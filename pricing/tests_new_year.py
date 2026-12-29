"""The change of year in Kyiv time: the age of the car, the excise, caches and saved calculations.

At 00:30 on 1 January in Kyiv it is still 31 December in UTC, so a UTC date would give the old year.
"""
from datetime import datetime
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.core.management import call_command
from rest_framework.test import APIClient

from pricing.models import Calculation
from tests.base import CleanCacheTestCase

KYIV = ZoneInfo('Europe/Kyiv')
SEEDED_AT = datetime(2026, 12, 1, 12, 0, tzinfo=KYIV)
BEFORE_NEW_YEAR = datetime(2026, 12, 31, 23, 30, tzinfo=KYIV)
AFTER_NEW_YEAR = datetime(2027, 1, 1, 0, 30, tzinfo=KYIV)

CAR = {'auction_price_usd': '5000', 'engine_cc': 2000, 'fuel_type': 'petrol', 'vehicle_year': 2020}


def at(moment):
    """The whole of Django (dates and auto_now fields) sees `moment` as the present."""
    return mock.patch('django.utils.timezone.now', return_value=moment.astimezone(ZoneInfo('UTC')))


class NewYearCase(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        # Tariffs are seeded from a fixed day: the result must not depend on the day the tests run.
        with at(SEEDED_AT):
            call_command('seed_rates', verbosity=0)
            call_command('seed_auction_fees', '--clear', verbosity=0)


class CalculatorNewYearTests(NewYearCase):
    def calculate(self, moment):
        with at(moment):
            response = APIClient().post('/api/v1/pricing/calculate/', CAR, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_calculation_year_and_age_follow_the_kyiv_date(self):
        for moment, day, age, excise_eur in ((BEFORE_NEW_YEAR, '2026-12-31', 5, 500),
                                             (AFTER_NEW_YEAR, '2027-01-01', 6, 600)):
            with self.subTest(day=day):
                data = self.calculate(moment)
                snapshot = Calculation.objects.get(pk=data['calculation_id']).rates_snapshot
                self.assertEqual((data['rates_validity_date'], snapshot['rates_date']), (day, day))
                self.assertEqual(Decimal(snapshot['age_coefficient']), age)
                self.assertEqual(Decimal(data['breakdown']['excise_eur']), excise_eur)

    def test_saved_calculation_keeps_its_numbers_after_new_year(self):
        data = self.calculate(BEFORE_NEW_YEAR)
        client = APIClient()
        with at(AFTER_NEW_YEAR):
            share = client.post(f'/api/v1/pricing/calculations/{data["calculation_id"]}/share/',
                                {'calculation_token': data['calculation_token']}, format='json')
            self.assertEqual(share.status_code, 200, share.data)
            shared = client.post('/api/v1/pricing/shared/', {'share_token': share.data['share_token']},
                                 format='json')
        self.assertEqual(shared.status_code, 200, shared.data)
        self.assertEqual((shared.data['created_at'], shared.data['rates_date']), ('2026-12-31', '2026-12-31'))
        for field in ('excise_eur', 'total_usd', 'total_usd_full', 'total_uah'):
            with self.subTest(field=field):
                self.assertEqual(shared.data['breakdown'][field], data['breakdown'][field])
