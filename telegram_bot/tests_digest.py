"""Task 9.44: the daily «lot + turnkey estimate» post to the channel."""
import datetime
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from aiogram.exceptions import TelegramRetryAfter
from aiohttp import ClientConnectorError, ClientOSError, ClientSession
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from integrations.models import LotSource
from pricing.models import Calculation
from telegram_bot import digest
from telegram_bot.models import ChannelPublishingSettings, DailyDigest
from telegram_bot.models import DailyDigestStatus as S
from telegram_bot.provider import NotSentError, RealTelegramProvider, SendResult
from telegram_bot.tasks import release_stuck_channel_posts, send_daily_digest
from telegram_bot.tests_channel import B2B, CONFIGURED, GET_PROVIDER, PUBLIC, FakeProvider
from tests.base import CleanCacheTestCase
from tests.factories import make_listing, make_staff, make_user, make_vehicle

TOTAL = '18500.50'


def ready_lot(seller, total=TOTAL, vehicle=None, calculation_price=None, **kw):
    """A retail lot with a calculation made for exactly this car and price."""
    vehicle = vehicle or make_vehicle()
    kw.setdefault('price', Decimal('10000'))
    calculation = Calculation.objects.create(
        inputs_snapshot={
            'auction_price_usd': str(calculation_price or kw['price']), 'engine_cc': vehicle.engine_cc,
            'fuel_type': vehicle.fuel_type, 'vehicle_year': vehicle.year,
        },
        rates_snapshot={}, breakdown={'total_usd_full': total} if total else {},
        total_usd=Decimal('15000'), total_uah=Decimal('600000'),
    )
    return make_listing(vehicle, seller, calculation=calculation, **kw)


def configure(**fields):
    defaults = {'digest_enabled': True, 'digest_time': datetime.time(0, 0), **fields}
    ChannelPublishingSettings.objects.update_or_create(pk=1, defaults=defaults)


def run(provider=None):
    provider = provider or FakeProvider()
    with mock.patch(GET_PROVIDER, return_value=provider):
        send_daily_digest.apply().get()
    return provider


def today_row() -> DailyDigest:
    return DailyDigest.objects.get()


def make_due():
    DailyDigest.objects.update(retry_at=timezone.now() - timedelta(seconds=1))


@override_settings(**CONFIGURED)
class DigestTestCase(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.seller = make_user('seller-private@test.com', first_name='Приватний', phone='+380501112233')
        configure()

    def lot(self, **kw):
        return ready_lot(self.seller, **kw)

    def assert_row(self, status, reason=''):
        row = today_row()
        self.assertEqual((row.status, row.reason), (status, reason))


class SwitchTests(DigestTestCase):
    def assert_nothing_happens(self):
        provider = run()
        self.assertEqual((provider.calls, DailyDigest.objects.count()), ([], 0))

    def test_off_by_default(self):
        self.lot()
        ChannelPublishingSettings.objects.all().delete()
        ChannelPublishingSettings.objects.create(digest_time=datetime.time(0, 0))  # due, only the switch is left
        self.assertFalse(ChannelPublishingSettings.load().digest_enabled)
        self.assert_nothing_happens()

    def test_waits_for_the_time_set_in_the_admin(self):
        self.lot()
        configure(digest_time=datetime.time(12, 0))
        now = timezone.localtime().replace(hour=11, minute=59)
        with mock.patch('telegram_bot.digest.timezone.localtime', return_value=now):
            self.assert_nothing_happens()
        with mock.patch('telegram_bot.digest.timezone.localtime', return_value=now.replace(hour=12, minute=0)):
            self.assertEqual(len(run().calls), 1)

    def test_module_or_telegram_or_publishing_switched_off(self):
        self.lot()
        for overrides in ({'LOTS_ENABLED': False}, {'TELEGRAM_MODE': 'off'}, {'TELEGRAM_CHANNEL_ID': ''}):
            with self.subTest(overrides=overrides), override_settings(**overrides):
                self.assert_nothing_happens()
        configure(enabled=False)
        self.assert_nothing_happens()

    def test_scheduled_next_to_the_stuck_release(self):
        entry = settings.CELERY_BEAT_SCHEDULE['send-telegram-daily-digest']
        self.assertEqual(entry['task'], send_daily_digest.name)
        self.assertEqual(entry['options'], {'expire_seconds': 240})


class ContentTests(DigestTestCase):
    def sent_text(self):
        provider = run()
        self.assertEqual([c[:2] for c in provider.calls], [('message', PUBLIC)])
        return provider.calls[0][2]

    def test_post_has_car_price_estimate_and_link(self):
        lot = self.lot(vehicle=make_vehicle(make='Mazda', model='CX-5', year=2021))
        text = self.sent_text()
        for part in ('Mazda CX-5 2021', 'Ціна: 10 000 USD', 'орієнтовно: 18 500.50 USD',
                     f'{settings.SITE_URL.rstrip("/")}/listings/{lot.pk}'):
            self.assertIn(part, text)
        row = today_row()
        self.assertEqual((row.status, row.message_id, row.chat_id, list(row.lots.all())),
                         (S.POSTED, 22, PUBLIC, [lot]))
        self.assertIsNotNone(row.posted_at)

    def test_no_personal_data_and_html_is_escaped(self):
        source = LotSource.objects.create(code='csv', title='Партнер <US>', adapter='csv')
        lot = self.lot(vehicle=make_vehicle(model='<b>X</b> & Y'), lot_source=source, external_id='A1')
        text = self.sent_text()
        self.assertIn('&lt;b&gt;X&lt;/b&gt; &amp; Y', text)
        self.assertIn('Джерело: Партнер &lt;US&gt;', text)
        for secret in (lot.vehicle.vin, 'seller-private', 'Приватний', '380501112233'):
            self.assertNotIn(secret, text)

    def test_number_of_lots_and_newest_first(self):
        lots = [self.lot() for _ in range(5)]
        self.assertEqual([lot for lot, _ in digest.pick_lots(3)], lots[:1:-1])
        configure(digest_size=2)
        run()
        self.assertEqual(set(today_row().lots.all()), set(lots[3:]))

    def test_lots_that_must_not_be_shown(self):
        cases = {
            'demo': {'is_demo': True},
            'hidden': {'is_hidden': True},
            'sold': {'status': 'sold'},
            'sold at the source': {'availability': 'sold'},
            'removed': {'availability': 'removed'},
            'wholesale': {'channel': 'wholesale'},
            'express buyout': {'is_express_buyout': True},
            'not USD': {'currency': 'EUR'},
            'no total': {'total': None},
            'calculation for another price': {'calculation_price': '9000'},
        }
        for name, fields in cases.items():
            with self.subTest(name):
                lot = self.lot(**fields)
                self.assertEqual(digest.pick_lots(10), [])
                lot.delete()

    def test_lot_without_calculation_is_left_out(self):
        make_listing(make_vehicle(), self.seller)
        ready = self.lot()
        self.assertEqual([lot for lot, _ in digest.pick_lots(10)], [ready])

    def test_b2b_chat_never_gets_the_digest(self):
        self.lot(channel='wholesale', is_express_buyout=True)
        with override_settings(TELEGRAM_B2B_CHANNEL_ID=B2B):
            self.assertEqual(run().calls, [])

    def test_empty_catalog_records_a_skip_once(self):
        self.assertEqual(run().calls, [])
        self.assert_row(S.SKIPPED, digest.REASON_NO_LOTS)
        self.lot()  # appeared later the same day: the day is already closed
        self.assertEqual(run().calls, [])

    def next_day(self):
        DailyDigest.objects.update(date=timezone.localdate() - timedelta(days=1))

    def test_a_lot_is_not_shown_twice(self):
        old = self.lot()
        run()
        self.next_day()
        new = self.lot()
        provider = run()
        self.assertIn(f'/listings/{new.pk}', provider.calls[0][2])
        self.assertNotIn(f'/listings/{old.pk}\n', provider.calls[0][2])
        self.assertEqual(list(DailyDigest.objects.get(date=timezone.localdate()).lots.all()), [new])

    def test_lot_of_a_digest_that_was_not_sent_may_be_shown_later(self):
        lot = self.lot()
        run(FakeProvider(message=SendResult(ok=False, reason='TelegramForbiddenError')))
        self.next_day()
        self.assertEqual([item for item, _ in digest.pick_lots(3)], [lot])


class DeliveryTests(DigestTestCase):
    def setUp(self):
        super().setUp()
        self.lot()

    def test_one_post_a_day(self):
        provider = FakeProvider()
        run(provider)
        self.lot()
        with mock.patch('telegram_bot.digest.pick_lots') as pick_lots:  # a closed day costs no lot query
            run(provider)
        pick_lots.assert_not_called()
        self.assertEqual((len(provider.calls), DailyDigest.objects.count()), (1, 1))

    def test_run_started_while_sending_does_not_send(self):
        provider = FakeProvider()
        send = provider.send_message

        def send_and_run_again(*args, **kwargs):
            if not provider.calls:
                result = send(*args, **kwargs)
                send_daily_digest.apply().get()
                return result
            return send(*args, **kwargs)

        provider.send_message = send_and_run_again
        run(provider)
        self.assertEqual(len(provider.calls), 1)

    def test_row_claimed_by_another_worker_between_reading_and_sending(self):
        def claim_elsewhere(_limit):
            DailyDigest.objects.update(status=S.SENDING)
            return []

        with mock.patch('telegram_bot.digest.pick_lots', side_effect=claim_elsewhere):
            self.assertEqual(run().calls, [])
        self.assert_row(S.SENDING)

    def test_error_before_the_send_leaves_the_day_open(self):
        with mock.patch('telegram_bot.digest.render', side_effect=RuntimeError('boom')):
            with self.assertRaisesMessage(RuntimeError, 'boom'):
                run()
        self.assertEqual(len(run().calls), 1)

    def test_retry_after_waits_and_sends_again(self):
        flood = TelegramRetryAfter(method=mock.Mock(), message='Too Many Requests', retry_after=900)
        run(FakeProvider(message=flood))
        self.assert_row(S.QUEUED, digest.REASON_RETRY_AFTER)
        self.assertGreater(today_row().retry_at, timezone.now() + timedelta(seconds=890))
        self.assertEqual(run().calls, [])  # too early
        make_due()
        self.assertEqual(len(run().calls), 1)
        self.assert_row(S.POSTED)

    def test_failure_to_connect_is_retried(self):
        run(FakeProvider(message=NotSentError('TelegramNetworkError')))
        self.assert_row(S.QUEUED, digest.REASON_NETWORK)
        self.assertEqual(len(run().calls), 1)
        self.assert_row(S.POSTED)

    @override_settings(TELEGRAM_CHANNEL_MAX_RETRIES=2)
    def test_retries_are_limited(self):
        provider = FakeProvider(message=NotSentError('TelegramNetworkError'))
        for _ in range(5):
            run(provider)
        self.assertEqual(len(provider.calls), 3)
        self.assert_row(S.FAILED, 'network_exhausted')

    def test_unknown_outcome_is_never_sent_again(self):
        for error in (ConnectionError('TelegramServerError'), TimeoutError(), ValueError()):
            with self.subTest(error=type(error).__name__):
                DailyDigest.objects.all().delete()
                run(FakeProvider(message=error))
                self.assert_row(S.UNKNOWN, f'unknown:{type(error).__name__}')
                self.assertEqual(run().calls, [])

    def test_refused_by_telegram(self):
        run(FakeProvider(message=SendResult(ok=False, reason='TelegramBadRequest')))
        self.assert_row(S.FAILED, 'TelegramBadRequest')
        self.assertEqual(run().calls, [])

    def test_demo_mode_is_marked(self):
        run(FakeProvider(mode='demo'))
        self.assertTrue(today_row().is_demo)

    def test_dead_worker_does_not_leave_sending_forever(self):
        row = DailyDigest.objects.create(date=timezone.localdate(), status=S.SENDING)
        release_stuck_channel_posts()
        self.assert_row(S.SENDING)
        DailyDigest.objects.filter(pk=row.pk).update(updated_at=timezone.now() - timedelta(hours=1))
        release_stuck_channel_posts()
        self.assert_row(S.UNKNOWN, 'stuck')
        self.assertEqual(run().calls, [])

    def test_waiting_retry_expires_with_its_day(self):
        DailyDigest.objects.create(date=timezone.localdate())
        release_stuck_channel_posts()
        self.assert_row(S.QUEUED)
        DailyDigest.objects.update(date=timezone.localdate() - timedelta(days=1))
        release_stuck_channel_posts()
        self.assert_row(S.FAILED, digest.REASON_EXPIRED)


class NetworkErrorClassificationTests(CleanCacheTestCase):
    """The real aiogram session with a mocked aiohttp: only a failure to connect means «not sent»."""

    def send(self, error):
        provider = RealTelegramProvider()
        with override_settings(TELEGRAM_BOT_TOKEN='123456:' + 'a' * 35), \
                mock.patch.object(ClientSession, 'post', side_effect=error):
            with self.assertRaises(ConnectionError) as ctx:
                provider.send_message(PUBLIC, 'text')
        return type(ctx.exception)

    def test_failure_to_connect(self):
        self.assertIs(self.send(ClientConnectorError(mock.Mock(), OSError(111, 'refused'))), NotSentError)

    def test_broken_connection_and_timeout_are_ambiguous(self):
        for error in (ClientOSError(104, 'reset'), TimeoutError()):
            with self.subTest(error=type(error).__name__):
                self.assertIs(self.send(error), ConnectionError)


@override_settings(**CONFIGURED)
class AdminTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        configure(digest_enabled=False)
        self.lot = ready_lot(make_user())
        self.preview = reverse('admin:telegram_bot_dailydigest_preview')

    def login(self, *codenames):
        user = make_staff()
        user.user_permissions.set(Permission.objects.filter(
            content_type__app_label='telegram_bot', codename__in=codenames))
        self.client.force_login(user)

    def test_preview_shows_the_text_and_sends_nothing(self):
        self.login('view_dailydigest')
        provider = FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider):
            response = self.client.get(self.preview)
        self.assertContains(response, f'/listings/{self.lot.pk}')
        self.assertEqual((provider.calls, DailyDigest.objects.count()), ([], 0))
        self.assertContains(self.client.get(reverse('admin:telegram_bot_dailydigest_changelist')), self.preview)

    def test_preview_needs_the_view_permission(self):
        self.login('view_channelpost')
        self.assertEqual(self.client.get(self.preview).status_code, 403)

    def test_preview_redirects_anonymous_to_login(self):
        response = self.client.get(self.preview)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('admin:login'), response['Location'])

    def test_journal_is_read_only_even_for_a_superuser(self):
        self.client.force_login(make_staff(superuser=True))
        row = DailyDigest.objects.create(date=timezone.localdate(), status=S.UNKNOWN)
        change = reverse('admin:telegram_bot_dailydigest_change', args=[row.pk])
        self.assertContains(self.client.get(change), 'перевірте канал')
        self.assertEqual(self.client.post(change, {'status': S.QUEUED}).status_code, 403)
        for name, args in (('add', []), ('delete', [row.pk])):
            url = reverse(f'admin:telegram_bot_dailydigest_{name}', args=args)
            self.assertEqual(self.client.get(url).status_code, 403, name)
