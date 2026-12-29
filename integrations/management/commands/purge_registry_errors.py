from django.core.management.base import BaseCommand

from integrations.models import RegistryReport


class Command(BaseCommand):
    help = (
        'Deletes cached RegistryReport records with the error field in the payload (it could contain an API key). '
        'By default dry-run: it only prints the count. Deletion requires the --confirm flag.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Only count (default).')
        parser.add_argument('--confirm', action='store_true', help='Really delete the records.')

    def handle(self, *args, **options):
        qs = RegistryReport.objects.filter(payload__has_key='error')
        count = qs.count()
        if options['confirm'] and not options['dry_run']:
            qs.delete()
            self.stdout.write(f'Deleted records: {count}')
        else:
            self.stdout.write(f'dry-run: records with error: {count}. To delete, add --confirm.')
