"""API resilience (task 10.16, E3): NUL byte in query -> 400, throttle survives a cache failure."""
import os
import tempfile
import time
from unittest import mock

import redis
from django.contrib.auth.models import AnonymousUser
from django.test import SimpleTestCase, TestCase, override_settings
from django_redis.exceptions import ConnectionInterrupted
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework.throttling import SimpleRateThrottle

from core import throttles
from leads import views as lead_views
from local_listings import dealer_views, import_views
from local_listings import views as listing_views
from messaging import views as messaging_views
from services import feed_views
from services import views as service_views
from tests.factories import make_user
from users import oidc_views, social_views
from users import views as user_views


class NulByteQueryTests(TestCase):
    def get(self, url):
        return APIClient().get(url)

    def test_city_search_nul_is_400(self):
        resp = self.get('/api/v1/local/cities/?q=%00')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('detail', resp.json())

    def test_local_catalog_filter_nul_is_400(self):
        self.assertEqual(self.get('/api/v1/local/listings/?q=ab%00cd').status_code, 400)

    def test_lots_catalog_filter_nul_is_400(self):
        self.assertEqual(self.get('/api/v1/listings/?make=%00').status_code, 400)

    def test_vehicles_filter_nul_is_400(self):
        self.assertEqual(self.get('/api/v1/vehicles/?search=%00').status_code, 400)

    def test_site_settings_nul_in_any_param_is_400(self):
        self.assertEqual(self.get('/api/v1/site-settings/?x=%00').status_code, 400)

    def test_uppercase_percent_and_raw_nul_is_400(self):
        self.assertEqual(self.get('/api/v1/site-settings/?x=a%2500%00').status_code, 400)
        resp = APIClient().generic('GET', '/api/v1/site-settings/', QUERY_STRING='x=\x00')
        self.assertEqual(resp.status_code, 400)

    def test_clean_query_passes(self):
        self.assertEqual(self.get('/api/v1/site-settings/?x=abc').status_code, 200)

    def test_literal_percent_zero_zero_text_is_not_nul(self):
        # %2500 is the literal "%00" after decoding, not NUL; but the substring '%00' does not occur in raw form.
        self.assertEqual(self.get('/api/v1/site-settings/?x=%2500').status_code, 200)


class FailOpenThrottleUnitTests(SimpleTestCase):
    def setUp(self):
        marker = tempfile.mkdtemp()
        patcher = mock.patch('core.throttles.tempfile.gettempdir', return_value=marker)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_alert_sent_once_per_interval(self):
        with mock.patch('core.throttles.threading.Thread') as thread:
            throttles._alert_once()
            throttles._alert_once()
        self.assertEqual(thread.call_count, 1)

    def test_alert_repeats_after_interval(self):
        with mock.patch('core.throttles.threading.Thread') as thread:
            throttles._alert_once()
            old = time.time() - throttles.ALERT_INTERVAL - 5
            os.utime(throttles._marker_path(), (old, old))
            throttles._alert_once()
        self.assertEqual(thread.call_count, 2)

    def test_cache_errors_include_django_redis_interrupted(self):
        self.assertIn(ConnectionInterrupted, throttles.cache_errors())


def broken_cache(exc):
    cache = mock.Mock()
    for name in ('get', 'set', 'add', 'incr', 'decr'):
        getattr(cache, name).side_effect = exc
    return cache


REDIS_DOWN = (redis.exceptions.ConnectionError('down'), ConnectionError('down'), ConnectionInterrupted(connection=None))


class ThrottleBrokenCacheMixin:
    """Replaces the throttle cache (not the whole project cache: captcha and idempotency live separately)."""

    def break_throttle_cache(self, exc):
        patcher = mock.patch.object(SimpleRateThrottle, 'cache', broken_cache(exc))
        patcher.start()
        self.addCleanup(patcher.stop)
        alert = mock.patch('core.throttles._alert_once')
        self.alert = alert.start()
        self.addCleanup(alert.stop)


class DefaultThrottleBrokenCacheTests(ThrottleBrokenCacheMixin, TestCase):
    def test_public_endpoint_with_default_limits_answers(self):
        self.break_throttle_cache(redis.ConnectionError('down'))
        self.assertEqual(APIClient().get('/api/v1/vehicles/').status_code, 200)
        self.alert.assert_called()

    def test_signed_in_reader_is_let_through(self):
        self.break_throttle_cache(redis.ConnectionError('down'))
        client = APIClient()
        client.force_authenticate(make_user())
        self.assertEqual(client.get('/api/v1/vehicles/').status_code, 200)

    def test_calculator_reference_data_answers(self):
        self.break_throttle_cache(ConnectionInterrupted(connection=None))
        for url in ('/api/v1/pricing/rates/', '/api/v1/pricing/price-table/'):
            with self.subTest(url=url):
                self.assertEqual(APIClient().get(url).status_code, 200)

    def test_login_stays_closed(self):
        self.break_throttle_cache(redis.ConnectionError('down'))
        with self.assertRaises(redis.ConnectionError):
            APIClient().post('/api/v1/auth/token/', {'email': 'a@example.com', 'password': 'x'}, format='json')


@override_settings(PHONE_LOG_IP_SALT='test-salt')  # without it the guest reveal answers 503 before any limit
class StrictThrottlesStayClosedTests(ThrottleBrokenCacheMixin, TestCase):
    """Only the general anon, user and page data limits (and the lead-like ones) open on a cache outage."""

    SIGN_IN = [
        (user_views.CookieTokenObtainView, 'post'), (user_views.CookieTokenRefreshView, 'post'),
        (social_views.SocialCallbackView, 'get'), (social_views.GoogleSignupView, 'post'),
        (oidc_views.OidcStartView, 'get'), (oidc_views.OidcCallbackView, 'get'),
    ]
    REGISTRATION_AND_PASSWORD = [
        (user_views.RegisterView, 'post'), (user_views.VerifyEmailView, 'post'),
        (user_views.PasswordResetRequestView, 'post'), (user_views.PasswordResetConfirmView, 'post'),
    ]
    PHONE_REVEAL = [
        (listing_views.LocalListingContactView, 'post'), (dealer_views.DealerContactView, 'post'),
        (service_views.ProContactView, 'post'),
    ]
    LETTERS = [
        (user_views.ResendVerificationView, 'post'), (user_views.EmailChangeView, 'post'),
        (lead_views.SendCalculationView, 'post'),
    ]
    UPLOADS = [
        (listing_views.LocalListingImageUploadView, 'post'), (dealer_views.MyDealerLogoView, 'post'),
        (service_views.MyPhotoListView, 'post'), (service_views.MyWorkListView, 'post'),
        (feed_views.OpenRequestPhotoListView, 'post'), (import_views.ImportCreateView, 'post'),
        (messaging_views.ConversationDetailView, 'post'),
    ]
    EXPORTS = [(user_views.DataExportView, 'get')]

    def assert_closed(self, views, user):
        for view_class, method in views:
            with self.subTest(view=view_class.__name__, user=type(user).__name__):
                view = view_class()
                view.kwargs = {}
                view.request = view.initialize_request(getattr(APIRequestFactory(), method)('/'))
                view.request.user = user
                with self.assertRaises(redis.ConnectionError):
                    view.check_throttles(view.request)

    def test_strict_endpoints_refuse_an_anonymous_visitor(self):
        self.break_throttle_cache(redis.ConnectionError('down'))
        self.assert_closed(
            self.SIGN_IN + self.REGISTRATION_AND_PASSWORD + self.PHONE_REVEAL + self.LETTERS + self.UPLOADS + self.EXPORTS,
            AnonymousUser())

    def test_strict_endpoints_refuse_a_signed_in_user(self):
        self.break_throttle_cache(redis.ConnectionError('down'))
        self.assert_closed(self.PHONE_REVEAL + self.LETTERS + self.UPLOADS + self.EXPORTS, make_user())
