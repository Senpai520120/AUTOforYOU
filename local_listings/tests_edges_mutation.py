"""Private ads: the exact edges of limits and terms, and what happens when a notice, a counter or a mail fails.
Found untested by the mutation run."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework import serializers as drf

from local_listings import (
    dealer_limits,
    dealer_pages,
    geo,
    hubs,
    moderation_hints,
    moderation_notify,
    places,
    seller_stats,
    services,
    stats,
    submission,
    tasks,
    throttles,
    transitions,
)
from local_listings import serializers as ad_serializers
from local_listings.filters import annotate_price_uah, catalog_rates, parse_ids
from local_listings.models import (
    BlockedSource,
    City,
    DealerPlan,
    DealerSubscription,
    ListingDailyStat,
    LocalListing,
    LocalListingImage,
    PromotionTariff,
    Region,
    StatusTrigger,
    validate_autohide_threshold,
)
from local_listings.search import build_search_key, query_words
from local_listings.status import change_status, change_status_bulk
from local_listings.transitions import ListingActionError
from local_listings.validators import validate_auction_url, validate_engine_cc
from local_listings.views import _int_param
from notifications.models import Notification
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_dealer,
    make_local_listing,
    make_moderator,
    make_photo,
    make_subscription,
    make_user,
)
from tests.test_uploads import use_temp_media

Status = LocalListing.Status
BROKEN = RuntimeError('down')


class NumberSettingsTests(SimpleTestCase):
    """A negative or an empty setting never turns into a strange limit."""

    def test_lowest_values(self):
        for name, read, lowest in (
            ('LOCAL_LISTING_MIN_PHOTOS', services.min_photos, 0), ('LOCAL_LISTING_EXPIRY_DAYS', services.expiry_days, 1),
            ('LISTING_FREE_RENEWALS', services.free_renewals_limit, 0),
            ('LOCAL_LISTING_PHOTO_PURGE_DAYS', services.photo_purge_days, 1),
            ('MODERATION_DIGEST_MINUTES', moderation_notify.digest_minutes, 0),
        ):
            for value, expected in ((-5, lowest), (0, lowest), (lowest + 1, lowest + 1)):
                with self.subTest(name=name, value=value), override_settings(**{name: value}):
                    self.assertEqual(read(), expected)

    def test_lowest_values_of_the_admin(self):
        for read, name in ((services.expiry_warn_days, 'listing_expiry_warn_days'),
                           (services.sold_noindex_days, 'listing_sold_noindex_days')):
            for value, expected in ((-5, 0), (0, 0), (1, 1)):
                with self.subTest(name=name, value=value), patch('local_listings.services._site_value', return_value=value):
                    self.assertEqual(read(), expected)

    def test_own_limit(self):
        user = SimpleNamespace(is_partner=False)
        with patch('local_listings.dealer_limits.live_subscription', return_value=None):
            for value, expected in ((None, 0), (0, 0), (-3, 0), (1, 1)):
                with self.subTest(value=value), override_settings(LOCAL_LISTING_MAX_ACTIVE=value):
                    self.assertEqual(dealer_limits.active_listing_limit(user), expected)

    def test_autohide_threshold(self):
        for value in (0, 2, 3):
            validate_autohide_threshold(value)
        with self.assertRaises(ValidationError):
            validate_autohide_threshold(1)


class FieldRulesTests(TestCase):
    def test_year_of_the_car(self):
        latest = timezone.localdate().year + 1
        for value, good in ((1899, False), (1900, True), (latest, True), (latest + 1, False)):
            with self.subTest(value=value):
                if good:
                    self.assertEqual(ad_serializers._check_year(value), value)
                else:
                    self.assertRaises(drf.ValidationError, ad_serializers._check_year, value)

    def test_engine_volume(self):
        for value in (None, 0, 500, 10_000):
            validate_engine_cc(value)
        for value in (499, 10_001):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                validate_engine_cc(value)

    def test_auction_domain_and_its_subdomains_only(self):
        from local_listings.models import AuctionHost
        AuctionHost.objects.all().delete()
        AuctionHost.objects.create(domain='copart.com')
        for host in ('copart.com', 'www.copart.com'):
            validate_auction_url(f'https://{host}/lot/1')
        for host in ('acopart.com', 'aaa.com', 'zzz.com', 'copart.com.evil.test'):
            with self.subTest(host=host), self.assertRaises(ValidationError):
                validate_auction_url(f'https://{host}/lot/1')

    def test_ids_from_the_address(self):
        self.assertEqual(parse_ids('3,1,2147483647'), [3, 1, 2147483647])
        for value in ('0', '2147483648', '1,', '²', '-1', '99999999999'):
            with self.subTest(value=value), self.assertRaises(drf.ValidationError):
                parse_ids(value)

    def test_number_from_the_address(self):
        def read(value):
            return _int_param(SimpleNamespace(query_params={'a': value}), 'a')
        self.assertEqual([read(v) for v in ('', None, '7', '9' * 18)], [None, None, 7, int('9' * 18)])
        for value in ('9' * 19, '²', '-1', 'x'):
            with self.subTest(value=value), self.assertRaises(drf.ValidationError):
                read(value)

    def test_periods_of_prices(self):
        day = timezone.localdate()
        PromotionTariff.objects.all().delete()
        DealerPlan.objects.all().delete()
        for model, fields in ((DealerPlan, {'max_active_listings': 10, 'duration_days': 30}),
                              (PromotionTariff, {'type': 'top', 'duration_days': 7})):
            for shift, good in ((-1, False), (0, True), (1, True)):
                row = model(valid_from=day, valid_to=day + timedelta(days=shift), **fields)
                with self.subTest(model=model.__name__, shift=shift):
                    if good:
                        row.clean()
                    else:
                        with self.assertRaisesMessage(ValidationError, 'не може бути раніше'):
                            row.clean()


class SearchWordsTests(SimpleTestCase):
    def test_one_letter_prepositions_are_dropped(self):
        self.assertEqual(query_words('а в ӿ ya z 5 авто'), ['ya', 'z', '5', 'авто'])

    def test_parts_of_a_name(self):
        self.assertEqual(build_search_key('Camry').split(), build_search_key('camry').split())
        self.assertEqual(len(build_search_key('Camry').split()), 1)
        self.assertEqual(len(build_search_key('CX-5').split()), 3)
        self.assertEqual(len(build_search_key('RAV4').split()), 3)
        self.assertEqual(build_search_key('', None), '')


class RatesTests(TestCase):
    def test_a_currency_without_a_rate_does_not_hide_the_next_one(self):
        day = timezone.localdate()
        with patch('local_listings.filters._pair_rate', side_effect=lambda rates, a, b, on: (Decimal(50), day) if a == 'EUR' else None), \
                patch('pricing.cache.get_exchange_rates', return_value=[]):
            self.assertEqual(catalog_rates(), ({'UAH': 1, 'EUR': 50}, day))

    def test_a_rate_through_the_dollar(self):
        day = timezone.localdate()
        pairs = {('EUR', 'USD'): (Decimal('1.1'), day), ('USD', 'UAH'): (Decimal(40), day - timedelta(days=1))}
        with patch('local_listings.filters._pair_rate', side_effect=lambda rates, a, b, on: pairs.get((a, b))), \
                patch('pricing.cache.get_exchange_rates', return_value=[]):
            rates, oldest = catalog_rates()
        self.assertEqual((rates['EUR'], oldest), (Decimal('44.0'), day - timedelta(days=1)))

    def test_price_in_hryvnias_takes_the_current_rates(self):
        ad = make_local_listing(make_user(), price=10, currency='USD')
        with patch('local_listings.filters.catalog_rates', return_value=({'USD': Decimal(40)}, None)):
            self.assertEqual(annotate_price_uah(LocalListing.objects.filter(pk=ad.pk)).get().price_uah, 400)
        self.assertIsNone(annotate_price_uah(LocalListing.objects.filter(pk=ad.pk), rates={}).get().price_uah)


class PlacesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.region = Region.objects.create(name='Полігонська', slug='poligon')
        cls.near, cls.far = (City.objects.create(region=cls.region, name=name, slug=slug, is_major=True)
                             for name, slug in (('Вишнянка', 'vyshnyanka'), ('Нова Вишнянка', 'nova')))

    def test_radius_includes_its_edge(self):
        points = {self.near.pk: (50.0, 30.0), self.far.pk: (50.0, 31.0)}
        with patch('local_listings.geo.city_points', return_value=points):
            distance = geo.nearby_cities(self.near.pk, 10_000)[self.far.pk]
            self.assertIn(self.far.pk, geo.nearby_cities(self.near.pk, distance))
            self.assertNotIn(self.far.pk, geo.nearby_cities(self.near.pk, distance - 0.001))
            self.assertEqual(geo.nearby_cities(0, 10), {0: 0.0})

    def test_two_places_of_one_name_get_no_coordinates(self):
        twin = City.objects.create(region=self.region, name='Нова Вишнянка', slug='nova-2', is_major=True)
        table = {(places.normalize_place_name('Полігонська'), places.normalize_place_name(c.name)): (Decimal(50), Decimal(30))
                 for c in (self.near, self.far)}
        with patch('local_listings.geo._read_coordinates', return_value=table):
            self.assertEqual(geo.fill_coordinates(City), 1)
        for city, latitude in ((self.near, 50), (self.far, None), (twin, None)):
            city.refresh_from_db()
            with self.subTest(city=city.slug):
                self.assertEqual(city.latitude, latitude)
        self.assertEqual(self.near.longitude, 30)

    @override_settings(CITY_SEARCH_MIN_CHARS=3, CITY_SEARCH_LIMIT=2)
    def test_search(self):
        def found(text, **kw):
            return [city.slug for city in places.search_cities(text, region_id=self.region.pk, **kw)]
        self.assertEqual(found('виш'), ['vyshnyanka', 'nova'])
        self.assertEqual(found('ви'), [])
        self.assertEqual(found('шнянка'), ['vyshnyanka', 'nova'])
        self.assertEqual([len(found('виш', limit=n)) for n in (-1, 0, 1, 2, 9)], [1, 1, 1, 2, 2])

    def test_page_of_a_town_only_when_its_name_is_single(self):
        self.assertEqual(hubs.find_city('poligon', 'Вишнянка'), self.near)
        City.objects.create(region=self.region, name='Вишнянка', slug='other')
        self.assertIsNone(hubs.find_city('poligon', 'Вишнянка'))
        self.assertIsNone(hubs.find_city('poligon', 'Немає'))


class AdTermsTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.now = make_user(), timezone.now()
        cls.ad = make_local_listing(cls.owner, vin='')

    def at_now(self, *names):
        for name in names:
            self.enterContext(patch(f'local_listings.{name}.timezone.now', return_value=self.now))

    def test_published_until_the_moment_of_its_term(self):
        self.at_now('services')
        for shift, shown in ((-1, False), (0, False), (1, True)):
            self.ad.expires_at = self.now + timedelta(seconds=shift)
            with self.subTest(shift=shift):
                self.assertIs(services.is_published(self.ad), shown)

    def test_renewal_opens_exactly_at_the_warning(self):
        self.at_now('services')
        for days, extra, soon in ((3, 0, True), (3, 1, False), (3, -1, True)):
            self.ad.expires_at = self.now + timedelta(days=days, seconds=extra)
            with self.subTest(extra=extra):
                self.assertIs(services.can_renew(self.ad, warn_days=3), soon)
        self.ad.expires_at = None
        self.assertIs(services.can_renew(self.ad, warn_days=3), False)

    def test_free_renewals_end(self):
        self.ad.status = Status.EXPIRED
        for limit, used, expected in ((0, 9, True), (2, 1, True), (2, 2, False), (2, 3, False)):
            self.ad.free_renewals_used = used
            with self.subTest(limit=limit, used=used), override_settings(LISTING_FREE_RENEWALS=limit):
                self.assertIs(services.can_renew(self.ad), expected)

    def test_refused_after_the_last_free_renewal(self):
        ad = make_local_listing(self.owner, status=Status.EXPIRED, free_renewals_used=3, moderated_at=self.now)
        with override_settings(LISTING_FREE_RENEWALS=2), self.assertRaisesMessage(ListingActionError, services.RENEWALS_EXHAUSTED_TEXT):
            services.renew_listing_free(ad)

    def test_sold_page_leaves_the_search(self):
        ad = LocalListing(status=Status.SOLD, sold_at=self.now - timedelta(days=30))
        self.assertIs(services.is_sold_noindex(ad, now=self.now, days=30), True)
        self.assertIs(services.is_sold_noindex(ad, now=self.now - timedelta(seconds=1), days=30), False)
        for other in (LocalListing(status=Status.ACTIVE, sold_at=self.now), LocalListing(status=Status.SOLD)):
            self.assertIs(services.is_sold_noindex(other, now=self.now, days=0), False)

    def test_no_place_over_the_limit(self):
        with patch('local_listings.services.active_listings_count') as count, override_settings(LOCAL_LISTING_MAX_ACTIVE=2):
            for used, free in ((1, True), (2, False), (3, False)):
                count.return_value = used
                with self.subTest(used=used):
                    self.assertIs(services.active_limit_error(self.owner) == '', free)

    def test_a_block_that_ends_with_the_term(self):
        moderator = make_moderator()
        self.at_now('services')
        for shift, status in ((0, Status.EXPIRED), (1, Status.ACTIVE)):
            ad = make_local_listing(self.owner, moderated_at=self.now, expires_at=self.now + timedelta(seconds=shift))
            services.block_listing(ad, moderator, 'x', BlockedSource.MODERATOR)
            services.unblock_listing(ad, moderator)
            with self.subTest(shift=shift):
                self.assertEqual(LocalListing.objects.get(pk=ad.pk).status, status)

    def test_end_of_a_ban_counts_the_ads(self):
        moderator = make_moderator()
        self.assertEqual(services.unblock_listings_of_user(self.owner, moderator), 0)
        for _ in range(2):
            services.block_listing(make_local_listing(self.owner), None, 'x', BlockedSource.USER_BAN)
        self.assertEqual(services.unblock_listings_of_user(self.owner, moderator), 2)

    def test_place_where_it_was_sold_is_kept_only_when_told(self):
        from local_listings.models import SoldWhereOption
        where = SoldWhereOption.objects.first() or SoldWhereOption.objects.create(name='x')
        for told in (None, where):
            ad = make_local_listing(self.owner)
            services.mark_sold(ad, where=told)
            with self.subTest(told=told):
                self.assertEqual(LocalListing.objects.get(pk=ad.pk).sold_where, told)

    def test_moderation_is_not_repeated_for_a_finished_ad(self):
        self.assertIs(services.send_back_to_moderation(make_local_listing(self.owner, status=Status.SOLD)), False)
        hidden = make_local_listing(self.owner, status=Status.HIDDEN, moderated_at=self.now)
        with patch('local_listings.services.no_place_error', return_value='full'):
            self.assertIs(services.send_back_to_moderation(hidden), False)

    def test_photos_needed_for_approval(self):
        with patch('local_listings.services._check_vin_not_active'), patch.object(LocalListingImage.objects.__class__, 'count') as count:
            for need, have, ready in ((0, 0, True), (2, 1, False), (2, 2, True), (2, 3, True), (3, 1, False)):
                count.return_value = have
                with self.subTest(need=need, have=have), override_settings(LOCAL_LISTING_MIN_PHOTOS=need):
                    if ready:
                        services.check_ready_for_approval(self.ad)
                    else:
                        self.assertRaises(services.ListingNotReadyError, services.check_ready_for_approval, self.ad)

    def test_blocked_ad_is_refused_with_the_right_code(self):
        blocked = LocalListing(status=Status.BLOCKED, owner=self.owner)
        for act in (lambda: transitions.check_requested_status(blocked, Status.ACTIVE, by_moderator=False),
                    lambda: transitions.resolve_owner_edit(blocked, {}, by_moderator=False)):
            with self.assertRaises(ListingActionError) as caught:
                act()
            self.assertEqual(caught.exception.status_code, 403)
        transitions.check_requested_status(blocked, Status.ACTIVE, by_moderator=True)
        transitions.check_requested_status(None, Status.ACTIVE, by_moderator=False)
        transitions.check_requested_status(self.ad, Status.HIDDEN, by_moderator=False)

    def test_an_ad_is_not_shown_again_at_the_moment_of_its_term(self):
        self.at_now('transitions')
        ad = LocalListing(status=Status.HIDDEN, moderated_at=self.now, expires_at=self.now, owner=self.owner)
        with self.assertRaisesMessage(ListingActionError, transitions.EXPIRED_TEXT):
            transitions._check_transition(ad, Status.ACTIVE, {}, False)
        ad.expires_at += timedelta(seconds=1)
        transitions._check_transition(ad, Status.ACTIVE, {}, False)

    def test_a_rejected_ad_needs_its_photos_back(self):
        ad = make_local_listing(self.owner, status=Status.REJECTED)
        with patch('local_listings.transitions.min_photos') as need, patch('local_listings.transitions.can_publish', return_value=True), \
                patch('local_listings.transitions.needs_remoderation', return_value=False):
            for minimum, ready in ((0, True), (1, False), (2, False)):
                need.return_value = minimum
                with self.subTest(minimum=minimum):
                    if ready:
                        self.assertEqual(transitions.resolve_owner_edit(ad, {}, by_moderator=False)['status'], Status.PENDING)
                    else:
                        with self.assertRaisesMessage(ListingActionError, 'Завантажте фото заново'):
                            transitions.resolve_owner_edit(ad, {}, by_moderator=False)

    def test_vin_taken_before_the_lock(self):
        ad = make_local_listing(self.owner, vin='1HGCM82633A004352')
        with patch('local_listings.transitions.active_ad_with_vin', return_value=7), \
                patch('local_listings.transitions.claim_own_vin'), patch('local_listings.transitions.lock_vin'):
            transitions._take_vin(ad, {'price': 1})  # nothing about the VIN changes
            for vin in ('0HGCM82633A004352', '2HGCM82633A004352'):
                with self.subTest(vin=vin), self.assertRaises(ListingActionError):
                    transitions._take_vin(ad, {'vin': vin})


class ReminderTaskTests(CleanCacheTestCase):
    """A lost notice or letter of one ad does not stop the others."""

    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user()

    def setUp(self):
        super().setUp()
        self.enterContext(patch('local_listings.tasks.c2c_enabled', return_value=True))

    def expired(self):
        return [make_local_listing(self.owner, expires_at=timezone.now() - timedelta(days=1)) for _ in range(2)]

    def test_expiry_survives_the_channel_and_the_notice(self):
        self.expired()
        with patch('telegram_bot.channel.on_local_listing_status_change', side_effect=BROKEN), \
                patch('notifications.services.notify', side_effect=BROKEN), self.assertLogs('local_listings', 'ERROR') as logs:
            self.assertEqual(tasks.expire_listings(), 'expired=2')
        self.assertEqual(len(logs.records), 4)

    def test_an_ad_renewed_meanwhile_does_not_stop_the_run(self):
        self.expired()
        with patch('local_listings.status.change_status_bulk', side_effect=[[], [1]]):
            self.assertEqual(tasks.expire_listings(), 'expired=1')

    def remind(self, *terms):
        for left in terms:
            make_local_listing(self.owner, expires_at=left)
        return tasks.warn_expiring_listings()

    def test_counts_of_the_reminders(self):
        now = timezone.localtime().replace(hour=12)
        with patch('local_listings.tasks.timezone.now', return_value=now), \
                patch('local_listings.services.remind_on_expiry_day', return_value=True), \
                patch('local_listings.services.expiry_warn_days', return_value=3):
            midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
            self.assertEqual(self.remind(now + timedelta(hours=1), midnight - timedelta(seconds=1), midnight,
                                         now + timedelta(days=3), now + timedelta(days=3, seconds=1)),
                             'final=2 warned=2 errors=0')

    def test_no_warning_when_it_is_off(self):
        with patch('local_listings.services.remind_on_expiry_day', return_value=False):
            for days, warned in ((0, 0), (1, 1)):
                LocalListing.objects.all().delete()
                with self.subTest(days=days), patch('local_listings.services.expiry_warn_days', return_value=days):
                    self.assertEqual(self.remind(timezone.now() + timedelta(hours=1)), f'final=0 warned={warned} errors=0')

    def test_a_notice_that_failed_is_not_counted(self):
        with patch('notifications.services.notify', side_effect=BROKEN), self.assertLogs('local_listings', 'ERROR'), \
                patch('local_listings.services.remind_on_expiry_day', return_value=False), \
                patch('local_listings.services.expiry_warn_days', return_value=3):
            self.assertEqual(self.remind(timezone.now() + timedelta(hours=1)), 'final=0 warned=0 errors=1')

    def test_moderation_notices_that_fail_are_only_logged(self):
        ad, reporter = make_local_listing(self.owner), make_user()
        with patch('local_listings.moderation_notify.notify', side_effect=BROKEN), self.assertLogs('local_listings', 'ERROR') as logs, \
                self.captureOnCommitCallbacks(execute=True):
            moderation_notify.notify_listing_hidden(ad, 'x')
            moderation_notify.notify_account_warning(self.owner, 'x')
            moderation_notify.notify_report_reviewed(
                SimpleNamespace(pk=1, reporter_id=reporter.pk, decision=next(iter(moderation_notify.REPORT_OUTCOMES))))
        self.assertEqual(len(logs.records), 3)

    def test_decision_reaches_the_owner_by_the_ways_that_work(self):
        ad = make_local_listing(self.owner)
        with patch('notifications.services.create_notification', side_effect=BROKEN), \
                patch('integrations.tasks.send_notification.delay', side_effect=BROKEN) as telegram, \
                self.assertLogs('local_listings', 'ERROR') as logs:
            services._notify_owner(ad, approved=False, reason='x')
        self.assertEqual((len(logs.records), telegram.call_args.kwargs), (2, {}))
        with patch('integrations.tasks.send_notification.delay') as telegram:
            services._notify_owner(ad, approved=True)
        self.assertEqual(telegram.call_args.kwargs['listing_id'], ad.pk)

    @override_settings(MODERATION_DIGEST_MINUTES=5)
    def test_digest_once_per_window_for_everybody(self):
        with patch('integrations.tasks.send_notification.delay', side_effect=[BROKEN, None]) as send, \
                patch('local_listings.moderation_notify.cache.add', return_value=True) as mark, \
                self.assertLogs('local_listings', 'ERROR'):
            moderation_notify._send_digest(next(iter(moderation_notify._DIGEST_TEXT)), [1, 2])
        self.assertEqual((send.call_count, mark.call_args.kwargs['timeout']), (2, 300))


class CountersTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.day = make_user(), timezone.localdate()
        cls.ad = make_local_listing(cls.owner)

    def test_a_row_created_in_parallel(self):
        ListingDailyStat.objects.create(listing=self.ad, date=self.day)
        with patch.object(ListingDailyStat.objects, 'get_or_create', side_effect=[IntegrityError, None]) as create:
            stats._increment(self.ad.pk, 'views', self.day)
        self.assertEqual((create.call_count, ListingDailyStat.objects.get().views), (2, 1))
        with patch.object(ListingDailyStat.objects, 'get_or_create', side_effect=IntegrityError) as create, \
                self.assertLogs('local_listings', 'WARNING'):
            stats._increment(self.ad.pk, 'views', self.day)
        self.assertEqual(create.call_count, 3)

    def test_favorite_of_the_owner_or_the_second_one_does_not_count(self):
        other = make_user()
        self.assertEqual([stats.is_countable_favorite(user, self.ad) for user in (self.owner, other, other)], [False, True, False])

    def test_a_broken_cache_counts_nothing(self):
        import redis
        with patch('local_listings.stats.cache.add', side_effect=redis.ConnectionError), \
                patch('local_listings.stats.cache_errors', return_value=(redis.ConnectionError,)):
            self.assertIs(stats._first_today('x', 1, 'y'), False)

    @override_settings(CONTACT_VIEW_ALERT_THRESHOLD=2)
    def test_too_many_phones_in_a_day(self):
        with patch('local_listings.services.alert_contact_anomaly') as alert:
            for number, alerted in ((1, False), (2, True), (3, True)):
                alert.reset_mock()
                services.record_contact_view(make_local_listing(self.owner), ip_hash='a' * 64)
                with self.subTest(number=number):
                    self.assertIs(alert.called, alerted)
            alert.reset_mock()
            with override_settings(CONTACT_VIEW_ALERT_THRESHOLD=0):
                services.record_contact_view(make_local_listing(self.owner), ip_hash='a' * 64)
            alert.assert_not_called()

    def test_hash_of_an_address_needs_both_parts(self):
        for salt, ip, size in (('s', '1.1.1.1', 64), ('', '1.1.1.1', 0), ('s', '', 0)):
            with self.subTest(salt=salt, ip=ip), override_settings(PHONE_LOG_IP_SALT=salt):
                self.assertEqual(len(throttles.ip_hash(ip)), size)


class PriceHistoryTests(TestCase):
    def test_one_public_row_for_one_price(self):
        ad = make_local_listing(make_user(), price=100, currency='USD')
        history = services.ListingPriceHistory.objects.filter(listing=ad)
        history.delete()
        services.publish_price(ad)
        services.publish_price(ad)
        self.assertEqual(history.count(), 1)
        for price, rows in ((90, 2), (100, 3)):
            ad.price = price
            services.publish_price(ad)
            with self.subTest(price=price):
                self.assertEqual(history.count(), rows)

    def test_a_waiting_row_of_the_same_price_is_used(self):
        ad = make_local_listing(make_user(), price=100, currency='USD')
        history = services.ListingPriceHistory.objects.filter(listing=ad)
        history.delete()
        services.ListingPriceHistory.objects.create(listing=ad, price=100, currency='USD')
        services.publish_price(ad)
        self.assertIsNotNone(history.get().published_at)
        for price, currency in ((80, 'USD'), (90, 'EUR')):
            history.delete()
            services.ListingPriceHistory.objects.create(listing=ad, price=price, currency=currency)
            ad.price = 90
            services.publish_price(ad)
            with self.subTest(price=price, currency=currency):
                self.assertEqual(history.count(), 2)


class StatusTests(TestCase):
    def test_the_feed_forgets_only_ads_that_were_hidden(self):
        owner = make_user()
        for bulk in (False, True):
            for start, target, trigger, forgotten in ((Status.HIDDEN, Status.ACTIVE, StatusTrigger.OWNER_SHOW, True),
                                                      (Status.PENDING, Status.ACTIVE, StatusTrigger.APPROVE, False)):
                ad = make_local_listing(owner, status=start)
                with self.subTest(bulk=bulk, start=start), patch('local_listings.status._forget_feed_hiding') as forget:
                    if bulk:
                        change_status_bulk(LocalListing.objects.filter(pk=ad.pk), target, trigger)
                    else:
                        change_status(ad, target, trigger)
                    forget.assert_called_once_with([ad.pk] if forgotten else [])


class PhotoRulesTests(TestCase):
    def setUp(self):
        use_temp_media(self)
        self.owner = make_user()
        self.ad = make_local_listing(self.owner, status=Status.DRAFT)

    def add(self, count):
        return submission.add_photos(self.ad.pk, self.owner, [submission.prepare_photo(make_photo(seed=n)) for n in range(count)])

    def test_one_main_photo_and_the_order(self):
        first, second, third = self.add(3)
        self.assertEqual([p.is_primary for p in self.ad.images.order_by('pk')], [True, False, False])
        self.assertEqual([p.position for p in self.ad.images.order_by('pk')], [0, 1, 2])
        for ids in ([third.pk, first.pk, second.pk], [first.pk, third.pk, second.pk]):
            submission.reorder_photos(self.ad.pk, self.owner, ids)
            rows = list(self.ad.images.order_by('position'))
            with self.subTest(ids=ids):
                self.assertEqual([p.pk for p in rows], ids)
                self.assertEqual([p.is_primary for p in rows], [True, False, False])

    def test_an_order_must_name_every_photo_once(self):
        first, second = self.add(2)
        for ids in ([first.pk], [first.pk, first.pk], [first.pk, 0], [first.pk, second.pk, second.pk], [second.pk + 1, first.pk], []):
            with self.subTest(ids=ids), self.assertRaisesMessage(drf.ValidationError, 'Передайте всі фото'):
                submission.reorder_photos(self.ad.pk, self.owner, ids)

    def test_order_from_the_form_is_checked(self):
        self.add(1)
        with patch('local_listings.views.reorder_photos') as reorder:
            answer = auth_client(self.owner).put(f'/api/v1/local/listings/{self.ad.pk}/images/order/', {'ids': 'x'}, format='json')
        self.assertEqual((answer.status_code, reorder.called), (400, False))

    def test_files_not_written_yet_are_not_deleted(self):
        storage = MagicMock()
        written = SimpleNamespace(_committed=True, storage=storage, name='a')
        waiting = SimpleNamespace(_committed=False, storage=storage, name='b')
        submission.delete_written_files([SimpleNamespace(image=written, thumbnail=waiting), SimpleNamespace(image=None, thumbnail=None)])
        storage.delete.assert_called_once_with('a')

    def test_a_position_given_by_the_caller_stays(self):
        self.add(1)
        photo = LocalListingImage(listing=self.ad, image=make_photo(seed=8), position=7)
        photo.save()
        photo.save()
        self.assertEqual(photo.position, 7)
        nameless = LocalListingImage(listing=self.ad, image=make_photo(seed=9))
        nameless.save()
        self.assertEqual(nameless.position, 8)


class DraftTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dealer = make_dealer()

    def draft(self, photos=1, **kw):
        ad = make_local_listing(self.dealer, status=Status.DRAFT, legal_confirmed=True, contact_phone='', **kw)
        LocalListingImage.objects.bulk_create([LocalListingImage(listing=ad, image='x.jpg', image_hash='') for _ in range(photos)])
        return ad

    def submit(self, ad):
        with patch('local_listings.submission.can_publish', return_value=True), patch('local_listings.submission.check_new_ad'), \
                patch('local_listings.submission.notify_pending'):
            return submission.submit_draft(self.dealer, ad.pk)

    def test_photos_needed(self):
        for need, have, good in ((2, 1, False), (3, 1, False), (2, 2, True), (1, 2, True), (0, 0, True)):
            ad = self.draft(have)
            with self.subTest(need=need, have=have), override_settings(LOCAL_LISTING_MIN_PHOTOS=need, LOCAL_LISTING_MAX_ACTIVE=0):
                if good:
                    self.assertEqual(self.submit(ad).status, Status.PENDING)
                else:
                    self.assertRaises(drf.ValidationError, self.submit, ad)

    def test_seller_and_phone_are_taken_from_the_account(self):
        with override_settings(LOCAL_LISTING_MIN_PHOTOS=0, LOCAL_LISTING_MAX_ACTIVE=0):
            for phone, expected in (('+380500000001', '+380500000001'), ('', '+380500000009')):
                ad = self.draft()
                LocalListing.objects.filter(pk=ad.pk).update(contact_phone='+380500000009')
                with self.subTest(phone=phone), patch('local_listings.submission.verified_phone', return_value=phone):
                    done = self.submit(ad)
                    self.assertEqual((done.contact_phone, done.seller_type), (expected, 'dealer'))

    def test_batch_goes_on_after_a_draft_that_is_gone(self):
        from django.http import Http404
        ads = [self.draft() for _ in range(2)] + [self.draft(photos=0)]
        with patch('local_listings.submission.submit_draft', side_effect=[Http404, None]), \
                patch('local_listings.submission.enforce_throttles'), override_settings(LOCAL_LISTING_MIN_PHOTOS=0):
            result = submission.submit_ready_drafts(self.dealer)
        self.assertEqual([row['status'] for row in result['rows']], ['error', 'ok'])
        self.assertEqual((result['next_after'], result['remaining']), (ads[1].pk, 0))

    def test_wrong_data_never_becomes_an_ad(self):
        with patch('local_listings.submission._check_permissions'), patch('local_listings.submission.enforce_throttles'), \
                patch('local_listings.submission.save_submission') as save, self.assertRaises(drf.ValidationError):
            submission.submit_listing(self.dealer, {})
        save.assert_not_called()


class DealerTermsTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dealer, cls.admin = make_dealer(), make_moderator()

    def notices(self):
        return list(Notification.objects.filter(user=self.dealer).order_by('pk').values_list('text', flat=True))

    def test_the_end_of_the_mark_is_told_only_when_no_package_is_left(self):
        for package in (False, True):
            Notification.objects.all().delete()
            if package:
                make_subscription(self.dealer)
            with self.subTest(package=package), self.captureOnCommitCallbacks(execute=True):
                self.assertIs(dealer_limits.set_partner(self.dealer, True, self.admin), True)
                self.assertIs(dealer_limits.set_partner(self.dealer, False, self.admin), True)
            self.assertEqual(len(self.notices()), 0 if package else 1)

    def test_an_ended_package_is_not_told_twice(self):
        for partner in (False, True):
            Notification.objects.all().delete()
            self.dealer.is_partner_dealer = partner
            self.dealer.save()
            row = make_subscription(self.dealer)
            with self.captureOnCommitCallbacks(execute=True):
                self.assertIs(dealer_limits.end_plans(self.dealer, self.admin, 'x'), True)
            row = DealerSubscription.objects.get(pk=row.pk)
            with self.subTest(partner=partner):
                self.assertEqual((row.ending_notified, row.ended_notified), (True, True))
                self.assertIs('звичайного ліміту' in self.notices()[0], not partner)

    def test_salon_address_taken_in_parallel(self):
        page = SimpleNamespace(name='Салон', slug='', save=MagicMock(side_effect=[IntegrityError, None]))
        dealer_pages._assign_slug(page)
        self.assertEqual((page.slug, page.save.call_count), ('salon', 2))
        page.save = MagicMock(side_effect=IntegrityError)
        with self.assertRaises(dealer_pages.TransitionError):
            dealer_pages._assign_slug(page)


class HintsTests(TestCase):
    CONFIG = SimpleNamespace(price_below_percent=20, price_min_sample=2, price_year_range=1, new_account_days=3,
                             check_photo_duplicates=True)

    @classmethod
    def setUpTestData(cls):
        cls.sellers = [make_user() for _ in range(3)]

    def ad(self, seller, price, **kw):
        return make_local_listing(self.sellers[seller], price=price, currency='USD', **kw)

    def test_price_far_below_the_market(self):
        for price in (1000, 1000):
            self.ad(1, price)
        self.ad(1, 1000, model='Corolla')
        cheap, edge, normal = self.ad(0, 799), self.ad(0, 800), self.ad(0, 1500)
        lonely = self.ad(0, 1, model='Corolla')
        with patch('local_listings.moderation_hints.LocalListing.objects.filter', wraps=LocalListing.objects.filter):
            hints = dict(moderation_hints._price_hints([lonely, normal, edge, cheap], self.CONFIG))
        self.assertEqual(list(hints), [cheap.pk])
        self.assertIn('на 20% нижча за медіану $1000 (схожих оголошень: 2)', hints[cheap.pk])

    def test_the_same_photo_of_another_seller(self):
        ads = [self.ad(seller, 100) for seller in (1, 0, 2, 1)]
        for ad in ads:
            LocalListingImage.objects.bulk_create([LocalListingImage(listing=ad, image='x.jpg', image_hash='ab' * 8)])
        hints = dict(moderation_hints._photo_hints([ads[0]], self.CONFIG))
        self.assertIn(f'#{ads[1].pk}, #{ads[2].pk}', hints[ads[0].pk])
        self.assertNotIn(f'#{ads[3].pk}', hints[ads[0].pk])

    def test_list_of_numbers(self):
        size = moderation_hints._MAX_IDS_SHOWN
        self.assertNotIn('та ще', moderation_hints._ids(range(size)))
        self.assertTrue(moderation_hints._ids(range(size + 2)).endswith('та ще 2'))

    def test_age_of_the_account(self):
        now = timezone.now()
        with patch('local_listings.moderation_hints.timezone.now', return_value=now):
            for seconds, new in ((0, False), (1, True)):
                owner = SimpleNamespace(created_at=now - timedelta(days=3) + timedelta(seconds=seconds))
                hints = list(moderation_hints._new_account_hints([SimpleNamespace(pk=1, owner=owner)], self.CONFIG))
                with self.subTest(seconds=seconds):
                    self.assertEqual(bool(hints), new)


class SellerTipsTests(TestCase):
    def test_term(self):
        now = timezone.now()
        with patch('local_listings.seller_stats.timezone.now', return_value=now), \
                patch('local_listings.seller_stats.expiry_warn_days', return_value=3):
            for left, shown in ((timedelta(0), False), (timedelta(seconds=1), True), (timedelta(days=3), True),
                                (timedelta(days=3, seconds=1), False), (timedelta(days=-1), False)):
                with self.subTest(left=left):
                    tip = seller_stats._expiry_tip(LocalListing(status=Status.ACTIVE, expires_at=now + left))
                    self.assertIs(bool(tip), shown)
            for ad in (LocalListing(status=Status.HIDDEN, expires_at=now + timedelta(days=1)), LocalListing(status=Status.ACTIVE)):
                self.assertIsNone(seller_stats._expiry_tip(ad))

    def test_photos(self):
        few = seller_stats.FEW_PHOTOS
        for count, shown in ((few - 1, True), (few, False), (few + 1, False)):
            with self.subTest(count=count):
                self.assertIs(bool(seller_stats._photos_tip(SimpleNamespace(photos_count=count))), shown)

    def test_price_above_the_median(self):
        seller, other = make_user(), make_user()
        for _ in range(seller_stats.PRICE_SAMPLE_MIN + 1):
            make_local_listing(other, price=1000, currency='USD')
        far = make_local_listing(seller, price=2000, currency='USD', year=2020 + seller_stats.PRICE_YEAR_RANGE + 1)
        self.assertIsNone(seller_stats._price_tip(far))
        for price, shown in ((900, False), (1000, False), (1001, True)):
            with self.subTest(price=price):
                self.assertIs(bool(seller_stats._price_tip(make_local_listing(seller, price=price, currency='USD'))), shown)


class DetailAnswerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user()

    def test_badge_and_distance(self):
        ad = make_local_listing(self.owner)
        serializer = ad_serializers.LocalListingDetailSerializer
        with patch('local_listings.serializers._confirmed_deals') as deals, override_settings(SELLER_BADGE_THRESHOLD=3):
            for count, badge in ((2, False), (3, True), (4, True)):
                deals.return_value = count
                with self.subTest(count=count):
                    self.assertIs(serializer(ad).data['seller_has_badge'], badge)

    def test_a_guest_sees_no_private_values(self):
        ad = make_local_listing(self.owner, vin='1HGCM82633A004352', rejection_reason='x')
        for request in (None, SimpleNamespace(user=None), SimpleNamespace(user=SimpleNamespace(is_authenticated=False))):
            with self.subTest(request=request):
                data = ad_serializers.LocalListingDetailSerializer(ad, context={'request': request} if request else {}).data
                self.assertIsNone(data['rejection_reason'])

    def test_source_that_cannot_be_read(self):
        with patch('core.attribution.clean_attribution', side_effect=BROKEN):
            self.assertEqual(ad_serializers._listing_source({}), {})

    def test_refusals_keep_their_code(self):
        from rest_framework.exceptions import PermissionDenied
        for code, error in ((403, PermissionDenied), (400, drf.ValidationError), (404, drf.ValidationError)):
            with self.subTest(code=code), self.assertRaises(error), ad_serializers._api_errors():
                raise ListingActionError('x', code)
