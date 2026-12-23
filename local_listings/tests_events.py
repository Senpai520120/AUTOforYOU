"""8.8: daily counters of a listing. No network; counters are written on commit."""
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.utils import timezone
from rest_framework.settings import api_settings
from rest_framework.test import APITestCase
from rest_framework.throttling import SimpleRateThrottle

from messaging.services import get_or_create_conversation
from tests.factories import auth_client, make_local_listing, make_staff, make_user

from .models import ListingDailyStat, LocalListing
from .stats import record_listing_event

BROWSER = 'Mozilla/5.0 (X11; Linux) Firefox/140'


class Base(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.listing = make_local_listing(make_user())

    def total(self, field):
        return sum(ListingDailyStat.objects.filter(listing=self.listing).values_list(field, flat=True))

    def view(self, client=None, agent=BROWSER, ip='10.0.0.1', pk=None):
        with self.captureOnCommitCallbacks(execute=True):
            return (client or self.client).post(
                f'/api/v1/local/listings/{pk or self.listing.pk}/view/', HTTP_USER_AGENT=agent, REMOTE_ADDR=ip)


class TestViews(Base):
    def test_one_per_visitor_per_day(self):
        self.assertEqual(self.view().status_code, 204)
        self.view()
        self.assertEqual(self.total('views'), 1)
        self.view(ip='10.0.0.2')
        self.assertEqual(self.total('views'), 2)
        tomorrow = timezone.localdate() + timedelta(days=1)
        with patch('local_listings.stats.timezone.localdate', return_value=tomorrow):
            self.view()
        self.assertEqual(ListingDailyStat.objects.get(listing=self.listing, date=tomorrow).views, 1)

    def test_owner_bots_and_hidden_listings_are_not_counted_and_get_the_same_answer(self):
        answers = [
            self.view(client=auth_client(self.listing.owner)),
            self.view(agent='Googlebot/2.1'), self.view(agent='Mozilla/5.0 HeadlessChrome'), self.view(agent=''),
            self.view(pk=999999),
        ]
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.PENDING)
        answers.append(self.view())
        self.assertEqual({r.status_code for r in answers}, {204})
        self.assertFalse(ListingDailyStat.objects.exists())

    def test_throttled(self):
        rates = {**api_settings.DEFAULT_THROTTLE_RATES, 'listing_view': '3/hour'}
        with patch.object(SimpleRateThrottle, 'THROTTLE_RATES', rates):
            codes = [self.view(ip='10.0.0.9', agent=f'{BROWSER} {n}').status_code for n in range(4)]
        self.assertEqual(codes, [204, 204, 204, 429])
        self.assertEqual(self.total('views'), 1)  # another user agent is not another visitor


class TestHooks(Base):
    def reveal(self, client):
        with self.captureOnCommitCallbacks(execute=True):
            return client.get(f'/api/v1/local/listings/{self.listing.pk}/contact/')

    def test_phone_reveal_once_an_hour_per_user_and_never_for_a_refusal(self):
        buyer = auth_client(make_user())
        self.assertEqual(self.reveal(buyer).status_code, 200)
        self.reveal(buyer)
        self.assertEqual(self.total('phone_reveals'), 1)
        self.assertEqual(self.reveal(self.client).status_code, 401)
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.PENDING)
        self.assertEqual(self.reveal(auth_client(make_user())).status_code, 404)
        self.assertEqual(self.total('phone_reveals'), 1)

    def test_broken_cache_does_not_break_adding_a_favorite(self):
        body = {'listing_type': 'local', 'listing_id': self.listing.pk}
        with patch('local_listings.stats.cache.add', side_effect=ConnectionError):
            resp = auth_client(make_user()).post('/api/v1/favorites/', body, format='json')
        self.assertEqual(resp.status_code, 201)

    def test_favorite_counts_once_a_day_and_never_the_owner(self):
        buyer, owner = auth_client(make_user()), auth_client(self.listing.owner)
        body = {'listing_type': 'local', 'listing_id': self.listing.pk}
        for client in (owner, buyer, buyer):
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(client.post('/api/v1/favorites/', body, format='json').status_code, 201)
                client.delete('/api/v1/favorites/', body, format='json')
        self.assertEqual(self.total('favorites_added'), 1)

    def test_dialog_counts_once_per_conversation(self):
        buyer = make_user()
        with patch('integrations.tasks.send_notification'):
            for text in ('Вітаю', 'Ще актуально?'):
                with self.captureOnCommitCallbacks(execute=True):
                    get_or_create_conversation(buyer, 'local', self.listing.pk, text)
        self.assertEqual(self.total('dialogs'), 1)

    def test_failed_counter_does_not_break_the_request(self):
        with patch.object(ListingDailyStat.objects, 'get_or_create', side_effect=RuntimeError('down')), \
                self.assertLogs('local_listings.stats', 'ERROR') as logs:
            self.assertEqual(self.view().status_code, 204)
        self.assertNotIn('10.0.0.1', '\n'.join(logs.output))

    def test_increments_add_up(self):
        for _ in range(2):
            with self.captureOnCommitCallbacks(execute=True):
                record_listing_event(self.listing.pk, 'view')
        self.assertEqual(self.total('views'), 2)


class TestAdmin(Base):
    URL = '/admin/local_listings/listingdailystat/'

    def test_read_only_with_totals(self):
        for day in (0, 1):
            ListingDailyStat.objects.create(
                listing=self.listing, date=timezone.localdate() - timedelta(days=day), views=3)
        self.client.force_login(make_staff(is_superuser=True))
        page = self.client.get(self.URL)
        self.assertContains(page, 'перегляди 6')
        self.assertEqual(self.client.get(f'{self.URL}add/').status_code, 403)

    def test_staff_without_the_permission_is_refused(self):
        self.client.force_login(make_staff())
        self.assertEqual(self.client.get(self.URL).status_code, 403)
