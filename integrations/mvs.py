"""Import of the open MVS register of vehicle registrations from data.gov.ua and lookup by VIN (9.62).

Every file is loaded into a new MvsImport in small batches; readers see only the active one of a year, so a failure
in the middle leaves the previous data as it was and no table is held for long. Owners, departments, colours and
plates are never stored.
"""
import codecs
import csv
import io
import json
import logging
import os
import re
import tempfile
import time
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

import httpx
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.safe_download import DownloadRejected, body_chunks, download_limited, host_allowed, make_client, open_checked

from .models import MvsImport, MvsImportStatus, MvsRegistration
from .validators import is_valid_vin, normalize_vin

logger = logging.getLogger(__name__)

DATASET_ID = '06779371-308f-42d7-895e-5a39833375f0'
DATASET_URL = f'https://data.gov.ua/dataset/{DATASET_ID}'
API_URL = f'https://data.gov.ua/api/3/action/package_show?id={DATASET_ID}'
LICENSE_NAME = 'CC BY 4.0'
LICENSE_URL = 'https://creativecommons.org/licenses/by/4.0/'
ALLOWED_HOSTS = ['data.gov.ua']
API_MAX_BYTES = 5 * 1024 * 1024
BATCH_SIZE = 2000
# A «running» import older than this belongs to a killed process. Longer than the task's time limit.
STALE_AFTER = timedelta(hours=4)
# A real line is a few hundred characters; a longer one is not read into memory as a whole.
MAX_LINE = 10_000
# Signs of a broken file: it does not replace the active one without --force.
MAX_BAD_SHARE = 0.05
MIN_ROWS_SHARE = 0.8
PASSENGER_KIND = 'ЛЕГКОВИЙ'

REQUIRED_COLUMNS = ('OPER', 'D_REG', 'BRAND', 'MODEL', 'VIN', 'MAKE_YEAR', 'KIND', 'FUEL', 'CAPACITY')
# Columns of the files of different years. Anything else means the format changed and must be looked at.
KNOWN_COLUMNS = frozenset(REQUIRED_COLUMNS) | {
    'PERSON', 'REG_ADDR_KOATUU', 'OPER_CODE', 'OPER_NAME', 'DEP_CODE', 'DEP', 'COLOR', 'PURPOSE', 'BODY',
    'POWER_KWT', 'OWN_WEIGHT', 'TOTAL_WEIGHT', 'N_REG_NEW',
}


class MvsImportError(Exception):
    """The register cannot be loaded; the text is safe to show and to log."""


# ─── Addresses and download ──────────────────────────────────────────────────


def _resource_year(resource):
    """Year of a yearly archive, from its name or file name. A period like z01012026 starts the year."""
    for text in (resource.get('name') or '', (resource.get('url') or '').rsplit('/', 1)[-1]):
        match = re.search(r'z0101(20\d\d)', text) or re.search(r'(?<!\d)(20\d\d)(?!\d)', text)
        if match:
            return int(match.group(1))
    return None


def fetch_resources(client):
    """{year: (url, modified)} of the zip archives of the dataset."""
    try:
        body = download_limited(client, API_URL, ALLOWED_HOSTS, API_MAX_BYTES)
        resources = json.loads(body)['result']['resources']
    except (DownloadRejected, httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise MvsImportError(f'data.gov.ua: не вдалося отримати список файлів ({type(exc).__name__}: {exc})') from exc
    found = {}
    for resource in resources:
        url = resource.get('url') or ''
        year = _resource_year(resource)
        if year is None or not url.lower().endswith('.zip'):
            continue
        modified = str(resource.get('last_modified') or resource.get('created') or '')[:40]
        if year not in found or modified > found[year][1]:
            found[year] = (url, modified)
    return found


def _on_the_portal(url):
    return host_allowed(url, ALLOWED_HOSTS)


def _download_archive(client, url, target):
    max_bytes = settings.MVS_REGISTRY_MAX_ARCHIVE_MB * 1024 * 1024
    deadline = time.monotonic() + settings.MVS_REGISTRY_DOWNLOAD_SECONDS
    with open_checked(client, url, _on_the_portal, deadline=deadline) as response:
        response.raise_for_status()
        for chunk in body_chunks(response, max_bytes=max_bytes, deadline=deadline):
            target.write(chunk)


# ─── Parsing ─────────────────────────────────────────────────────────────────


class _LimitedReader(io.RawIOBase):
    """Counts unpacked bytes: the size written in a zip header cannot be trusted (zip bomb)."""

    def __init__(self, source, budget):
        self.source, self.budget = source, budget

    def readable(self):
        return True

    def readinto(self, buffer):
        data = self.source.read(len(buffer))
        self.budget[0] -= len(data)
        if self.budget[0] < 0:
            raise MvsImportError(f'розпакований файл більший за {settings.MVS_REGISTRY_MAX_UNPACKED_MB} МБ')
        buffer[:len(data)] = data
        return len(data)


def _encoding(sample: bytes) -> str:
    if sample.startswith(codecs.BOM_UTF8):
        return 'utf-8-sig'
    try:
        # incremental: the sample may end in the middle of a letter
        codecs.getincrementaldecoder('utf-8')().decode(sample)
    except UnicodeDecodeError:
        return 'cp1251'
    return 'utf-8'


def _lines(text):
    """Lines of at most MAX_LINE characters; a longer one is dropped and comes out empty, so it counts as bad."""
    while line := text.readline(MAX_LINE):
        if len(line) == MAX_LINE and not line.endswith(('\n', '\r')):
            while (rest := text.readline(MAX_LINE)) and not rest.endswith(('\n', '\r')):
                pass
            line = '\n'
        yield line


def _csv_rows(archive_path):
    """(header index, row) of every CSV file in the archive; row is None for a line the parser rejects."""
    budget = [settings.MVS_REGISTRY_MAX_UNPACKED_MB * 1024 * 1024]
    try:
        with zipfile.ZipFile(archive_path) as archive:
            names = [name for name in archive.namelist() if name.lower().endswith('.csv')]
            if not names:
                raise MvsImportError('в архіві немає CSV-файлу')
            for name in names:
                with archive.open(name) as member:
                    buffered = io.BufferedReader(_LimitedReader(member, budget), 64 * 1024)
                    encoding = _encoding(buffered.peek(64 * 1024))
                    text = io.TextIOWrapper(buffered, encoding, errors='replace', newline='')
                    reader = csv.reader(_lines(text), delimiter=';')
                    index = _header_index(next(reader, []))
                    while True:
                        try:
                            row = next(reader)
                        except StopIteration:
                            break
                        except csv.Error:
                            row = None
                        yield index, row
    except zipfile.BadZipFile as exc:
        raise MvsImportError('пошкоджений zip-архів') from exc


def _header_index(header):
    names = [name.strip().upper() for name in header]
    if 'OPER' not in names:
        # the file of 2026 names the column by its SQL expression: CD.OPER_CODE||'-'||CD.OPERAS
        operation = [position for position, name in enumerate(names) if re.search(r'\bOPER_CODE\b', name)]
        if len(operation) == 1:
            names[operation[0]] = 'OPER'
    missing = [name for name in REQUIRED_COLUMNS if name not in names]
    unknown = [name for name in names if name not in KNOWN_COLUMNS]
    if missing or unknown:
        raise MvsImportError(
            f'формат файлу змінився. Немає колонок: {", ".join(missing) or "-"}; '
            f'незнайомі колонки: {", ".join(unknown)[:300] or "-"}'
        )
    return {name: position for position, name in enumerate(names)}


def _parse_date(value):
    for pattern in ('%d.%m.%Y', '%Y-%m-%d', '%d.%m.%y'):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    return None


def _parse_int(value, low, high):
    try:
        number = Decimal(value.replace(',', '.'))
    except InvalidOperation:
        return None
    return int(number) if number.is_finite() and low <= number <= high else None


def parse_row(index, row):
    """('store', fields), ('skip', None) for a row that is not kept, ('bad', None) for a broken one."""
    if row is None or len(row) != len(index):
        return 'bad', None

    def cell(name):
        return row[index[name]].strip()

    if cell('KIND').upper() != PASSENGER_KIND:
        return 'skip', None
    vin = normalize_vin(cell('VIN'))
    if not is_valid_vin(vin):
        return 'skip', None
    reg_date = _parse_date(cell('D_REG'))
    operation = cell('OPER')
    if reg_date is None or reg_date > date.today() or not operation:
        return 'bad', None
    code = re.match(r'\d+', operation)
    fields = {
        'vin': vin,
        'reg_date': reg_date,
        'operation': code.group() if code else operation[:120],
        'make': cell('BRAND')[:60],
        'model': cell('MODEL')[:80],
        'make_year': _parse_int(cell('MAKE_YEAR'), 1900, 2100),
        'engine_cc': _parse_int(cell('CAPACITY'), 1, 30000),
        'fuel': cell('FUEL')[:60],
    }
    if any('\x00' in value or '�' in value for value in fields.values() if isinstance(value, str)):
        return 'bad', None
    return 'store', fields


# ─── Import ──────────────────────────────────────────────────────────────────


def _delete_rows(batch):
    rows = MvsRegistration.objects.filter(batch=batch)
    while ids := list(rows.values_list('pk', flat=True)[:BATCH_SIZE]):
        MvsRegistration.objects.filter(pk__in=ids).delete()


def _drop_leftovers():
    """Rows of replaced, failed and abandoned imports; the journal records stay."""
    MvsImport.objects.filter(status=MvsImportStatus.RUNNING, started_at__lt=timezone.now() - STALE_AFTER).update(
        status=MvsImportStatus.FAILED, finished_at=timezone.now(), error='Перервано: процес не завершив імпорт.')
    stale = MvsImport.objects.exclude(status__in=[MvsImportStatus.ACTIVE, MvsImportStatus.RUNNING])
    for batch in stale.filter(registrations__isnull=False).distinct():
        _delete_rows(batch)


def _start(year, url, modified):
    """The only running import: the database refuses a second one, whatever process asks."""
    try:
        with transaction.atomic():
            return MvsImport.objects.create(source_year=year, resource_url=url[:500], resource_modified=modified)
    except IntegrityError as exc:
        raise MvsImportError('інший імпорт ще виконується; спробуйте пізніше') from exc


def _check_against_active(batch, active, force):
    if active and active.slice_date and batch.slice_date < active.slice_date:
        raise MvsImportError(
            f'файл старіший за діючий (дані по {batch.slice_date} проти {active.slice_date}); залишено діючий')
    if force:
        return
    if batch.rows_bad > batch.rows_read * MAX_BAD_SHARE:
        raise MvsImportError(
            f'зіпсованих рядків {batch.rows_bad} з {batch.rows_read}: перевірте файл або запустіть з --force')
    if active and batch.rows_stored < active.rows_stored * MIN_ROWS_SHARE:
        raise MvsImportError(
            f'записів {batch.rows_stored} проти {active.rows_stored} у діючих даних: '
            f'перевірте файл або запустіть з --force')


def _activate(batch, force):
    with transaction.atomic():
        # a run that was taken for dead meanwhile must not switch its data on
        if not MvsImport.objects.select_for_update().filter(pk=batch.pk, status=MvsImportStatus.RUNNING).exists():
            raise MvsImportError('імпорт визнано перерваним, дані не увімкнено')
        current = MvsImport.objects.select_for_update().filter(
            source_year=batch.source_year, status=MvsImportStatus.ACTIVE)
        _check_against_active(batch, current.first(), force)
        current.update(status=MvsImportStatus.REPLACED)
        batch.status = MvsImportStatus.ACTIVE
        batch.finished_at = timezone.now()
        batch.save()


def load_archive(batch, archive_path):
    pending, last_date = [], None
    for index, row in _csv_rows(archive_path):
        batch.rows_read += 1
        verdict, fields = parse_row(index, row)
        if verdict == 'skip':
            batch.rows_skipped += 1
        elif verdict == 'bad':
            batch.rows_bad += 1
        else:
            last_date = max(last_date or fields['reg_date'], fields['reg_date'])
            pending.append(MvsRegistration(batch=batch, **fields))
            if len(pending) >= BATCH_SIZE:
                MvsRegistration.objects.bulk_create(pending, ignore_conflicts=True)
                pending = []
    MvsRegistration.objects.bulk_create(pending, ignore_conflicts=True)
    batch.rows_stored = MvsRegistration.objects.filter(batch=batch).count()
    batch.slice_date = last_date
    if not batch.rows_stored:
        raise MvsImportError('у файлі немає жодного запису легкового авто з VIN; попередні дані залишено')


def import_year(client, year, url, modified, force=False):
    """One yearly archive into a new batch, switched on only when it is complete and looks sound."""
    batch = _start(year, url, modified)
    path = None
    try:
        with tempfile.NamedTemporaryFile(suffix='.zip', delete=False) as target:
            path = target.name
            _download_archive(client, url, target)
        # outside the block above: the file is complete and closed before it is read
        load_archive(batch, path)
        _activate(batch, force)
    except BaseException as exc:  # also the soft time limit and Ctrl+C: the journal must not stay «running»
        batch.status = MvsImportStatus.FAILED
        batch.finished_at = timezone.now()
        batch.error = f'{type(exc).__name__}: {exc}'[:500]
        batch.save()
        logger.error('mvs_import.failed year=%s error=%s', year, batch.error)
        _delete_rows(batch)
        raise
    finally:
        if path:
            os.remove(path)
    logger.info('mvs_import.done year=%s read=%s stored=%s skipped=%s bad=%s', year, batch.rows_read,
                batch.rows_stored, batch.rows_skipped, batch.rows_bad)
    _drop_leftovers()
    return batch


def run_import(years=None, force=False):
    """Loads the archives of `years`; by default the newest one and every year already loaded.

    A file whose address and date did not change is not downloaded again. `force` loads it anyway and accepts many
    bad or missing rows; an older file never replaces newer data.
    """
    _drop_leftovers()
    with make_client() as client:
        resources = fetch_resources(client)
        if not resources:
            raise MvsImportError('на data.gov.ua не знайдено жодного річного zip-архіву')
        loaded = set(MvsImport.objects.filter(status=MvsImportStatus.ACTIVE).values_list('source_year', flat=True))
        if not years:
            years = loaded & resources.keys() | {max(resources)}
        missing = sorted(set(years) - resources.keys())
        if missing:
            raise MvsImportError(f'немає архіву за роки: {", ".join(map(str, missing))}')
        done, failed = [], []
        for year in sorted(years):
            url, modified = resources[year]
            unchanged = MvsImport.objects.filter(source_year=year, status=MvsImportStatus.ACTIVE,
                                                 resource_url=url[:500], resource_modified=modified)
            if force or not unchanged.exists():
                try:
                    done.append(import_year(client, year, url, modified, force))
                except (DownloadRejected, httpx.HTTPError) as exc:
                    failed.append(f'{year}: не вдалося завантажити архів: {exc}')
                except MvsImportError as exc:
                    failed.append(f'{year}: {exc}')
    if failed:  # after the loop: a broken archive of an old year must not hold back the newer ones
        raise MvsImportError('; '.join(failed))
    return done
