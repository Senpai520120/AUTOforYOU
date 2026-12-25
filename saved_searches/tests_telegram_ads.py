"""The Telegram alert about new ads: the cars, their prices and a button to each."""
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from local_listings.models import LocalListing
from saved_searches.models import SavedSearch
from saved_searches.tasks import check_instant_saved_searches
from saved_searches.telegram_ads import SHOWN
from tests.factories import make_local_listing, make_user

SEND = 'integrations.tasks.send_notification.delay'


@override_settings(C2C_ENABLED=True, C2C_PUBLIC_POSTING_ENABLED=True, SITE_URL='https://site.test')
class TelegramAdsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = make_user()
        search = SavedSearch.objects.create(
            user=make_user(), name='Моя <Octavia>', filters={'price_max': '20000'}, frequency='instant')
        SavedSearch.objects.filter(pk=search.pk).update(created_at=timezone.now() - timedelta(hours=1))

    def publish(self, count=1, **fields):
        ads = [make_local_listing(self.seller, price=12000, **fields) for _ in range(count)]
        LocalListing.objects.filter(pk__in=[ad.pk for ad in ads]).update(moderated_at=timezone.now())
        return ads

    def alert(self):
        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=True):
            check_instant_saved_searches()
        send.assert_called_once()
        return send.call_args.args[1], send.call_args.kwargs

    def test_one_car(self):
        ad = self.publish(year=2018, mileage_km=98000)[0]
        text, sent = self.alert()
        self.assertEqual(text, (
            '🔔 Нові авто за пошуком «Моя <Octavia>»: 1\n\n'
            f'🚗 {ad.make} {ad.model}, 2018\n💵 12 000 {ad.currency} · 98 000 км · {ad.city.name}'))
        self.assertEqual(sent['buttons'], [
            {'text': f'Переглянути: {ad.make} {ad.model}, 2018', 'url': f'https://site.test/local/{ad.pk}'}])
        # held till the morning by the quiet hours, it is dropped if the car is sold by then
        self.assertEqual(sent['listing_id'], ad.pk)

    def test_many_cars_end_with_the_catalogue(self):
        self.publish(SHOWN + 2)
        text, sent = self.alert()
        self.assertEqual(text.count('🚗'), SHOWN)
        self.assertIn('І ще 2 — на сайті.', text)
        self.assertEqual(len(sent['buttons']), SHOWN + 1)
        self.assertTrue(sent['buttons'][-1]['url'].startswith('https://site.test/ua?price_max=20000'))
        self.assertIsNone(sent['listing_id'])

    @override_settings(SITE_URL='http://localhost')
    def test_no_buttons_on_a_dev_address(self):
        self.publish()
        self.assertIsNone(self.alert()[1]['buttons'])
