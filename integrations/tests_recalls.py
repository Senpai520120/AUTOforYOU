"""9.61: NHTSA recalls by make/model/year. The network is always mocked."""
from unittest.mock import MagicMock, patch

import httpx
from django.conf import settings
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase
from rest_framework.throttling import SimpleRateThrottle

from integrations.models import IntegrationHealth
from integrations.providers import RECALL_SUMMARY_MAX
from integrations.services import RECALLS_DOWN_KEY, get_recalls
from tests.factories import nhtsa_recalls_response, nhtsa_response

URL = '/api/v1/vehicles/recalls/'
QUERY = {'make': 'Ford', 'model': 'Fusion', 'year': '2013'}


def _status_response(status: int) -> MagicMock:
    response = MagicMock()
    response.raise_for_status.side_effect = httpx.HTTPStatusError(
        str(status), request=MagicMock(), response=MagicMock(status_code=status))
    return response


class RecallsTests(APITestCase):

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_success_is_normalized(self):
        with patch('httpx.get', return_value=nhtsa_recalls_response()) as g:
            resp = self.client.get(URL, QUERY)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, {'count': 1, 'results': [{
            'campaign': '13V123000', 'component': 'FUEL SYSTEM, GASOLINE', 'summary': 'Fuel pump may fail.',
            'report_date': '2013-09-04', 'url': 'https://www.nhtsa.gov/recalls?nhtsaId=13V123000',
        }]})
        self.assertEqual(g.call_args.args[0], 'https://api.nhtsa.gov/recalls/recallsByVehicle')
        self.assertEqual(g.call_args.kwargs['params'], {'make': 'Ford', 'model': 'Fusion', 'modelYear': 2013})
        self.assertEqual(g.call_args.kwargs['timeout'], 4)

    def test_long_summary_is_truncated_and_bad_date_is_none(self):
        rows = [{'NHTSACampaignNumber': '1', 'Summary': 'x' * 1000, 'ReportReceivedDate': 'garbage'}]
        with patch('httpx.get', return_value=nhtsa_recalls_response(rows)):
            item = self.client.get(URL, QUERY).data['results'][0]
        self.assertEqual(len(item['summary']), RECALL_SUMMARY_MAX)
        self.assertIsNone(item['report_date'])

    def test_rows_without_campaign_are_skipped(self):
        rows = [{'Component': 'x'}, 'junk', {'NHTSACampaignNumber': '2'}]
        with patch('httpx.get', return_value=nhtsa_recalls_response(rows)):
            data = self.client.get(URL, QUERY).data
        self.assertEqual([r['campaign'] for r in data['results']], ['2'])
        self.assertEqual(data['count'], 1)

    def test_empty_response(self):
        with patch('httpx.get', return_value=nhtsa_recalls_response([])):
            resp = self.client.get(URL, QUERY)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, {'count': 0, 'results': []})

    def test_timeout_returns_empty_200_and_records_error(self):
        with patch('httpx.get', side_effect=httpx.ReadTimeout('slow')):
            resp = self.client.get(URL, QUERY)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, {'count': 0, 'results': []})
        self.assertEqual(IntegrationHealth.objects.get(provider_key='nhtsa_recalls').error_count, 1)

    def test_http_error_returns_empty_200(self):
        with patch('httpx.get', return_value=_status_response(500)):
            resp = self.client.get(URL, QUERY)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['count'], 0)

    def test_unexpected_shape_returns_empty_200(self):
        bad = MagicMock()
        bad.json.return_value = {'results': 'oops'}
        with patch('httpx.get', return_value=bad):
            resp = self.client.get(URL, QUERY)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['count'], 0)

    def test_nhtsa_is_left_alone_after_a_failure_even_for_another_model(self):
        with patch('httpx.get', side_effect=httpx.ConnectError('down')) as g:
            self.client.get(URL, QUERY)
            self.client.get(URL, {**QUERY, 'model': 'Focus'})
        g.assert_called_once()

    def test_server_error_and_rate_limit_pause_every_car(self):
        for status in (500, 429):
            cache.clear()
            with self.subTest(status=status), patch('httpx.get', return_value=_status_response(status)) as g:
                self.client.get(URL, QUERY)
                self.client.get(URL, {**QUERY, 'model': 'Focus'})
                g.assert_called_once()

    def test_client_error_for_one_car_does_not_pause_the_others(self):
        with patch('httpx.get', return_value=_status_response(400)) as g:
            self.client.get(URL, QUERY)
            self.client.get(URL, QUERY)
            self.client.get(URL, {**QUERY, 'model': 'Focus'})
        self.assertEqual(g.call_count, 2)
        self.assertIsNone(cache.get(RECALLS_DOWN_KEY))

    def test_unknown_car_is_an_empty_answer_and_not_a_failure(self):
        answer = httpx.Response(400, request=httpx.Request('GET', 'https://api.nhtsa.gov/'), json={
            'Count': 0, 'Message': 'Results returned successfully', 'results': []})
        with patch('httpx.get', return_value=answer):
            resp = self.client.get(URL, QUERY)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['count'], 0)
        health = IntegrationHealth.objects.get(provider_key='nhtsa_recalls')
        self.assertEqual(health.error_count, 0)
        self.assertIsNotNone(health.last_success_at)

    def test_bad_request_without_a_result_list_is_a_failure(self):
        for answer in ({'json': {'message': 'Bad request'}}, {'text': 'not json'}):
            cache.clear()
            IntegrationHealth.objects.all().delete()
            response = httpx.Response(400, request=httpx.Request('GET', 'https://api.nhtsa.gov/'), **answer)
            with self.subTest(answer=answer), patch('httpx.get', return_value=response):
                resp = self.client.get(URL, QUERY)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(IntegrationHealth.objects.get(provider_key='nhtsa_recalls').error_count, 1)

    def test_failure_is_retried_after_the_pause(self):
        with patch('httpx.get', side_effect=httpx.ConnectError('down')):
            self.client.get(URL, QUERY)
        cache.delete(RECALLS_DOWN_KEY)
        with patch('httpx.get', return_value=nhtsa_recalls_response()) as g:
            resp = self.client.get(URL, QUERY)
        g.assert_called_once()
        self.assertEqual(resp.data['count'], 1)

    def test_second_call_is_served_from_cache(self):
        with patch('httpx.get', return_value=nhtsa_recalls_response()) as g:
            first = self.client.get(URL, QUERY)
            second = self.client.get(URL, QUERY)
        g.assert_called_once()
        self.assertEqual(first.data, second.data)

    def test_cache_key_is_normalized(self):
        with patch('httpx.get', return_value=nhtsa_recalls_response()) as g:
            get_recalls('Ford', 'Fusion', 2013)
            get_recalls('  FORD ', 'fusion', 2013)
        g.assert_called_once()

    def test_different_year_is_a_different_cache_entry(self):
        with patch('httpx.get', return_value=nhtsa_recalls_response()) as g:
            get_recalls('Ford', 'Fusion', 2013)
            get_recalls('Ford', 'Fusion', 2014)
        self.assertEqual(g.call_count, 2)

    def test_make_with_space_and_special_chars_goes_through_params(self):
        with patch('httpx.get', return_value=nhtsa_recalls_response()) as g:
            resp = self.client.get(URL, {'make': 'Land Rover', 'model': 'F-150 & Co/?x=1', 'year': '2013'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            g.call_args.kwargs['params'],
            {'make': 'Land Rover', 'model': 'F-150 & Co/?x=1', 'modelYear': 2013},
        )
        # httpx itself percent-encodes params: the real request URL must keep one query string.
        url = str(httpx.Request('GET', g.call_args.args[0], params=g.call_args.kwargs['params']).url)
        self.assertIn('make=Land+Rover', url)
        self.assertIn('model=F-150+%26+Co%2F%3Fx%3D1', url)
        self.assertEqual(url.count('?'), 1)

    def test_campaign_in_link_is_escaped(self):
        rows = [{'NHTSACampaignNumber': '1&x=2'}]
        with patch('httpx.get', return_value=nhtsa_recalls_response(rows)):
            item = self.client.get(URL, QUERY).data['results'][0]
        self.assertEqual(item['url'], 'https://www.nhtsa.gov/recalls?nhtsaId=1%26x%3D2')

    @override_settings(NHTSA_RECALLS_MODE='off')
    def test_mode_off_no_network(self):
        with patch('httpx.get') as g:
            resp = self.client.get(URL, QUERY)
        g.assert_not_called()
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, {'count': 0, 'results': []})

    @override_settings(NHTSA_RECALLS_MODE='demo')
    def test_mode_demo_no_network_no_fake_data(self):
        with patch('httpx.get') as g:
            resp = self.client.get(URL, QUERY)
        g.assert_not_called()
        self.assertEqual(resp.data, {'count': 0, 'results': []})

    def test_anonymous_is_allowed(self):
        with patch('httpx.get', return_value=nhtsa_recalls_response()):
            resp = self.client.get(URL, QUERY)
        self.assertEqual(resp.status_code, 200)

    def test_own_throttle_scope_does_not_spend_the_vin_quota(self):
        # The block loads on every listing page: with the shared `expensive` scope, viewing ads would block VIN decoding.
        rates = {**settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'], 'expensive': '1/hour', 'recalls': '2/hour'}
        with patch.object(SimpleRateThrottle, 'THROTTLE_RATES', rates), \
                patch('httpx.get', return_value=nhtsa_recalls_response()):
            recalls = [self.client.get(URL, QUERY).status_code for _ in range(3)]
        with patch.object(SimpleRateThrottle, 'THROTTLE_RATES', rates), \
                patch('httpx.get', return_value=nhtsa_response()):
            vin = self.client.get('/api/v1/vehicles/1HGCM82633A004352/decode/').status_code
        self.assertEqual(recalls, [200, 200, 429])
        self.assertEqual(vin, 200)

    def test_invalid_params_are_400_without_network(self):
        bad = [
            {}, {'make': 'Ford', 'model': 'Fusion'}, {**QUERY, 'year': 'abc'}, {**QUERY, 'year': '1800'},
            {**QUERY, 'make': ' '}, {**QUERY, 'model': 'x' * 65},
        ]
        for params in bad:
            with self.subTest(params=params), patch('httpx.get') as g:
                resp = self.client.get(URL, params)
                g.assert_not_called()
            self.assertEqual(resp.status_code, 400)

    def test_status_page_lists_provider(self):
        from integrations import registry
        self.assertIn('nhtsa_recalls', {s.key for s in registry.get_statuses()})
