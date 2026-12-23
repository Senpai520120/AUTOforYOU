"""4.12: import estimate of a car similar to a private ad, and the lead sent from it."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from leads.models import Lead
from leads.services import _journal_car
from local_listings.models import LocalListing
from pricing.cache import invalidate_all
from pricing.models import AnalogPriceEstimate, Calculation, CustomsCalcRule, OceanFreightRate
from pricing.tests_helpers import cache_invalidation_immediate
from site_settings.models import SiteSettings
from tests.base import CleanCacheTestCase
from tests.factories import make_local_listing, make_user

LEADS_URL = '/api/v1/leads/'


def make_analog(**kw):
    return AnalogPriceEstimate.objects.create(**{
        'make': 'Toyota', 'model': 'Camry', 'year_from': 2015, 'year_to': 2020, 'price_usd': Decimal('5000'),
        'source_note': 'test', 'valid_from': timezone.localdate() - timedelta(days=10), **kw})


class EstimateCase(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_rates', verbosity=0)
        call_command('seed_auction_fees', '--clear', verbosity=0)
        cls.owner = make_user()

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.listing = self.make_ad()

    def make_ad(self, **kw):
        return make_local_listing(self.owner, **{
            'make': 'Toyota', 'model': 'Camry', 'year': 2018, 'engine_cc': 2000, 'fuel_type': 'petrol',
            'price': Decimal('9000'), 'currency': 'USD', 'contact_phone': '+380671112233', **kw})

    def get(self, listing=None):
        return self.client.get(f'/api/v1/local/listings/{(listing or self.listing).pk}/import-estimate/')

    def estimate(self, listing=None):
        response = self.get(listing)
        self.assertEqual(response.status_code, 200)
        return response.data['estimate']

    def assertNoFigure(self, reason, listing=None):
        response = self.get(listing)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {'estimate': None, 'reason': reason})


class EstimateTests(EstimateCase):
    def test_same_result_as_the_calculator(self):
        make_analog()
        estimate = self.estimate()
        direct = self.client.post('/api/v1/pricing/calculate/', {
            'auction_price_usd': '5000', 'engine_cc': 2000, 'fuel_type': 'petrol', 'vehicle_year': 2018})
        self.assertEqual(direct.status_code, 201)
        self.assertEqual(estimate['total_usd_full'], direct.data['breakdown']['total_usd_full'])
        self.assertEqual(estimate['total_uah'], direct.data['breakdown']['total_uah'])
        self.assertIs(estimate['is_estimate'], True)
        self.assertEqual((estimate['currency'], estimate['local_currency']), ('USD', 'UAH'))
        saved = Calculation.objects.get(pk=estimate['calculation_id'])
        self.assertEqual(saved.breakdown, direct.data['breakdown'])
        self.assertEqual(saved.inputs_snapshot['auction_price_usd'], '5000.00')
        self.assertIsNone(saved.user_id)

    def test_answer_has_no_seller_contacts(self):
        make_analog()
        body = self.get().content.decode()
        self.assertNotIn('380671112233', body)
        self.assertNotIn(self.owner.email, body)

    def test_no_analog_no_figure(self):
        self.assertNoFigure('no_analog')
        self.assertFalse(Calculation.objects.exists())

    def test_analog_must_fit_the_year_and_the_period(self):
        today = timezone.localdate()
        for kw in ({'year_to': 2017}, {'year_from': 2019}, {'model': 'Corolla'}, {'make': 'Honda'},
                   {'valid_to': today - timedelta(days=1)}, {'valid_from': today + timedelta(days=1)}):
            with self.subTest(**kw):
                analog = make_analog(**kw)
                self.assertNoFigure('no_analog')
                analog.delete()

    def test_analog_matches_whatever_the_case_and_on_the_borders(self):
        make_analog(make='TOYOTA', model='camry', year_from=2018, year_to=2018, valid_to=timezone.localdate())
        self.assertIsNotNone(self.estimate())

    def test_analog_price_changes_the_result_at_once(self):
        analog = make_analog()
        before = Decimal(self.estimate()['total_usd_full'])
        analog.price_usd = Decimal('7000')
        analog.save()
        self.assertGreater(Decimal(self.estimate()['total_usd_full']), before)

    def test_tariff_change_resets_the_cached_estimate(self):
        make_analog()
        before = Decimal(self.estimate()['total_usd_full'])
        with cache_invalidation_immediate:
            for rate in OceanFreightRate.objects.all():
                rate.cost_usd += 500
                rate.save()
        self.assertGreater(Decimal(self.estimate()['total_usd_full']), before)

    def test_repeat_does_not_write_a_second_calculation(self):
        make_analog()
        self.assertEqual(self.estimate()['calculation_id'], self.estimate()['calculation_id'])
        self.assertEqual(Calculation.objects.count(), 1)

    def test_cache_down_shows_the_figure_and_writes_nothing(self):
        make_analog()
        expected = self.estimate()
        for broken in ({'get': OSError('redis')}, {'get': None, 'set': OSError('redis')}):
            with self.subTest(broken=list(broken)):
                Calculation.objects.all().delete()
                down = mock.Mock()
                for name, effect in broken.items():
                    getattr(down, name).side_effect = effect
                    getattr(down, name).return_value = None
                with mock.patch('pricing.listing_estimate.cache', down):
                    estimate = self.estimate()
                self.assertEqual(estimate, {key: value for key, value in expected.items()
                                            if key not in ('calculation_id', 'calculation_token')})
                self.assertFalse(Calculation.objects.exists())

    def test_missing_rates_give_no_figure(self):
        make_analog()
        yesterday = timezone.localdate() - timedelta(days=1)
        OceanFreightRate.objects.update(valid_from=yesterday - timedelta(days=9), valid_to=yesterday)
        with cache_invalidation_immediate:
            invalidate_all()
        self.assertNoFigure('no_rates')

    def test_missing_inputs_come_from_the_admin_or_give_no_figure(self):
        no_engine = self.make_ad(engine_cc=None)
        electric = self.make_ad(engine_cc=None, fuel_type='electric')
        analog = make_analog()
        self.assertNoFigure('insufficient_data', no_engine)
        self.assertNoFigure('insufficient_data', electric)
        self.assertNoFigure('insufficient_data', self.make_ad(fuel_type='gas'))
        analog.engine_cc, analog.battery_capacity_kwh = 2500, Decimal('60')
        analog.save()
        self.assertIsNotNone(self.estimate(no_engine))
        self.assertIsNotNone(self.estimate(electric))

    def test_year_in_the_future_does_not_reach_the_calculator(self):
        next_year = timezone.localdate().year + 1
        make_analog(year_to=next_year + 1)
        self.assertNoFigure('insufficient_data', self.make_ad(year=next_year + 1))
        self.assertIsNotNone(self.estimate(self.make_ad(year=next_year)))

    def test_difference_is_in_one_currency(self):
        make_analog()
        usd = self.estimate()
        self.assertEqual(Decimal(usd['difference_usd']), Decimal('9000') - Decimal(usd['total_usd_full']))
        uah = self.make_ad(currency='UAH', price=Decimal('9000') * Decimal(usd['usd_to_uah']))
        self.assertEqual(self.estimate(uah)['listing_price_usd'], '9000.00')
        eur = self.make_ad(currency='EUR', price=Decimal('9000') * Decimal(usd['usd_to_eur']))
        self.assertEqual(self.estimate(eur)['listing_price_usd'], '9000.00')

    def test_not_cleared_car_is_not_compared(self):
        make_analog()
        self.assertIsNone(self.estimate(self.make_ad(customs_cleared=False))['difference_usd'])

    def test_unverified_analog_and_rule_are_reported(self):
        analog = make_analog()
        CustomsCalcRule.objects.update(confirmed_by_broker=False)
        self.assertIs(self.estimate()['rules_confirmed'], False)
        cache.clear()
        with mock.patch('pricing.services.selection_is_demo', return_value=False):
            self.assertIs(self.estimate()['is_demo'], True)
            analog.is_verified = True
            analog.save()
            self.assertIs(self.estimate()['is_demo'], False)

    def test_only_active_ads(self):
        make_analog()
        for status in set(LocalListing.Status.values) - {'active'}:
            with self.subTest(status=status):
                self.assertEqual(self.get(self.make_ad(status=status)).status_code, 404)

    def test_flags_close_the_endpoint(self):
        make_analog()
        for flag in ('BUY_VS_IMPORT_ENABLED', 'C2C_ENABLED'):
            with self.subTest(flag=flag), override_settings(**{flag: False}):
                self.assertEqual(self.get().status_code, 404)

    def test_throttle(self):
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'import_estimate': '2/hour'}):
            self.assertEqual([self.get().status_code for _ in range(3)], [200, 200, 429])


class AnalogValidationTests(EstimateCase):
    def test_overlap_is_refused(self):
        make_analog()
        new = AnalogPriceEstimate(make='toyota', model='CAMRY', year_from=2020, year_to=2022, price_usd=Decimal('1'),
                                  source_note='x', valid_from=timezone.localdate())
        with self.assertRaisesMessage(ValidationError, 'перетинаються'):
            new.full_clean()
        new.year_from = 2021
        new.full_clean()

    def test_years_in_order(self):
        with self.assertRaisesMessage(ValidationError, 'Рік «до»'):
            AnalogPriceEstimate(make='A', model='B', year_from=2020, year_to=2019, price_usd=Decimal('1'),
                                source_note='x', valid_from=timezone.localdate()).full_clean()


class LeadFromAdTests(EstimateCase):
    def setUp(self):
        super().setUp()
        settings = SiteSettings.load()
        settings.partner_name = 'Partner'
        settings.save()
        rates = mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'lead': '1000/hour'})
        rates.start()
        self.addCleanup(rates.stop)

    def post(self, **kw):
        return self.client.post(LEADS_URL, {
            'name': 'Іван', 'phone': '0671234567', 'consent': True, 'partner_consent': True,
            'local_listing_id': self.listing.pk, **kw}, format='json')

    def test_lead_with_the_estimate(self):
        make_analog()
        estimate = self.estimate()
        response = self.post(source='home', vehicle_label='підробка', calculation_id=estimate['calculation_id'],
                             calculation_token=estimate['calculation_token'])
        self.assertEqual(response.status_code, 201, response.data)
        lead = Lead.objects.get()
        self.assertEqual((lead.source, lead.local_listing, lead.listing), ('local_listing', self.listing, None))
        self.assertEqual(lead.vehicle_label, 'Toyota Camry 2018')
        self.assertEqual(lead.calculation_id, estimate['calculation_id'])
        self.assertEqual(_journal_car(lead), 'Toyota Camry 2018')

    def test_lead_without_a_calculation(self):
        self.assertEqual(self.post(source='local_listing').status_code, 201)
        self.assertIsNone(Lead.objects.get().calculation_id)

    def test_calculation_needs_its_token(self):
        make_analog()
        self.assertEqual(self.post(calculation_id=self.estimate()['calculation_id']).status_code, 400)

    def test_ad_not_on_offer_is_an_unknown_ad(self):
        hidden = self.make_ad(status='hidden')
        for pk in (hidden.pk, 10**9):
            response = self.post(local_listing_id=pk)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data['local_listing_id'], ['Оголошення не знайдено.'])
        for flag in ('BUY_VS_IMPORT_ENABLED', 'C2C_ENABLED'):
            with override_settings(**{flag: False}):
                self.assertEqual(self.post().status_code, 400)

    def test_source_needs_the_ad(self):
        response = self.post(source='local_listing', local_listing_id=None)
        self.assertEqual(response.status_code, 400)
        self.assertIn('local_listing_id', response.data)
