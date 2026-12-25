"""Pauses of sections set in the admin (9.36): the bound of the environment, the caches, and who sees a pause."""
from decimal import Decimal
from pathlib import Path
from unittest import mock

from asgiref.sync import async_to_sync
from django.core.cache import cache
from django.core.exceptions import SynchronousOnlyOperation
from django.db import OperationalError
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

from core import launch, switches
from core.c2c import c2c_enabled, c2c_public_posting_enabled, payments_enabled
from core.middleware import c2c_closed_reason
from core.modules import module_enabled
from local_listings.models import PromotionTariff
from local_listings.tasks import expire_listings
from payments.models import Payment
from payments.providers import LiqPayProvider
from payments.tasks import check_pending
from payments.tests_flags import KEYS, _signed
from site_settings.models import SectionPause
from site_settings.sections import pause_section, resume_section
from telegram_bot.ad_handlers import _section_open
from telegram_bot.bot_commands import install_bot_commands
from telegram_bot.handlers import cmd_help
from telegram_bot.texts import get_text
from tests.base import SectionPausesTestCase
from tests.factories import auth_client, make_admin_role, make_local_listing, make_user
from users import social

PROS = '/api/v1/services/pros/'
SETTINGS_URL = '/api/v1/site-settings/'
CALLBACK = '/api/v1/payments/liqpay/callback/'


class DefaultsTests(SimpleTestCase):
    def test_pauses_are_looked_up_outside_tests(self):
        source = (Path(__file__).resolve().parent / 'settings.py').read_text(encoding='utf-8')
        self.assertIn('\nSECTION_PAUSES_ACTIVE = True\n', source)


class ReaderTests(SectionPausesTestCase):
    def pause(self, flag='LOTS_ENABLED'):
        """A pause written by another process: this one is not told."""
        return SectionPause.objects.create(flag=flag, reason='test')

    def test_pause_closes_only_its_section(self):
        self.pause()
        self.assertFalse(module_enabled('lots'))
        self.assertTrue(module_enabled('b2b'))

    def test_pause_of_a_section_closes_its_parts(self):
        self.pause('SERVICES_ENABLED')
        self.assertFalse(module_enabled('service_feed'))

    def test_pause_of_the_catalogue_closes_posting(self):
        self.pause('C2C_ENABLED')
        self.assertEqual((c2c_enabled(), c2c_public_posting_enabled(), payments_enabled()), (False, False, True))

    @override_settings(LOTS_ENABLED=False)
    def test_environment_off_needs_no_lookup(self):
        with self.assertNumQueries(0), mock.patch.object(switches.cache, 'get') as get:
            self.assertFalse(module_enabled('lots'))
        get.assert_not_called()

    def test_many_reads_cost_one_query_and_one_cache_call(self):
        with self.assertNumQueries(1), mock.patch.object(switches.cache, 'get', wraps=cache.get) as get:
            for _ in range(5):
                module_enabled('lots')
        self.assertEqual(get.call_count, 1)

    def test_another_process_reads_the_shared_cache(self):
        self.pause()
        module_enabled('lots')
        switches.forget()
        with self.assertNumQueries(0):
            self.assertFalse(module_enabled('lots'))

    def test_empty_set_is_cached_too(self):
        module_enabled('lots')
        switches.forget()
        with self.assertNumQueries(0):
            self.assertTrue(module_enabled('lots'))

    def test_process_memory_expires(self):
        with mock.patch.object(switches.time, 'monotonic', return_value=100) as clock:
            self.assertTrue(module_enabled('lots'))
            self.pause()
            cache.clear()
            clock.return_value = 100 + switches.PROCESS_TTL - 0.1
            self.assertTrue(module_enabled('lots'))
            clock.return_value = 100 + switches.PROCESS_TTL
            self.assertFalse(module_enabled('lots'))

    def test_late_reader_does_not_overwrite_a_change(self):
        cache.set(switches.CACHE_KEY, ['LOTS_ENABLED'], 30)
        with mock.patch.object(switches.cache, 'get', return_value=None):  # it looked just before the change
            module_enabled('lots')
        self.assertEqual(cache.get(switches.CACHE_KEY), ['LOTS_ENABLED'])

    def test_change_resets_the_caches_after_commit(self):
        admin = make_admin_role()
        self.assertTrue(module_enabled('lots'))
        with self.captureOnCommitCallbacks(execute=True):
            pause_section('LOTS_ENABLED', admin, 'incident')
            self.assertTrue(module_enabled('lots'))
        self.assertFalse(module_enabled('lots'))
        self.assertEqual(cache.get(switches.CACHE_KEY), ['LOTS_ENABLED'])
        with self.captureOnCommitCallbacks(execute=True):
            resume_section('LOTS_ENABLED', admin, 'fixed')
        self.assertTrue(module_enabled('lots'))
        self.assertEqual(cache.get(switches.CACHE_KEY), [])


class OutageTests(SectionPausesTestCase):
    def broken_cache(self):
        self.enterContext(mock.patch.multiple(
            switches.cache, get=mock.Mock(side_effect=ConnectionError), add=mock.Mock(side_effect=ConnectionError),
            set=mock.Mock(side_effect=ConnectionError)))
        self.enterContext(self.assertLogs('core.switches', level='WARNING'))

    def broken_database(self):
        self.enterContext(mock.patch.object(SectionPause.objects, 'values_list', side_effect=OperationalError))

    def test_without_the_cache_the_database_answers(self):
        SectionPause.objects.create(flag='LOTS_ENABLED', reason='test')
        self.broken_cache()
        self.assertFalse(module_enabled('lots'))
        self.assertTrue(module_enabled('b2b'))

    def test_failed_cache_is_not_asked_twice(self):
        self.broken_cache()
        module_enabled('lots')
        switches.cache.add.assert_not_called()

    def test_rubbish_in_the_cache_is_not_an_error(self):
        SectionPause.objects.create(flag='LOTS_ENABLED', reason='test')
        cache.set(switches.CACHE_KEY, 5)
        with self.assertLogs('core.switches', level='WARNING'):
            self.assertFalse(module_enabled('lots'))

    def test_read_from_async_code_is_an_error_not_an_open_section(self):
        async def read():
            return module_enabled('lots')

        with self.assertRaises(SynchronousOnlyOperation):
            async_to_sync(read)()

    def test_change_works_without_the_cache(self):
        self.broken_cache()
        with self.captureOnCommitCallbacks(execute=True):
            pause_section('LOTS_ENABLED', make_admin_role(), 'incident')
        self.assertFalse(module_enabled('lots'))

    @override_settings(LOTS_ENABLED=False)
    def test_nothing_readable_does_not_open_what_the_environment_closes(self):
        self.broken_cache()
        self.broken_database()
        self.assertFalse(module_enabled('lots'))
        self.assertTrue(module_enabled('b2b'))

    def test_outage_keeps_the_last_known_pause(self):
        SectionPause.objects.create(flag='LOTS_ENABLED', reason='test')
        self.assertFalse(module_enabled('lots'))
        self.broken_cache()
        self.broken_database()
        with mock.patch.object(switches.time, 'monotonic', return_value=switches.time.monotonic() + 3600):
            self.assertFalse(module_enabled('lots'))


class _PauseTestCase(SectionPausesTestCase):
    def pause(self, flag):
        with self.captureOnCommitCallbacks(execute=True):
            pause_section(flag, None, 'incident')

    def resume(self, flag):
        with self.captureOnCommitCallbacks(execute=True):
            resume_section(flag, None, 'fixed')


class PausedSectionTests(_PauseTestCase):
    """Everything that reads a flag sees the pause."""

    def test_endpoint_closes_and_comes_back(self):
        self.assertEqual(APIClient().get(PROS).status_code, 200)
        self.pause('SERVICES_ENABLED')
        self.assertEqual(APIClient().get(PROS).status_code, 404)
        self.resume('SERVICES_ENABLED')
        self.assertEqual(APIClient().get(PROS).status_code, 200)

    def test_c2c_endpoint_closes(self):
        self.pause('C2C_ENABLED')
        self.assertEqual(APIClient().get('/api/v1/local/listings/').status_code, 404)

    def test_public_config_tells_the_frontend(self):
        APIClient().get(SETTINGS_URL)  # the config itself is cached for minutes, the flags must not be
        for flag, field in (('SERVICES_ENABLED', 'services_enabled'), ('C2C_ENABLED', 'c2c_enabled'),
                            ('PAYMENTS_ENABLED', 'payments_enabled')):
            with self.subTest(flag):
                self.pause(flag)
                self.assertIs(APIClient().get(SETTINGS_URL).json()[field], False)

    def test_paths_outside_the_section_do_not_look_the_pauses_up(self):
        cache.clear()
        switches.forget()
        with self.assertNumQueries(0):
            self.assertIsNone(c2c_closed_reason('/healthz'))

    def test_background_task_stops(self):
        self.pause('C2C_ENABLED')
        with self.assertNumQueries(0):
            expire_listings()

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_external_sign_in_closes(self):
        self.assertTrue(social.is_enabled('google'))
        self.pause('GOOGLE_LOGIN_ENABLED')
        self.assertEqual(APIClient().get('/api/v1/auth/external/google/start/').status_code, 404)

    def test_bot_sees_the_pause_from_async_code(self):
        self.pause('C2C_ENABLED')
        cache.clear()
        switches.forget()  # the read reaches the database, which async code may not touch directly
        self.assertIs(async_to_sync(_section_open)(None), False)
        cache.clear()
        switches.forget()
        bot = mock.AsyncMock()
        async_to_sync(install_bot_commands)(bot)
        names = [command.command for command in bot.set_my_commands.await_args.args[0]]
        self.assertNotIn('sell', names)
        self.assertIn('searches', names)

    def test_bot_help_does_not_offer_a_paused_section(self):
        for flag in ('C2C_ENABLED', 'LOTS_ENABLED'):
            self.pause(flag)
        cache.clear()
        switches.forget()
        message = mock.AsyncMock()
        message.chat.type, message.from_user.id = 'private', 1
        async_to_sync(cmd_help)(message)
        self.assertNotIn(get_text('help_searches'), message.answer.await_args.kwargs['text'])

    @override_settings(DEBUG=False, PAYMENTS_ENABLED=True)
    def test_launch_check_still_reports_the_environment(self):
        self.pause('PAYMENTS_ENABLED')
        errors = [f.text for f in launch.check_flags() if f.level == launch.ERROR]
        self.assertTrue(any(message.startswith('PAYMENTS_ENABLED=true') for message in errors), errors)


@override_settings(**KEYS)
class PausedPaymentsTests(_PauseTestCase):
    """No new orders; the money of the orders already started is still accounted for."""

    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.listing = make_local_listing(self.owner)
        self.tariff = PromotionTariff.objects.create(
            code='sw-top', name='top', type='top', price=Decimal('10'), currency='USD', duration_days=7,
            is_confirmed=True)

    def promote(self):
        return auth_client(self.owner).post(
            f'/api/v1/local/listings/{self.listing.pk}/promote/', {'tariff': 'sw-top'}, format='json')

    def test_no_new_orders(self):
        self.pause('PAYMENTS_ENABLED')
        self.assertEqual(self.promote().status_code, 404)
        self.assertFalse(Payment.objects.exists())
        self.resume('PAYMENTS_ENABLED')
        self.assertEqual(self.promote().status_code, 201)

    def test_callback_of_a_started_order_is_applied(self):
        self.promote()
        payment = Payment.objects.get()
        self.pause('PAYMENTS_ENABLED')
        self.pause('C2C_ENABLED')
        response = APIClient().post(CALLBACK, _signed(payment.order_id))
        payment.refresh_from_db()
        self.assertEqual((response.status_code, payment.status), (200, Payment.Status.COMPLETED))
        self.assertIsNotNone(payment.applied_at)

    def test_payer_still_sees_own_payments_and_nobody_else_does(self):
        self.promote()
        payment = Payment.objects.get()
        Payment.objects.update(status=Payment.Status.COMPLETED)
        self.pause('PAYMENTS_ENABLED')
        self.pause('C2C_ENABLED')
        own = f'/api/v1/payments/{payment.order_id}/'
        for url in (own, f'{own}receipt/', '/api/v1/payments/mine/'):
            with self.subTest(url):
                self.assertEqual(auth_client(self.owner).get(url).status_code, 200)
                self.assertEqual(APIClient().get(url).status_code, 401)
        self.assertEqual(auth_client(make_user()).get(own).status_code, 404)
        self.assertEqual(APIClient().get('/api/v1/payments/config/').status_code, 404)
        self.assertEqual(auth_client(self.owner).post('/api/v1/payments/liqpay/checkout/').status_code, 404)

    @override_settings(LIQPAY_MODE='real')
    def test_check_of_started_orders_goes_on(self):
        self.promote()
        payment = Payment.objects.get()
        Payment.objects.update(created_at='2026-01-01T00:00Z', updated_at='2026-01-01T00:00Z')
        self.pause('PAYMENTS_ENABLED')
        self.pause('C2C_ENABLED')
        answer = {'result': 'ok', 'action': 'pay', 'order_id': payment.order_id, 'status': 'success', 'amount': 10.0,
                  'currency': 'USD', 'payment_id': 5}
        with mock.patch.object(LiqPayProvider, 'fetch_status', return_value=answer):
            check_pending()
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.COMPLETED)
