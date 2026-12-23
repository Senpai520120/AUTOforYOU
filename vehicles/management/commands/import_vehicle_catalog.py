"""Loads makes, models and their other spellings from the owner's file (8.1). Adds only, never changes or deletes.

CSV (UTF-8, header): make,model,make_aliases,model_aliases - one model per row, aliases separated by «|».
JSON: [{"make": "Volkswagen", "aliases": ["VW"], "models": [{"name": "Golf", "aliases": []}]}]
"""
import csv
import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from vehicles.catalog import clean_name, get_or_create_make, get_or_create_model, normalize_key
from vehicles.models import VehicleMake, VehicleMakeAlias, VehicleModel, VehicleModelAlias


def _split(value) -> list:
    return [part for part in str(value or '').split('|') if normalize_key(part)]


def _read(path: Path) -> list[tuple]:
    """Rows of (make, make_aliases, model, model_aliases); model may be empty."""
    text = path.read_text(encoding='utf-8-sig')
    if path.suffix.lower() != '.json':
        reader = csv.DictReader(text.splitlines())
        if not {'make', 'model'} <= set(reader.fieldnames or ()):
            raise CommandError('CSV: потрібні колонки make, model.')
        return [(r['make'], _split(r.get('make_aliases')), r['model'], _split(r.get('model_aliases'))) for r in reader]
    rows = []
    for item in json.loads(text):
        rows.append((item['make'], item.get('aliases', []), '', []))
        rows += [(item['make'], [], m['name'], m.get('aliases', [])) for m in item.get('models', [])]
    return rows


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument('--file', default=settings.VEHICLE_CATALOG_FILE, help='csv або json')
        parser.add_argument('--dry-run', action='store_true', help='Лише порахувати, нічого не записувати')

    def handle(self, *args, **options):
        if not options['file']:
            raise CommandError('Вкажіть --file або VEHICLE_CATALOG_FILE.')
        try:
            rows = _read(Path(options['file']))
        except (OSError, ValueError, KeyError, TypeError) as err:
            raise CommandError(f'Не вдалося прочитати файл: {err}') from err
        with transaction.atomic():
            before = VehicleMake.objects.count(), VehicleModel.objects.count()
            for make_name, make_aliases, model_name, model_aliases in rows:
                if not clean_name(make_name):
                    continue
                make = get_or_create_make(make_name, VehicleMake)
                for alias in make_aliases:
                    VehicleMakeAlias.objects.get_or_create(alias=normalize_key(alias), defaults={'make': make})
                if clean_name(model_name):
                    model = get_or_create_model(make, model_name, VehicleModel)
                    for alias in model_aliases:
                        VehicleModelAlias.objects.get_or_create(model=model, alias=normalize_key(alias))
            makes = VehicleMake.objects.count() - before[0]
            models = VehicleModel.objects.count() - before[1]
            transaction.set_rollback(options['dry_run'])
        note = ' (dry-run, нічого не записано)' if options['dry_run'] else ''
        self.stdout.write(f'Нових марок: {makes}, моделей: {models}{note}')
