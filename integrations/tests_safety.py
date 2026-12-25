"""9.86: NHTSA crash-test stars by make/model/year. The network is always mocked."""
from unittest.mock import MagicMock, patch

import httpx
from django.core.cache import cache
from django.test import override_settings
from kombu.exceptions import OperationalError
from rest_framework.test import APITestCase

from integrations.models import IntegrationHealth
from integrations.services import SAFETY_LOOKUPS_PER_MINUTE, load_safety_rating
from tests.factories import make_catalog

URL = '/api/v1/vehicles/safety-rating/'
QUERY = {'make': 'Toyota', 'model': 'Camry', 'year': '2018'}
CAR = ('Toyota', 'Camry', 2018)
DELAY = 'integrations.tasks.fetch_safety_rating.delay'


def answer(*rows):
    resp = MagicMock()
    resp.json.return_value = {'Count': len(rows), 'Results': list(rows)}
    return resp


def rated(overall='5', rollover='4'):
    return {'OverallRating': overall, 'OverallFrontCrashRating': '5', 'OverallSideCrashRating': 'Not Rated',
            'RolloverRating': rollover, 'VehicleDescription': '2018 Toyota Camry 4 DR FWD'}


def answer_junk():
    resp = MagicMock()
    resp.json.return_value = {'Results': 'junk'}
    return resp


class SafetyRatingTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def load(self, *answers):
        with patch('httpx.get', side_effect=answers) as get:
            load_safety_rating(*CAR)
        return [call.args[0] for call in get.call_args_list]

    def ask(self, **over):
        with patch(DELAY) as delay:
            response = self.client.get(URL, {**QUERY, **over})
        return response, delay

    def test_first_visitor_queues_the_lookup_and_the_others_wait_for_it(self):
        response, delay = self.ask()
        self.assertEqual(response.data, {'rating': None, 'pending': True})
        delay.assert_called_once_with(*CAR)
        response, delay = self.ask(make=' TOYOTA ')
        self.assertEqual(response.data, {'rating': None, 'pending': True})
        delay.assert_not_called()

    def test_stars_of_the_first_rated_variant(self):
        urls = self.load(answer({'VehicleId': 1}, {'VehicleId': 2}), answer(rated('Not Rated')), answer(rated()))
        self.assertEqual(urls, [
            'https://api.nhtsa.gov/SafetyRatings/modelyear/2018/make/Toyota/model/Camry',
            'https://api.nhtsa.gov/SafetyRatings/VehicleId/1', 'https://api.nhtsa.gov/SafetyRatings/VehicleId/2'])
        response, delay = self.ask()
        self.assertEqual(response.data, {'pending': False, 'rating': {
            'overall': 5, 'front': 5, 'side': None, 'rollover': 4, 'tested': '2018 Toyota Camry 4 DR FWD',
            'url': 'https://www.nhtsa.gov/vehicle/2018/TOYOTA/CAMRY'}})
        delay.assert_not_called()

    def test_model_without_a_rating_is_remembered(self):
        self.load(answer())
        response, delay = self.ask()
        self.assertEqual(response.data, {'rating': None, 'pending': False})
        delay.assert_not_called()

    def test_name_cannot_change_the_address(self):
        with patch('httpx.get', return_value=answer()) as get:
            load_safety_rating('../x?y', 'C/HR', 2018)
        self.assertEqual(get.call_args.args[0],
                         'https://api.nhtsa.gov/SafetyRatings/modelyear/2018/make/..%2Fx%3Fy/model/C%2FHR')

    def test_failure_is_recorded_and_asked_again_later(self):
        for failure in (httpx.ReadTimeout('slow'), answer_junk()):
            with self.subTest(failure=type(failure).__name__):
                cache.clear()
                IntegrationHealth.objects.all().delete()
                self.load(failure)
                self.assertTrue(IntegrationHealth.objects.filter(provider_key='nhtsa_safety', error_count=1).exists())
                response, delay = self.ask()
                self.assertTrue(response.data['pending'])
                delay.assert_called_once()

    def test_made_up_models_do_not_fill_the_queue(self):
        with patch('integrations.services.time.time', return_value=0):
            asked = [self.ask(model=f'X{n}') for n in range(SAFETY_LOOKUPS_PER_MINUTE + 1)]
            for n in range(SAFETY_LOOKUPS_PER_MINUTE + 1):
                make_catalog('Kia', f'K{n}')
            known = [self.ask(make='Kia', model=f'K{n}') for n in range(SAFETY_LOOKUPS_PER_MINUTE + 1)]
        self.assertEqual([delay.call_count for _, delay in asked], [1] + [0] * SAFETY_LOOKUPS_PER_MINUTE)
        self.assertEqual(asked[-1][0].data, {'rating': None, 'pending': False})
        # The made-up ones do not use up the lookups of real cars.
        self.assertEqual([delay.call_count for _, delay in known], [1] * SAFETY_LOOKUPS_PER_MINUTE + [0])

    def test_broker_down_is_not_an_error_of_the_page(self):
        with patch(DELAY, side_effect=OperationalError), self.assertLogs('integrations.services', 'WARNING'):
            response = self.client.get(URL, QUERY)
        self.assertEqual((response.status_code, response.data), (200, {'rating': None, 'pending': False}))

    @override_settings(NHTSA_SAFETY_MODE='off')
    def test_switched_off(self):
        response, delay = self.ask()
        self.assertEqual(response.data, {'rating': None, 'pending': False})
        delay.assert_not_called()

    def test_bad_query(self):
        for over in ({'make': ''}, {'model': 'x' * 65}, {'year': 'abc'}, {'year': '1900'}):
            with self.subTest(over=over):
                response, delay = self.ask(**over)
                self.assertEqual(response.status_code, 400)
                delay.assert_not_called()
