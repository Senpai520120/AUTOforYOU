"""9.13: the seller's statistics of one ad. No network."""
from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from tests.factories import auth_client, make_local_listing, make_moderator, make_photo, make_user

from .models import ListingDailyStat, LocalListing, LocalListingImage
from .seller_stats import FEW_PHOTOS, PRICE_SAMPLE_MIN, counting_since


def days_ago(n):
    return timezone.localdate() - timedelta(days=n)


class Base(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.owner = make_user()
        self.listing = make_local_listing(self.owner, description='Опис авто', price='10000', currency='USD')
        self.age(self.listing, 100)
        self.counted_for(100)

    def age(self, listing, days):
        born = timezone.make_aware(datetime.combine(days_ago(days), time(12)))
        LocalListing.objects.filter(pk=listing.pk).update(created_at=born)

    def counted_for(self, days):
        patcher = patch('local_listings.seller_stats.counting_since', return_value=days_ago(days))
        patcher.start()
        self.addCleanup(patcher.stop)

    def stat(self, back, **counts):
        ListingDailyStat.objects.create(listing=self.listing, date=days_ago(back), **counts)

    def get(self, user=None, pk=None):
        client = auth_client(user or self.owner)
        return client.get(f'/api/v1/local/my-listings/{pk or self.listing.pk}/stats/')

    def report(self):
        response = self.get()
        self.assertEqual(response.status_code, 200)
        return response.data

    def period(self, length):
        return next(p for p in self.report()['periods'] if p['days'] == length)

    def tips(self):
        return [tip['code'] for tip in self.report()['tips']]


class TestAccess(Base):
    def test_guest(self):
        url = f'/api/v1/local/my-listings/{self.listing.pk}/stats/'
        self.assertEqual(self.client.get(url).status_code, 401)

    def test_stranger_gets_404(self):
        self.assertEqual(self.get(make_user()).status_code, 404)

    def test_moderator_sees_it(self):
        self.assertEqual(self.get(make_moderator()).status_code, 200)

    def test_removed_ad_is_gone_for_the_owner(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.DELETED)
        self.assertEqual(self.get().status_code, 404)

    def test_counters_leave_with_the_ad(self):
        self.stat(0, views=1)
        self.listing.delete()
        self.assertFalse(ListingDailyStat.objects.exists())


class TestNumbers(Base):
    def test_days_are_filled_and_periods_compared(self):
        self.stat(0, views=5, dialogs=1)
        self.stat(6, views=2, phone_reveals=3)
        self.stat(7, views=4, favorites_added=2)
        self.stat(13, views=1)
        self.stat(14, views=100)  # outside both weeks
        data = self.report()
        self.assertEqual(len(data['days']), 30)
        self.assertEqual(data['days'][-1]['date'], str(days_ago(0)))
        self.assertEqual(data['days'][-1]['views'], 5)
        self.assertEqual(data['days'][-2]['views'], 0)
        week = self.period(7)
        self.assertEqual(week['current'], {'views': 7, 'phone_reveals': 3, 'favorites_added': 0, 'dialogs': 1})
        self.assertEqual(week['previous'], {'views': 5, 'phone_reveals': 0, 'favorites_added': 2, 'dialogs': 0})
        self.assertEqual(self.period(30)['current']['views'], 112)

    def test_days_before_the_ad_have_no_data(self):
        self.age(self.listing, 2)
        data = self.report()
        self.assertEqual(data['data_since'], str(days_ago(2)))
        self.assertIsNone(data['days'][-4]['views'])
        self.assertEqual(data['days'][-3]['views'], 0)
        self.assertEqual([p['previous'] for p in data['periods']], [None, None])

    def test_previous_period_needs_all_its_days(self):
        self.age(self.listing, 13)
        self.assertIsNotNone(self.period(7)['previous'])
        self.age(self.listing, 12)
        self.assertIsNone(self.period(7)['previous'])

    def test_counting_began_after_the_ad(self):
        self.counted_for(3)
        data = self.report()
        self.assertEqual(data['data_since'], str(days_ago(3)))
        self.assertIsNone(data['days'][-5]['views'])

    def test_nothing_about_who_looked(self):
        self.stat(0, views=1)
        self.assertEqual(set(self.report()['days'][-1]), {'date', 'views', 'phone_reveals', 'favorites_added', 'dialogs'})

    def test_owner_reveal_of_own_phone_is_not_counted(self):
        for user, expected in ((self.owner, 0), (make_user(), 1)):
            with self.captureOnCommitCallbacks(execute=True):
                response = auth_client(user).get(f'/api/v1/local/listings/{self.listing.pk}/contact/')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(sum(ListingDailyStat.objects.values_list('phone_reveals', flat=True)), expected)

    def test_constant_number_of_queries(self):
        def count():
            client = auth_client(self.owner)
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(client.get(f'/api/v1/local/my-listings/{self.listing.pk}/stats/').status_code, 200)
            return len(queries)

        self.report()  # warms what is cached between requests
        before = count()
        for back in range(20):
            self.stat(back, views=1)
        for seed in range(3):
            LocalListingImage.objects.create(listing=self.listing, image=make_photo(seed=seed))
            make_local_listing(make_user(), price='9000', currency='USD')
        self.assertEqual(count(), before)


class TestCountingSince(APITestCase):
    def test_the_day_the_counters_were_migrated_in(self):
        record = MigrationRecorder(connection).migration_qs.filter(
            app='local_listings', name='0027_listingdailystat')
        record.update(applied=timezone.make_aware(datetime(2026, 3, 5, 12)))
        self.assertEqual(str(counting_since()), '2026-03-05')


class TestTips(Base):
    def photos(self, count):
        for seed in range(count):
            LocalListingImage.objects.create(listing=self.listing, image=make_photo(seed=seed))

    def market(self, count, price='9000', **kw):
        for _ in range(count):
            make_local_listing(make_user(), price=price, currency='USD', **kw)

    def test_few_photos(self):
        self.photos(FEW_PHOTOS - 1)
        self.assertEqual(self.tips(), ['few_photos'])
        self.photos(1)
        self.assertEqual(self.tips(), [])

    def test_no_description(self):
        self.photos(FEW_PHOTOS)
        LocalListing.objects.filter(pk=self.listing.pk).update(description='  ')
        self.assertEqual(self.tips(), ['no_description'])

    def test_price_above_median_needs_a_sample(self):
        self.photos(FEW_PHOTOS)
        self.market(PRICE_SAMPLE_MIN - 1)
        self.assertEqual(self.tips(), [])
        self.market(1)
        tip = self.report()['tips'][0]
        self.assertEqual(tip['code'], 'price_above_median')
        self.assertIn('$9 000', tip['text'])

    def test_price_at_the_median_is_fine(self):
        self.photos(FEW_PHOTOS)
        self.market(PRICE_SAMPLE_MIN, price='10000')
        self.assertEqual(self.tips(), [])

    def test_only_similar_ads_of_others_are_the_market(self):
        self.photos(FEW_PHOTOS)
        self.market(PRICE_SAMPLE_MIN, year=2010)
        self.market(PRICE_SAMPLE_MIN, model='Corolla')
        self.market(PRICE_SAMPLE_MIN, status=LocalListing.Status.PENDING)
        for _ in range(PRICE_SAMPLE_MIN):
            make_local_listing(self.owner, price='1000', currency='USD')
        self.assertEqual(self.tips(), [])

    def test_term_ending_soon(self):
        self.photos(FEW_PHOTOS)
        LocalListing.objects.filter(pk=self.listing.pk).update(expires_at=timezone.now() + timedelta(days=2))
        with patch('local_listings.seller_stats.expiry_warn_days', return_value=3):
            self.assertEqual(self.tips(), ['expiring'])
        with patch('local_listings.seller_stats.expiry_warn_days', return_value=1):
            self.assertEqual(self.tips(), [])

    def test_at_most_three_and_none_for_a_sold_ad(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(
            description='', expires_at=timezone.now() + timedelta(days=1))
        self.market(PRICE_SAMPLE_MIN)
        with patch('local_listings.seller_stats.expiry_warn_days', return_value=3):
            self.assertEqual(self.tips(), ['expiring', 'no_description', 'few_photos'])
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.SOLD)
        self.assertEqual(self.tips(), [])

    def test_no_word_about_paid_promotion(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(description='')
        texts = ' '.join(tip['text'] for tip in self.report()['tips'])
        for word in ('ТОП', 'Підняти', 'грн'):
            self.assertNotIn(word, texts)
