"""Check the active auction fees in the DB against the CSV from the repository (9.51, step b).
Read-only, no network.

Exit code 1 - there is a mismatch. Once a quarter: open the public Copart and IAA pages
(addresses in the CSV, column source_url), update the CSV, run this command,
apply `seed_auction_fees --update`.
Run: python manage.py check_fee_tables [--date YYYY-MM-DD]
"""
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from pricing import fee_tables
from pricing.calculator import FEES_STALE_DAYS


class Command(BaseCommand):
    help = 'Compare the current auction fees in the DB with pricing/data/*.csv (a mismatch = exit code 1)'

    def add_arguments(self, parser):
        parser.add_argument('--date', help='Date to check against (default today), YYYY-MM-DD')

    def handle(self, *args, **options):
        on_date = date.fromisoformat(options['date']) if options['date'] else timezone.localdate()
        tier_rows = fee_tables.load_tier_rows()
        fixed_rows = fee_tables.load_fixed_rows()
        found = fee_tables.compare_with_db(on_date, tier_rows, fixed_rows)

        oldest = min(r['checked_at'] for r in (*tier_rows, *fixed_rows))
        age = (on_date - oldest).days
        self.stdout.write(f'CSV: tiers {len(tier_rows)}, fixed fees {len(fixed_rows)}; '
                          f'oldest check against the source: {oldest} ({age} days).')
        if age > FEES_STALE_DAYS:
            self.stdout.write(self.style.WARNING(
                f'The CSV was checked against the auction sites more than {FEES_STALE_DAYS} days ago: time to re-read the pages.'))
        if not found:
            self.stdout.write(self.style.SUCCESS('DB matches the CSV.'))
            return
        for d in found:
            self.stdout.write(self.style.ERROR(str(d)))
        raise CommandError(f'Mismatches: {len(found)}. Apply the CSV: python manage.py seed_auction_fees --update')
