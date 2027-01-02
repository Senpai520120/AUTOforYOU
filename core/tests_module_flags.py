"""Module freezing flags (task 2.8): middleware, favourites, signal, CLI, site-settings, frontend."""
import re
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework import status
from rest_framework.test import APIClient

from core.middleware import frozen_module_for
from core.modules import MODULE_FLAGS, module_enabled
from tests.factories import auth_client, make_listing, make_local_listing, make_staff, make_user, make_vehicle

ALL_OFF = dict(LOTS_ENABLED=False, B2B_ENABLED=False, DEALERS_ENABLED=False, SHIPMENTS_ENABLED=False,
               SERVICES_ENABLED=False, SERVICE_FEED_ENABLED=False, SERVICE_FEED_PHOTOS_ENABLED=False,
               SERVICE_WORKS_ENABLED=False, SERVICE_BOOKING_ENABLED=False,
               DIRECT_MESSAGES_ENABLED=False)

# Routes /api/v1/vehicles/<vin>/... not belonging to the lots module: NHTSA decoder, VIN reports
# and recall campaigns (9.61).
VIN_ROUTE_MARKERS = ('/decode/', '/report/', '/registry/', '/recalls/', '/safety-rating/')

CONVERTER_SAMPLES = {'int': '1', 'str': 'X', 'slug': 'x', 'uuid': '00000000-0000-0000-0000-000000000001'}


def _routes(patterns=None, prefix=''):
    """All urlconf routes as strings '/api/v1/...' with the converter values substituted."""
    patterns = get_resolver().url_patterns if patterns is None else patterns
    for p in patterns:
        route = prefix + str(p.pattern)
        if isinstance(p, URLResolver):
            yield from _routes(p.url_patterns, route)
        elif isinstance(p, URLPattern):
            yield re.sub(r'<(?:(\w+):)?\w+>', lambda m: CONVERTER_SAMPLES.get(m.group(1) or 'str', 'x'), route)


# The explicit list from the 2.8 statement: what must be frozen (converter values substituted).
EXPECTED_FROZEN_PATHS = {
    '/api/v1/listings/', '/api/v1/listings/1/', '/api/v1/listings/create/',
    '/api/v1/lots/import/',
    '/api/v1/vehicles/', '/api/v1/vehicles/1/',
    '/api/v1/b2b/board/',
    '/api/v1/dealers/apply/', '/api/v1/dealers/application/',
    '/api/v1/messages/direct/', '/api/v1/messages/settings/',
    '/api/v1/shipments/', '/api/v1/shipments/1/', '/api/v1/shipments/1/events/1/photo/',
    '/api/v1/auth/me/shipments/',
    *(f'/api/v1/services/{p}' for p in (
        'categories/', 'cities/', 'regions/', 'regions/1/cities/', 'places/', 'pros/', 'pros/1/', 'pros/1/contact/',
        'pros/1/save/', 'saved/', 'saved/status/', 'saved/1/',
        'me/profile/', 'me/profile/submit/', 'me/profile/photos/', 'me/profile/photos/1/',
        'me/profile/works/', 'me/profile/works/1/',
        'booking/slots/', 'booking/slots/1/', 'booking/slots/1/book/', 'booking/masters/1/slots/', 'booking/mine/',
        'booking/1/confirm/', 'booking/1/decline/', 'booking/1/cancel/',
        'requests/', 'requests/incoming/', 'requests/1/status/', 'requests/1/cancel/',
        'pros/1/reviews/', 'requests/1/review/', 'reviews/1/reply/', 'reviews/1/report/',
        'open-requests/', 'open-requests/1/', 'open-requests/1/extend/', 'open-requests/1/close/',
        'open-requests/1/offers/', 'open-requests/1/offers/1/choose/', 'open-requests/1/photos/',
        'open-requests/photos/1/', 'feed/', 'feed/settings/', 'feed/unseen/',
        'feed/1/offers/', 'feed/1/report/', 'offers/', 'offers/1/withdraw/', 'requests/1/outcome/',
    )),
}


def _frozen_paths():
    return sorted({'/' + r for r in _routes() if frozen_module_for('/' + r)})


class TestModuleHelper(TestCase):
    @override_settings(LOTS_ENABLED=False)
    def test_disabled_flag(self):
        self.assertFalse(module_enabled('lots'))

    @override_settings(LOTS_ENABLED=True)
    def test_enabled_flag(self):
        self.assertTrue(module_enabled('lots'))

    def test_unknown_module_raises(self):
        with self.assertRaises(KeyError):
            module_enabled('typo')

    def test_default_in_settings_is_false_without_env(self):
        # The test block enables the modules, but the production default is false: we read from the settings source.
        src = (Path(__file__).resolve().parent / 'settings.py').read_text(encoding='utf-8')
        for name in (*MODULE_FLAGS.values(), 'LEGACY_CARS_API_ENABLED'):
            self.assertRegex(src, rf"{name} = os\.environ\.get\('{name}', 'false'\)")


@override_settings(**ALL_OFF)
class TestFrozenRoutes(TestCase):
    """Any method, any user (including staff) - 404 from middleware."""

    @classmethod
    def setUpTestData(cls):
        cls.users = {'anon': None, 'buyer': make_user(), 'staff': make_staff(superuser=True)}

    def test_frozen_paths_match_expected_list(self):
        # Check against an independent list: a line removed from FROZEN_ROUTES or a new route without
        # classification makes the test red.
        self.assertEqual(set(_frozen_paths()), EXPECTED_FROZEN_PATHS)

    def test_every_frozen_route_is_404_for_everyone_and_every_method(self):
        for path in _frozen_paths():
            for who, user in self.users.items():
                client = APIClient() if user is None else auth_client(user)
                for method in ('get', 'post', 'put', 'patch', 'delete'):
                    with self.subTest(path=path, who=who, method=method):
                        self.assertEqual(getattr(client, method)(path).status_code, status.HTTP_404_NOT_FOUND)

    def test_no_unclassified_route_under_vehicles(self):
        # A new route under /api/v1/vehicles/ must either be frozen or be explicitly a VIN endpoint.
        paths = [path for path in ('/' + r for r in _routes()) if path.startswith('/api/v1/vehicles/')]
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(path=path):
                self.assertTrue(
                    frozen_module_for(path) == 'lots' or any(m in path for m in VIN_ROUTE_MARKERS),
                    f'{path}: not classified',
                )

    def test_vin_decode_not_frozen(self):
        # Short VIN: the view answers 400 without network; the main thing is not a 404 from middleware.
        resp = APIClient().get('/api/v1/vehicles/SHORT/decode/')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_and_other_apis_not_frozen(self):
        self.assertEqual(APIClient().get('/api/v1/pricing/rates/').status_code, status.HTTP_200_OK)
        self.assertEqual(APIClient().get('/admin/login/').status_code, status.HTTP_200_OK)

    def test_create_listing_404_even_for_admin(self):
        resp = auth_client(self.users['staff']).post('/api/v1/listings/create/', {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class TestEnabledRoutesPass(TestCase):
    """With the flags on (test default) routes answer with the view logic, not a 404 from middleware."""

    def test_flat_routes_are_not_404(self):
        for path, expected in (
            ('/api/v1/listings/', status.HTTP_200_OK),
            ('/api/v1/vehicles/', status.HTTP_200_OK),
            ('/api/v1/b2b/board/', status.HTTP_401_UNAUTHORIZED),
            ('/api/v1/dealers/application/', status.HTTP_401_UNAUTHORIZED),
            ('/api/v1/shipments/', status.HTTP_401_UNAUTHORIZED),
            ('/api/v1/auth/me/shipments/', status.HTTP_401_UNAUTHORIZED),
            ('/api/v1/lots/import/', status.HTTP_405_METHOD_NOT_ALLOWED),
        ):
            with self.subTest(path=path):
                method = APIClient().get
                if path.endswith('/import/'):
                    # POST without permissions: 401; GET is 405 only after the permissions, so we check POST.
                    expected = status.HTTP_401_UNAUTHORIZED
                    method = APIClient().post
                self.assertEqual(method(path).status_code, expected)

    @override_settings(LOTS_ENABLED=False)
    def test_one_flag_does_not_freeze_other_modules(self):
        self.assertEqual(APIClient().get('/api/v1/b2b/board/').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(APIClient().get('/api/v1/shipments/').status_code, status.HTTP_401_UNAUTHORIZED)


class TestFavoritesByFlag(TestCase):
    URL = '/api/v1/favorites/'

    def setUp(self):
        self.user = make_user()
        self.client = auth_client(self.user)
        self.local = make_local_listing(make_user())
        self.lot = make_listing(make_vehicle(), make_user())

    @override_settings(LOTS_ENABLED=False)
    def test_add_lot_is_404_when_lots_disabled(self):
        resp = self.client.post(self.URL, {'listing_type': 'imported', 'listing_id': self.lot.pk}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    @override_settings(LOTS_ENABLED=False)
    def test_delete_and_status_of_lot_are_404_when_lots_disabled(self):
        resp = self.client.delete(self.URL, {'listing_type': 'imported', 'listing_id': self.lot.pk}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)
        resp = self.client.get(self.URL + 'status/', {'listing_type': 'imported', 'listing_id': self.lot.pk})
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    @override_settings(LOTS_ENABLED=False)
    def test_local_favorite_works_when_lots_disabled(self):
        resp = self.client.post(self.URL, {'listing_type': 'local', 'listing_id': self.local.pk}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_add_lot_works_when_lots_enabled(self):
        resp = self.client.post(self.URL, {'listing_type': 'imported', 'listing_id': self.lot.pk}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

    def test_existing_lot_favorites_hidden_from_list_when_lots_disabled(self):
        self.client.post(self.URL, {'listing_type': 'imported', 'listing_id': self.lot.pk}, format='json')
        self.client.post(self.URL, {'listing_type': 'local', 'listing_id': self.local.pk}, format='json')
        with override_settings(LOTS_ENABLED=False):
            resp = self.client.get(self.URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual([f['listing_type'] for f in resp.json()['results']], ['local'])


class TestTelegramSignalByFlag(TestCase):
    TASK = 'telegram_bot.tasks.publish_to_channel.delay'

    def setUp(self):
        from telegram_bot.models import ChannelPublishingSettings
        ChannelPublishingSettings.objects.update_or_create(pk=1, defaults={'autopost_listings': True})

    def test_listing_not_queued_when_lots_disabled(self):
        with override_settings(LOTS_ENABLED=False), mock.patch(self.TASK) as delay, \
                self.captureOnCommitCallbacks(execute=True):
            make_listing(make_vehicle(), make_user())
        delay.assert_not_called()

    @override_settings(TELEGRAM_MODE='demo', TELEGRAM_CHANNEL_ID='@ch')
    def test_listing_queued_when_lots_enabled(self):
        with mock.patch(self.TASK) as delay, self.captureOnCommitCallbacks(execute=True):
            listing = make_listing(make_vehicle(), make_user())
        delay.assert_called_once_with(listing.channel_posts.get().pk)


class TestImportCommandsByFlag(TestCase):
    @override_settings(LOTS_ENABLED=False)
    def test_import_lot_refuses_when_lots_disabled(self):
        with self.assertRaisesMessage(CommandError, 'LOTS_ENABLED=false'):
            call_command('import_lot', json_str='{}', stdout=StringIO())

    @override_settings(LOTS_ENABLED=False)
    def test_upload_lot_photos_refuses_when_lots_disabled(self):
        with self.assertRaisesMessage(CommandError, 'LOTS_ENABLED=false'):
            call_command('upload_lot_photos', stdout=StringIO())


class TestSiteSettingsFlags(TestCase):
    URL = '/api/v1/site-settings/'

    def test_contains_four_flags_as_booleans(self):
        data = APIClient().get(self.URL).json()
        for name in ('lots_enabled', 'b2b_enabled', 'dealers_enabled', 'shipments_enabled'):
            with self.subTest(name=name):
                self.assertIs(data[name], True)

    def test_flags_follow_settings_not_cache(self):
        APIClient().get(self.URL)  # cache warm-up with the flags on
        with override_settings(LOTS_ENABLED=False, B2B_ENABLED=False):
            data = APIClient().get(self.URL).json()
        self.assertIs(data['lots_enabled'], False)
        self.assertIs(data['b2b_enabled'], False)
        self.assertIs(data['dealers_enabled'], True)


FRONTEND = Path(__file__).resolve().parent.parent / 'frontend'
LINK_FILES = (
    'components/layout/Header.tsx', 'app/page.tsx', 'app/error.tsx', 'app/not-found.tsx',
    'components/listings/ListingDetail.tsx', 'app/b2b/page.tsx', 'app/me/page.tsx', 'app/me/MeDashboard.tsx', 'app/dealers/apply/page.tsx',
)
FROZEN_HREFS = ('/listings', '/b2b', '/dealers/apply', '/me/shipments')


class TestFrontendHasNoFrozenLinks(TestCase):
    def test_no_legacy_cars_api_in_frontend(self):
        needles = (r'api/calculate', r'api/list', r'/cars')
        hits = []
        for ext in ('ts', 'tsx'):
            for path in FRONTEND.rglob(f'*.{ext}'):
                parts = path.relative_to(FRONTEND).parts
                if parts[0] in ('node_modules', '.next', 'e2e'):
                    continue
                text = path.read_text(encoding='utf-8')
                hits += [f'{path.name}: {n}' for n in needles if re.search(n, text)]
        self.assertEqual(hits, [])

    def test_no_href_to_frozen_modules_in_ui_files(self):
        pattern = re.compile(r"""href=(?:["']|\{\s*[`"'])(%s)""" % '|'.join(re.escape(h) for h in FROZEN_HREFS))
        for rel in LINK_FILES:
            with self.subTest(file=rel):
                text = (FRONTEND / rel).read_text(encoding='utf-8')
                self.assertEqual(pattern.findall(text), [])
