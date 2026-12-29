"""Saved ads: when a price counts as lower, what a card shows, notices of a broken row. Found untested by the mutation run."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.db import IntegrityError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from favorites import serializers, services
from favorites.models import Favorite, PriceDropNotice
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_listing, make_local_listing, make_user, make_vehicle

URL = '/api/v1/favorites/'


class PriceDropTests(SimpleTestCase):
    def drop(self, now, *earlier, saved=0, currency='USD'):
        """``earlier``: (price, hours ago), newest first; the ad costs ``now``."""
        day = timezone.now()
        rows = [SimpleNamespace(price=Decimal(price), currency='USD', published_at=day - timedelta(hours=hours)) for price, hours in earlier]
        ad = SimpleNamespace(price=Decimal(now), currency=currency)
        with patch('favorites.serializers.public_price_rows', return_value=rows), override_settings(LOCAL_LISTING_PRICE_DROP_MIN_PERCENT=5):
            return serializers.price_drop(SimpleNamespace(local_listing=ad, created_at=day - timedelta(hours=saved)))

    def test_against_the_price_at_the_time_of_saving(self):
        self.assertIsNotNone(self.drop(95, (95, 1), (100, 5), saved=5))
        self.assertIsNotNone(self.drop(90, (90, 1), (100, 5), saved=3))
        for why, args, kw in (
            ('less than the smallest drop', (96, (96, 1), (100, 5)), {'saved': 5}), ('the same', (100, (100, 1), (100, 5)), {'saved': 5}),
            ('dearer', (110, (110, 1), (100, 5)), {'saved': 5}), ('saved after the drop', (90, (90, 1), (100, 5)), {'saved': 1}),
            ('saved before any price', (90, (90, 1), (100, 5)), {'saved': 6}), ('no history', (90,), {}),
            ('the history knows another price', (90, (80, 1), (100, 5)), {'saved': 5}), ('and a higher one', (90, (95, 1), (100, 5)), {'saved': 5}),
            ('another currency', (90, (90, 1), (100, 5)), {'saved': 5, 'currency': 'EUR'}),
        ):
            with self.subTest(why=why):
                self.assertIsNone(self.drop(*args, **kw))


class CardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user()
        cls.ad = make_local_listing(cls.user, price=100, currency='USD')
        cls.lot = make_listing(make_vehicle(), cls.user)

    def card(self, **kw):
        methods = next(c for c in vars(serializers).values() if hasattr(c, 'get_image_url') and hasattr(c, 'get_url'))(context={})
        favorite = Favorite(user=self.user, **kw)
        return [getattr(methods, f'get_{name}')(favorite) for name in ('title', 'url', 'price', 'currency', 'image_url')]

    def test_each_kind(self):
        self.assertEqual(self.card(local_listing=self.ad), ['Toyota Camry 2020', f'/local/{self.ad.pk}', self.ad.price, 'USD', None])
        self.assertEqual(self.card(imported_listing=self.lot), ['Toyota Camry 2020', f'/listings/{self.lot.pk}', self.lot.price, 'USD', None])
        self.assertEqual(self.card(), ['', '/', None, None, None])

    def test_photo(self):
        def photo(name, primary):
            return SimpleNamespace(is_primary=primary, image=SimpleNamespace(url=f'/media/{name}'), source_url='')
        methods = next(c for c in vars(serializers).values() if hasattr(c, '_photo_url'))
        for photos, expected in (([photo('a', False), photo('b', True)], '/media/b'), ([photo('a', False), photo('b', False)], '/media/a'), ([], None)):
            with self.subTest(expected=expected):
                self.assertEqual(methods(context={})._photo_url(photos), expected)
        request = SimpleNamespace(build_absolute_uri=lambda url: f'https://site.test{url}')
        self.assertEqual(methods(context={'request': request})._photo_url([photo('a', True)]), 'https://site.test/media/a')


class NoticeTests(CleanCacheTestCase):
    def test_a_broken_row_does_not_stop_the_others(self):
        ad = make_local_listing(make_user())
        for _ in range(2):
            PriceDropNotice.objects.create(listing=ad, user=make_user(), drop_at=timezone.now(), context={})
        for answers, handled, batch, again in (([ValueError, 1], 1, 2, True), ([1, 1], 2, 3, False), ([0, 0], 0, 2, False)):
            with self.subTest(answers=answers), patch('favorites.services._send_notice', side_effect=answers), \
                    patch('favorites.services.BATCH_SIZE', batch), patch('favorites.tasks.send_price_drop_notices.delay') as task:
                self.assertEqual(services.send_price_drop_notices(), handled)
                self.assertIs(task.called, again)

    def test_answers_of_the_page(self):
        user, ad = make_user(), make_local_listing(make_user())
        client, body = auth_client(user), {'listing_type': 'local', 'listing_id': ad.pk}
        with patch.object(Favorite.objects, 'get_or_create', side_effect=IntegrityError), patch('favorites.views.record_metric') as metric:
            Favorite.objects.create(user=user, local_listing=ad)
            self.assertEqual(client.post(URL, body, format='json').status_code, 200)
            metric.assert_not_called()
        for deleted in (True, False):
            self.assertIs(client.delete(URL, body, format='json').json()['deleted'], deleted)
        self.assertEqual(client.delete(f'{URL}?listing_type=local').status_code, 400)
