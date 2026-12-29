"""One car, one sum: the calculator with untouched defaults, a bare API request and a model page."""
from decimal import Decimal

from django.core.management import call_command
from rest_framework.test import APIClient

from landings.services import build_landing_calculation
from landings.tests import make_page
from pricing.inputs import ROUTE_DEFAULTS
from tests.base import CleanCacheTestCase

CAR = {'auction_price_usd': '7500', 'engine_cc': 2500, 'fuel_type': 'petrol', 'vehicle_year': 2018}


class DefaultRouteTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_rates', verbosity=0)
        call_command('seed_auction_fees', '--clear', verbosity=0)

    def total(self, **route):
        response = APIClient().post('/api/v1/pricing/calculate/', {**CAR, **route})
        self.assertEqual(response.status_code, 201)
        return response.data['breakdown']['total_usd_full']

    def test_the_form_starts_from_the_general_route(self):
        defaults = APIClient().get('/api/v1/pricing/rates/').data['options']['defaults']

        self.assertEqual({key: defaults[key] for key in ROUTE_DEFAULTS}, ROUTE_DEFAULTS)

    def test_form_bare_request_and_model_page_give_one_sum(self):
        options = APIClient().get('/api/v1/pricing/rates/').data['options']
        form = self.total(auction=options['auctions'][0]['value'], **options['defaults'])
        page = build_landing_calculation(make_page(
            **{**ROUTE_DEFAULTS, 'auction_price_usd': Decimal('7500'), 'engine_cc': 2500, 'calc_year': 2018}))

        self.assertEqual([self.total(), page['total_usd_full']], [form, form])
        # The guard of the test itself: another route does cost another sum.
        self.assertNotEqual(form, self.total(auction_location='california', us_port='baltimore'))

    def test_location_without_a_name_is_not_shown_as_a_code(self):
        locations = APIClient().get('/api/v1/pricing/rates/').data['options']['auction_locations']

        labels = {item['value']: item['label'] for item in locations}
        self.assertEqual(labels['general'], 'Загальний тариф (решта США)')
