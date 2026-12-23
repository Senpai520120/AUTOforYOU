"""2.20: the US delivery price depends on the region of the state the auction yard is in."""
from datetime import date
from decimal import Decimal

from django.core.management import call_command
from rest_framework.test import APIClient

from pricing.cache import invalidate_all
from pricing.models import Calculation, UsLandRoute, UsStateRegion
from pricing.tests_helpers import cache_invalidation_immediate
from tests.base import CleanCacheTestCase

CALCULATE = '/api/v1/pricing/calculate/'
RATES = '/api/v1/pricing/rates/'
PARAMS = {'auction_price_usd': '5000', 'fuel_type': 'petrol', 'engine_cc': '2000', 'vehicle_year': '2019',
          'us_port': 'houston', 'eu_port': 'klaipeda'}


class UsStateRegionTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_rates', verbosity=0)
        call_command('seed_auction_fees', '--clear', verbosity=0)

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        invalidate_all()

    def tariffs(self):
        """Test figures only, not real regional prices."""
        for region, cost in (('east', '400'), ('midwest', '900')):
            UsLandRoute.objects.create(auction_location=region, us_port='houston', cost_usd=Decimal(cost),
                                       valid_from=date(2000, 1, 1))
        UsStateRegion.objects.create(state='NJ', region='East')
        UsStateRegion.objects.create(state='MN', region='midwest')
        invalidate_all()

    def states(self):
        return {s['value']: s['region'] for s in self.client.get(RATES).json()['options']['us_states']}

    def test_without_mappings_the_form_and_calculation_are_unchanged(self):
        self.assertNotIn('us_states', self.client.get(RATES).json()['options'])
        response = self.client.post(CALCULATE, PARAMS)
        self.assertEqual(response.status_code, 201)
        snapshot = Calculation.objects.get(pk=response.json()['calculation_id']).inputs_snapshot
        self.assertEqual(snapshot['auction_location'], 'general')
        self.assertNotIn('us_state', snapshot)

    @cache_invalidation_immediate
    def test_admin_edit_of_a_mapping_is_visible_at_once(self):
        self.tariffs()
        self.assertIsNone(self.states()['TX'])
        UsStateRegion.objects.create(state='TX', region='east')
        self.assertEqual(self.states()['TX'], 'east')

    def test_two_states_give_different_delivery(self):
        self.tariffs()
        costs = [self.client.post(CALCULATE, {**PARAMS, 'us_state': s}).json()['breakdown']['us_land_usd']
                 for s in ('NJ', 'MN')]
        self.assertEqual([Decimal(c) for c in costs], [Decimal('400'), Decimal('900')])

    def test_snapshot_keeps_state_region_and_frozen_cost(self):
        self.tariffs()
        response = self.client.post(CALCULATE, {**PARAMS, 'us_state': 'MN', 'auction_location': 'california'})
        UsLandRoute.objects.filter(auction_location='midwest').update(cost_usd=Decimal('1'))
        calc = Calculation.objects.get(pk=response.json()['calculation_id'])
        self.assertEqual((calc.inputs_snapshot['us_state'], calc.inputs_snapshot['auction_location']),
                         ('MN', 'midwest'))
        self.assertEqual(Decimal(calc.rates_snapshot['us_land_cost_usd']), Decimal('900'))

    def test_state_without_tariff_is_refused_not_calculated_as_general(self):
        self.tariffs()
        response = self.client.post(CALCULATE, {**PARAMS, 'us_state': 'TX'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('us_state', response.json())
        self.assertEqual(Calculation.objects.count(), 0)

    def test_region_without_a_route_to_the_port_is_refused(self):
        self.tariffs()
        response = self.client.post(CALCULATE, {**PARAMS, 'us_state': 'NJ', 'us_port': 'new_york'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('us_state', response.json())

    def test_general_applies_to_a_state_only_when_the_owner_maps_it(self):
        UsStateRegion.objects.create(state='TX', region='general')
        invalidate_all()
        self.assertEqual(self.client.post(CALCULATE, {**PARAMS, 'us_state': 'TX'}).status_code, 201)

    def test_dropdown_marks_states_without_tariff_and_ignores_inactive_mapping(self):
        self.tariffs()
        UsStateRegion.objects.create(state='CA', region='california', is_active=False)
        UsStateRegion.objects.create(state='WA', region='no-such-region')
        invalidate_all()
        states = self.states()
        self.assertEqual((states['NJ'], states['MN'], states['CA'], states['WA'], states['TX']),
                         ('east', 'midwest', None, None, None))
