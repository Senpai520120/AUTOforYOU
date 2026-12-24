"""11.10: e-mail about matches of a saved search and its one-click unsubscribe."""
from datetime import timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from local_listings.models import LocalListing
from notifications.deferred import send_due
from notifications.models import DeferredMessage, Notification, NotificationPreference
from notifications.tokens import make_search_token, parse_search_token, parse_token
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_listing, make_local_listing, make_user, make_vehicle

from .lot_alerts import match_new_lots
from .models import SavedSearch
from .serializers import SavedSearchSerializer
from .tasks import check_saved_searches

OPEN = {'C2C_ENABLED': True, 'C2C_PUBLIC_POSTING_ENABLED': True, 'LOTS_ENABLED': True,
        'SITE_URL': 'https://site.test'}
INVALID = {'detail': 'Недійсне посилання для відписки'}


def url(token):
    return f'/api/v1/notifications/unsubscribe/{token}/'


@override_settings(**OPEN)
class SearchEmailTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user('buyer.private@test.com')
        cls.seller = make_user()

    def search(self, kind='local', **kw):
        kw.setdefault('email', True)
        search = SavedSearch.objects.create(user=self.user, name='Мій\nпошук', kind=kind, filters={}, **kw)
        SavedSearch.objects.filter(pk=search.pk).update(created_at=timezone.now() - timedelta(hours=1))
        return search

    def publish_ad(self):
        listing = make_local_listing(self.seller)
        LocalListing.objects.filter(pk=listing.pk).update(moderated_at=timezone.now())
        return listing

    def run_ads(self):
        with patch('integrations.tasks.send_notification.delay'), self.captureOnCommitCallbacks(execute=True):
            check_saved_searches()

    def run_lots(self):
        with patch('saved_searches.tasks.send_lot_alert.delay'), self.captureOnCommitCallbacks(execute=True):
            match_new_lots()

    def token_of(self, message):
        return message.extra_headers['List-Unsubscribe'].rstrip('>').rstrip('/').rsplit('/', 1)[1]

    def test_ads_letter_has_the_link_of_its_search(self):
        search = self.search()
        listing = self.publish_ad()
        self.run_ads()
        [message] = mail.outbox
        token = self.token_of(message)
        self.assertEqual(parse_search_token(token), (search.pk, self.user.pk))
        self.assertIsNone(parse_token(token))
        self.assertIn(f'https://site.test/local/{listing.pk}', message.body)
        self.assertIn(f'https://site.test/unsubscribe/{token}', message.body)
        self.assertEqual(message.extra_headers['List-Unsubscribe'], f'<https://site.test{url(token)}>')
        self.assertEqual(message.extra_headers['List-Unsubscribe-Post'], 'List-Unsubscribe=One-Click')
        self.assertNotIn('buyer.private', token)

    def test_one_letter_per_lot_search_that_asked_for_email(self):
        search = self.search('lot')
        self.search('lot', email=False)
        lot = make_listing(make_vehicle(), self.seller)
        self.run_lots()
        [message] = mail.outbox
        self.assertEqual(parse_search_token(self.token_of(message)), (search.pk, self.user.pk))
        self.assertIn(f'https://site.test/listings/{lot.pk}', message.body)

    def test_no_letter_unless_asked(self):
        self.search(email=False)
        self.publish_ad()
        self.run_ads()
        self.assertEqual(mail.outbox, [])

    def test_no_letter_for_a_paused_search(self):
        self.search(notify=False)
        self.publish_ad()
        self.run_ads()
        self.assertEqual(mail.outbox, [])

    def test_no_letter_to_an_unconfirmed_address(self):
        self.user.is_email_verified = False
        self.user.save(update_fields=['is_email_verified'])
        self.search()
        self.publish_ad()
        self.run_ads()
        self.assertEqual(mail.outbox, [])

    def test_a_resumed_search_skips_what_was_published_while_paused(self):
        search = self.search()
        self.publish_ad()
        SavedSearch.objects.filter(pk=search.pk).update(notify_since=timezone.now())
        self.run_ads()
        self.assertEqual(mail.outbox, [])

    def test_get_changes_nothing(self):
        search = self.search()
        response = APIClient().get(url(make_search_token(search.pk, self.user.pk)))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['unsubscribed'], False)
        search.refresh_from_db()
        self.assertTrue(search.email)

    def test_one_click_post_switches_off_only_this_search_and_repeats_harmlessly(self):
        search, other = self.search(), self.search()
        client = APIClient(enforce_csrf_checks=True)
        for attempt in range(2):
            with self.subTest(attempt):
                response = client.post(url(make_search_token(search.pk, self.user.pk)),
                                       'List-Unsubscribe=One-Click', content_type='application/x-www-form-urlencoded')
                self.assertEqual(response.status_code, 200)
        search.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((search.email, search.notify, other.email), (False, True, True))

    def test_bad_links_get_the_same_answer(self):
        search = self.search()
        for token in (
            make_search_token(search.pk, self.seller.pk),  # not the owner of the search
            make_search_token(search.pk + 1000, self.user.pk),  # no such search
            make_search_token(search.pk, self.user.pk) + 'x',
        ):
            with self.subTest(token):
                response = APIClient().post(url(token))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), INVALID)
        search.refresh_from_db()
        self.assertTrue(search.email)

    def test_api_email_is_off_until_asked_and_foreign_search_is_404(self):
        client = auth_client(self.user)
        created = client.post('/api/v1/saved-searches/', {'name': 'x', 'filters': {}}, format='json')
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()['email'], False)
        detail = f'/api/v1/saved-searches/{created.json()["id"]}/'
        self.assertEqual(client.patch(detail, {'email': True}, format='json').json()['email'], True)
        self.assertEqual(auth_client(self.seller).patch(detail, {'email': False}, format='json').status_code, 404)

    def test_link_cannot_switch_email_back_on(self):
        search = self.search(email=False)
        response = APIClient().post(
            url(make_search_token(search.pk, self.user.pk)), {'action': 'resubscribe'}, format='json')
        self.assertEqual(response.status_code, 400)
        search.refresh_from_db()
        self.assertFalse(search.email)

    def hold_a_letter(self):
        now = timezone.now().astimezone(ZoneInfo('Europe/Kyiv'))
        NotificationPreference.objects.create(
            user=self.user, quiet_enabled=True,
            quiet_start=(now - timedelta(hours=1)).time(), quiet_end=(now + timedelta(hours=1)).time())
        search = self.search()
        self.publish_ad()
        self.run_ads()
        self.assertEqual((mail.outbox, DeferredMessage.objects.count()), ([], 1))
        return search

    def release(self):
        send_due(now=timezone.now() + timedelta(hours=2))
        return len(mail.outbox)

    def test_held_letter_is_sent_when_nothing_changed(self):
        self.hold_a_letter()
        self.assertEqual(self.release(), 1)

    def test_held_letter_is_dropped_after_unsubscribe(self):
        search = self.hold_a_letter()
        APIClient().post(url(make_search_token(search.pk, self.user.pk)))
        self.assertEqual(self.release(), 0)

    def test_held_letter_is_dropped_after_pause(self):
        search = self.hold_a_letter()
        SavedSearch.objects.filter(pk=search.pk).update(notify=False)
        self.assertEqual(self.release(), 0)

    def test_held_letter_is_dropped_after_delete(self):
        self.hold_a_letter().delete()
        self.assertEqual(self.release(), 0)

    @override_settings(SAVED_SEARCH_EMAILS_MAX_PER_DAY=2)
    def test_daily_limit_of_letters_covers_all_searches_and_kinds(self):
        self.search()
        self.search()
        self.search('lot')
        self.publish_ad()
        make_listing(make_vehicle(), self.seller)
        self.run_ads()
        self.run_lots()
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(Notification.objects.filter(user=self.user).count(), 3)

    @override_settings(SAVED_SEARCH_EMAILS_MAX_PER_DAY=1)
    def test_held_letter_counts_against_the_limit(self):
        self.hold_a_letter()
        self.publish_ad()
        self.run_ads()
        self.assertEqual(DeferredMessage.objects.count(), 1)

    def test_a_change_made_on_a_stale_object_keeps_the_unsubscribe(self):
        search = self.search()
        SavedSearch.objects.filter(pk=search.pk).update(email=False)
        serializer = SavedSearchSerializer(search, data={'notify': False}, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        search.refresh_from_db()
        self.assertEqual((search.notify, search.email), (False, False))
