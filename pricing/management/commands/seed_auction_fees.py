"""
Copart and IAAI auction fee grids.

Two sources (9.51):
- public auction pages, recorded by hand in the CSV `pricing/data/` (with `source_url` and `checked_at`):
  Copart public and licensed (<25 cars/year), IAA public, fixed Copart and IAA fees, virtual bid by price;
- baseline in this file, marked «# baseline»: the Copart broker grid, the IAA licensed grid,
  IAA environmental. There is no public source for them: the real rates are your broker's tariff.
Run: python manage.py seed_auction_fees [--clear] [--force] [--update]

Container start safety (1.18, E2): each table (AuctionFeeTier, AuctionFixedFee) is seeded
only if it is empty. Records deleted or closed by the admin are not revived. `--force` creates
the missing records by key (without valid_from) and prints how many were created.
`--update` brings the rates from the CSV up to date: mismatching active records are closed with
the end date «по», new ones are created, nothing is deleted (edits in the admin for CSV groups
will be closed, groups outside the CSV are not touched).
"""
from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand

from pricing import fee_tables
from pricing.models import AuctionFeeTier, AuctionFixedFee

TODAY = date(2026, 1, 1)   # baseline date; update before deploy


class Command(BaseCommand):
    help = 'Creates baseline Copart/IAAI buyer fee grids (check against the broker tariff!)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--clear', action='store_true',
            help='Delete all existing records before filling',
        )
        parser.add_argument(
            '--update', action='store_true',
            help='Bring the rates from the CSV (public pages) up to date: close the mismatching ones, create new ones.',
        )
        parser.add_argument(
            '--force', action='store_true',
            help='Create missing records also in non-empty tables',
        )

    def handle(self, *args, **options):
        if options['update']:
            result = fee_tables.apply_csv()
            self.stdout.write(self.style.SUCCESS(
                'Grids from the CSV applied: '
                f"tiers closed {result['tiers_closed']}, created {result['tiers_created']}; "
                f"fixed fees closed {result['fixed_closed']}, created {result['fixed_created']}."
            ))
            return

        if options['clear']:
            AuctionFeeTier.objects.all().delete()
            AuctionFixedFee.objects.all().delete()
            self.stdout.write('Existing records deleted.')

        # The decision «seed or skip» is made once, before filling (otherwise the second grid would see the first).
        self.seed_tiers = options['force'] or not AuctionFeeTier.objects.exists()
        self.seed_fixed = options['force'] or not AuctionFixedFee.objects.exists()
        if not self.seed_tiers:
            self.stdout.write('  AuctionFeeTier: skipped, the table is not empty.')
        if not self.seed_fixed:
            self.stdout.write('  AuctionFixedFee: skipped, the table is not empty.')

        self._seed_csv()
        self._seed_copart_broker()
        self._seed_iaai_licensed()
        self._seed_iaai_fixed_fees()

        self.stdout.write(self.style.SUCCESS(
            'Baseline grids created. '
            'IMPORTANT: check against the official auction price list and the broker tariff!'
        ))

    # ── Public pages (CSV) ──────────────────────────────────────────────────

    def _seed_csv(self):
        """Rates with `source_url`/`checked_at` from pricing/data/*.csv; only the missing ones are created by key."""
        if self.seed_tiers:
            count = 0
            for row in fee_tables.load_tier_rows():
                key = {f: row[f] for f in fee_tables.TIER_KEY}
                if not AuctionFeeTier.objects.filter(**key).exists():
                    AuctionFeeTier.objects.create(**{f: row[f] for f in fee_tables.TIER_CREATE})
                    count += 1
            self.stdout.write(f'  buyer fee from the CSV: {count} tiers created.')
        if self.seed_fixed:
            count = 0
            for row in fee_tables.load_fixed_rows():
                key = {f: row[f] for f in fee_tables.FIXED_KEY}
                if not AuctionFixedFee.objects.filter(**key).exists():
                    AuctionFixedFee.objects.create(**{f: row[f] for f in fee_tables.FIXED_CREATE})
                    count += 1
            self.stdout.write(f'  fixed fees from the CSV: {count} created.')

    # ── Copart, broker (baseline: there is no public page) ─────────────────────

    def _seed_copart_broker(self):
        """
        Copart broker, secured/unsecured. There is no public grid: the broker's tariff.
        ~6% of the bid (min ~$100 → expressed via flat for the lower range).
        # baseline — check against the official grid and the broker's tariff
        """
        for member in ('broker',):
            secured_tiers = [
                # $0–1666.99: flat $100 (6% of 1666 ≈ $100 — expressed via floor)
                (0,    '1666.99',  100,   None),   # baseline min fee
                (1667, None,  None,  '0.0600'),  # 6% baseline
            ]
            self._bulk_create_tiers('copart', member, 'secured', 'any', secured_tiers)

            # unsecured — more expensive (~8%)
            unsecured_tiers = [
                (0,    '1249.99',  100,   None),   # baseline
                (1250, None,  None,  '0.0800'),  # 8% baseline
            ]
            self._bulk_create_tiers('copart', member, 'unsecured', 'any', unsecured_tiers)

    # ── IAAI, licensed ────────────────────────────────────────────────────────

    def _seed_iaai_licensed(self):
        """
        IAAI licensed/broker buyer fee (the public IAA grid is in the CSV).
        IAAI does not distinguish title_type in tiers → 'any'.
        # baseline — check against the official IAAI grid and the broker's tariff
        """
        licensed_tiers = [
            (0,     '499.99',   75,   None),   # baseline
            (500,   '999.99',   100,  None),   # baseline
            (1000,  '1499.99',  125,  None),   # baseline
            (1500,  '1999.99',  150,  None),   # baseline
            (2000,  '2999.99',  200,  None),   # baseline
            (3000,  '3999.99',  250,  None),   # baseline
            (4000,  '4999.99',  325,  None),   # baseline
            (5000,  '7499.99',  None, '0.0800'),  # 8% baseline
            (7500,  None,  None, '0.1000'),  # 10% baseline (non-licence extra %)
        ]
        for member in ('licensed', 'broker'):
            self._bulk_create_tiers('iaai', member, 'secured', 'any', licensed_tiers)

    # ── Fixed IAAI fees ──────────────────────────────────────────────────────

    def _seed_iaai_fixed_fees(self):
        """
        IAAI: service fee, title handling and internet bid - in the CSV (IAA page, from 01.10.2026).
        The IAA page does not name an amount for EH&S and Fuel Surcharge: $15 - baseline.
        # baseline — check against the broker's tariff
        """
        fixed = [
            ('environmental', 'any', '15.00'),  # baseline: the EH&S surcharge amount is not published
        ]
        self._bulk_create_fixed('iaai', fixed)

    # ── Helper methods ────────────────────────────────────────────────────────

    def _bulk_create_tiers(self, auction, member_type, payment_type, title_type, tiers):
        if not self.seed_tiers:
            return
        count = 0
        for bid_min, bid_max, fee_flat, fee_percent in tiers:
            key = dict(auction=auction, member_type=member_type, payment_type=payment_type,
                       title_type=title_type, bid_min=Decimal(str(bid_min)))
            if AuctionFeeTier.objects.filter(**key).exists():
                continue
            AuctionFeeTier.objects.create(
                **key,
                bid_max=Decimal(str(bid_max)) if bid_max is not None else None,
                fee_flat=Decimal(str(fee_flat)) if fee_flat is not None else None,
                fee_percent=Decimal(fee_percent) if fee_percent is not None else None,
                valid_from=TODAY,
            )
            count += 1
        self.stdout.write(f'  {auction}/{member_type}/{payment_type}/{title_type}: {count} tiers created.')

    def _bulk_create_fixed(self, auction, fees):
        if not self.seed_fixed:
            return
        count = 0
        for fee_type, title_type, amount in fees:
            key = dict(auction=auction, fee_type=fee_type, title_type=title_type)
            if AuctionFixedFee.objects.filter(**key).exists():
                continue
            AuctionFixedFee.objects.create(**key, amount=Decimal(amount), valid_from=TODAY)
            count += 1
        self.stdout.write(f'  {auction} fixed fees: {count} created.')
