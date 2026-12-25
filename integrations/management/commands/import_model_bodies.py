import os
import tempfile
from collections import Counter, defaultdict

import httpx
from django.core.management.base import BaseCommand, CommandError

from core.safe_download import DownloadRejected, make_client
from integrations.mvs import PASSENGER_KIND, MvsImportError, _csv_rows, _download_archive, fetch_resources
from vehicles.bodies import save_usual_bodies


def count_bodies(archive_path) -> dict[tuple[str, str], Counter]:
    counts = defaultdict(Counter)
    for index, row in _csv_rows(archive_path):
        if row is None or len(row) != len(index):
            continue
        if 'BODY' not in index:
            raise MvsImportError('у файлі немає колонки BODY')
        make, model, body, kind = (row[index[name]].strip() for name in ('BRAND', 'MODEL', 'BODY', 'KIND'))
        if kind.upper() == PASSENGER_KIND:
            counts[make, model][body.upper()] += 1
    if not counts:
        raise MvsImportError('у файлі немає легкових авто')
    return counts


class Command(BaseCommand):
    help = 'Learns the usual bodies of the catalogue models from the newest yearly file of the open MVS register.'

    def handle(self, *args, **options):
        path = None
        try:
            with make_client() as client:
                resources = fetch_resources(client)
                if not resources:
                    raise CommandError('На data.gov.ua не знайдено жодного річного архіву.')
                with tempfile.NamedTemporaryFile(suffix='.zip', delete=False) as target:
                    path = target.name
                    _download_archive(client, resources[max(resources)][0], target)
            updated = save_usual_bodies(count_bodies(path))
        except (DownloadRejected, httpx.HTTPError, MvsImportError) as exc:
            raise CommandError(f'Кузови не оновлено: {exc}') from exc
        finally:
            if path:
                os.remove(path)
        self.stdout.write(f'{max(resources)}: моделей з підказкою про кузов: {updated}')
