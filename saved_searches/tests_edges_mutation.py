"""Saved searches: daily limits, one broken subscription among others, the tail «and N more». Found untested by the mutation run."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from celery.exceptions import SoftTimeLimitExceeded
from django.db.models import F
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework import serializers

from local_listings.models import LocalListing
from saved_searches import emails, lot_alerts, tasks, telegram_ads
from saved_searches.models import SavedSearch
from saved_searches.serializers import normalize_saved_filters
from tests.base import CleanCacheTestCase
from tests.factories import make_listing, make_local_listing, make_user, make_vehicle


class LimitTests(TestCase):
    def test_messages_of_the_last_day(self):
        now = timezone.now()
        day = timedelta(days=1)
        self.assertEqual(tasks._recent(None, now), [])
        stamps = [(now - shift).isoformat() for shift in (day + timedelta(seconds=1), day, day - timedelta(seconds=1), timedelta(0))]
        self.assertEqual(tasks._recent(stamps, now), stamps[2:])
        user = make_user()
        SavedSearch.objects.create(user=user, name='a', filters={}, alerted_at=stamps)
        for limit, reached in ((1, True), (2, True), (3, False)):
            with self.subTest(limit=limit), override_settings(LOT_ALERTS_MAX_PER_DAY=limit):
                self.assertIs(tasks._limit_reached(user.pk, now), reached)

    def test_letters_of_the_day(self):
        user = make_user()
        search = SavedSearch.objects.create(user=user, name='a\nb', filters={})
        for sent, more in ((1, True), (2, False), (3, False)):
            with self.subTest(sent=sent), patch('saved_searches.emails._letters_today', return_value=sent), \
                    patch('saved_searches.emails.send_user_email') as send, override_settings(SAVED_SEARCH_EMAILS_MAX_PER_DAY=2):
                emails.email_matches(user.pk, search, 'Нові авто', [('x', '/1')], 3, '/ua')
                self.assertIs(send.called, more)
                if more:
                    self.assertIn('і ще 2:', ' '.join(map(str, send.call_args.args)))

    def test_size_of_the_filters(self):
        filters = {'make': 'x'}
        size = len('{"make": "x"}')
        for limit, good in ((size, True), (size - 1, False)):
            with self.subTest(limit=limit), override_settings(SAVED_SEARCH_MAX_FILTERS_BYTES=limit):
                if good:
                    self.assertEqual(normalize_saved_filters(filters)['make'], 'x')
                else:
                    self.assertRaises(serializers.ValidationError, normalize_saved_filters, filters)
        with self.assertRaisesMessage(serializers.ValidationError, 'Некоректні'):
            normalize_saved_filters({'make': object()})


class TailTests(SimpleTestCase):
    def test_and_more(self):
        ad = SimpleNamespace(pk=1, make='A', model='B', year=2020, price=Decimal(5), currency='USD', mileage_km=1000, city=SimpleNamespace(name='К'))
        for total, tail in ((1, 0), (2, 1), (3, 2)):
            with self.subTest(total=total), override_settings(SITE_URL='https://site.test'):
                text, buttons = telegram_ads.ads_message('x', [ad], total, {'make': 'A'})
                bare, _ = telegram_ads.ads_message('x', [ad], 1, {})
                self.assertIs(len(text) > len(bare), bool(tail))
                self.assertEqual(len(buttons), 2 if tail else 1)


class LotAlertTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch('saved_searches.lot_alerts.module_enabled', return_value=True))
        self.lot = make_listing(make_vehicle(), make_user())
        self.enterContext(patch('saved_searches.lot_alerts.alertable_lots', return_value=type(self.lot).objects.all()))
        self.searches = [SavedSearch.objects.create(user=make_user(), name='x', filters={}, kind=SavedSearch.Kind.LOT) for _ in range(3)]
        SavedSearch.objects.update(created_at=timezone.now() - timedelta(days=3))

    def test_one_broken_subscription(self):
        with patch('saved_searches.lot_alerts._match_user', side_effect=[ValueError, True, False]), self.assertLogs('saved_searches', 'ERROR'):
            self.assertEqual(lot_alerts.match_new_lots(), {'alerted': 1})
        with patch('saved_searches.lot_alerts._match_user', side_effect=SoftTimeLimitExceeded), self.assertRaises(SoftTimeLimitExceeded):
            lot_alerts.match_new_lots()

    def test_answers_for_one_person(self):
        user, now = self.searches[0].user_id, timezone.now()
        with patch('saved_searches.lot_alerts._new_lot_ids', return_value=[]):
            self.assertIs(lot_alerts._match_user(user, now), False)
        for limit, told in ((2, True), (2, True), (2, False), (1, False)):
            with self.subTest(limit=limit), patch('saved_searches.lot_alerts._new_lot_ids', return_value=[make_listing(make_vehicle(), self.lot.seller).pk]), \
                    override_settings(LOT_ALERTS_MAX_PER_DAY=limit):
                self.assertIs(lot_alerts._match_user(user, now), told)

    def test_wrong_filters_are_skipped(self):
        self.searches[0].filters = {'year_min': 'x', 'make': []}
        with self.assertLogs('saved_searches', 'WARNING'):
            self.assertEqual(list(lot_alerts._new_lot_ids(self.searches[0])), [])

    def test_address_of_the_search(self):
        limit = lot_alerts.Notification._meta.get_field('link').max_length
        for size, kept in ((limit, True), (limit + 1, False)):
            search = SimpleNamespace(filters={'make': 'x' * (size - len('/listings?make='))})
            with self.subTest(size=size):
                self.assertEqual(lot_alerts._catalog_path(search) != '/listings', kept)
        self.assertEqual(lot_alerts._catalog_path(SimpleNamespace(filters=None)), '/listings')


class AdAlertTests(CleanCacheTestCase):
    def test_the_only_ad_is_named_to_the_bot(self):
        owner = make_user()
        search = SavedSearch.objects.create(user=make_user(), name='x', filters={})
        SavedSearch.objects.update(notify_since=timezone.now() - timedelta(days=3))
        ads = [make_local_listing(owner) for _ in range(2)]
        for rows, only in ((ads[:1], ads[0].pk), (ads, None), ([], False)):
            queryset = LocalListing.objects.filter(pk__in=[ad.pk for ad in rows]).annotate(published_at=F('created_at'))
            with self.subTest(rows=len(rows)), patch('saved_searches.tasks._matching_listings', return_value=(queryset, {})), \
                    patch('saved_searches.tasks._send_summary') as send, self.captureOnCommitCallbacks(execute=True):
                self.assertIs(tasks._process_search(search.pk, timezone.now()), bool(rows))
            self.assertEqual(send.call_args.args[3] if send.called else False, only)
