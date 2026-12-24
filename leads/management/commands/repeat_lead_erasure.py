from importlib import import_module

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import transaction

# The data migrations themselves, so that the command and the deployment cannot differ. The order matters:
# the first one marks the erased requests, the others look for the mark.
STEPS = (
    ('0024_mark_erased_leads', 'mark_erased'),
    ('0025_erase_status_notes', 'erase_status_notes'),
    ('0026_erase_city_and_car', 'erase_city_and_car'),
)


class Command(BaseCommand):
    help = 'Repeats the data migrations of the erasure for requests an old worker erased during a deployment.'

    @transaction.atomic
    def handle(self, *args, **options):
        for migration, function in STEPS:
            getattr(import_module(f'leads.migrations.{migration}'), function)(apps, None)
        self.stdout.write('Done.')
