"""9.7: price history of a private ad and the "price reduced" badge."""
from datetime import timedelta
from decimal import Decimal
from importlib import import_module
from unittest import mock

from django.apps import apps
from django.contrib.admin.sites import site
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_local_listing, make_staff, make_user

from .admin import LocalListingAdmin
from .models import ListingPriceHistory, LocalListing
from .services import approve_listing, record_price_change, reject_listing

URL = '/api/v1/local/listings/'


def make_history(*prices, currency='USD', last_age_days=1, **kw):
    """An ad whose price went through `prices` (oldest first); the last one is its current price."""
    listing = make_local_listing(make_user(), price=Decimal(prices[-1]), currency=currency, **kw)
    last_at = timezone.now() - timedelta(days=last_age_days)
    for age, price in enumerate(reversed(prices)):
        at = last_at - timedelta(days=age)
        ListingPriceHistory.objects.create(
            listing=listing, price=Decimal(price), currency=currency, changed_at=at, published_at=at,
        )
    return listing


def page(listing) -> dict:
    return APIClient().get(f'{URL}{listing.pk}/').json()


def reduced(listing) -> bool:
    return page(listing)['price_reduced']


def shown_prices(listing) -> list:
    return [row['price'] for row in page(listing)['price_history']]


@override_settings(LOCAL_LISTING_PRICE_DROP_DAYS=14)
class TestPriceReducedBadge(CleanCacheTestCase, APITestCase):
    def test_recent_cut_is_shown_on_the_page(self):
        self.assertIs(reduced(make_history('10000', '9000')), True)

    def test_recent_cut_is_shown_on_the_list(self):
        make_history('10000', '9000')
        self.assertIs(APIClient().get(URL).json()['results'][0]['price_reduced'], True)

    def test_single_price_is_not_a_cut(self):
        self.assertIs(reduced(make_history('9000')), False)

    def test_raise_after_a_cut_removes_the_badge(self):
        self.assertIs(reduced(make_history('10000', '8000', '9000')), False)

    def test_raise_and_return_is_not_a_cut(self):
        self.assertIs(reduced(make_history('10000', '12000', '10000')), False)

    def test_cut_below_the_price_before_the_raise_counts(self):
        self.assertIs(reduced(make_history('10000', '12000', '9500')), True)

    def test_old_cut_is_not_shown(self):
        self.assertIs(reduced(make_history('10000', '9000', last_age_days=15)), False)

    @override_settings(LOCAL_LISTING_PRICE_DROP_DAYS=0)
    def test_zero_days_turns_the_badge_off(self):
        self.assertIs(reduced(make_history('10000', '9000')), False)

    def test_change_of_currency_is_not_a_cut(self):
        listing = make_history('10000', '9000')
        ListingPriceHistory.objects.filter(listing=listing, price=Decimal('10000')).update(currency='UAH')
        self.assertIs(reduced(listing), False)

    def test_price_written_around_the_history_is_not_a_cut(self):
        listing = make_history('10000', '9000')
        LocalListing.objects.filter(pk=listing.pk).update(price=Decimal('9900'))
        self.assertIs(reduced(listing), False)

    def test_usd_recount_is_not_a_cut(self):
        listing = make_history('400000', '410000', currency='UAH')
        LocalListing.objects.filter(pk=listing.pk).update(price_usd=Decimal('1'))
        self.assertIs(reduced(listing), False)

    def test_sold_ad_has_no_badge(self):
        self.assertIs(reduced(make_history('10000', '9000', status=LocalListing.Status.SOLD)), False)


class TestPriceHistoryInApi(CleanCacheTestCase, APITestCase):
    def test_page_gives_date_price_and_currency_newest_first(self):
        listing = make_history('10000', '9000')
        rows = APIClient().get(f'{URL}{listing.pk}/').json()['price_history']
        self.assertEqual([(row['price'], row['currency']) for row in rows], [('9000.00', 'USD'), ('10000.00', 'USD')])

    def test_list_does_not_carry_the_history(self):
        make_history('10000', '9000')
        self.assertNotIn('price_history', APIClient().get(URL).json()['results'][0])

    def test_history_of_an_unpublished_ad_is_not_public(self):
        listing = make_history('10000', '9000', status=LocalListing.Status.PENDING)
        self.assertEqual(APIClient().get(f'{URL}{listing.pk}/').status_code, 404)

    def test_list_queries_do_not_grow(self):
        make_history('10000', '9000')
        APIClient().get(URL)  # warm up: the first request reads what is cached afterwards
        with CaptureQueriesContext(connection) as small:
            APIClient().get(URL)
        for _ in range(4):
            make_history('10000', '9000')
        with CaptureQueriesContext(connection) as big:
            APIClient().get(URL)
        self.assertEqual(len(big), len(small))


@override_settings(LOCAL_LISTING_PRICE_DROP_DAYS=14)
class TestOnlyApprovedPricesArePublic(CleanCacheTestCase, APITestCase):
    def setUp(self):
        super().setUp()
        self.owner, self.moderator = make_user(), make_staff(superuser=True)
        self.listing = make_local_listing(
            self.owner, status=LocalListing.Status.PENDING, price=Decimal('10000'), currency='USD',
        )
        record_price_change(self.listing)

    def reprice(self, price):
        response = auth_client(self.owner).patch(f'{URL}{self.listing.pk}/', {'price': price}, format='json')
        self.assertEqual(response.status_code, 200)
        self.listing.refresh_from_db()

    def approve(self):
        approve_listing(self.listing, self.moderator)

    def test_price_typed_before_the_approval_is_not_public(self):
        self.reprice('9000')
        self.approve()
        self.assertEqual((shown_prices(self.listing), reduced(self.listing)), (['9000.00'], False))

    def test_rejected_price_gives_no_fake_cut(self):
        self.approve()
        self.reprice('20000')
        reject_listing(self.listing, self.moderator)
        self.reprice('10000')
        self.approve()
        self.assertEqual((shown_prices(self.listing), reduced(self.listing)), (['10000.00'], False))

    def test_approved_cut_is_shown(self):
        self.approve()
        self.reprice('9000')
        self.approve()
        self.assertEqual(
            (shown_prices(self.listing), reduced(self.listing)), (['9000.00', '10000.00'], True),
        )

    def test_days_are_counted_from_the_publication(self):
        self.approve()
        self.reprice('9000')
        ListingPriceHistory.objects.update(changed_at=timezone.now() - timedelta(days=30))
        self.approve()
        self.assertIs(reduced(self.listing), True)

    def test_approval_of_another_edit_does_not_restart_the_badge(self):
        self.approve()
        self.reprice('9000')
        self.approve()
        ListingPriceHistory.objects.update(published_at=timezone.now() - timedelta(days=15))
        response = auth_client(self.owner).patch(
            f'{URL}{self.listing.pk}/', {'description': 'Новий опис авто, один власник.'}, format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.listing.refresh_from_db()
        self.approve()
        self.assertEqual(
            (shown_prices(self.listing), reduced(self.listing)), (['9000.00', '10000.00'], False),
        )

    def test_moderators_price_on_an_active_ad_is_public_at_once(self):
        self.approve()
        self.listing.price = Decimal('9000')
        self.listing.save()
        record_price_change(self.listing)
        self.assertEqual(shown_prices(self.listing), ['9000.00', '10000.00'])

    def test_activation_in_the_admin_form_publishes_the_price(self):
        self.listing.status = LocalListing.Status.ACTIVE
        form = mock.Mock(changed_data=['status'])
        LocalListingAdmin(LocalListing, site).save_model(mock.Mock(), self.listing, form, change=True)
        self.assertEqual(shown_prices(self.listing), ['10000.00'])


@override_settings(LOCAL_LISTING_PRICE_DROP_DAYS=14)
class TestPriceLimits(CleanCacheTestCase, APITestCase):
    def test_cut_under_three_percent_has_no_badge_by_default(self):
        self.assertIs(reduced(make_history('10000', '9701')), False)

    def test_cut_of_three_percent_has_the_badge_by_default(self):
        self.assertIs(reduced(make_history('10000', '9700')), True)

    @override_settings(LOCAL_LISTING_PRICE_DROP_MIN_PERCENT=5)
    def test_cut_smaller_than_the_minimum_has_no_badge(self):
        self.assertIs(reduced(make_history('10000', '9501')), False)

    @override_settings(LOCAL_LISTING_PRICE_DROP_MIN_PERCENT=5)
    def test_cut_of_the_minimum_has_the_badge(self):
        self.assertIs(reduced(make_history('10000', '9500')), True)

    @override_settings(LOCAL_LISTING_PRICE_DROP_MIN_PERCENT=5)
    def test_minimum_is_measured_from_the_lowest_earlier_price(self):
        self.assertIs(reduced(make_history('9600', '12000', '9500')), False)

    @override_settings(LOCAL_LISTING_PRICE_HISTORY_ROWS=2)
    def test_history_is_limited_to_the_latest_rows(self):
        self.assertEqual(shown_prices(make_history('10000', '9500', '9000')), ['9000.00', '9500.00'])

    @override_settings(LOCAL_LISTING_PRICE_HISTORY_ROWS=1)
    def test_badge_looks_at_the_rows_beyond_the_limit(self):
        self.assertIs(reduced(make_history('8000', '12000', '9000')), False)

    def test_ad_that_is_not_active_has_no_history(self):
        self.assertEqual(shown_prices(make_history('10000', '9000', status=LocalListing.Status.SOLD)), [])


class TestMigrationOfExistingRows(CleanCacheTestCase):
    publish = staticmethod(import_module('local_listings.migrations.0029_public_price_history').publish_current_prices)

    def published(self, **listing_fields) -> list:
        listing = make_history('10000', '9000', **listing_fields)
        ListingPriceHistory.objects.update(published_at=None)
        self.publish(apps, None)
        rows = ListingPriceHistory.objects.filter(listing=listing, published_at__isnull=False)
        return list(rows.values_list('price', flat=True))

    def test_active_ad_gets_only_its_current_price(self):
        self.assertEqual(self.published(), [Decimal('9000')])

    def test_approved_sold_ad_gets_its_current_price(self):
        self.assertEqual(
            self.published(status=LocalListing.Status.SOLD, moderated_at=timezone.now()), [Decimal('9000')],
        )

    def test_price_missing_from_the_history_publishes_nothing(self):
        listing = make_history('10000', '9000')
        ListingPriceHistory.objects.update(published_at=None)
        LocalListing.objects.filter(pk=listing.pk).update(price=Decimal('9900'))
        self.publish(apps, None)
        self.assertFalse(ListingPriceHistory.objects.filter(published_at__isnull=False).exists())

    def test_rejected_ad_gets_nothing(self):
        self.assertEqual(self.published(status=LocalListing.Status.REJECTED, moderated_at=timezone.now()), [])

    def test_never_approved_hidden_ad_gets_nothing(self):
        self.assertEqual(self.published(status=LocalListing.Status.HIDDEN), [])
