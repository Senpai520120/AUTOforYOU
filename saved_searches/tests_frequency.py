"""9.20: how often a saved search writes."""
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from local_listings.models import LocalListing
from notifications.models import Notification
from saved_searches.lot_alerts import match_new_lots
from saved_searches.models import SavedSearch
from saved_searches.tasks import check_instant_saved_searches, check_saved_searches
from tests.factories import auth_client, make_listing, make_local_listing, make_user, make_vehicle

OPEN = {'C2C_ENABLED': True, 'C2C_PUBLIC_POSTING_ENABLED': True, 'LOTS_ENABLED': True}


def make_search(user, kind, frequency=''):
    search = SavedSearch.objects.create(user=user, name=frequency or kind, kind=kind, filters={}, frequency=frequency)
    SavedSearch.objects.filter(pk=search.pk).update(created_at=timezone.now() - timedelta(hours=1))
    return search


@override_settings(**OPEN)
class FrequencyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user()
        cls.seller = make_user()

    def told(self):
        return sorted(n.title.split('«')[1].rstrip('»') for n in Notification.objects.all())

    def test_ads_default_to_daily(self):
        make_search(self.user, 'local')
        make_search(self.user, 'local', 'instant')
        listing = make_local_listing(self.seller)
        LocalListing.objects.filter(pk=listing.pk).update(moderated_at=timezone.now())
        check_instant_saved_searches()
        self.assertEqual(self.told(), ['instant'])
        check_saved_searches()
        self.assertEqual(self.told(), ['instant', 'local'])

    @override_settings(LOT_ALERTS_MAX_PER_DAY=2)
    def test_instant_searches_of_ads_have_a_daily_limit(self):
        search = make_search(self.user, 'local', 'instant')

        def publish_and_run():
            listing = make_local_listing(self.seller)
            LocalListing.objects.filter(pk=listing.pk).update(moderated_at=timezone.now())
            check_instant_saved_searches()

        for _ in range(3):
            publish_and_run()
        self.assertEqual(Notification.objects.count(), 2)
        # A day later the held back ad goes out together with the new one.
        search.refresh_from_db()
        SavedSearch.objects.filter(pk=search.pk).update(alerted_at=[
            (timezone.now() - timedelta(days=1, minutes=1)).isoformat()] * 2)
        publish_and_run()
        self.assertEqual(Notification.objects.count(), 4)

    def test_lots_default_to_instant(self):
        for frequency, expected in (('instant', ['lot']), ('daily', ['daily'])):
            SavedSearch.objects.all().delete()
            Notification.objects.all().delete()
            make_search(self.user, 'lot', '' if frequency == 'instant' else 'daily')
            make_listing(make_vehicle(), self.seller)
            other = 'daily' if frequency == 'instant' else 'instant'
            match_new_lots(other)
            self.assertEqual(self.told(), [])
            match_new_lots(frequency)
            self.assertEqual(self.told(), expected)

    def test_api_shows_the_default_and_keeps_the_choice(self):
        search = make_search(self.user, 'local')
        client = auth_client(self.user)
        url = f'/api/v1/saved-searches/{search.pk}/'
        with patch('integrations.tasks.send_notification.delay'):
            self.assertEqual(client.get('/api/v1/saved-searches/').json()['results'][0]['frequency'], 'daily')
        self.assertEqual(client.patch(url, {'frequency': 'instant'}, format='json').json()['frequency'], 'instant')
        self.assertEqual(client.patch(url, {'frequency': 'weekly'}, format='json').status_code, 400)

    def test_another_user_cannot_change_it(self):
        search = make_search(self.user, 'local')
        response = auth_client(self.seller).patch(
            f'/api/v1/saved-searches/{search.pk}/', {'frequency': 'instant'}, format='json')
        self.assertEqual(response.status_code, 404)
