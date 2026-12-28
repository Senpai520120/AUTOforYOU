"""Small modules: ends of limits, private chats of the bot, wrong input of the masters' section."""
import os
import tempfile
import time
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core import launch
from integrations import registry
from integrations import services as integration_services
from leads import tasks as lead_tasks
from local_listings import seller_stats
from local_listings.models import ListingDailyStat, LocalListing
from metrics import dashboard
from metrics.models import DailyMetric
from services.models import WorkCard
from telegram_bot import prigon, prigon_state, search_handlers, texts
from telegram_bot.tests import BotRuntimeTestCase
from tests.base import CleanCacheTestCase
from tests.factories import make_local_listing, make_photo, make_pro, make_user


class ChatLockTests(CleanCacheTestCase):
    """A second message of the same chat waits for the first, but not for ever."""

    def _enter(self, clock):
        with patch('telegram_bot.prigon_state.time.monotonic', side_effect=clock), patch('telegram_bot.prigon_state.time.sleep') as sleep:
            with prigon_state._lock(5):
                pass
        return sleep.call_count

    def test_a_free_chat_does_not_wait(self):
        self.assertEqual(self._enter([100]), 0)
        self.assertEqual(self._enter([100]), 0)  # the lock was given back

    def test_a_busy_chat_waits_to_the_deadline(self):
        cache.add(f'{prigon_state._key(5)}:lock', 1, 30)
        wait = prigon_state.LOCK_WAIT_SECONDS
        clock = iter([100, 100, 100 + wait, 100 + wait + 1])
        with self.assertRaises(TimeoutError):
            self._enter(clock)
        self.assertEqual(list(clock), [])

    def test_a_request_lives_half_an_hour(self):
        self.assertEqual(timedelta(seconds=prigon_state.STATE_SECONDS), timedelta(minutes=30))


class PrigonRuleTests(CleanCacheTestCase):
    @override_settings(LEAD_TELEGRAM_DAILY_LIMIT=2)
    def test_requests_of_a_day(self):
        seen = []
        for _ in range(3):
            seen.append(prigon._over_limit(5))
            prigon._count_lead(5)
        self.assertEqual(seen, [False, False, True])
        self.assertFalse(prigon._over_limit(6))

    def test_the_button_fits_the_limit_of_telegram(self):
        self.assertEqual(len(prigon._new_token()), 8)


class PrivateChatTests(BotRuntimeTestCase):
    """Personal numbers and questions about an account are not for a group."""

    def test_personal_commands_are_silent_in_a_group(self):
        for number, command in enumerate(('/start', '/menu', '/searches'), 1):
            with self.subTest(command=command):
                self.send(command, update_id=number, chat_type='group')
                self.assertEqual(self.replies(), [])
                self.send(command, update_id=100 + number)
                self.assertTrue(self.replies())
                self.sent.clear()

    def test_buttons_of_searches_and_of_the_account(self):
        for data in (search_handlers.SearchButton(action='list').pack(), 'lk:no:x'):
            with self.subTest(data=data):
                self.press(data, chat_type='group')
                self.assertEqual(self.replies(), [])
                self.press(data)
                self.assertTrue(self.replies())
                self.sent.clear()

    def test_help_has_a_way_home_only_in_a_private_chat(self):
        for number, (chat, home) in enumerate((('group', False), ('private', True)), 1):
            with self.subTest(chat=chat):
                self.send('/help', update_id=number, chat_type=chat)
                self.assertIs(bool(self.messages()[-1].reply_markup), home)

    def test_a_closed_section_of_searches_is_an_alert(self):
        with patch('telegram_bot.search_handlers.available_kinds', return_value=[]):
            self.assertIs(search_handlers.run_step(5, 'list').alert, True)


class BotTextTests(SimpleTestCase):
    def errors(self, text):
        checker = texts._TagChecker()
        checker.feed(text)
        checker.close()
        return checker.errors

    def test_tags_close_in_order(self):
        for text, good in (('<b><i>x</i></b>', True), ('<b><i>x</b></i>', False), ('<i><b>x</i></b>', False), ('x</b>', False)):
            with self.subTest(text=text):
                self.assertIs(self.errors(text) == [], good)

    def test_numbers_of_characters(self):
        for code, good in (('1', True), ('0', False), ('55295', True), ('55296', False), ('57343', False), ('57344', True),
                           ('1114111', True), ('1114112', False), ('x41', True), ('X41', True), ('x110000', False)):
            checker = texts._TagChecker()
            checker.handle_charref(code)
            with self.subTest(code=code):
                self.assertIs(checker.errors == [], good)

    def test_a_plain_text_has_no_brackets(self):
        key = next(key for key, definition in texts.REGISTRY.items() if definition.kind == texts.PLAIN and key.startswith('btn_') and not definition.placeholders)
        for text, good in (('abc', True), ('a<b', False), ('a>b', False)):
            with self.subTest(text=text):
                self.assertIs(texts.validate_text(key, text) == [], good)
        self.assertIn('допустимые: нет', texts.validate_text(key, 'abc {zzz}')[0])


class SellerStatsTests(CleanCacheTestCase):
    def test_days_and_periods(self):
        ad, today = make_local_listing(make_user()), timezone.localdate()
        longest = max(seller_stats.PERIODS)
        LocalListing.objects.filter(pk=ad.pk).update(created_at=timezone.now() - timedelta(days=5 * longest))
        ad.refresh_from_db()
        ad.photos_count = 1
        metric = seller_stats.METRICS[0]
        for back in range(2 * longest + 1):
            ListingDailyStat.objects.create(listing=ad, date=today - timedelta(days=back), **{metric: 1})
        with patch('local_listings.seller_stats.counting_since', return_value=None):
            report = seller_stats.build_report(ad)
        self.assertEqual([day['date'] for day in report['days']], [today - timedelta(days=back) for back in range(longest - 1, -1, -1)])
        for period in report['periods']:
            with self.subTest(days=period['days']):
                self.assertEqual((period['current'][metric], period['previous'][metric]), (period['days'], period['days']))

    def test_a_period_counted_in_part_is_not_compared(self):
        ad, today = make_local_listing(make_user()), timezone.localdate()
        LocalListing.objects.filter(pk=ad.pk).update(created_at=timezone.now() - timedelta(days=400))
        ad.refresh_from_db()
        ad.photos_count = 1
        shortest = min(seller_stats.PERIODS)
        for back, compared in ((2 * shortest - 1, True), (2 * shortest - 2, False)):
            with self.subTest(back=back), patch('local_listings.seller_stats.counting_since', return_value=today - timedelta(days=back)):
                period = next(item for item in seller_stats.build_report(ad)['periods'] if item['days'] == shortest)
                self.assertIs(period['previous'] is not None, compared)

    def test_a_review_with_contacts_is_hidden(self):
        self.assertEqual([seller_stats._public_review_text(text) for text in ('добре', None, '+380501234567')], ['добре', '', ''])


class DashboardTests(CleanCacheTestCase):
    def test_width_of_the_chart_and_the_first_day(self):
        today = timezone.localdate()
        window = dashboard._Window(7, today)
        row = window.row('x', {window.days[0]: 1, window.previous_days[0]: 1, window.previous_days[0] - timedelta(days=1): 9, today: 4})
        self.assertEqual((row['current'], row['previous'], row['today'], row['width']), (1, 1, 4, 70))
        self.assertEqual([timezone.localtime(moment).isoformat()[:16] for moment in (window.since, window.period_since, window.period_until)],
                         [f'{day}T00:00' for day in (today - timedelta(days=14), today - timedelta(days=7), today)])

    def test_order_of_the_rows(self):
        labels = [row['label'] for row in dashboard._event_series(dashboard._Window(7, timezone.localdate()))]
        self.assertEqual([labels.index(name) for name in ('Заявки на пригін (без повторів і спаму)', 'Схвалення оголошень', 'Нові діалоги')], [1, 4, 5])


class LaunchCheckTests(CleanCacheTestCase):
    def test_age_of_the_backup(self):
        now = timezone.now()
        limit = timedelta(hours=launch.BACKUP_STALE_HOURS)
        with tempfile.TemporaryDirectory() as folder:
            mark = Path(folder) / '.last_success'
            mark.write_text('x')
            stamp = int(time.time())
            os.utime(mark, (stamp, stamp))
            made = now.fromtimestamp(stamp, tz=now.tzinfo)
            with patch.dict('os.environ', {'BACKUP_DIR': folder}):
                self.assertEqual([launch.check_backup_mark(made + limit + extra)[0].level for extra in (timedelta(0), timedelta(seconds=1))],
                                 [launch.OK, launch.WARNING])

    def test_age_of_the_counters(self):
        row = DailyMetric.objects.create(key='x', date=timezone.localdate() - timedelta(days=launch.METRICS_STALE_DAYS), value=1)
        self.assertEqual(launch.check_metrics_and_tasks()[0].level, launch.OK)
        DailyMetric.objects.filter(pk=row.pk).update(date=row.date - timedelta(days=1))
        self.assertEqual(launch.check_metrics_and_tasks()[0].level, launch.WARNING)

    def test_enough_ads(self):
        for _ in range(2):
            make_local_listing(make_user())
        with patch('core.launch.c2c_in_environment', return_value=True):
            self.assertEqual([launch.check_seeding(threshold)[0].level for threshold in (1, 2, 3)], [launch.OK, launch.OK, launch.WARNING])


class LeadMailTests(SimpleTestCase):
    def send(self, *answers):
        with patch('time.sleep'):
            return lead_tasks._send_to_all(lambda address, *_, **__: answers[int(address)], [str(n) for n in range(len(answers))], 's', 'b', 1)[0]

    def test_result_for_several_addresses(self):
        sent, off, failed = {'configured': True, 'queued': True}, {'configured': False}, {'configured': True, 'queued': False}
        status = lead_tasks.NotifyStatus
        for answers, expected in (((sent,), status.SENT), ((failed, sent), status.SENT), ((off, off), status.SKIPPED),
                                  ((off, failed), status.FAILED), ((failed,), status.FAILED)):
            with self.subTest(answers=answers):
                self.assertEqual(self.send(*answers), expected)

    def test_the_owner_hears_of_one_set_of_leads_once_a_week(self):
        self.assertEqual(timedelta(seconds=lead_tasks.OWNER_ALERT_KEY_TTL), timedelta(days=7))


class IntegrationTests(CleanCacheTestCase):
    def test_lookups_of_a_minute(self):
        with patch('integrations.services.time.time', return_value=1_800_000_000):
            seen = [integration_services._safety_lookup_allowed('Zzz', 'zzz') for _ in range(3)]
        self.assertEqual(seen, [True, False, False])
        with patch('integrations.services.time.time', return_value=1_800_000_060):
            self.assertTrue(integration_services._safety_lookup_allowed('Zzz', 'zzz'))

    def test_how_long_answers_are_kept(self):
        kept = (integration_services.RECALLS_CACHE_TTL, integration_services.SAFETY_CACHE_TTL, integration_services.SAFETY_LOOKUP_TTL)
        self.assertEqual([timedelta(seconds=seconds) for seconds in kept], [timedelta(days=1), timedelta(days=30), timedelta(minutes=5)])

    def test_a_broken_status_is_shown_as_off(self):
        def broken():
            raise RuntimeError
        provider = registry.RegisteredProvider(key='x', title='X', status_fn=broken)
        status = registry.build_status(provider)
        self.assertEqual((status.mode, status.configured, status.title), (registry.MODE_OFF, False, 'X'))

    def test_free_sources_need_no_keys(self):
        for key in ('vin_decode', 'nhtsa_recalls', 'nhtsa_safety', 'lots'):
            provider = next(item for item in registry.get_providers() if item.key == key)
            with self.subTest(key=key), override_settings(**{f'{key.upper()}_MODE': 'auto'}):
                self.assertNotIn('ключ', registry.build_status(provider).reason.lower())


class MastersInputTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.master = make_user()
        cls.profile = make_pro(cls.master)

    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.api.force_authenticate(self.master)

    def test_ids_that_are_not_numbers(self):
        answer = self.api.get('/api/v1/services/saved/status/', {'ids': f'{self.profile.pk},abc,²,{"9" * 19},'})
        self.assertEqual((answer.status_code, [row['id'] for row in answer.data]), (200, [self.profile.pk]))

    def test_a_new_work_is_the_last(self):
        for expected in (0, 1, 2):
            answer = self.api.post('/api/v1/services/me/profile/works/', {'text': 'Ремонт', 'before': make_photo(expected), 'after': make_photo(expected + 9)}, format='multipart')
            self.assertEqual(answer.status_code, 201, answer.data)
            self.assertEqual(WorkCard.objects.latest('pk').position, expected)

    def test_a_wrong_city_of_the_feed_is_no_filter(self):
        for city in ('abc', '9' * 10, '²'):
            with self.subTest(city=city):
                self.assertEqual(self.api.get('/api/v1/services/feed/', {'city': city}).status_code, 200)
