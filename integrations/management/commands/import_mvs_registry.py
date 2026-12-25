from django.core.management.base import BaseCommand, CommandError

from core.modules import module_enabled
from integrations.mvs import MvsImportError, run_import


class Command(BaseCommand):
    help = 'Loads the open MVS register of vehicle registrations from data.gov.ua (9.62).'

    def add_arguments(self, parser):
        parser.add_argument('--year', type=int, action='append', dest='years',
                            help='Year of the file, repeatable. Default: the newest and every year already loaded.')
        parser.add_argument('--force', action='store_true', 
                            help='Load even an unchanged file, and accept many bad or missing rows.')

    def handle(self, *args, **options):
        if not module_enabled('mvs_registry'):
            raise CommandError('MVS_REGISTRY_ENABLED=false: імпорт вимкнено.')
        try:
            batches = run_import(options['years'], options['force'])
        except MvsImportError as exc:
            raise CommandError(str(exc)) from exc
        if not batches:
            self.stdout.write('Нових файлів немає.')
        for batch in batches:
            self.stdout.write(
                f'{batch.source_year}: прочитано {batch.rows_read}, збережено {batch.rows_stored}, '
                f'пропущено {batch.rows_skipped}, зіпсованих {batch.rows_bad}, дані по {batch.slice_date}'
            )
