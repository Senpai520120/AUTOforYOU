"""GET /healthz (task 7.3, 23-D105): liveness for container healthchecks and the uptime monitor."""
import time
from unittest import mock

from django.core.cache import cache
from django.db import OperationalError
from django.test import SimpleTestCase, TestCase, override_settings

from core import watchdog


class HealthzTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_anonymous_gets_ok_without_cache(self):
        with mock.patch.dict('os.environ', {'REDIS_URL': ''}):
            response = self.client.get('/healthz')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok', 'db': 'ok', 'cache': 'skipped', 'beat': 'skipped'})
        self.assertIn('no-store', response['Cache-Control'])

    def test_db_failure_returns_503_without_exception_text(self):
        with mock.patch.dict('os.environ', {'REDIS_URL': ''}), \
                mock.patch('core.health.connection.cursor', side_effect=OperationalError('secret-host:5432 refused')):
            response = self.client.get('/healthz')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'status': 'error', 'db': 'error', 'cache': 'skipped', 'beat': 'skipped'})
        self.assertNotIn('secret-host', response.content.decode())
        self.assertIn('no-store', response['Cache-Control'])

    def test_cache_checked_when_redis_url_set(self):
        with mock.patch.dict('os.environ', {'REDIS_URL': 'redis://:x@redis:6379/0'}):
            response = self.client.get('/healthz')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['cache'], 'ok')

    def test_beat_is_reported_without_changing_the_status(self):
        with mock.patch.dict('os.environ', {'REDIS_URL': 'redis://:x@redis:6379/0'}):
            silent = self.client.get('/healthz')
            watchdog.mark_beat_seen()
            alive = self.client.get('/healthz')
            with mock.patch('core.watchdog.time.time', return_value=time.time() + 16 * 60):
                dead = self.client.get('/healthz')
        self.assertEqual([r.status_code for r in (silent, alive, dead)], [200, 200, 200])
        self.assertEqual([r.json()['beat'] for r in (silent, alive, dead)], ['stale', 'ok', 'stale'])

    def test_cache_failure_returns_503(self):
        with mock.patch.dict('os.environ', {'REDIS_URL': 'redis://:x@redis:6379/0'}), \
                mock.patch('core.health.cache.set', side_effect=ConnectionError('redis://:pw@redis down')), \
                mock.patch('core.watchdog.cache.get') as beat_read:
            response = self.client.get('/healthz')
        beat_read.assert_not_called()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'status': 'error', 'db': 'ok', 'cache': 'error', 'beat': 'unknown'})
        self.assertNotIn('pw', response.content.decode())

    def test_not_throttled(self):
        with mock.patch.dict('os.environ', {'REDIS_URL': ''}):
            codes = {self.client.get('/healthz').status_code for _ in range(100)}
        self.assertEqual(codes, {200})

    def test_head_returns_200_without_body(self):
        with mock.patch.dict('os.environ', {'REDIS_URL': ''}):
            response = self.client.head('/healthz')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b'')

    def test_post_not_allowed(self):
        self.assertEqual(self.client.post('/healthz').status_code, 405)


class HealthzRouteTests(SimpleTestCase):
    @override_settings(ALLOWED_HOSTS=['testserver'])
    def test_route_has_no_api_prefix(self):
        from django.urls import reverse
        self.assertEqual(reverse('healthz'), '/healthz')
