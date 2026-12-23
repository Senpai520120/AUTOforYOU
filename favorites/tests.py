"""ROADMAP 9.14: "price reduced" in the favorites list."""
from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from local_listings.services import publish_price, record_price_change
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_listing, make_local_listing, make_user, make_vehicle

from .models import Favorite

URL = '/api/v1/favorites/'


class FavoritePriceDropTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user()
        cls.seller = make_user()

    def setUp(self):
        super().setUp()
        self.client_ = auth_client(self.user)

    def ad(self, price='500000'):
        listing = make_local_listing(self.seller, price=price)
        publish_price(listing, at=timezone.now() - timedelta(days=30))
        return listing

    def favorite(self, listing):
        return Favorite.objects.create(user=self.user, local_listing=listing)

    def reprice(self, listing, price, currency='UAH'):
        listing.price, listing.currency = Decimal(price), currency
        listing.save()
        record_price_change(listing)

    def drop(self):
        return self.client_.get(URL).data['results'][0]['price_drop']

    def test_drop_since_the_ad_was_added(self):
        listing = self.ad()
        self.favorite(listing)
        self.reprice(listing, '480000')
        self.reprice(listing, '450000')
        self.assertEqual(self.drop(), {
            'old_price': '500000.00', 'new_price': '450000.00', 'difference': '50000.00', 'currency': 'UAH',
        })

    def test_threshold_of_three_percent(self):
        listing = self.ad()
        self.favorite(listing)
        self.reprice(listing, '485001')
        self.assertIsNone(self.drop())
        self.reprice(listing, '485000')
        self.assertEqual(self.drop()['difference'], '15000.00')

    def test_cut_made_before_adding_is_not_counted(self):
        listing = self.ad()
        self.reprice(listing, '450000')
        self.favorite(listing)
        self.assertIsNone(self.drop())

    def test_raise_and_return_is_not_a_drop(self):
        listing = self.ad()
        self.favorite(listing)
        self.reprice(listing, '600000')
        self.reprice(listing, '500000')
        self.assertIsNone(self.drop())

    def test_currencies_are_not_compared(self):
        listing = self.ad()
        self.favorite(listing)
        self.reprice(listing, '10000', 'USD')
        self.assertIsNone(self.drop())

    def test_price_that_was_never_public_is_not_a_base(self):
        listing = self.ad()
        listing.price_history.update(published_at=None)
        self.favorite(listing)
        self.reprice(listing, '450000')
        self.assertIsNone(self.drop())

    def test_current_price_missing_from_the_public_history(self):
        listing = self.ad()
        self.favorite(listing)
        type(listing).objects.filter(pk=listing.pk).update(price=Decimal('450000'))
        self.assertIsNone(self.drop())

    def test_imported_lot_has_no_price_history(self):
        Favorite.objects.create(user=self.user, imported_listing=make_listing(make_vehicle(), self.seller))
        self.assertIsNone(self.drop())

    def test_queries_do_not_grow_with_the_list(self):
        def count():
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.client_.get(URL).status_code, 200)
            return len(ctx)

        self.favorite(self.ad())
        one = count()
        for _ in range(3):
            listing = self.ad()
            self.favorite(listing)
            self.reprice(listing, '450000')
        self.assertEqual(count(), one)
