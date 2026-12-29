"""A model page at the change of year: yesterday's cached calculation must not be served."""
from decimal import Decimal

from rest_framework.test import APIClient

from landings.tests import detail_url, make_page
from pricing.tests_new_year import AFTER_NEW_YEAR, BEFORE_NEW_YEAR, NewYearCase, at


class LandingNewYearTests(NewYearCase):
    def test_new_year_recalculates_a_cached_page(self):
        make_page(is_published=True, calc_year=2020)
        results = []
        for moment in (BEFORE_NEW_YEAR, AFTER_NEW_YEAR):
            with at(moment):
                response = APIClient().get(detail_url('toyota-camry'))
            self.assertEqual(response.status_code, 200)
            results.append(response.data['calculation'])
        self.assertEqual([r['rates_date'] for r in results], ['2026-12-31', '2027-01-01'])
        self.assertEqual([Decimal(r['breakdown']['excise_eur']) for r in results], [500, 600])
