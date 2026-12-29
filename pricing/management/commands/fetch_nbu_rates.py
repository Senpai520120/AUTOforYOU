"""
Management command: updates ExchangeRate from the NBU API (free, no key).

Source: https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange
Supports the --date YYYYMMDD parameter to get the rate for a specific date.
Without the parameter - the current rate (today's date per NBU).

For customs it matters: the customs value is recalculated at the NBU rate
on the CLEARANCE DATE (not "today"), so the command takes the date explicitly.
"""
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from pricing.nbu import refresh_rates
from pricing.tasks import NBU_RETRYABLE


class Command(BaseCommand):
    help = 'Get USD/UAH and EUR/UAH rates from the NBU API and save them to ExchangeRate'

    def add_arguments(self, parser):
        parser.add_argument(
            '--date',
            metavar='YYYYMMDD',
            help='Rate date in YYYYMMDD format (default: today)',
        )

    def handle(self, *args, **options):
        raw_date = options.get('date')
        if raw_date:
            try:
                rate_date = date(int(raw_date[:4]), int(raw_date[4:6]), int(raw_date[6:8]))
            except (ValueError, IndexError):
                raise CommandError(f'Invalid date format: {raw_date!r}. Expected YYYYMMDD.')
        else:
            rate_date = timezone.localdate()

        try:
            updated = refresh_rates(rate_date)
        except NBU_RETRYABLE as exc:
            raise CommandError(f'NBU request error: {type(exc).__name__}')

        if updated:
            for item in updated:
                self.stdout.write(self.style.SUCCESS(f'Updated: {item} on {rate_date}'))
            self.stdout.write(f'Done. Updated: {", ".join(updated)}')
        else:
            self.stdout.write(self.style.WARNING('No rate was updated.'))
