"""
Management command: import_lot

Manual / script import of a lot into Vehicle + Listing.

Examples:
  python manage.py import_lot --seller-email broker@example.com --json '{"vin":"...","make":"Honda",...}'
  python manage.py import_lot --file /path/to/lot.json

Without --seller-email the seller is taken from LOTS_IMPORT_SELLER_EMAIL.
"""
import json
import sys

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from core.modules import module_enabled
from integrations.base import MODE_OFF, resolve_mode
from integrations.importer import import_lot
from integrations.providers import ManualLotProvider

User = get_user_model()


class Command(BaseCommand):
    help = 'Imports an auction lot into Vehicle + Listing.'

    def add_arguments(self, parser):
        parser.add_argument('--json', dest='json_str', help='JSON string with the lot data')
        parser.add_argument('--file', dest='json_file', help='Path to the JSON file with the lot data')
        parser.add_argument(
            '--seller-email', default=None,
            help='Seller email (must exist in the DB). Defaults to LOTS_IMPORT_SELLER_EMAIL.',
        )

    def handle(self, *args, **options):
        if not module_enabled('lots'):
            raise CommandError('The lots module is frozen (LOTS_ENABLED=false). Import is disabled.')
        if resolve_mode('lots', False, needs_credentials=False).mode == MODE_OFF:
            raise CommandError('Lot import is disabled (LOTS_MODE).')
        seller = self._resolve_seller(options['seller_email'])

        lot_data = ManualLotProvider().fetch_lot(self._load_json(options))
        if lot_data.get('error'):
            raise CommandError(lot_data['error'])

        vehicle, listing, created = import_lot(lot_data, seller=seller)

        action = 'Created' if created else 'Updated'
        self.stdout.write(self.style.SUCCESS(
            f'{action}: Vehicle #{vehicle.id} ({vehicle.vin}), '
            f'Listing #{listing.id} [{listing.status}]'
        ))

    def _load_json(self, options) -> dict:
        json_str = options.get('json_str')
        json_file = options.get('json_file')

        if json_str:
            try:
                return json.loads(json_str)
            except json.JSONDecodeError as exc:
                raise CommandError(f'Invalid JSON: {exc}')

        if json_file:
            try:
                with open(json_file) as f:
                    return json.load(f)
            except (OSError, json.JSONDecodeError) as exc:
                raise CommandError(f'File read error: {exc}')

        # Read from stdin if there is any
        if not sys.stdin.isatty():
            try:
                return json.load(sys.stdin)
            except json.JSONDecodeError as exc:
                raise CommandError(f'Invalid JSON from stdin: {exc}')

        raise CommandError('Specify --json, --file or pass JSON via stdin')

    def _resolve_seller(self, email: str | None):
        email = email or settings.LOTS_IMPORT_SELLER_EMAIL
        if not email:
            raise CommandError('Specify --seller-email or LOTS_IMPORT_SELLER_EMAIL in .env.')
        try:
            return User.objects.get(email=email)
        except User.DoesNotExist:
            raise CommandError(f'User {email} not found')
