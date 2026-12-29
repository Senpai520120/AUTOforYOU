"""4.5b (05-Q9, 05-Q15): moderator notifications for pending listings, Telegram digest, error logging."""
from unittest import mock

from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from notifications.models import Notification
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_local_listing, make_moderator, make_staff, make_user

from .models import LocalListing, PendingLocalListingProxy
from .tests import _listing_payload, _make_city, _make_region

URL = '/api/v1/local/listings/'
SEND = 'integrations.tasks.send_notification.delay'


class TestPendingNotifications(APITestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user('owner45b@test.com')
        self.region = _make_region()
        self.city = _make_city(self.region)
        self.client = auth_client(self.owner)
        self.moderator = make_moderator('mod45b@test.com')
        self.plain_staff = make_staff('staff45b@test.com')  # staff without the moderation permission

    def _create(self):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(URL, _listing_payload(self.region, self.city), format='json')

    def test_create_notifies_only_moderators(self):
        with mock.patch(SEND):
            r = self._create()
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Notification.objects.filter(user=self.moderator, type='moderation_pending').count(), 1)
        self.assertFalse(Notification.objects.filter(user=self.plain_staff).exists())
        self.assertFalse(Notification.objects.filter(user=self.owner).exists())

    def test_no_notification_before_commit(self):
        self.client.post(URL, _listing_payload(self.region, self.city), format='json')
        # the test transaction never commits, so on_commit callbacks have not run
        self.assertFalse(Notification.objects.filter(type='moderation_pending').exists())

    @override_settings(MODERATION_DIGEST_MINUTES=15)
    def test_two_listings_one_telegram_digest(self):
        with mock.patch(SEND) as send:
            self._create()
            self._create()
        self.assertEqual(Notification.objects.filter(user=self.moderator, type='moderation_pending').count(), 2)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(send.call_args.args[0], self.moderator.pk)

    @override_settings(MODERATION_DIGEST_MINUTES=0)
    def test_digest_disabled_sends_each(self):
        with mock.patch(SEND) as send:
            self._create()
            self._create()
        self.assertEqual(send.call_count, 2)

    def test_telegram_failure_is_logged_and_api_still_201(self):
        with mock.patch(SEND, side_effect=RuntimeError('tg down')), \
                self.assertLogs('local_listings.moderation_notify', level='ERROR'):
            r = self._create()
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Notification.objects.filter(user=self.moderator, type='moderation_pending').count(), 1)

    def test_remoderation_by_substantive_edit_notifies(self):
        listing = make_local_listing(self.owner, price='100000')
        with mock.patch(SEND), self.captureOnCommitCallbacks(execute=True):
            r = self.client.patch(f'{URL}{listing.pk}/', {'price': '120000'}, format='json')
        self.assertEqual(r.status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.PENDING)
        self.assertEqual(Notification.objects.filter(user=self.moderator, type='moderation_pending').count(), 1)

    def test_non_substantive_edit_does_not_notify(self):
        listing = make_local_listing(self.owner)
        with mock.patch(SEND), self.captureOnCommitCallbacks(execute=True):
            self.client.patch(f'{URL}{listing.pk}/', {'contact_phone': '+380991112233'}, format='json')
        self.assertFalse(Notification.objects.filter(type='moderation_pending').exists())


class TestModerationQueueAccess(CleanCacheTestCase):
    """Postponed from 1.2: the proxy lives in models.py and the moderator opens «Черга модерації»."""

    def test_proxy_is_declared_in_models_module(self):
        self.assertEqual(PendingLocalListingProxy.__module__, 'local_listings.models')

    def test_moderator_opens_queue_plain_staff_does_not(self):
        url = '/admin/local_listings/pendinglocallistingproxy/'
        self.client.force_login(make_moderator('queue-mod@test.com'))
        self.assertEqual(self.client.get(url).status_code, 200)
        staff = make_staff('queue-staff@test.com')
        self.client.force_login(staff)
        self.assertEqual(self.client.get(url).status_code, 403)
        staff.user_permissions.add(Permission.objects.get(codename='view_pendinglocallistingproxy'))
        staff = type(staff).objects.get(pk=staff.pk)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(url).status_code, 200)


class TestSendBackToModerationNotifies(CleanCacheTestCase):
    def test_photo_change_returns_to_pending_and_notifies(self):
        from .services import send_back_to_moderation
        moderator = make_moderator('photo-mod@test.com')
        listing = make_local_listing(make_user('photo-owner@test.com'))
        with mock.patch(SEND), self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(send_back_to_moderation(listing))
        self.assertEqual(Notification.objects.filter(user=moderator, type='moderation_pending').count(), 1)
