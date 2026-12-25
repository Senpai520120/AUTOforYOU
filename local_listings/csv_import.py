"""9.22: many ads of a verified dealer from one CSV file.

Every row goes through the serializer of the ordinary form, so limits, the contact antispam, VIN rules and the phone
rule are the same. The ads are saved as drafts: photos are added afterwards and the owner submits each one.
A check is the same run inside a transaction that is rolled back, so both steps always agree.
"""
import csv
import io
from collections import Counter

from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import APIException, ValidationError

from leads.exports import csv_safe
from users.new_account import check_new_ad, lock_users
from vehicles.catalog import resolve_make, resolve_model
from vehicles.models import VehicleModel

from .models import City, ImportOrigin, LocalListing, Region
from .places import normalize_place_name
from .serializers import LocalListingCreateSerializer
from .submission import OwnerRequest

REQUIRED_COLUMNS = (
    'make', 'model', 'year', 'mileage_km', 'fuel_type', 'transmission', 'body_type', 'drive_type', 'color',
    'customs_cleared', 'accident', 'price', 'currency', 'region', 'city',
)
OPTIONAL_COLUMNS = (
    'external_id', 'vin', 'engine_cc', 'doors', 'condition', 'price_type', 'import_origin', 'description',
    'engine_power_hp', 'owners_count', 'was_taxi', 'exchange', 'exchange_note', 'auction_history_url',
    'plate_number', 'contact_phone', 'show_vin', 'show_plate',
)
COLUMNS = REQUIRED_COLUMNS + OPTIONAL_COLUMNS

_CHOICES = {
    'fuel_type': LocalListing.FuelType, 'transmission': LocalListing.Transmission,
    'body_type': LocalListing.BodyType, 'condition': LocalListing.Condition, 'drive_type': LocalListing.DriveType,
    'color': LocalListing.Color, 'currency': LocalListing.Currency, 'price_type': LocalListing.PriceType,
    'import_origin': ImportOrigin,
}
_BOOLEANS = ('customs_cleared', 'accident', 'was_taxi', 'exchange', 'show_vin', 'show_plate')
_NUMBERS = ('year', 'mileage_km', 'engine_cc', 'doors', 'engine_power_hp', 'owners_count', 'price')
_YES_NO = {'так': True, 'ні': False}
_SERIALIZER_COLUMNS = {'make_id': 'make', 'model_id': 'model', 'non_field_errors': '', 'detail': ''}
_MAX_COLUMNS = 100  # the template has about thirty: a huge header is not a table of cars
_EXTERNAL_ID_MAX = LocalListing._meta.get_field('external_id').max_length

OK, DUPLICATE, ERROR = 'ok', 'duplicate', 'error'


def _file_error(text: str) -> ValidationError:
    return ValidationError({'file': [text]})


def _decode(data: bytes) -> str:
    if not data.strip():
        raise _file_error('Файл порожній.')
    if b'\x00' in data:
        raise _file_error('Це не CSV-файл. Збережіть таблицю як «CSV» і завантажте ще раз.')
    for encoding in ('utf-8-sig', 'cp1251'):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise _file_error('Не вдалося прочитати файл. Збережіть його в кодуванні UTF-8.')


def read_file(upload) -> tuple[list[tuple[int, dict, bool]], list[str]]:
    size_limit = settings.LOCAL_LISTING_CSV_MAX_SIZE_MB
    if upload.size > size_limit * 1024 * 1024:
        raise _file_error(f'Файл завеликий: не більше {size_limit} МБ.')
    return read_table(upload.read(), settings.LOCAL_LISTING_CSV_MAX_ROWS)


def read_table(data: bytes, row_limit: int) -> tuple[list[tuple[int, dict, bool]], list[str]]:
    """([(row number as in a spreadsheet, {column: cell}, has extra cells)], unknown columns).

    Nothing of ``data`` is repeated in an error before its header proves to be a table of cars.
    """
    text = _decode(data)
    header_line = text.split('\n', 1)[0]
    delimiter = ';' if header_line.count(';') > header_line.count(',') else ','
    # one record at a time: a small file of blank lines or of too many rows must not take much memory
    records = csv.reader(io.StringIO(text, newline=''), delimiter=delimiter)
    try:
        header = _header(next(records, []))
        rows = []
        for number, cells in enumerate(records, start=2):
            if not any(cell.strip() for cell in cells):
                continue
            if len(rows) == row_limit:
                raise _file_error(f'Забагато рядків: не більше {row_limit} за один раз.')
            values = {name: cell.strip() for name, cell in zip(header, cells) if name in COLUMNS}
            rows.append((number, values, any(cell.strip() for cell in cells[len(header):])))
    except csv.Error:
        raise _file_error('Файл пошкоджений: перевірте лапки в комірках.') from None
    if not rows:
        raise _file_error('У файлі немає жодного рядка з авто.')
    return rows, [name for name in header if name and name not in COLUMNS]


def _header(cells: list[str]) -> list[str]:
    if len(cells) > _MAX_COLUMNS:
        raise _file_error(f'Забагато колонок: не більше {_MAX_COLUMNS}. Візьміть за основу шаблон.')
    header = [name.strip().lower() for name in cells]
    if missing := [name for name in REQUIRED_COLUMNS if name not in header]:
        raise _file_error(f'У першому рядку немає колонок: {", ".join(missing)}. Візьміть за основу шаблон.')
    if repeated := sorted(name for name, times in Counter(header).items() if name and times > 1):
        raise _file_error(f'Колонки повторюються: {", ".join(repeated)}.')
    return header


def _choice(column: str, cell: str) -> str:
    """The code of a choice, written either as the code or as its Ukrainian label."""
    wanted = cell.casefold()
    for value, label in _CHOICES[column].choices:
        if wanted in (value.casefold(), label.casefold()):
            return value
    return cell  # the serializer refuses it with its own text


def _region(text: str):
    wanted = normalize_place_name(text).removesuffix(' область')
    for region in Region.objects.all():
        if wanted in (region.slug, normalize_place_name(region.name).removesuffix(' область')):
            return region
    return None


def _city(region, text: str):
    found = list(City.objects.filter(region=region, search_name=normalize_place_name(text), is_active=True))
    if len(found) > 1:
        found = [city for city in found if city.is_major]
    return found[0] if len(found) == 1 else None


def row_data(values: dict) -> tuple[dict, dict]:
    """(data for the serializer, {column: error} of what could not be looked up). Empty cells are left out."""
    data, errors = {}, {}
    for column, cell in values.items():
        if not cell or column in ('make', 'model', 'region', 'city', 'external_id'):
            continue
        if column in _CHOICES:
            cell = _choice(column, cell)
        elif column in _BOOLEANS:
            cell = _YES_NO.get(cell.casefold(), cell)
        elif column in _NUMBERS:
            cell = ''.join(cell.split()).replace(',', '.')  # «12 500,50» as a spreadsheet writes it
        data[column] = cell

    if make_text := values.get('make'):
        make = resolve_make(make_text)
        if make is None:
            errors['make'] = f'Марки «{make_text}» немає в довіднику.'
        else:
            data['make_id'] = make.pk
            if model_text := values.get('model'):
                model = resolve_model(make, model_text)
                if model is None:
                    errors['model'] = f'Моделі «{model_text}» немає в довіднику цієї марки.'
                else:
                    data['model_id'] = model.pk
    if region_text := values.get('region'):
        region = _region(region_text)
        if region is None:
            errors['region'] = f'Області «{region_text}» немає в довіднику.'
        else:
            data['region'] = region.pk
            if city_text := values.get('city'):
                city = _city(region, city_text)
                if city is None:
                    errors['city'] = f'У цій області не знайдено населений пункт «{city_text}».'
                else:
                    data['city'] = city.pk
    return data, errors


def _messages(detail) -> list[str]:
    if isinstance(detail, dict):
        return [text for value in detail.values() for text in _messages(value)]
    if isinstance(detail, list):
        return [text for value in detail for text in _messages(value)]
    return [str(detail)]


def column_errors(detail) -> list[dict]:
    if not isinstance(detail, dict):
        detail = {'detail': detail}
    return [
        {'column': _SERIALIZER_COLUMNS.get(field, field), 'message': ' '.join(_messages(value))}
        for field, value in detail.items()
    ]


def _existing_ad(user, external_id: str, attrs: dict) -> tuple[str, int | None]:
    """(what matched, id) of the seller's own ad that this row would repeat."""
    own = LocalListing.objects.filter(owner=user).exclude(status=LocalListing.Status.DELETED)
    vin = attrs.get('vin', '')
    lookups = []
    if external_id:
        lookups.append(('external_id', {'external_id': external_id}))
    if vin:
        lookups.append(('vin', {'vin': vin}))
    if not lookups:  # nothing names the car: the same description of it is the same car
        lookups.append(('', {name: attrs.get(name, empty) for name, empty in (
            ('make_ref', None), ('model_ref', None), ('year', None), ('mileage_km', None), ('price', None),
            ('currency', None), ('engine_cc', None), ('fuel_type', ''), ('color', ''), ('city', None),
            ('description', ''),
        )}))
    for matched, lookup in lookups:
        if pk := own.filter(**lookup).values_list('pk', flat=True).first():
            return matched, pk
    return '', None


def _duplicate_text(matched: str, pk: int, created: dict) -> str:
    what = {'external_id': 'з таким external_id', 'vin': 'з таким VIN'}.get(matched, 'з такими самими даними')
    if pk in created:
        return f'Повтор рядка {created[pk]} (авто {what}).'
    return f'У вас уже є оголошення {what}: №{pk}.'


def _draft_limit_error(user) -> str:
    limit = settings.LOCAL_LISTING_MAX_DRAFTS
    if limit <= 0 or user.is_partner or LocalListing.objects.filter(owner=user, status=LocalListing.Status.DRAFT).count() < limit:
        return ''
    return f'Досягнуто ліміт чернеток ({limit}). Надішліть їх на перевірку або видаліть зайві.'


def import_row(user, values: dict, extra_cells: bool, confirmations: dict, created: dict) -> tuple:
    """(status, errors, id of the new draft). Call inside a transaction."""
    data, errors = row_data(values)
    external_id = values.get('external_id', '')
    if len(external_id) > _EXTERNAL_ID_MAX:
        errors['external_id'] = f'Не довше {_EXTERNAL_ID_MAX} символів.'
    if extra_cells:
        errors[''] = 'У рядку більше значень, ніж колонок. Перевірте роздільник і лапки.'

    lock_users(user.pk)  # the same file sent twice at once must not pass the duplicate check twice
    serializer = LocalListingCreateSerializer(
        data={**data, **confirmations}, context={'request': OwnerRequest(user), 'as_draft': True})
    if not serializer.is_valid() or errors:
        found = {item['column']: item['message'] for item in column_errors(serializer.errors)}
        for column, parent in (('model', 'make'), ('city', 'region')):
            if parent in errors and values.get(column):
                found.pop(column, None)  # it cannot be looked up without its parent: not a mistake of its own
        return ERROR, [{'column': c, 'message': m} for c, m in {**found, **errors}.items()], None

    matched, pk = _existing_ad(user, external_id, serializer.validated_data)
    if pk:
        return DUPLICATE, [{'column': matched, 'message': _duplicate_text(matched, pk, created)}], None
    if error := _draft_limit_error(user):
        return ERROR, [{'column': '', 'message': error}], None
    try:
        with transaction.atomic():
            check_new_ad(user)
            listing = serializer.save(external_id=external_id)
    except APIException as error:  # contacts in the text, a new-account limit
        return ERROR, column_errors(error.detail), None
    return OK, [], listing.pk


def run_import(user, rows, *, confirmations: dict, dry_run: bool) -> list[dict]:
    """One result per row. A row is saved entirely or not at all and does not stop the others."""
    def process() -> list[dict]:
        results, created = [], {}
        for number, values, extra_cells in rows:
            with transaction.atomic():
                status, errors, pk = import_row(user, values, extra_cells, confirmations, created)
            if pk:
                created[pk] = number
            title = ' '.join(filter(None, (values.get(name) for name in ('make', 'model', 'year'))))
            results.append({
                'row': number, 'title': title, 'status': status, 'errors': errors,
                'listing_id': None if dry_run else pk,
            })
        return results

    if not dry_run:
        return process()
    with transaction.atomic():
        results = process()
        transaction.set_rollback(True)
    return results


def template_csv() -> str:
    """Headers and one example row with names from the live catalogue, as UTF-8 with BOM for Excel."""
    models = VehicleModel.objects.filter(is_active=True, make__is_active=True).select_related('make')
    car = models.filter(make__slug='toyota', slug='camry').first() or models.order_by('make__name', 'name').first()
    city = City.objects.filter(is_active=True).select_related('region').order_by('-is_major', 'name', 'pk').first()
    example = {
        'make': car.make.name if car else '', 'model': car.name if car else '', 'year': 2019, 'mileage_km': 85000,
        'fuel_type': LocalListing.FuelType.PETROL.label, 'transmission': LocalListing.Transmission.AUTO.label,
        'body_type': LocalListing.BodyType.SEDAN.label, 'drive_type': LocalListing.DriveType.FRONT.label,
        'color': LocalListing.Color.BLACK.label, 'customs_cleared': 'так', 'accident': 'ні', 'price': 15500,
        'currency': LocalListing.Currency.USD.value, 'region': city.region.name if city else '',
        'city': city.name if city else '', 'external_id': 'EXAMPLE-1', 'engine_cc': 2500,
        'description': 'Приклад: замініть цей рядок своїм авто',
    }
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=';')  # what a Ukrainian Excel opens into columns
    writer.writerow(COLUMNS)
    writer.writerow([csv_safe(example.get(name, '')) for name in COLUMNS])
    return '\ufeff' + buffer.getvalue()
