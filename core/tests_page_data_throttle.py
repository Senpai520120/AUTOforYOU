"""Pages must not use up a visitor's limit by themselves: reference lists and polled counters have their own one."""
from unittest.mock import patch

from django.core.cache import cache
from rest_framework.test import APITestCase
from rest_framework.throttling import SimpleRateThrottle

from tests.factories import make_user

DEFAULT_LIMIT = 2
RATES = {**SimpleRateThrottle.THROTTLE_RATES, 'anon': f'{DEFAULT_LIMIT}/hour', 'user': f'{DEFAULT_LIMIT}/hour', 'page_data': '5/min'}

GUEST_PAGE_DATA = (
    '/api/v1/local/makes/',
    '/api/v1/local/regions/',
    '/api/v1/local/config/',
    '/api/v1/pricing/rates/',
    '/api/v1/auth/csrf/',
    '/api/v1/leads/email-options/',
)
SIGNED_IN_PAGE_DATA = (
    '/api/v1/auth/profile/',
    '/api/v1/messages/unread-count/',
    '/api/v1/messages/conversations/',
    '/api/v1/notifications/unread-count/',
)


@patch.object(SimpleRateThrottle, 'THROTTLE_RATES', RATES)
class PageDataThrottleTests(APITestCase):

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def _statuses(self, url, times):
        return [self.client.get(url).status_code for _ in range(times)]

    def test_guest_pages_do_not_use_the_default_limit(self):
        for url in GUEST_PAGE_DATA:
            with self.subTest(url=url):
                cache.clear()
                self.assertNotIn(429, self._statuses(url, DEFAULT_LIMIT + 1))

    def test_polling_does_not_use_the_default_limit(self):
        self.client.force_authenticate(make_user())
        for url in SIGNED_IN_PAGE_DATA:
            with self.subTest(url=url):
                cache.clear()
                self.assertEqual(self._statuses(url, DEFAULT_LIMIT + 1), [200] * (DEFAULT_LIMIT + 1))

    def test_page_data_has_a_limit_of_its_own(self):
        self.assertEqual(self._statuses('/api/v1/local/regions/', 6), [200] * 5 + [429])

    def test_changing_the_profile_keeps_the_default_limit(self):
        self.client.force_authenticate(make_user())
        statuses = [self.client.patch('/api/v1/auth/profile/', {}).status_code for _ in range(DEFAULT_LIMIT + 1)]
        self.assertEqual(statuses, [200] * DEFAULT_LIMIT + [429])

    def test_the_catalogue_itself_keeps_the_default_limit(self):
        self.assertEqual(self._statuses('/api/v1/local/listings/', DEFAULT_LIMIT + 1)[-1], 429)
