"""Calculator review findings: the exclusions list, a dead cache, the euro rate of the excise, admin wording."""
from datetime import date, timedelta
from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib import admin
from django.test import SimpleTestCase

from pricing import cache as pricing_cache
from pricing.admin import CalculationAdmin, RepairCostRangeAdmin
from pricing.calculator import BROKER_FEE_EXCLUSION, UA_DELIVERY_EXCLUSION, applicable_exclusions, pick_eur_to_uah
from pricing.models import (
    DEFAULT_EXCLUSIONS_TEXT,
    BrokerServiceFee,
    Calculation,
    ExchangeRate,
    RepairCostRange,
    UaDeliveryRate,
)
from pricing.tests_config import RATES_URL, SeededCase
from tests.base import CleanCacheTestCase

SHARE_URL = '/api/v1/pricing/calculations/{}/share/'
SHARED_URL = '/api/v1/pricing/shared/'
DAY = date(2026, 5, 10)
BOTH = [UA_DELIVERY_EXCLUSION, BROKER_FEE_EXCLUSION]


class ExclusionPureTests(SimpleTestCase):
    def test_only_what_is_in_the_sum_is_omitted(self):
        lines = ['Ремонт', 'доставка по україні.', BROKER_FEE_EXCLUSION]
        for ua_pending, broker_pending, expected in (
            (True, True, lines), (False, True, ['Ремонт', BROKER_FEE_EXCLUSION]), (True, False, lines[:2]),
            (False, False, ['Ремонт']),
        ):
            with self.subTest(ua_pending=ua_pending, broker_pending=broker_pending):
                breakdown = {'ua_delivery_pending': ua_pending, 'broker_services_pending': broker_pending}
                self.assertEqual(applicable_exclusions(lines, breakdown), expected)

    def test_old_snapshot_keeps_the_whole_list(self):
        self.assertEqual(applicable_exclusions(BOTH, {}), BOTH)

    def test_recognised_lines_are_the_default_ones(self):
        self.assertLessEqual(set(BOTH), set(DEFAULT_EXCLUSIONS_TEXT.splitlines()))


class ExclusionApiTests(SeededCase):
    def test_calculation_and_its_shared_link_omit_what_the_sum_includes(self):
        start = date.today() - timedelta(days=1)
        delivery = UaDeliveryRate.objects.create(destination='Київ', cost_usd=D('300'), valid_from=start)
        BrokerServiceFee.objects.create(title='Брокер', fee_mode='fixed', amount_usd=D('200'), valid_from=start)
        body = self.calc(ua_delivery_rate=delivery.pk).json()
        token = self.client.post(SHARE_URL.format(body['calculation_id']),
                                 {'calculation_token': body['calculation_token']}, 'application/json').json()
        shared = self.client.post(SHARED_URL, {'share_token': token['share_token']}, 'application/json').json()
        for exclusions in (body['exclusions'], shared['exclusions']):
            self.assertEqual(set(BOTH) & set(exclusions), set())
            self.assertIn('Ремонт автомобіля', exclusions)

    def test_calculation_without_them_lists_both(self):
        self.assertLessEqual(set(BOTH), set(self.calc().json()['exclusions']))


class DeadCacheTests(SeededCase):
    def _dead(self, **calls):
        patcher = patch('pricing.cache.cache', **calls)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_one_failed_read_is_the_only_wait_of_a_request(self):
        cache = self._dead(**{'get.side_effect': ConnectionError})
        with self.assertLogs('pricing.cache', 'WARNING'):
            self.assertEqual(self.client.get(RATES_URL).status_code, 200)
            self.assertEqual(cache.get.call_count, 1)
            self.client.get(RATES_URL)
        self.assertEqual(cache.get.call_count, 2)  # the next request tries the cache again

    def test_failed_write_stops_the_reads_too(self):
        cache = self._dead(**{'get.return_value': None, 'set.side_effect': ConnectionError})
        with self.assertLogs('pricing.cache', 'WARNING'):
            self.client.get(RATES_URL)
        self.assertEqual(cache.get.call_count, 1)

    def test_outside_a_request_every_read_tries_the_cache(self):
        cache = self._dead(**{'get.side_effect': ConnectionError})
        self.client.get('/api/v1/pricing/rates/')  # a finished request must leave nothing behind
        cache.get.reset_mock()
        with self.assertLogs('pricing.cache', 'WARNING'):
            pricing_cache.get_exchange_rates()
            pricing_cache.get_exchange_rates()
        self.assertEqual(cache.get.call_count, 2)


def _rate(currency, day, source='nbu', to='UAH', from_currency='EUR'):
    return SimpleNamespace(pk=1, from_currency=from_currency, to_currency=to, date=day, source=source, rate=D('1'))


class PickEuroRateTests(SimpleTestCase):
    CROSS = _rate('USD', DAY, to='EUR', from_currency='USD')

    def test_quoted_rate_not_older_than_the_cross_is_used(self):
        for day in (DAY, DAY + timedelta(days=1)):
            direct = _rate('EUR', day, source='manual')
            self.assertIs(pick_eur_to_uah([direct], self.CROSS, day), direct)

    def test_older_or_seed_rate_leaves_the_cross(self):
        for direct in (_rate('EUR', DAY - timedelta(days=1)), _rate('EUR', DAY, source='demo')):
            self.assertIsNone(pick_eur_to_uah([direct], self.CROSS, DAY))


class EuroExciseApiTests(SeededCase):
    def test_manual_dollar_rate_does_not_move_the_euro_excise(self):
        ExchangeRate.objects.all().delete()
        today = date.today()
        for from_currency, to_currency, rate, source in (
            ('USD', 'UAH', '49', 'manual'), ('EUR', 'UAH', '48.0514', 'nbu'), ('USD', 'EUR', '0.936187', 'nbu'),
        ):
            ExchangeRate.objects.create(from_currency=from_currency, to_currency=to_currency, rate=D(rate),
                                        date=today, source=source)
        body = self.calc().json()
        breakdown = body['breakdown']
        self.assertEqual(D(breakdown['excise_uah']),
                         (D(breakdown['excise_eur']) * D('48.0514')).quantize(D('0.01')))
        snapshot = Calculation.objects.get(pk=body['calculation_id']).rates_snapshot
        self.assertEqual((D(snapshot['eur_to_uah']), snapshot['eur_to_uah_date']), (D('48.0514'), today.isoformat()))


class AdminWordingTests(CleanCacheTestCase):
    def test_calculation_list_shows_the_sum_with_taxes(self):
        model_admin = CalculationAdmin(Calculation, admin.site)
        calculation = Calculation(total_usd=D('12000'), breakdown={'total_usd_full': '15000.00'})
        self.assertIn('total_full', model_admin.list_display)
        self.assertEqual((model_admin.total_full(calculation), model_admin.total_without_taxes(calculation)),
                         ('15000.00', D('12000')))

    def test_repair_list_promises_no_site_banner(self):
        RepairCostRange.objects.create(damage_type='Перед', min_usd=D('1'), max_usd=D('2'), valid_from=date.today())
        notice = RepairCostRangeAdmin(RepairCostRange, admin.site).unverified_notice()
        self.assertIn('оцінок ремонту: 1', notice)
        self.assertNotIn('демо-банер', notice)
