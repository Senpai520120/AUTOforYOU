"""12.2: the calculation available by link and the «engine x year» table."""
from decimal import Decimal
from unittest import mock

from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from landings.models import ModelLandingPage
from pricing.cache import invalidate_all
from pricing.models import Calculation, CalculatorSettings, CustomsExciseRate
from pricing.services import build_price_table
from tests.base import CleanCacheTestCase

CALCULATE = '/api/v1/pricing/calculate/'
TABLE = '/api/v1/pricing/price-table/'
PARAMS = {'auction_price_usd': '5000', 'fuel_type': 'petrol', 'engine_cc': '2000', 'vehicle_year': '2019'}


class SeededCase(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_rates', verbosity=0)
        call_command('seed_auction_fees', '--clear', verbosity=0)

    def setUp(self):
        super().setUp()
        invalidate_all()
        self.client = APIClient()


class GetCalculationTests(SeededCase):
    def test_same_figures_as_post_without_saving(self):
        posted = self.client.post(CALCULATE, PARAMS).json()
        saved = Calculation.objects.count()
        response = self.client.get(CALCULATE, PARAMS)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body['breakdown'], posted['breakdown'])
        self.assertIs(body['is_estimate'], True)
        self.assertEqual(set(posted) - set(body), {'calculation_id', 'calculation_token'})
        self.assertEqual(Calculation.objects.count(), saved)

    def test_get_is_not_indexable(self):
        self.assertEqual(self.client.get(CALCULATE, PARAMS)['X-Robots-Tag'], 'noindex')

    def test_invalid_query_is_400(self):
        self.assertEqual(self.client.get(CALCULATE, {**PARAMS, 'auction_price_usd': '-1'}).status_code, 400)

    def test_get_shares_the_calculator_throttle_with_post(self):
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'calculator': '2/min'}):
            self.assertEqual(self.client.post(CALCULATE, PARAMS).status_code, 201)
            self.assertEqual(self.client.get(CALCULATE, PARAMS).status_code, 200)
            self.assertEqual(self.client.get(CALCULATE, PARAMS).status_code, 429)


class PriceTableTests(SeededCase):
    def configure(self, **kw):
        settings = CalculatorSettings.load()
        for field, value in kw.items():
            setattr(settings, field, value)
        settings.save()
        invalidate_all()

    def test_hidden_until_the_owner_sets_a_price(self):
        self.assertIsNone(self.client.get(TABLE).json()['table'])

    def test_cells_match_the_calculator(self):
        self.configure(table_auction_price_usd=Decimal('5000'), table_engine_volumes='1600, 2000',
                       table_vehicle_ages='3,7')
        table = self.client.get(TABLE).json()['table']
        year = timezone.localdate().year
        self.assertEqual(table['years'], [year - 3, year - 7])
        self.assertEqual([r['engine_cc'] for r in table['rows']], [1600, 2000])
        expected = self.client.get(CALCULATE, {**PARAMS, 'vehicle_year': year - 7}).json()
        self.assertEqual(table['rows'][1]['totals_usd'][1], expected['breakdown']['total_usd_full'])
        self.assertIs(table['is_estimate'], True)
        self.assertEqual(table['rates_date'], timezone.localdate().isoformat())

    def test_customs_cells_and_exchange_rate_match_the_calculator(self):
        self.configure(table_auction_price_usd=Decimal('5000'), table_engine_volumes='1600, 2000',
                       table_vehicle_ages='3,7')
        table = self.client.get(TABLE).json()['table']
        year = timezone.localdate().year
        for fuel_type, rows in (('petrol', table['rows']), ('diesel', table['diesel_rows'])):
            with self.subTest(fuel_type=fuel_type):
                expected = self.client.get(
                    CALCULATE, {**PARAMS, 'fuel_type': fuel_type, 'vehicle_year': year - 7}).json()
                self.assertEqual(rows[1]['customs_uah'][1], expected['breakdown']['customs_total_uah'])
                self.assertEqual(table['usd_to_uah'], expected['usd_to_uah'])
                self.assertEqual(table['exchange_rate_date'], expected['exchange_rate_date'])
        self.assertNotEqual(table['rows'][1]['customs_uah'], table['diesel_rows'][1]['customs_uah'])
        self.assertEqual((table['fuel_type'], table['customs_currency']), ('petrol', 'UAH'))

    def test_no_table_without_tariffs(self):
        self.configure(table_auction_price_usd=Decimal('5000'))
        with self.captureOnCommitCallbacks(execute=True):
            CustomsExciseRate.objects.all().delete()
        self.assertIsNone(self.client.get(TABLE).json()['table'])

    def test_table_is_built_once_until_a_tariff_changes(self):
        self.configure(table_auction_price_usd=Decimal('5000'), table_engine_volumes='2000', table_vehicle_ages='3')
        with mock.patch('pricing.views.build_price_table', wraps=build_price_table) as built:
            before = self.client.get(TABLE).json()['table']['rows'][0]['customs_uah']
            self.client.get(TABLE)
            self.assertEqual(built.call_count, 2)  # petrol and diesel, once each
            with self.captureOnCommitCallbacks(execute=True):
                for rate in CustomsExciseRate.objects.filter(fuel_type='petrol'):
                    rate.vat_rate = Decimal('0.5')
                    rate.save()
            self.assertNotEqual(self.client.get(TABLE).json()['table']['rows'][0]['customs_uah'], before)

    def test_landing_table_uses_page_inputs_and_production_years(self):
        year = timezone.localdate().year
        ModelLandingPage.objects.create(
            slug='camry', make='Toyota', model='Camry', year_from=year - 7, year_to=year - 4, calc_year=year - 5,
            auction_price_usd=Decimal('7000'), fuel_type='petrol', engine_cc=2000,
            us_port='houston', eu_port='klaipeda', auction_location='general', is_published=True)
        table = self.client.get('/api/v1/landings/camry/').json()['price_table']
        self.assertEqual(table['years'], [year - 5, year - 7])
        self.assertEqual(table['auction_price_usd'], '7000.00')
        self.assertNotIn('diesel_rows', table)  # the page's own fuel only

    def test_electric_landing_has_no_table(self):
        ModelLandingPage.objects.create(
            slug='ev', make='Tesla', model='3', calc_year=timezone.localdate().year - 5,
            auction_price_usd=Decimal('7000'), fuel_type='electric', battery_capacity_kwh=Decimal('75'),
            us_port='houston', eu_port='klaipeda', auction_location='general', is_published=True)
        response = self.client.get('/api/v1/landings/ev/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('price_table', response.json())

    def test_axis_rejects_junk(self):
        from django.core.exceptions import ValidationError

        settings = CalculatorSettings.load()
        settings.table_engine_volumes = '2000,abc'
        with self.assertRaisesMessage(ValidationError, 'table_engine_volumes'):
            settings.full_clean()
