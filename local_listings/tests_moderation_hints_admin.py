"""9.3: who sees the hints in the admin, and where they never appear."""
from django.contrib.auth.models import Permission
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from local_listings.models import LocalListing, ModerationHintSettings
from tests.factories import auth_client, make_admin_role, make_local_listing, make_moderator, make_staff, make_user

_HINT = 'Стоп-слова в тексті: передоплата'
_QUEUE = 'admin:local_listings_pendinglocallistingproxy_changelist'
_CARD = 'admin:local_listings_pendinglocallistingproxy_change'
_SETTINGS = 'admin:local_listings_moderationhintsettings_changelist'


class HintAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ModerationHintSettings.objects.create(stop_words='передоплата')
        cls.owner = make_user()
        cls.listing = make_local_listing(cls.owner, status=LocalListing.Status.PENDING, description='передоплата')
        cls.moderator = make_moderator()

    def _viewer(self):
        """Staff who may open the queue but has no moderation right."""
        staff = make_staff()
        staff.user_permissions.add(Permission.objects.get(codename='view_pendinglocallistingproxy'))
        return staff

    def _get(self, user, name, *args):
        self.client.force_login(user)
        return self.client.get(reverse(name, args=args))

    def test_moderator_sees_the_hint_in_the_queue(self):
        self.assertContains(self._get(self.moderator, _QUEUE), _HINT, count=1)

    def test_moderator_sees_the_hint_on_the_card(self):
        self.assertContains(self._get(self.moderator, _CARD, self.listing.pk), _HINT, count=1)

    def test_viewer_does_not_see_the_hint_in_the_queue(self):
        self.assertNotContains(self._get(self._viewer(), _QUEUE), _HINT)

    def test_viewer_does_not_see_the_hint_on_the_card(self):
        self.assertNotContains(self._get(self._viewer(), _CARD, self.listing.pk), _HINT)

    def test_hint_text_is_escaped(self):
        ModerationHintSettings.objects.update(stop_words='<b>')
        LocalListing.objects.filter(pk=self.listing.pk).update(description='<b>')
        self.assertContains(self._get(self.moderator, _QUEUE), '<div>Стоп-слова в тексті: &lt;b&gt;</div>', count=1)

    def test_queue_queries_do_not_grow_with_rows(self):
        self.client.force_login(self.moderator)
        url = reverse(_QUEUE)
        self.client.get(url)
        with CaptureQueriesContext(connection) as one:
            self.client.get(url)
        for _ in range(3):
            make_local_listing(make_user(), status=LocalListing.Status.PENDING)
        with CaptureQueriesContext(connection) as four:
            self.client.get(url)
        self.assertEqual(len(four), len(one))

    def test_seller_does_not_get_the_hint_from_the_api(self):
        response = auth_client(self.owner).get(f'/api/v1/local/listings/{self.listing.pk}/')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Стоп-слова')
        self.assertNotContains(response, 'image_hash')

    def test_admin_role_opens_the_settings(self):
        response = self._get(make_admin_role(), _SETTINGS)
        self.assertEqual(response.status_code, 302)

    def test_moderator_does_not_open_the_settings(self):
        self.assertEqual(self._get(self.moderator, _SETTINGS).status_code, 403)

    def test_moderator_does_not_change_the_settings_by_url(self):
        response = self._get(self.moderator, 'admin:local_listings_moderationhintsettings_change', 1)
        self.assertEqual(response.status_code, 403)
