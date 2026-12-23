"""10.27: the daily recount of price_usd when the exchange rate changes."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.db import connection
from django.db.models.signals import post_save
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from audit.models import AuditLog
from favorites.models import Favorite
from notifications.models import Notification
from pricing.models import ExchangeRate
from tests.base import CleanCacheTestCase
from tests.factories import make_local_listing, make_user

from . import models as listing_models
from .models import ListingPriceHistory, LocalListing
from .tasks import recount_price_usd


def set_rate(currency, rate, days_ago=0):
    ExchangeRate.objects.update_or_create(
        from_currency='USD', to_currency=currency, date=timezone.localdate() - timedelta(days=days_ago),
        defaults={'rate': Decimal(rate)},
    )


class RecountPriceUsdTest(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        ExchangeRate.objects.all().delete()
        set_rate('UAH', '40', days_ago=1)
        cls.owner = make_user()

    def make(self, price='400000', currency='UAH', **kw):
        with self.captureOnCommitCallbacks(execute=True):
            return make_local_listing(self.owner, price=Decimal(price), currency=currency, **kw)

    def price_usd(self, listing):
        return LocalListing.objects.values_list('price_usd', flat=True).get(pk=listing.pk)

    def test_new_rate_recounts_uah_and_eur(self):
        set_rate('EUR', '0.8', days_ago=1)
        uah, eur = self.make(), self.make('8000', 'EUR')
        set_rate('UAH', '50')
        set_rate('EUR', '0.5')

        self.assertEqual(recount_price_usd(), 'stale=2 without_rate=0')

        self.assertEqual(self.price_usd(uah), Decimal('8000.00'))
        self.assertEqual(self.price_usd(eur), Decimal('16000.00'))

    def test_future_rate_is_not_applied(self):
        listing = self.make()
        set_rate('UAH', '50', days_ago=-1)

        recount_price_usd()

        self.assertEqual(self.price_usd(listing), Decimal('10000.00'))

    def test_every_status_is_recounted(self):
        listings = [self.make(status=status) for status in LocalListing.Status.values]
        set_rate('UAH', '50')

        recount_price_usd()

        self.assertEqual({self.price_usd(listing) for listing in listings}, {Decimal('8000.00')})

    def test_rate_is_read_from_the_database_not_from_the_cache(self):
        listing = self.make()  # save() has put the rates into the cache
        ExchangeRate.objects.update(rate=Decimal('50'))  # update() does not invalidate it

        recount_price_usd()

        self.assertEqual(self.price_usd(listing), Decimal('8000.00'))

    def test_usd_listing_is_not_touched(self):
        listing = self.make('7000', 'USD')
        LocalListing.objects.filter(pk=listing.pk).update(price_usd=Decimal('1.00'))

        recount_price_usd()

        self.assertEqual(self.price_usd(listing), Decimal('1.00'))

    def test_missing_rate_keeps_the_value_and_logs(self):
        listing = self.make('8000', 'EUR')
        LocalListing.objects.filter(pk=listing.pk).update(price_usd=Decimal('9000.00'))

        with self.assertLogs('local_listings.tasks', 'WARNING') as logs:
            self.assertEqual(recount_price_usd(), 'stale=0 without_rate=1')

        self.assertEqual(self.price_usd(listing), Decimal('9000.00'))
        self.assertIn('no EUR rate, listings=1', logs.output[0])

    def test_empty_value_is_filled_once_the_rate_exists(self):
        listing = self.make('8000', 'EUR')
        self.assertIsNone(self.price_usd(listing))
        set_rate('EUR', '0.8')

        recount_price_usd()

        self.assertEqual(self.price_usd(listing), Decimal('10000.00'))

    def test_unchanged_value_is_not_written(self):
        self.make()

        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(recount_price_usd(), 'stale=0 without_rate=0')

        self.assertFalse([q for q in queries if q['sql'].startswith('UPDATE')])

    @mock.patch('local_listings.tasks.PRICE_USD_BATCH_SIZE', 2)
    def test_queries_grow_with_batches_not_with_listings(self):
        listings = [self.make() for _ in range(5)]
        set_rate('UAH', '50')

        # rates + three batches of (SELECT, UPDATE) + the empty SELECT that ends the loop
        with self.assertNumQueries(8):
            recount_price_usd()

        self.assertEqual({self.price_usd(listing) for listing in listings}, {Decimal('8000.00')})

    def _recount_while_owner_edits(self, listing, **edit):
        real = listing_models.price_to_usd

        def edit_then_count(*args, **kwargs):
            LocalListing.objects.filter(pk=listing.pk).update(**edit)
            return real(*args, **kwargs)

        with mock.patch.object(listing_models, 'price_to_usd', side_effect=edit_then_count):
            recount_price_usd()

    def test_price_edited_during_the_run_is_not_overwritten(self):
        listing = self.make()
        set_rate('UAH', '50')

        self._recount_while_owner_edits(listing, price=Decimal('100000'), price_usd=Decimal('2000.00'))

        self.assertEqual(self.price_usd(listing), Decimal('2000.00'))

    def test_currency_edited_during_the_run_is_not_overwritten(self):
        listing = self.make()
        set_rate('UAH', '50')

        self._recount_while_owner_edits(listing, currency='USD', price_usd=Decimal('400000.00'))

        self.assertEqual(self.price_usd(listing), Decimal('400000.00'))

    def test_recount_is_not_a_price_change(self):
        listing = self.make()
        Favorite.objects.create(user=make_user(), local_listing=listing)
        set_rate('UAH', '50')
        updated_at = LocalListing.objects.get(pk=listing.pk).updated_at
        counts = [ListingPriceHistory.objects.count(), Notification.objects.count(), AuditLog.objects.count()]
        saved = mock.Mock()
        post_save.connect(saved)
        self.addCleanup(post_save.disconnect, saved)

        with self.captureOnCommitCallbacks() as callbacks:
            recount_price_usd()

        self.assertEqual(self.price_usd(listing), Decimal('8000.00'))
        self.assertEqual(LocalListing.objects.get(pk=listing.pk).updated_at, updated_at)
        self.assertEqual(
            [ListingPriceHistory.objects.count(), Notification.objects.count(), AuditLog.objects.count()], counts,
        )
        saved.assert_not_called()
        self.assertEqual(callbacks, [])

    def test_beat_schedule_has_the_recount_after_the_rate_fetch(self):
        entry = settings.CELERY_BEAT_SCHEDULE['recount-listing-price-usd-daily']
        fetch = settings.CELERY_BEAT_SCHEDULE['fetch-nbu-rates-daily']['schedule']

        self.assertEqual(entry['task'], recount_price_usd.name)
        self.assertGreater((min(entry['schedule'].hour), min(entry['schedule'].minute)),
                           (min(fetch.hour), min(fetch.minute)))
