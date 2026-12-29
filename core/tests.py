"""Tests of the permission model (task 1.2): audit of views, default IsAuthenticated, public endpoints."""
from django.conf import settings
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import URLPattern, URLResolver, get_resolver, path
from rest_framework import status
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView

from tests.base import CleanCacheTestCase

# Views that need no explicit permissions: the service OpenAPI views set SERVE_PERMISSIONS
# in the drf_spectacular classes themselves. New entries - only with a justification.
AUDIT_WHITELIST_MODULES = ('drf_spectacular.',)


def _iter_callbacks(patterns):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _iter_callbacks(p.url_patterns)
        elif isinstance(p, URLPattern):
            yield p.callback


def _declares_permissions(callback):
    cls = getattr(callback, 'cls', None)
    initkwargs = getattr(callback, 'initkwargs', {}) or {}
    if 'permission_classes' in initkwargs:
        return True
    for klass in cls.__mro__:
        if klass.__module__.startswith('rest_framework.'):
            break  # reached the DRF base classes: the default from settings
        if 'permission_classes' in klass.__dict__ or 'get_permissions' in klass.__dict__:
            return True
    return False


class TestPermissionAudit(TestCase):
    def test_every_api_view_declares_permissions(self):
        missing = []
        for callback in _iter_callbacks(get_resolver().url_patterns):
            cls = getattr(callback, 'cls', None)
            if cls is None or not issubclass(cls, APIView):
                continue
            if cls.__module__.startswith(AUDIT_WHITELIST_MODULES):
                continue
            if not _declares_permissions(callback):
                missing.append(f'{cls.__module__}.{cls.__qualname__}')
        self.assertEqual(
            sorted(set(missing)), [],
            'The view has no explicit permission_classes (otherwise the default IsAuthenticated applies, '
            'and the intent is not documented). Set AllowAny/IsAuthenticated explicitly.',
        )


class _NoPermsView(APIView):
    def get(self, request):
        return Response({'ok': True})


urlpatterns = [path('no-perms/', _NoPermsView.as_view())]


@override_settings(ROOT_URLCONF='core.tests')
class TestDefaultPermission(TestCase):
    def test_default_permission_is_authenticated(self):
        resp = APIClient().get('/no-perms/')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


class TestPublicEndpointsStayPublic(CleanCacheTestCase):
    """Regression: after the IsAuthenticated default, public endpoints are still available to anonymous users."""

    @classmethod
    def setUpTestData(cls):
        call_command('seed_rates', verbosity=0)
        call_command('seed_auction_fees', '--clear', verbosity=0)

    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def test_pricing_calculate(self):
        resp = self.client.post('/api/v1/pricing/calculate/', {
            'auction': 'copart', 'auction_price_usd': '5000', 'engine_cc': 2000,
            'fuel_type': 'petrol', 'vehicle_year': 2018, 'member_type': 'broker',
            'payment_type': 'secured', 'title_type': 'salvage',
            'us_port': 'houston', 'eu_port': 'klaipeda',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, getattr(resp, 'data', None))

    def test_pricing_rates(self):
        self.assertEqual(self.client.get('/api/v1/pricing/rates/').status_code, status.HTTP_200_OK)

    def test_listings(self):
        self.assertEqual(self.client.get('/api/v1/listings/').status_code, status.HTTP_200_OK)

    def test_local(self):
        self.assertEqual(self.client.get('/api/v1/local/listings/').status_code, status.HTTP_200_OK)

    def test_vehicles(self):
        self.assertEqual(self.client.get('/api/v1/vehicles/').status_code, status.HTTP_200_OK)


class TestLegacyCarsApiFlag(TestCase):
    """Q7, 23-D56: legacy /api/calculate/ and /api/list/ are connected only with LEGACY_CARS_API_ENABLED."""

    URLS = ('/api/calculate/', '/api/list/')

    def _reload_urlconf(self):
        import importlib

        from django.urls import clear_url_caches

        import core.urls
        importlib.reload(core.urls)
        clear_url_caches()

    def _check(self, flag, expected):
        with override_settings(LEGACY_CARS_API_ENABLED=flag):
            self._reload_urlconf()
            self.addCleanup(self._reload_urlconf)
            for url in self.URLS:
                with self.subTest(url=url, flag=flag):
                    self.assertEqual(APIClient().get(url).status_code, expected)

    def test_disabled_by_default_in_tests(self):
        self.assertFalse(settings.LEGACY_CARS_API_ENABLED)

    def test_disabled_returns_404(self):
        self._check(False, status.HTTP_404_NOT_FOUND)

    def test_enabled_returns_200(self):
        self._check(True, status.HTTP_200_OK)

    def test_disabled_routes_absent_from_openapi_schema(self):
        with override_settings(LEGACY_CARS_API_ENABLED=False):
            self._reload_urlconf()
            from drf_spectacular.generators import SchemaGenerator
            paths = SchemaGenerator().get_schema(request=None, public=True)['paths']
        self.assertEqual([p for p in paths if p.startswith(('/api/calculate', '/api/list'))], [])


class TestingFlagTests(TestCase):
    """D5 (1.17): only `manage.py test` / `python -m django test` counts as a test run."""

    def test_flag_is_true_for_test_runs(self):
        from core.settings import _is_test_run
        self.assertTrue(_is_test_run(['manage.py', 'test']))
        self.assertTrue(_is_test_run(['manage.py', 'test', 'users', '--parallel']))
        self.assertTrue(_is_test_run(['/venv/lib/django/__main__.py', 'test']))  # python -m django test

    def test_flag_is_false_for_other_commands_with_test_word(self):
        from core.settings import _is_test_run
        self.assertFalse(_is_test_run(['celery', '-A', 'core', 'worker', '-Q', 'test']))
        self.assertFalse(_is_test_run(['celery', 'worker', '--hostname', 'test']))
        self.assertFalse(_is_test_run(['manage.py', 'runserver', 'test']))
        self.assertFalse(_is_test_run(['gunicorn']))
        self.assertFalse(_is_test_run([]))

    def test_current_run_is_detected_as_test(self):
        self.assertTrue(settings.IS_TESTING)


class NetworkGuardTests(TestCase):
    """D9 (1.17): the fuse catches connect_ex and UDP sendto, not only connect."""

    def _sock(self, kind):
        import socket
        sock = socket.socket(socket.AF_INET, kind)
        self.addCleanup(sock.close)
        return sock

    def test_connect_ex_to_external_host_is_blocked(self):
        import socket

        from core.test_runner import ExternalNetworkBlocked
        with self.assertRaises(ExternalNetworkBlocked):
            self._sock(socket.SOCK_STREAM).connect_ex(('example.com', 80))

    def test_sendto_two_args_to_external_host_is_blocked(self):
        import socket

        from core.test_runner import ExternalNetworkBlocked
        with self.assertRaises(ExternalNetworkBlocked):
            self._sock(socket.SOCK_DGRAM).sendto(b'x', ('example.com', 53))

    def test_sendto_with_flags_to_external_host_is_blocked(self):
        import socket

        from core.test_runner import ExternalNetworkBlocked
        with self.assertRaises(ExternalNetworkBlocked):
            self._sock(socket.SOCK_DGRAM).sendto(b'x', 0, ('example.com', 53))

    def test_sendto_localhost_is_allowed(self):
        import socket
        receiver = self._sock(socket.SOCK_DGRAM)
        receiver.bind(('127.0.0.1', 0))
        sender = self._sock(socket.SOCK_DGRAM)
        self.assertEqual(sender.sendto(b'x', receiver.getsockname()), 1)
