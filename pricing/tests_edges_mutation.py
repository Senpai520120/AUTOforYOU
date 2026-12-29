"""Tariffs and rates: exact edges, unreadable answers of outside services, the tables loaded from files.
Found untested by the mutation run."""
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
from celery.exceptions import Retry
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework import serializers

from pricing import cache as pricing_cache
from pricing import fee_tables, fee_watch, nbu, rates_provider, tasks
from pricing.calculator import MissingRate
from pricing.models import AnalogPriceEstimate, AuctionFeeTier, ExchangeRate, RepairCostRange, _periods_overlap
from pricing.serializers import CalculateInputSerializer, _validate_own_repair, shared_calculation
from pricing.services import _calculate_or_none
from tests.base import CleanCacheTestCase

DAY = date(2026, 5, 10)


class PeriodTests(TestCase):
    def test_last_day_belongs_to_the_period(self):
        def period(start, end):
            return SimpleNamespace(valid_from=DAY + timedelta(days=start), valid_to=end if end is None else DAY + timedelta(days=end))
        for a, b, overlap in (((0, 5), (5, 9), True), ((0, 5), (6, 9), False), ((0, None), (6, 9), True),
                              ((0, 5), (0, None), True), ((3, 5), (0, 3), True), ((4, 5), (0, 3), False)):
            for first, second in ((a, b), (b, a)):
                with self.subTest(first=first, second=second):
                    self.assertIs(_periods_overlap(period(*first), period(*second)), overlap)

    def test_ranges_of_one_value(self):
        for low, high, good in ((5, 5, True), (5, 6, True), (6, 5, False)):
            repair = RepairCostRange(min_usd=low, max_usd=high)
            car = AnalogPriceEstimate(make='A', model='B', year_from=2000 + low, year_to=2000 + high, valid_from=DAY)
            for row in (repair, car):
                with self.subTest(row=type(row).__name__, low=low, high=high):
                    if good:
                        row.clean()
                    else:
                        self.assertRaises(ValidationError, row.clean)

    def test_own_repair_of_one_sum(self):
        for low, high, good in ((5, 5, True), (6, 5, False)):
            attrs = {'repair_min_usd': Decimal(low), 'repair_max_usd': Decimal(high)}
            with self.subTest(low=low):
                if good:
                    _validate_own_repair(attrs)
                else:
                    self.assertRaises(serializers.ValidationError, _validate_own_repair, attrs)

    def test_battery_of_an_electric_car(self):
        for kwh, good in ((None, False), (0, False), (-1, False), ('0.5', True), (1, True)):
            attrs = {'fuel_type': 'electric', 'battery_capacity_kwh': None if kwh is None else Decimal(kwh)}
            with self.subTest(kwh=kwh):
                if good:
                    CalculateInputSerializer().validate(attrs)
                else:
                    with self.assertRaises(serializers.ValidationError) as refused:
                        CalculateInputSerializer().validate(attrs)
                    self.assertIn('battery_capacity_kwh', refused.exception.detail)


class BankAnswerTests(SimpleTestCase):
    def ask(self, raw):
        answer = MagicMock()
        answer.__enter__.return_value.read.side_effect = lambda size: raw[:size]
        with patch('pricing.rates_provider.urlopen', return_value=answer):
            return rates_provider.NbuRateProvider()._rate('USD', DAY)

    def test_rate(self):
        self.assertEqual(self.ask(b'[{"rate": 41.5}, {"rate": 9}]'), Decimal('41.5'))
        self.assertEqual(self.ask(b'[{"rate": 0.01}]'), Decimal('0.01'))
        for raw in (b'[]', b'{}', b'x', b'[{}]', b'[1]', b'[{"rate": "x"}]', b'[{"rate": 0}]', b'[{"rate": -1}]', b'[{"rate": NaN}]',
                    b'[[]]', b'[{"rate": "NaN"}]'):
            with self.subTest(raw=raw), self.assertRaises(rates_provider.RatesUnavailable):
                self.ask(raw)

    def test_size_of_the_answer(self):
        body = b'[{"rate": 2}]'
        with patch('pricing.rates_provider.MAX_RESPONSE_BYTES', len(body)):
            self.assertEqual(self.ask(body), 2)
            with self.assertRaisesMessage(rates_provider.RatesUnavailable, 'слишком большой'):
                self.ask(body + b' ')


class SavedRateTests(CleanCacheTestCase):
    def save(self, rate, source='nbu'):
        return nbu._save(rates_provider.RateQuote('USD', 'UAH', Decimal(rate), source), DAY)

    def test_only_a_change_is_written(self):
        ExchangeRate.objects.all().delete()
        self.assertEqual([self.save(rate) for rate in ('41', '41', '40', '42')], [True, False, True, True])
        ExchangeRate.objects.update(source='demo', rate=Decimal(42))
        self.assertIs(self.save('42'), True)
        self.assertEqual(ExchangeRate.objects.get().source, 'nbu')
        self.assertIs(self.save('1', source='demo'), False)

    def test_stored_rates_are_dropped_only_after_a_change(self):
        for updated in ([], ['USD']):
            with self.subTest(updated=updated), patch('pricing.nbu.fetch_and_save_rates', return_value=updated), \
                    patch('pricing.nbu.pricing_cache.invalidate') as drop:
                self.assertEqual(nbu.refresh_rates(), updated)
                self.assertIs(drop.called, bool(updated))


class BrokenCacheTests(CleanCacheTestCase):
    def test_tariffs_come_from_the_database(self):
        for broken in ('get', 'set'):
            with self.subTest(broken=broken), patch(f'pricing.cache.cache.{broken}', side_effect=OSError), \
                    self.assertLogs('pricing', 'WARNING'):
                self.assertEqual(pricing_cache._load('x', lambda: [1]), [1])

    def test_a_failed_reset_is_only_logged(self):
        with patch('pricing.cache.cache.delete_many', side_effect=OSError), self.assertLogs('pricing', 'WARNING'), \
                self.captureOnCommitCallbacks(execute=True):
            pricing_cache.invalidate('exchange')

    def test_cache_of_one_process_is_short(self):
        for backend, seconds in (('django.core.cache.backends.locmem.LocMemCache', 30), ('django_redis.cache.RedisCache', 86400)):
            with self.subTest(backend=backend), patch('pricing.cache.settings', SimpleNamespace(CACHES={'default': {'BACKEND': backend}})):
                self.assertEqual(pricing_cache._ttl(), seconds)


class FeeWatchTests(SimpleTestCase):
    GRID = fee_watch.GRIDS[0]

    def tier(self, low, high, **kw):
        return SimpleNamespace(**{
            'auction': self.GRID.auction, 'member_type': fee_watch.MEMBER_TYPE, 'payment_type': self.GRID.payment_type,
            'title_type': 'any', 'bid_min': Decimal(low), 'bid_max': None if high is None else Decimal(high),
            'valid_from': DAY, 'valid_to': None, 'pk': 1, **kw})

    def test_one_price_of_every_step(self):
        tiers = [self.tier('0', '49.99'), self.tier('50', '99.99'), self.tier('15000', None)]
        for other in ('auction', 'member_type', 'payment_type'):
            tiers += [self.tier('200', '300', **{other: 'aaa'}), self.tier('400', '500', **{other: 'zzz'})]
        self.assertEqual(fee_watch._bids(tiers, self.GRID, DAY), [1, 50, 15000 + fee_watch.OPEN_STEP_OFFSET])

    def test_a_fee_must_be_a_positive_number(self):
        client = MagicMock()
        for fee, good in ('0.5', True), (1, True), (0, False), (-1, False), ('"x"', False), ('NaN', False), ('null', False):
            client.post.return_value.text = f'{{"quote": {{"auctionFees": {{"auctionFee": {fee}}}}}}}'
            with self.subTest(fee=fee), override_settings(FEE_CHECK_API_URL='https://fees.test'):
                if good:
                    self.assertEqual(fee_watch._service_fee(client, self.GRID, 1), Decimal(str(fee)))
                else:
                    self.assertRaises(fee_watch.FeeServiceError, fee_watch._service_fee, client, self.GRID, 1)

    def test_a_difference_either_way(self):
        extra = {grid: grid.known_extra for grid in fee_watch.GRIDS}
        for shift, differs in ((0, False), (1, True), (-1, True)):
            with self.subTest(shift=shift), patch('pricing.fee_watch.pricing_cache'), patch('pricing.fee_watch.time.sleep'), \
                    patch('pricing.fee_watch._bids', return_value=[5]), patch('pricing.fee_watch._our_fee', return_value=Decimal(100)), \
                    patch('pricing.fee_watch._service_fee', side_effect=lambda client, grid, bid: 100 + shift + extra[grid]):
                compared, found = fee_watch.compare_with_service(DAY)
                self.assertEqual((compared, len(found)), (3, 3 if differs else 0))

    def test_the_message_does_not_grow(self):
        one = fee_watch.Difference(self.GRID, 5, Decimal(1), Decimal(2))
        for extra, tail in ((-1, False), (0, False), (2, True)):
            with self.subTest(extra=extra):
                text = fee_watch.difference_text(99, [one] * (fee_watch.SHOWN_DIFFERENCES + extra))
                self.assertIs('…і ще 2.' in text, tail)
                self.assertIs('…і ще' in text, tail)

    @override_settings(FEE_CHECK_ENABLED=True)
    def test_the_owner_hears_only_after_the_last_attempt(self):
        most = tasks.check_auction_fees.max_retries
        for retries in range(most + 1):
            with self.subTest(retries=retries), patch('pricing.fee_watch.compare_with_service', side_effect=httpx.ConnectError('x')), \
                    patch('core.tasks.send_owner_alert') as alert, self.assertLogs('pricing', 'WARNING'), \
                    patch.object(tasks.check_auction_fees, 'retry', return_value=Retry()):
                tasks.check_auction_fees.push_request(retries=retries)
                try:
                    if retries < most:
                        self.assertRaises(Retry, tasks.check_auction_fees.run)
                    else:
                        tasks.check_auction_fees.run()
                finally:
                    tasks.check_auction_fees.pop_request()
                self.assertIs(alert.called, retries == most)


class FeeTableTests(TestCase):
    """The tariffs of the auctions are replaced by closing the old rows, never by deleting them."""

    KEY, VALUES = ('auction', 'member_type', 'payment_type', 'title_type', 'bid_min', 'bid_max'), ('fee_flat',)
    GROUP = ('auction', 'member_type', 'payment_type')

    def row(self, low, fee, start=DAY):
        return {'auction': 'copart', 'member_type': 'public', 'payment_type': 'secured', 'title_type': 'any',
                'bid_min': Decimal(low), 'bid_max': Decimal(low) + 9, 'fee_flat': Decimal(fee), 'valid_from': start}

    def load(self, *rows):
        return fee_tables._close_and_create(
            AuctionFeeTier, rows, self.KEY, self.VALUES, self.GROUP, (*self.KEY, *self.VALUES, 'valid_from'))

    def compare(self, on_date, *rows):
        return [d.kind for d in fee_tables._compare(AuctionFeeTier, 'x', rows, self.KEY, self.VALUES, self.GROUP, on_date)]

    def test_replacement(self):
        AuctionFeeTier.objects.all().delete()
        self.assertEqual(self.load(self.row(0, 5), self.row(10, 6), self.row(20, 7)), (0, 3))
        self.assertEqual(self.load(self.row(0, 5), self.row(10, 6), self.row(20, 7)), (0, 0))
        later = DAY + timedelta(days=30)
        self.assertEqual(self.load(self.row(0, 5, later), self.row(10, 8, later), self.row(20, 9, later)), (2, 2))
        closed = AuctionFeeTier.objects.filter(valid_to__isnull=False)
        self.assertEqual({row.valid_to for row in closed}, {later - timedelta(days=1)})
        self.assertEqual(closed.count(), 2)

    def test_a_row_that_ends_by_itself(self):
        AuctionFeeTier.objects.all().delete()
        end = DAY + timedelta(days=5)
        AuctionFeeTier.objects.create(**self.row(0, 5), valid_to=end)
        with patch('pricing.fee_tables._active_on', side_effect=lambda qs, on: qs):
            for start, closed, left in ((end + timedelta(days=9), 0, end), (end + timedelta(days=1), 0, end), (end, 1, end - timedelta(days=1))):
                with self.subTest(start=start):
                    AuctionFeeTier.objects.exclude(fee_flat=5).delete()
                    self.assertEqual(self.load(self.row(0, 6, start)), (closed, 1))
                    self.assertEqual(AuctionFeeTier.objects.get(fee_flat=5).valid_to, left)

    def test_a_future_row_is_not_missing_yet(self):
        AuctionFeeTier.objects.all().delete()
        for shift, kinds in ((-1, []), (0, ['missing']), (1, ['missing'])):
            with self.subTest(shift=shift):
                self.assertEqual(self.compare(DAY + timedelta(days=shift), self.row(0, 5)), kinds)


class MissingRateTests(SimpleTestCase):
    def test_a_cell_without_rates_is_empty(self):
        with patch('pricing.services.select_rates', return_value=SimpleNamespace(missing=[])), \
                patch('pricing.services.run_calculation', side_effect=MissingRate('x')):
            self.assertIsNone(_calculate_or_none(None, {}, DAY))

    def test_an_old_calculation_does_not_vouch_for_its_rates(self):
        from django.utils import timezone
        for snapshot, demo in (({}, True), ({'is_demo': False}, False)):
            calculation = MagicMock(rates_snapshot=snapshot, inputs_snapshot={}, breakdown={}, created_at=timezone.now())
            with self.subTest(snapshot=snapshot):
                self.assertIs(shared_calculation(calculation)['is_demo'], demo)

    def test_no_term_keeps_the_calculations(self):
        with override_settings(USER_CALCULATION_RETENTION_DAYS=0):
            self.assertEqual(tasks.purge_user_calculations(), 0)
