import hashlib
import json
import threading
import uuid
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import AsyncMock, patch

from aiogram import Bot, Dispatcher
from aiogram.methods import EditMessageText, SendMessage
from aiogram.types import InlineKeyboardMarkup
from asgiref.sync import async_to_sync, sync_to_async
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from core.test_runner import aiogram_update_cache_size, clear_aiogram_update_cache

from .dispatcher import get_dispatcher
from .management.commands.run_bot import Command as RunBotCommand
from .management.commands.run_bot import fresh_db_connection
from .middleware import UserBindingMiddleware
from .models import TelegramLinkToken
from .views import UNLINK_NO_PASSWORD_DETAIL

User = get_user_model()


# ─── TelegramLinkToken model ─────────────────────────────────────────────────

class TelegramLinkTokenModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='token@test.com', password='pass')

    def _make(self, **kw):
        defaults = {'user': self.user, 'expires_at': timezone.now() + timedelta(minutes=30)}
        defaults.update(kw)
        return TelegramLinkToken.issue(**defaults)

    def test_valid_token(self):
        self.assertTrue(self._make().is_valid())

    def test_expired_token(self):
        t = self._make(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertFalse(t.is_valid())

    def test_used_token(self):
        self.assertFalse(self._make(used=True).is_valid())


# ─── Link-token API ───────────────────────────────────────────────────────────

LINK_URL = '/api/v1/telegram/link-token/'
BOT_NAME = 'afy_test_bot'


class TelegramLinkApiTest(TestCase):
    """POST link-token: issuing a link, honest status «не налаштовано», invalidating previous tokens (5.4)."""

    def setUp(self):
        cache.clear()  # throttle counters live in the cache
        self.user = User.objects.create_user(email='api@test.com', password='pass')
        self.client = APIClient()

    def _configured(self, **kw):
        return self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN, TELEGRAM_BOT_USERNAME=BOT_NAME, **kw)

    def test_unauth_returns_401(self):
        self.assertEqual(self.client.post(LINK_URL).status_code, 401)

    def test_get_not_allowed(self):
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(LINK_URL).status_code, 405)

    def test_configured_returns_link_with_bot_username(self):
        self.client.force_authenticate(self.user)
        with self._configured():
            r = self.client.post(LINK_URL)
        self.assertEqual(r.status_code, 200)
        token = TelegramLinkToken.objects.get(user=self.user)
        raw = r.data['token']
        self.assertEqual(r.data['link'], f'https://t.me/{BOT_NAME}?start=link_{raw}')
        # 10.32: the database alone is not enough to link someone else's account
        self.assertEqual(token.token_hash, hashlib.sha256(raw.encode()).hexdigest())
        self.assertNotIn(raw, [str(v) for v in TelegramLinkToken.objects.filter(pk=token.pk).values_list()[0]])
        # Telegram accepts a start payload of at most 64 characters [A-Za-z0-9_-]
        self.assertRegex(f'link_{raw}', r'^[A-Za-z0-9_-]{1,64}$')
        self.assertEqual(r.data['bot_username'], BOT_NAME)
        self.assertTrue(r.data['configured'])
        self.assertEqual(r.data['expires_at'], token.expires_at.isoformat())
        self.assertIn('30', r.data['note'])

    def test_without_bot_username_not_configured_and_no_token_created(self):
        self.client.force_authenticate(self.user)
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN, TELEGRAM_BOT_USERNAME=''):
            r = self.client.post(LINK_URL)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data['configured'])
        self.assertIsNone(r.data['link'])
        self.assertFalse(TelegramLinkToken.objects.filter(user=self.user).exists())

    def test_without_bot_token_not_configured(self):
        self.client.force_authenticate(self.user)
        with self.settings(TELEGRAM_BOT_TOKEN='', TELEGRAM_BOT_USERNAME=BOT_NAME):
            r = self.client.post(LINK_URL)
        self.assertFalse(r.data['configured'])
        self.assertFalse(TelegramLinkToken.objects.filter(user=self.user).exists())

    def test_provider_off_not_configured(self):
        self.client.force_authenticate(self.user)
        with self._configured(TELEGRAM_MODE='off'):
            r = self.client.post(LINK_URL)
        self.assertFalse(r.data['configured'])
        self.assertFalse(TelegramLinkToken.objects.filter(user=self.user).exists())

    def test_new_token_revokes_previous_unused_only_for_this_user(self):
        other = User.objects.create_user(email='other-link@test.com', password='pass')
        exp = timezone.now() + timedelta(minutes=10)
        old = TelegramLinkToken.issue(user=self.user, expires_at=exp)
        foreign = TelegramLinkToken.issue(user=other, expires_at=exp)
        self.client.force_authenticate(self.user)
        with self._configured():
            r = self.client.post(LINK_URL)
        old.refresh_from_db()
        foreign.refresh_from_db()
        self.assertTrue(old.used)
        self.assertFalse(foreign.used)
        self.assertFalse(TelegramLinkToken.objects.get(token_hash=TelegramLinkToken.hash_token(r.data['token'])).used)

    def test_throttle_429(self):
        self.client.force_authenticate(self.user)
        with self._configured(), patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'telegram_link': '2/hour'}):
            codes = [self.client.post(LINK_URL).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_throttle_rate_is_configured_in_settings(self):
        from django.conf import settings
        self.assertEqual(settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']['telegram_link'], '10/hour')


class TelegramUnlinkApiTest(TestCase):
    """23-D91: DELETE telegram/link/ - only the logged-in user, only their own link."""
    URL = '/api/v1/telegram/link/'

    def test_anonymous_401(self):
        self.assertEqual(APIClient().delete(self.URL).status_code, 401)

    def test_not_linked_400(self):
        user = User.objects.create_user(email='unlinked@test.com', password='pass')
        client = APIClient()
        client.force_authenticate(user)
        self.assertEqual(client.delete(self.URL).status_code, 400)

    def test_linked_200_resets_only_own_telegram_id(self):
        user = User.objects.create_user(email='linked@test.com', password='pass', telegram_id=777001)
        neighbour = User.objects.create_user(email='neighbour@test.com', password='pass', telegram_id=777002)
        client = APIClient()
        client.force_authenticate(user)
        self.assertEqual(client.delete(self.URL, {'password': 'pass'}, format='json').status_code, 200)
        self.assertEqual([(m.to, m.subject) for m in mail.outbox], [([user.email], "AUTOforYOU: Telegram відв'язано")])
        user.refresh_from_db()
        neighbour.refresh_from_db()
        self.assertIsNone(user.telegram_id)
        self.assertEqual(neighbour.telegram_id, 777002)

    def test_unlink_needs_the_password(self):
        user = User.objects.create_user(email='kept@test.com', password='pass', telegram_id=777004)
        client = APIClient()
        client.force_authenticate(user)
        for body in ({}, {'password': 'wrong'}):
            with self.subTest(body):
                response = client.delete(self.URL, body, format='json')
                self.assertEqual((response.status_code, list(response.json())), (400, ['password']))
        user.set_unusable_password()
        self.assertEqual(client.delete(self.URL, {'password': 'pass'}, format='json').json(),
                         {'detail': UNLINK_NO_PASSWORD_DETAIL})
        user.refresh_from_db()
        self.assertEqual(user.telegram_id, 777004)

    def test_unlink_revokes_unused_tokens(self):
        user = User.objects.create_user(email='tok@test.com', password='pass', telegram_id=777003)
        token = TelegramLinkToken.issue(user=user, expires_at=timezone.now() + timedelta(minutes=10))
        client = APIClient()
        client.force_authenticate(user)
        self.assertEqual(client.delete(self.URL, {'password': 'pass'}, format='json').status_code, 200)
        token.refresh_from_db()
        self.assertTrue(token.used)


# ─── Bot runtime: update → webhook → dispatcher → handler ────────────────────
#
# Handlers run through the real path: a POST to the webhook, the aiogram Dispatcher,
# command filters, middleware. Only the exit to the Telegram API is replaced — Bot.__call__,
# through which any method passes (SendMessage etc.). Sent methods
# are collected in a list and checked.

BOT_TOKEN = '123456:TEST-TOKEN'
WEBHOOK_SECRET = 'test-secret'
TG_USER_ID = 555001
SITE_URL = 'https://site.test'


def _update(text: str, update_id: int = 1, from_id: int = TG_USER_ID, chat_type: str = 'private') -> str:
    command_len = len(text.split(' ', 1)[0]) if text.startswith('/') else 0
    message = {
        'message_id': update_id,
        'date': 0,
        'chat': {'id': from_id, 'type': chat_type},
        'from': {'id': from_id, 'is_bot': False, 'first_name': 'Test'},
        'text': text,
    }
    if command_len:
        message['entities'] = [{'type': 'bot_command', 'offset': 0, 'length': command_len}]
    return json.dumps({'update_id': update_id, 'message': message})


def _press(data: str, update_id: int, from_id: int, chat_type: str) -> str:
    return json.dumps({'update_id': update_id, 'callback_query': {
        'id': '1', 'from': {'id': from_id, 'is_bot': False, 'first_name': 'Test'}, 'chat_instance': '1', 'data': data,
        'message': {'message_id': 1, 'date': 1_700_000_000, 'chat': {'id': from_id, 'type': chat_type}, 'text': 'x'},
    }})


class TelegramUpdateTestCase(TestCase):
    """Base for tests that parse a real `Update` or go to the webhook (23-D4).

    In aiogram, Update.event_type is a @property on top of @lru_cache: parsed Updates live in the class cache
    until the process ends, and on Python builds in GitHub Actions this is a segfault (exit 139)
    after 'OK'. The cache is cleared after each test; the safeguard checks that it is empty.
    The Django cache (update_id deduplication) is cleared before the test: in locmem it lives the whole run.
    """

    def setUp(self):
        super().setUp()
        cache.clear()
        # Cleanups run in reverse order: the check runs after cache_clear.
        self.addCleanup(self._assert_update_cache_empty)
        self.addCleanup(clear_aiogram_update_cache)

    def _assert_update_cache_empty(self):
        self.assertEqual(aiogram_update_cache_size(), 0)


class BotRuntimeTestCase(TelegramUpdateTestCase):
    URL = '/api/v1/telegram/webhook/'

    def setUp(self):
        super().setUp()
        self.sent = []
        self.presses = 0
        sent = self.sent

        async def fake_call(bot, method, request_timeout=None):
            sent.append(method)

        patcher = patch.object(Bot, '__call__', fake_call)
        patcher.start()
        self.addCleanup(patcher.stop)

        # Clearing the Update cache (segfault 139) is in the base class TelegramUpdateTestCase,
        # the second safeguard is core.test_runner.IsolatedDiscoverRunner.

    def send(self, text: str, update_id: int = 1, from_id: int = TG_USER_ID, chat_type: str = 'private'):
        return self._post_update(_update(text, update_id, from_id, chat_type))

    def press(self, data: str, from_id: int = TG_USER_ID, chat_type: str = 'private'):
        self.presses += 1
        return self._post_update(_press(data, 1000 + self.presses, from_id, chat_type))  # not an id of a message

    def confirm_link(self, token, from_id: int = TG_USER_ID):
        """«Так» under the question of /start link_<token>."""
        return self.press(f'lk:yes:{token.raw_token}', from_id)

    def _post_update(self, body: str):
        with self.settings(
            TELEGRAM_BOT_TOKEN=BOT_TOKEN,
            TELEGRAM_WEBHOOK_SECRET=WEBHOOK_SECRET,
            SITE_URL=SITE_URL,
        ):
            return self.client.post(
                self.URL, data=body,
                content_type='application/json',
                HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=WEBHOOK_SECRET,
            )

    def messages(self) -> list[SendMessage | EditMessageText]:
        return [m for m in self.sent if isinstance(m, SendMessage | EditMessageText)]

    def replies(self) -> list[str]:
        return [m.text for m in self.messages()]


class BotCommandsTest(BotRuntimeTestCase):
    def test_start_shows_the_menu(self):
        self.assertEqual(self.send('/start').status_code, 200)
        _, message = self.messages()
        self.assertIn('AUTOforYOU', message.text)
        self.assertIn('mn:prigon', [b.callback_data for row in message.reply_markup.inline_keyboard for b in row])

    def test_help_lists_commands(self):
        self.send('/help')
        [reply] = self.replies()
        self.assertIn('/start', reply)
        self.assertIn('/latest', reply)

    @override_settings(C2C_ENABLED=False)
    def test_plain_text_is_answered_with_the_way_to_the_menu(self):
        self.assertEqual(self.send('привіт').status_code, 200)
        [message] = self.messages()
        self.assertIn('Не зрозумів', message.text)
        self.assertEqual(message.reply_markup.inline_keyboard[-1][0].callback_data, 'mn:home')

    def test_consecutive_updates_are_all_processed(self):
        """
        Regression: the view assembled a Dispatcher on each request and attached
        the same module-level router to it. The first update passed, the second failed
        with RuntimeError 'Router is already attached'.
        """
        self.assertEqual(self.send('/help', update_id=1).status_code, 200)
        self.assertEqual(self.send('/unlink', update_id=2).status_code, 200)
        self.assertEqual(self.send('/help', update_id=3).status_code, 200)
        self.assertEqual(len(self.replies()), 3)


class BotLatestTest(BotRuntimeTestCase):
    def setUp(self):
        super().setUp()
        self.seller = User.objects.create_user(email='seller@test.com', password='pass')

    def _listing(self, vin: str, **kw):
        from listings.models import Listing
        from vehicles.models import Vehicle
        v = Vehicle.objects.create(
            vin=vin, make='Honda', model='Civic', year=2019,
            engine_cc=1500, fuel_type='petrol', mileage_km=30000,
        )
        defaults = {'vehicle': v, 'seller': self.seller, 'price': '12000.00', 'channel': 'retail'}
        defaults.update(kw)
        return Listing.objects.create(**defaults)

    def _listing_ids(self) -> list[int]:
        [message] = self.messages()
        return [int(b.url.rsplit('/', 1)[1]) for row in message.reply_markup.inline_keyboard for b in row if b.url]

    def test_no_listings(self):
        self.send('/latest')
        self.assertEqual(self.replies(), ['Наразі немає активних оголошень.'])

    def test_only_retail_in_stock_or_in_transit(self):
        in_stock = self._listing('1HGCM82633A000001', status='in_stock')
        in_transit = self._listing('1HGCM82633A000002', status='in_transit')
        self._listing('1HGCM82633A000003', status='sold')
        self._listing('1HGCM82633A000004', status='in_stock', channel='wholesale')

        self.send('/latest')

        self.assertEqual(sorted(self._listing_ids()), sorted([in_stock.pk, in_transit.pk]))

    def test_demo_lots_are_not_shown(self):
        self._listing('1HGCM82633A000301', is_demo=True)
        self.send('/latest')
        self.assertEqual(self.replies(), ['Наразі немає активних оголошень.'])

    def test_latest_hides_lots_when_lots_disabled(self):
        self._listing('1HGCM82633A000201')
        with self.settings(LOTS_ENABLED=False):
            self.send('/latest')
        self.assertEqual(self.replies(), ['Наразі немає активних оголошень.'])

    def test_button_links_to_listing_page(self):
        listing = self._listing('1HGCM82633A000005')
        self.send('/latest')
        [msg] = self.messages()
        self.assertEqual(msg.reply_markup.inline_keyboard[0][0].url, f'{SITE_URL}/listings/{listing.pk}')
        self.assertIn('Honda Civic 2019', msg.text)

    def test_at_most_five_newest(self):
        from listings.models import Listing
        created = [self._listing(f'1HGCM82633A00010{i}') for i in range(7)]
        # We set the creation time explicitly: records created one after another may get
        # the same created_at, and the order between them is undefined.
        base = timezone.now()
        for i, lst in enumerate(created):
            Listing.objects.filter(pk=lst.pk).update(created_at=base + timedelta(minutes=i))
        self.send('/latest')
        self.assertEqual(self._listing_ids(), [lst.pk for lst in reversed(created)][:5])


class BotAccountLinkTest(BotRuntimeTestCase):
    """
    /start link_<uuid> — deep link from the personal account.

    Replaces the former TelegramLinkFlowTest: that one did not call the handler at all,
    and only assigned telegram_id itself and checked its own assignment.
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(email='link@test.com', password='pass')

    def _token(self, **kw):
        defaults = {'user': self.user, 'expires_at': timezone.now() + timedelta(minutes=10)}
        defaults.update(kw)
        return TelegramLinkToken.issue(**defaults)

    def test_valid_token_links_account(self):
        token = self._token()
        self.send(f'/start link_{token.raw_token}')
        self.confirm_link(token)

        self.user.refresh_from_db()
        token.refresh_from_db()
        self.assertEqual(self.user.telegram_id, TG_USER_ID)
        self.assertTrue(token.used)
        _question, reply, ask = self.replies()  # 4.10: after linking, the bot asks to share the contact
        self.assertIn('успішно', reply)
        self.assertIn('Поділитися контактом', ask)

    def test_hash_from_database_does_not_link(self):  # 10.32
        token = self._token()
        self.send(f'/start link_{token.token_hash}')
        self.user.refresh_from_db()
        self.assertIsNone(self.user.telegram_id)

    def test_banned_or_leaving_account_is_not_linked(self):  # 10.32
        for change in ({'is_banned': True}, {'is_active': False},
                       {'deletion_scheduled_at': timezone.now()}, {'deleted_at': timezone.now()}):
            with self.subTest(change):
                User.objects.filter(pk=self.user.pk).update(
                    **{'is_banned': False, 'is_active': True, 'deletion_scheduled_at': None, 'deleted_at': None, **change})
                token = self._token()
                self.send(f'/start link_{token.raw_token}')
                self.confirm_link(token)
                self.user.refresh_from_db()
                token.refresh_from_db()
                self.assertIsNone(self.user.telegram_id)
                self.assertFalse(token.used)

    def test_relink_to_other_telegram_resets_phone_and_hides_listing_phone(self):
        # 10.23: phone confirmation related to chat A; after relinking to B it is invalid
        from local_listings.models import LocalListing
        from tests.factories import auth_client, make_local_listing
        User.objects.filter(pk=self.user.pk).update(
            telegram_id=TG_USER_ID + 500, verified_phone='+380671234567', phone_verified_at=timezone.now())
        listing = make_local_listing(self.user, contact_phone='+380671234567')
        token = self._token()
        self.confirm_link(token)

        self.user.refresh_from_db()
        self.assertEqual(self.user.telegram_id, TG_USER_ID)
        self.assertIsNone(self.user.verified_phone)
        self.assertIsNone(self.user.phone_verified_at)
        with override_settings(PHONE_VERIFICATION_REQUIRED=True):
            resp = auth_client(User.objects.create_user(email='viewer@test.com', password='pass')).get(
                f'/api/v1/local/listings/{listing.pk}/contact/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {'contact_phone': None})
        self.assertEqual(LocalListing.objects.get(pk=listing.pk).contact_phone, '+380671234567')

    def test_first_link_keeps_existing_verified_phone_untouched(self):
        # first link (telegram_id was empty): we reset nothing
        User.objects.filter(pk=self.user.pk).update(verified_phone='+380671234567', phone_verified_at=timezone.now())
        token = self._token()
        self.confirm_link(token)
        self.user.refresh_from_db()
        self.assertEqual(self.user.verified_phone, '+380671234567')

    def test_token_cannot_be_reused(self):
        token = self._token()
        self.confirm_link(token)
        self.confirm_link(token, from_id=TG_USER_ID + 1)

        self.user.refresh_from_db()
        self.assertEqual(self.user.telegram_id, TG_USER_ID)
        self.assertIn('застаріло', self.replies()[-1])

    def test_expired_token_does_not_link(self):
        token = self._token(expires_at=timezone.now() - timedelta(minutes=1))
        self.send(f'/start link_{token.raw_token}')
        self.confirm_link(token)

        self.user.refresh_from_db()
        self.assertIsNone(self.user.telegram_id)
        for reply in self.replies():
            self.assertIn('застаріло', reply)

    def test_used_token_does_not_link(self):
        token = self._token(used=True)
        self.send(f'/start link_{token.raw_token}')
        self.confirm_link(token)

        self.user.refresh_from_db()
        self.assertIsNone(self.user.telegram_id)
        for reply in self.replies():
            self.assertIn('застаріло', reply)

    def test_malformed_token(self):
        self.send('/start link_not-a-uuid')
        self.user.refresh_from_db()
        self.assertIsNone(self.user.telegram_id)
        self.assertIn('Невалідне', self.replies()[0])

    def test_unknown_token(self):
        self.send(f'/start link_{uuid.uuid4()}')
        self.assertIn('Невалідне', self.replies()[0])

    def test_other_deeplink_payload_greets(self):
        self.send('/start promo2026')
        self.user.refresh_from_db()
        self.assertIsNone(self.user.telegram_id)
        self.assertIn('Ласкаво просимо', self.replies()[0])


class UserBindingMiddlewareTest(TestCase):
    def _run(self, from_id):
        seen = {}

        async def handler(event, data):
            seen.update(data)

        event = SimpleNamespace(from_user=SimpleNamespace(id=from_id) if from_id else None)
        async_to_sync(UserBindingMiddleware())(handler, event, {})
        return seen

    def test_linked_user_is_resolved(self):
        user = User.objects.create_user(email='mw@test.com', password='pass', telegram_id=777)
        data = self._run(777)
        self.assertTrue(data['is_linked'])
        self.assertEqual(data['telegram_user'], user)

    def test_unknown_telegram_id(self):
        data = self._run(778)
        self.assertFalse(data['is_linked'])
        self.assertIsNone(data['telegram_user'])

    def test_event_without_sender(self):
        data = self._run(None)
        self.assertFalse(data['is_linked'])
        self.assertIsNone(data['telegram_user'])


def mute_bot_profile(case) -> list:
    """The texts around the Start button are set together with the commands: no test may send them to Telegram."""
    mocks = []
    for name in ('set_my_description', 'set_my_short_description'):
        patcher = patch.object(Bot, name)
        mocks.append(patcher.start())
        case.addCleanup(patcher.stop)
    return mocks


class RunBotCommandTest(TestCase):
    def setUp(self):
        super().setUp()
        self.profile = mute_bot_profile(self)

    def test_without_token_exits_with_message(self):
        err = StringIO()
        with self.settings(TELEGRAM_BOT_TOKEN=''), patch('asyncio.run') as run:
            call_command('run_bot', stderr=err)
        run.assert_not_called()
        self.assertIn('TELEGRAM_BOT_TOKEN is not set', err.getvalue())

    def test_polling_reopens_the_database_connection_before_each_update(self):
        registered = []

        async def polling(dispatcher, *args, **kwargs):
            registered.extend(dispatcher.update.outer_middleware)

        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN), patch.object(Bot, 'delete_webhook'), \
                patch.object(Bot, 'set_my_commands'), patch.object(Dispatcher, 'start_polling', polling):
            async_to_sync(RunBotCommand._run)()

        self.assertIn(fresh_db_connection, registered)
        self.assertNotIn(fresh_db_connection, list(get_dispatcher().update.outer_middleware))

    def test_the_connection_is_closed_in_the_thread_of_the_queries(self):
        threads = {}

        async def handler(event, data):
            threads['query'] = await sync_to_async(threading.get_ident)()
            return 'handled'

        with patch('telegram_bot.management.commands.run_bot.close_old_connections',
                   side_effect=lambda: threads.setdefault('close', threading.get_ident())):
            result = async_to_sync(fresh_db_connection)(handler, None, {})

        self.assertEqual(result, 'handled')
        self.assertEqual(threads['close'], threads['query'])

    @override_settings(C2C_ENABLED=False, LOTS_ENABLED=False)
    def test_polling_uses_shared_dispatcher(self):
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN), patch.object(Bot, 'delete_webhook') as delete_webhook, \
                patch.object(Bot, 'set_my_commands') as set_my_commands, \
                patch.object(Dispatcher, 'start_polling', autospec=True) as start_polling:
            async_to_sync(RunBotCommand._run)()

        delete_webhook.assert_awaited_once_with(drop_pending_updates=False)
        start_polling.assert_awaited_once()
        self.assertIs(start_polling.await_args.args[0], get_dispatcher())
        set_my_commands.assert_awaited_once()
        self.assertEqual([c.command for c in set_my_commands.await_args.args[0]],
                         ['start', 'help', 'prigon', 'latest', 'unlink', 'master'])


# ─── send_notification task ───────────────────────────────────────────────────

class SendNotificationTaskTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='notify@test.com', password='pass')

    def test_no_token_returns_no_send(self):
        from integrations.tasks import send_notification
        with self.settings(TELEGRAM_BOT_TOKEN=''):
            result = send_notification(self.user.pk, 'Hello')
        self.assertFalse(result['sent'])
        self.assertEqual(result['reason'], 'not_configured')

    def test_unlinked_user_skipped(self):
        from integrations.tasks import send_notification
        with self.settings(TELEGRAM_BOT_TOKEN='fake-token'):
            result = send_notification(self.user.pk, 'Hello')
        self.assertFalse(result['sent'])
        self.assertEqual(result['reason'], 'not linked')

    def test_nonexistent_user_handled(self):
        from integrations.tasks import send_notification
        with self.settings(TELEGRAM_BOT_TOKEN='fake-token'):
            result = send_notification(999999, 'Hello')
        self.assertFalse(result['sent'])
        self.assertEqual(result['reason'], 'user not found')

    def test_linked_user_sends(self):
        from integrations.tasks import send_notification
        self.user.telegram_id = 123456789
        self.user.save()

        with self.settings(TELEGRAM_BOT_TOKEN='123456:ABCdef'):
            with patch.object(Bot, 'send_message', new_callable=AsyncMock) as send:
                result = send_notification(self.user.pk, 'Hello')
        # The coroutine is actually awaited (previously asyncio.run was mocked and gave a RuntimeWarning).
        send.assert_awaited_once()
        self.assertEqual(send.await_args.kwargs['chat_id'], 123456789)
        self.assertTrue(result['sent'])


# ─── Webhook: secret is required ───────────────────────────────────────────────

class TelegramWebhookSecretTest(TelegramUpdateTestCase):
    """
    Previously, with an empty TELEGRAM_WEBHOOK_SECRET the check was skipped entirely:
    anyone could send an arbitrary Update, and it was processed by the bot's router
    as a real message from Telegram.
    """

    URL = '/api/v1/telegram/webhook/'

    def _post(self, **headers):
        return self.client.post(
            self.URL, data='{}', content_type='application/json', **headers,
        )

    def test_no_token_returns_503(self):
        with self.settings(TELEGRAM_BOT_TOKEN='', TELEGRAM_WEBHOOK_SECRET=''):
            self.assertEqual(self._post().status_code, 503)

    def test_token_without_secret_disables_endpoint(self):
        with self.settings(TELEGRAM_BOT_TOKEN='fake', TELEGRAM_WEBHOOK_SECRET=''):
            resp = self._post()
        self.assertEqual(resp.status_code, 503)

    def test_wrong_secret_rejected(self):
        with self.settings(TELEGRAM_BOT_TOKEN='fake', TELEGRAM_WEBHOOK_SECRET='right'):
            resp = self._post(HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN='wrong')
        self.assertEqual(resp.status_code, 403)

    def test_missing_secret_header_rejected(self):
        with self.settings(TELEGRAM_BOT_TOKEN='fake', TELEGRAM_WEBHOOK_SECRET='right'):
            resp = self._post()
        self.assertEqual(resp.status_code, 403)


class TelegramTokenDisabledInTestsTest(SimpleTestCase):
    """
    Safeguard against returning to the old behavior.

    Publishing a lot to the channel (publish_to_channel), and in tests
    CELERY_TASK_ALWAYS_EAGER=True — the task runs synchronously. With a real
    token these were real authenticated requests to api.telegram.org:
    the listings run took 22.5 s instead of 4.5 s.
    """

    def test_token_is_empty_under_test_runner(self):
        from django.conf import settings
        self.assertEqual(
            settings.TELEGRAM_BOT_TOKEN, '',
            'In tests TELEGRAM_BOT_TOKEN must be empty — see core/settings.py',
        )


# ─── 5.1: escaping, linking, webhook, modes ───────────────────────────

class BotEscapingTest(BotRuntimeTestCase):
    """07-S3: data from the DB is shown literally and does not break sending."""

    def test_latest_escapes_make_and_does_not_fail(self):
        from tests.factories import make_listing, make_user, make_vehicle
        with patch('telegram_bot.tasks.publish_to_channel.delay'):
            make_listing(make_vehicle(make='<b>X & Y', model='"M"'), make_user())
        self.assertEqual(self.send('/latest').status_code, 200)
        [msg] = self.messages()
        self.assertIn('&lt;b&gt;X &amp; Y &quot;M&quot;', msg.text)
        self.assertNotIn('<b>X', msg.text)


class BotLinkConflictTest(BotRuntimeTestCase):
    """07-Q1, 07-S4: a busy Telegram and the one-time nature of the token."""

    def setUp(self):
        super().setUp()
        from tests.factories import make_user
        self.user = make_user()

    def _token(self, **kw):
        defaults = {'user': self.user, 'expires_at': timezone.now() + timedelta(minutes=10)}
        defaults.update(kw)
        return TelegramLinkToken.issue(**defaults)

    def test_telegram_taken_by_other_account(self):
        from tests.factories import make_user
        other = make_user(telegram_id=TG_USER_ID)
        token = self._token()
        self.send(f'/start link_{token.raw_token}')
        self.confirm_link(token)

        self.user.refresh_from_db()
        other.refresh_from_db()
        token.refresh_from_db()
        self.assertIsNone(self.user.telegram_id)
        self.assertEqual(other.telegram_id, TG_USER_ID)
        self.assertFalse(token.used)
        reply, answer = self.replies()
        self.assertIn('уже прив\'язано до іншого акаунту', reply)
        self.assertEqual(answer, reply)

    def test_integrity_error_is_reported_as_taken(self):
        """Race: the busy check passed, and the unique index fired on write."""
        from django.db import IntegrityError

        from users.models import CustomUser
        token = self._token()

        def failing_save(obj, *a, **kw):
            raise IntegrityError('dup')
        with patch.object(CustomUser, 'save', failing_save):
            self.assertEqual(self.confirm_link(token).status_code, 200)
        token.refresh_from_db()
        self.assertFalse(token.used)
        self.assertIn('іншого акаунту', self.replies()[0])

    def test_same_telegram_same_account_is_already(self):
        self.user.telegram_id = TG_USER_ID
        self.user.save(update_fields=['telegram_id'])
        token = self._token()
        self.assertEqual(self.send(f'/start link_{token.raw_token}').status_code, 200)
        reply, _ask = self.replies()  # 4.10: + request to share the contact
        self.assertIn('уже прив\'язано до вашого акаунту', reply)

    def test_second_update_with_same_token_gets_expired(self):
        token = self._token()
        self.confirm_link(token)
        self.confirm_link(token, from_id=TG_USER_ID + 1)
        self.assertIn('успішно', self.replies()[0])
        self.assertIn('застаріло', self.replies()[2])  # [1] - request to share the contact (4.10)

    def test_token_redeemed_in_parallel_does_not_link(self):
        """The handler read the token as valid, but a parallel update managed to revoke it: no link."""
        token = self._token()

        def valid_but_redeemed_meanwhile(obj):
            TelegramLinkToken.objects.filter(pk=obj.pk).update(used=True)
            return True
        with patch.object(TelegramLinkToken, 'is_valid', valid_but_redeemed_meanwhile):
            self.confirm_link(token)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.telegram_id)
        self.assertIn('застаріло', self.replies()[0])


@skipUnless(connection.vendor == 'postgresql', 'race condition is checked only on PostgreSQL (select_for_update)')
class BotLinkRaceTest(TransactionTestCase):
    """F9: two parallel updates with one token link exactly one Telegram."""

    def test_parallel_redeem_links_exactly_one(self):
        import threading

        from django.db import connections

        from telegram_bot.linking import confirm
        from tests.factories import make_user

        user = make_user()
        token = TelegramLinkToken.issue(user=user, expires_at=timezone.now() + timedelta(minutes=10))
        barrier = threading.Barrier(2)
        replies, errors = [], []

        def worker(tg_id):
            try:
                barrier.wait(timeout=10)
                replies.append(confirm(tg_id, token.raw_token).text)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=worker, args=(tg,)) for tg in (900001, 900002)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        self.assertEqual(errors, [])
        self.assertEqual(len(replies), 2)
        user.refresh_from_db()
        token.refresh_from_db()
        self.assertIn(user.telegram_id, (900001, 900002))
        self.assertTrue(token.used)
        self.assertEqual(sum('успішно' in r for r in replies), 1)


class WebhookReliabilityTest(BotRuntimeTestCase):
    """07-Q6, 23-D100: response codes, deduplication, handler exceptions."""

    def _raw(self, body, secret=WEBHOOK_SECRET):
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET=WEBHOOK_SECRET):
            return self.client.post(
                self.URL, data=body, content_type='application/json',
                HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=secret,
            )

    def test_invalid_json_400(self):
        self.assertEqual(self._raw('{not json').status_code, 400)

    def test_json_without_update_id_400(self):
        self.assertEqual(self._raw('{"message": {}}').status_code, 400)

    def test_non_integer_update_id_400(self):
        self.assertEqual(self._raw('{"update_id": "7"}').status_code, 400)

    def test_json_array_400(self):
        self.assertEqual(self._raw('[1, 2]').status_code, 400)

    def test_handler_exception_returns_200_and_logs_without_pii(self):
        with patch.object(Dispatcher, 'feed_update', side_effect=RuntimeError('boom')), \
                self.assertLogs('telegram_bot.views', level='ERROR') as logs:
            resp = self.send('секретний текст', update_id=42)
        self.assertEqual(resp.status_code, 200)
        out = '\n'.join(logs.output)
        self.assertIn('update_id=42', out)
        self.assertIn('type=message', out)
        self.assertNotIn('секретний текст', out)
        self.assertNotIn(str(TG_USER_ID), out)

    def test_exception_text_with_pii_not_logged(self):
        boom = RuntimeError(f'input_value={TG_USER_ID} text=приватне повідомлення')
        with patch.object(Dispatcher, 'feed_update', side_effect=boom), \
                self.assertLogs('telegram_bot.views', level='ERROR') as logs:
            self.assertEqual(self.send('приватне повідомлення', update_id=43).status_code, 200)
        out = '\n'.join(logs.output)
        self.assertIn('exc=RuntimeError', out)
        self.assertNotIn('приватне', out)
        self.assertNotIn(str(TG_USER_ID), out)
        self.assertNotIn('Traceback', out)

    def test_same_update_id_from_other_bot_is_processed(self):
        self.assertEqual(self.send('/help', update_id=11).status_code, 200)
        with self.settings(TELEGRAM_BOT_TOKEN='777000:OTHER-TEST-TOKEN', TELEGRAM_WEBHOOK_SECRET=WEBHOOK_SECRET):
            resp = self.client.post(
                self.URL, data=_update('/help', 11), content_type='application/json',
                HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=WEBHOOK_SECRET,
            )
            self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(self.replies()), 2)

    def test_duplicate_update_processed_once(self):
        self.assertEqual(self.send('/help', update_id=9).status_code, 200)
        self.assertEqual(self.send('/help', update_id=9).status_code, 200)
        self.assertEqual(len(self.replies()), 1)

    def test_failed_update_is_not_retried(self):
        with patch.object(Dispatcher, 'feed_update', side_effect=RuntimeError('boom')) as feed, \
                self.assertLogs('telegram_bot.views', level='ERROR'):
            self.send('/start', update_id=5)
            self.assertEqual(self.send('/start', update_id=5).status_code, 200)
        self.assertEqual(feed.call_count, 1)

    def test_secret_compared_via_compare_digest(self):
        with patch('telegram_bot.views.hmac.compare_digest', return_value=False) as cmp:
            resp = self._raw(_update('/start'))
        self.assertEqual(resp.status_code, 403)
        cmp.assert_called_once()


class RunBotModesTest(TestCase):
    def setUp(self):
        super().setUp()
        self.profile = mute_bot_profile(self)

    SECRET32 = 'a1B2_c3-' * 4
    URL_OK = 'https://site.test/api/v1/telegram/webhook/'

    def _cfg(self, **kw):
        base = dict(TELEGRAM_BOT_TOKEN=BOT_TOKEN, TELEGRAM_UPDATES_MODE='webhook',
                    TELEGRAM_WEBHOOK_SECRET=self.SECRET32, SITE_URL='https://site.test')
        base.update(kw)
        return self.settings(**base)

    def test_webhook_mode_sets_webhook_and_exits(self):
        out = StringIO()
        with self._cfg(), \
                patch.object(Bot, 'set_webhook') as set_webhook, \
                patch.object(Bot, 'get_webhook_info', return_value=SimpleNamespace(url=self.URL_OK)), \
                patch.object(Bot, 'delete_webhook') as delete_webhook, \
                patch.object(Bot, 'set_my_commands') as set_my_commands, \
                patch.object(Dispatcher, 'start_polling') as start_polling:
            call_command('run_bot', stdout=out)
        set_webhook.assert_awaited_once_with(self.URL_OK, secret_token=self.SECRET32, drop_pending_updates=False)
        delete_webhook.assert_not_called()
        start_polling.assert_not_called()
        set_my_commands.assert_awaited_once()
        self.assertIn(f'Webhook installed: {self.URL_OK}', out.getvalue())

    def test_webhook_mode_without_secret_fails_and_does_not_touch_webhook(self):
        with self._cfg(TELEGRAM_WEBHOOK_SECRET=''), patch.object(Bot, 'set_webhook') as set_webhook:
            with self.assertRaisesMessage(CommandError, 'TELEGRAM_WEBHOOK_SECRET'):
                call_command('run_bot')
        set_webhook.assert_not_called()

    def test_webhook_mode_with_http_site_url_fails(self):
        with self._cfg(SITE_URL='http://site.test'), patch.object(Bot, 'set_webhook') as set_webhook:
            with self.assertRaisesMessage(CommandError, 'https://'):
                call_command('run_bot')
        set_webhook.assert_not_called()

    def test_webhook_mode_with_short_secret_fails(self):
        with self._cfg(TELEGRAM_WEBHOOK_SECRET='short-secret'), patch.object(Bot, 'set_webhook') as set_webhook:
            with self.assertRaisesMessage(CommandError, '32-256'):
                call_command('run_bot')
        set_webhook.assert_not_called()

    def test_unknown_mode_fails(self):
        with self._cfg(TELEGRAM_UPDATES_MODE='sockets'), patch('asyncio.run') as run:
            with self.assertRaisesMessage(CommandError, 'TELEGRAM_UPDATES_MODE'):
                call_command('run_bot')
        run.assert_not_called()

    def test_polling_mode_runs_polling_not_set_webhook(self):
        with self._cfg(TELEGRAM_UPDATES_MODE='polling'), patch('asyncio.run', side_effect=lambda coro: coro.close()) as run, \
                patch.object(Bot, 'set_webhook') as set_webhook:
            call_command('run_bot', stdout=StringIO())
        run.assert_called_once()
        set_webhook.assert_not_called()


# ─── Bot texts in the admin (5.4) ─────────────────────────────────────────────

class BotTextRegistryTest(TestCase):
    def test_data_migration_filled_every_registry_key(self):
        from .models import BotText
        from .text_registry import REGISTRY
        self.assertEqual(set(BotText.objects.values_list('key', flat=True)), set(REGISTRY))

    def test_defaults_are_valid_for_their_own_rules(self):
        from .text_registry import REGISTRY
        from .texts import validate_text
        for key, definition in REGISTRY.items():
            with self.subTest(key=key):
                self.assertEqual(validate_text(key, definition.default), [])

    def test_reminder_keys_have_required_placeholders(self):
        from .text_registry import REGISTRY
        self.assertEqual(REGISTRY['listing_expiring'].placeholders, ('title', 'days', 'renew_url'))
        self.assertIn('renew_url', REGISTRY['listing_expires_today'].placeholders)
        self.assertIn('renew_url', REGISTRY['listing_expired'].placeholders)


class BotTextValidationTest(TestCase):
    def _errors(self, key, text):
        from .texts import validate_text
        return validate_text(key, text)

    def test_unknown_placeholder_rejected(self):
        [err] = self._errors('start', 'Привіт, {name}')
        self.assertIn('{name}', err)

    def test_attribute_access_in_placeholder_rejected(self):
        self.assertEqual(len(self._errors('latest_item', '{title.__class__}')), 1)

    def test_format_spec_rejected(self):
        self.assertEqual(len(self._errors('latest_item', '{title!r}')), 1)

    def test_script_tag_rejected(self):
        errors = self._errors('start', 'Привіт <script>alert(1)</script>')
        self.assertTrue(errors)
        self.assertIn('<script>', errors[0])

    def test_unclosed_tag_rejected(self):
        [err] = self._errors('start', 'Привіт <b>друже')
        self.assertIn('не закрыт тег', err)

    def test_bare_ampersand_and_angle_bracket_rejected(self):
        self.assertEqual(len(self._errors('start', 'Tom & Jerry')), 1)
        self.assertEqual(len(self._errors('start', '2 < 3')), 1)

    def test_escaped_entities_and_allowed_tags_accepted(self):
        self.assertEqual(self._errors('start', '<b>Tom</b> &amp; <i>Jerry</i> <a href="https://x.test">s</a>'), [])

    def test_plain_text_rejects_tags(self):
        self.assertEqual(len(self._errors('btn_view', '<b>Дивитись</b>')), 1)

    def test_model_clean_raises_validation_error(self):
        from django.core.exceptions import ValidationError

        from .models import BotText
        with self.assertRaises(ValidationError) as ctx:
            BotText(key='start', text='<script>').full_clean(exclude=['updated_at'], validate_unique=False)
        self.assertIn('text', ctx.exception.message_dict)


class BotTextRuntimeTest(BotRuntimeTestCase):
    def _set(self, key, text):
        from .models import BotText
        BotText.objects.update_or_create(key=key, defaults={'text': text})

    def test_edit_applies_without_restart(self):
        self.send('/start', update_id=1)  # warms up the cache
        self._set('start', 'Новий <b>привіт</b>')
        self.send('/start', update_id=2)
        self.assertTrue(self.replies()[-1].startswith('Новий <b>привіт</b>\n'), self.replies()[-1])

    @override_settings(C2C_ENABLED=False, LOTS_ENABLED=False, SERVICES_ENABLED=False)  # /help without the optional parts
    def test_missing_key_falls_back_to_default_with_warning(self):
        from .models import BotText
        from .text_registry import REGISTRY
        BotText.objects.filter(key='help').delete()
        with self.assertLogs('telegram_bot.texts', 'WARNING') as logs:
            self.send('/help')
        self.assertEqual(self.replies(), [REGISTRY['help'].default])
        self.assertIn('help', logs.output[0])

    def test_stored_text_with_bad_placeholder_falls_back_to_default(self):
        from .text_registry import REGISTRY
        from .texts import get_text
        self._set('latest_item', '{zzz}')
        with self.assertLogs('telegram_bot.texts', 'WARNING'):
            text = get_text('latest_item', title='T', price=1, currency='USD', status='S')
        self.assertEqual(text, REGISTRY['latest_item'].default.format(title='T', price=1, currency='USD', status='S'))

    def test_latest_uses_edited_card_template_and_escapes_values(self):
        from tests.factories import make_listing, make_user, make_vehicle
        self._set('latest_item', '<i>{title}</i> / {price}')
        with patch('telegram_bot.tasks.publish_to_channel.delay'):
            make_listing(make_vehicle(make='<b>X'), make_user())
        self.send('/latest')
        [text] = self.replies()
        self.assertTrue(text.startswith('<i>&lt;b&gt;X '), text)

    def test_latest_button_text_from_bottext(self):
        from tests.factories import make_listing, make_user, make_vehicle
        self._set('btn_view', 'Дивитись')
        with patch('telegram_bot.tasks.publish_to_channel.delay'):
            make_listing(make_vehicle(), make_user())
        self.send('/latest')
        [msg] = self.messages()
        self.assertTrue(msg.reply_markup.inline_keyboard[0][0].text.startswith('Дивитись: '))

    def test_empty_latest_text_from_bottext(self):
        self._set('latest_empty', 'Порожньо')
        self.send('/latest')
        self.assertEqual(self.replies(), ['Порожньо'])

    def test_help_sent_with_html_parse_mode(self):
        self.send('/help')
        self.assertEqual(self.messages()[0].parse_mode, 'HTML')


class BotTextAdminTest(TestCase):
    def setUp(self):
        from tests.factories import make_user
        cache.clear()
        self.admin = make_user(is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)

    def _change_url(self, key):
        from django.urls import reverse

        from .models import BotText
        return reverse('admin:telegram_bot_bottext_change', args=[BotText.objects.get(key=key).pk])

    def test_save_with_unknown_placeholder_shows_error_and_does_not_save(self):
        from .models import BotText
        from .text_registry import REGISTRY
        r = self.client.post(self._change_url('start'), {'text': 'Привіт {unknown}'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '{unknown}')
        self.assertEqual(BotText.objects.get(key='start').text, REGISTRY['start'].default)

    def test_save_with_script_tag_shows_error(self):
        from .models import BotText
        r = self.client.post(self._change_url('start'), {'text': '<script>x</script>'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '&lt;script&gt;')
        self.assertNotEqual(BotText.objects.get(key='start').text, '<script>x</script>')

    def test_valid_save_updates_and_invalidates_cache(self):
        from .texts import get_text
        self.assertIn('AUTOforYOU', get_text('start'))  # cache warmed up
        r = self.client.post(self._change_url('start'), {'text': 'Інший <b>текст</b>'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(get_text('start'), 'Інший <b>текст</b>')

    def test_key_is_readonly_on_change_form(self):
        r = self.client.get(self._change_url('start'))
        self.assertNotContains(r, 'name="key"')

    def test_placeholder_hint_lists_allowed(self):
        from .admin import BotTextAdmin
        from .models import BotText
        hint = BotTextAdmin(BotText, None).allowed_placeholders(BotText.objects.get(key='latest_item'))
        self.assertIn('{title}', hint)
        self.assertIn('{status}', hint)


class TelegramLinkTokenAdminTest(TestCase):
    def setUp(self):
        from tests.factories import make_user
        self.admin = make_user(is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.token = TelegramLinkToken.issue(
            user=self.admin, expires_at=timezone.now() + timedelta(minutes=10))

    def test_changelist_shows_neither_token_nor_hash(self):
        from django.urls import reverse
        r = self.client.get(reverse('admin:telegram_bot_telegramlinktoken_changelist'))
        self.assertContains(r, self.admin.email)
        self.assertNotContains(r, self.token.raw_token)
        self.assertNotContains(r, self.token.token_hash)

    def test_change_form_is_readonly_and_hides_token(self):
        from django.urls import reverse
        r = self.client.get(reverse('admin:telegram_bot_telegramlinktoken_change', args=[self.token.pk]))
        self.assertNotContains(r, self.token.raw_token)
        self.assertNotContains(r, self.token.token_hash)
        for field in ('used', 'expires_at_0', 'user', 'token'):
            self.assertNotContains(r, f'name="{field}"')

    def test_add_forbidden(self):
        from django.urls import reverse
        self.assertEqual(self.client.get(reverse('admin:telegram_bot_telegramlinktoken_add')).status_code, 403)


# ─── /unlink, command menu, link URL ───────────────────────────────────

class BotUnlinkCommandTest(BotRuntimeTestCase):
    def test_linked_user_unlinked_and_tokens_revoked(self):
        from tests.factories import make_user

        from .text_registry import REGISTRY
        user = make_user(telegram_id=TG_USER_ID)
        token = TelegramLinkToken.issue(user=user, expires_at=timezone.now() + timedelta(minutes=10))
        self.send('/unlink')
        user.refresh_from_db()
        token.refresh_from_db()
        self.assertIsNone(user.telegram_id)
        self.assertTrue(token.used)
        self.assertEqual(self.replies(), [REGISTRY['unlink_ok'].default])

    def test_not_linked_gets_not_linked_reply_and_other_users_untouched(self):
        from tests.factories import make_user

        from .text_registry import REGISTRY
        other = make_user(telegram_id=TG_USER_ID + 1)
        self.send('/unlink')
        other.refresh_from_db()
        self.assertEqual(other.telegram_id, TG_USER_ID + 1)
        self.assertEqual(self.replies(), [REGISTRY['unlink_not_linked'].default])

    def test_second_link_token_makes_first_stale(self):
        """23-D93: after issuing a new token, linking by the old one gives «посилання застаріло»."""
        from tests.factories import make_user
        cache.clear()
        user = make_user()
        client = APIClient()
        client.force_authenticate(user)
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN, TELEGRAM_BOT_USERNAME=BOT_NAME):
            first = client.post(LINK_URL).data['token']
            client.post(LINK_URL)
        self.send(f'/start link_{first}')
        user.refresh_from_db()
        self.assertIsNone(user.telegram_id)
        self.assertIn('застаріло', self.replies()[0])


class SetBotCommandsTest(TestCase):
    def setUp(self):
        super().setUp()
        self.profile = mute_bot_profile(self)

    def test_empty_chat_says_what_the_bot_does(self):
        from .bot_commands import install_bot_commands
        with patch.object(Bot, 'set_my_commands'):
            async_to_sync(install_bot_commands)(Bot(token=BOT_TOKEN))
        description, about = (mock.await_args.args[0] for mock in self.profile)
        self.assertIn('щоб почати', description)
        self.assertIn('AUTOforYOU', about)

    def test_texts_longer_than_telegram_allows_are_refused(self):
        from .texts import validate_text
        for key, limit in (('bot_description', 512), ('bot_about', 120)):
            self.assertEqual(validate_text(key, 'я' * limit), [])
            self.assertTrue(validate_text(key, 'я' * (limit + 1)))

    def test_command_sets_the_base_commands(self):
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN, C2C_ENABLED=False, LOTS_ENABLED=False, SERVICES_ENABLED=False), \
                patch.object(Bot, 'set_my_commands') as setter:
            call_command('set_bot_commands', stdout=StringIO())
        [commands] = setter.await_args.args
        self.assertEqual([(c.command, c.description) for c in commands],
                         [('start', 'Головне меню'), ('help', 'Список команд'), ('prigon', 'Заявка на пригін авто'),
                          ('latest', 'Останні оголошення'), ('unlink', "Відв'язати акаунт")])

    def test_partner_ads_commands_need_open_posting(self):
        from .bot_commands import install_bot_commands
        for is_open in (True, False):
            with self.subTest(is_open), \
                    self.settings(C2C_PUBLIC_POSTING_ENABLED=is_open, LOTS_ENABLED=False, SERVICES_ENABLED=False), \
                    patch.object(Bot, 'set_my_commands') as setter:
                async_to_sync(install_bot_commands)(Bot(token=BOT_TOKEN))
            names = [c.command for c in setter.await_args.args[0]]
            self.assertEqual(names[5:], ['find', *(['sell', 'myads', 'searches'] if is_open else [])])

    def test_descriptions_come_from_bottext(self):
        from .bot_commands import install_bot_commands
        from .models import BotText
        BotText.objects.filter(key='cmd_help').update(text='Допомога')
        cache.clear()
        with patch.object(Bot, 'set_my_commands') as setter:
            async_to_sync(install_bot_commands)(Bot(token=BOT_TOKEN))
        [commands] = setter.await_args.args
        self.assertEqual(commands[1].description, 'Допомога')

    def test_without_token_fails(self):
        with self.settings(TELEGRAM_BOT_TOKEN=''), patch.object(Bot, 'set_my_commands') as setter:
            with self.assertRaisesMessage(CommandError, 'TELEGRAM_BOT_TOKEN'):
                call_command('set_bot_commands')
        setter.assert_not_called()

    def test_run_bot_survives_menu_failure(self):
        from aiogram.exceptions import TelegramNetworkError
        err = TelegramNetworkError(method=SendMessage(chat_id=1, text='x'), message='boom')
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN), patch.object(Bot, 'delete_webhook'), \
                patch.object(Bot, 'set_my_commands', side_effect=err), \
                patch.object(Dispatcher, 'start_polling', autospec=True) as start_polling:
            async_to_sync(RunBotCommand._run)()
        start_polling.assert_awaited_once()


class SetWebhookCommandTest(TestCase):
    SECRET32 = 'a1B2_c3-' * 4

    def _cfg(self, **kw):
        base = dict(TELEGRAM_BOT_TOKEN=BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET=self.SECRET32, SITE_URL='https://site.test')
        base.update(kw)
        return self.settings(**base)

    def test_without_secret_fails_and_bot_api_not_called(self):
        with self._cfg(TELEGRAM_WEBHOOK_SECRET=''), patch.object(Bot, 'set_webhook') as set_webhook:
            with self.assertRaisesMessage(CommandError, 'TELEGRAM_WEBHOOK_SECRET'):
                call_command('set_webhook')
        set_webhook.assert_not_called()

    def test_default_url_from_site_url(self):
        out = StringIO()
        url = 'https://site.test/api/v1/telegram/webhook/'
        with self._cfg(), patch.object(Bot, 'set_webhook') as set_webhook, \
                patch.object(Bot, 'get_webhook_info', return_value=SimpleNamespace(url=url)):
            call_command('set_webhook', stdout=out)
        set_webhook.assert_awaited_once_with(url, secret_token=self.SECRET32, drop_pending_updates=False)
        self.assertIn(url, out.getvalue())

    def test_explicit_https_url_overrides_site_url(self):
        url = 'https://other.test/hook/'
        with self._cfg(SITE_URL='http://localhost'), patch.object(Bot, 'set_webhook') as set_webhook, \
                patch.object(Bot, 'get_webhook_info', return_value=SimpleNamespace(url=url)):
            call_command('set_webhook', url, stdout=StringIO())
        set_webhook.assert_awaited_once_with(url, secret_token=self.SECRET32, drop_pending_updates=False)

    def test_http_url_fails(self):
        with self._cfg(), patch.object(Bot, 'set_webhook') as set_webhook:
            with self.assertRaisesMessage(CommandError, 'https://'):
                call_command('set_webhook', 'http://site.test/hook/')
        set_webhook.assert_not_called()

    def test_http_site_url_fails(self):
        with self._cfg(SITE_URL='http://site.test'), patch.object(Bot, 'set_webhook') as set_webhook:
            with self.assertRaisesMessage(CommandError, 'SITE_URL'):
                call_command('set_webhook')
        set_webhook.assert_not_called()

    def test_delete_option_is_gone(self):
        with self._cfg(), self.assertRaises(CommandError):
            call_command('set_webhook', '--delete')


class UnsetWebhookCommandTest(TestCase):
    def _run(self, *args):
        info = SimpleNamespace(url='')
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN), patch.object(Bot, 'get_webhook_info', return_value=info), \
                patch.object(Bot, 'delete_webhook') as delete_webhook:
            call_command('unset_webhook', *args, stdout=StringIO())
        return delete_webhook

    def test_keeps_pending_updates_by_default(self):
        self._run().assert_awaited_once_with(drop_pending_updates=False)

    def test_drop_pending_flag(self):
        self._run('--drop-pending').assert_awaited_once_with(drop_pending_updates=True)


# ─── send_notification: blocked bot ──────────────────────────────────

class SendNotificationBlockedTest(TestCase):
    def setUp(self):
        from tests.factories import make_user
        self.user = make_user(telegram_id=424242)
        self.token = TelegramLinkToken.issue(
            user=self.user, expires_at=timezone.now() + timedelta(minutes=10))

    def _send(self, exc):
        from integrations.tasks import send_notification
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN), \
                patch.object(Bot, 'send_message', new_callable=AsyncMock, side_effect=exc):
            return send_notification(self.user.pk, 'Hello')

    def test_forbidden_unlinks_and_returns_blocked(self):
        from aiogram.exceptions import TelegramForbiddenError
        result = self._send(TelegramForbiddenError(method=SendMessage(chat_id=1, text='x'),
                                                   message='Forbidden: bot was blocked by the user'))
        self.assertEqual(result, {'sent': False, 'reason': 'blocked'})
        self.user.refresh_from_db()
        self.token.refresh_from_db()
        self.assertIsNone(self.user.telegram_id)
        self.assertTrue(self.token.used)

    def _blocked(self, times=1):
        from aiogram.exceptions import TelegramForbiddenError
        for _ in range(times):
            self._send(TelegramForbiddenError(method=SendMessage(chat_id=1, text='x'),
                                              message='Forbidden: bot was blocked by the user'))

    @override_settings(SITE_URL='https://site.test')
    def test_the_owner_of_a_confirmed_email_is_told_once(self):
        self.user.verified_phone, self.user.phone_verified_at = '+380671234567', timezone.now()
        self.user.save(update_fields=['verified_phone', 'phone_verified_at'])
        with patch('users.emails.send_email', return_value={'queued': True}) as send:
            self._blocked(times=2)
        send.assert_called_once()
        address, subject, body = send.call_args.args
        self.assertEqual((address, subject), (self.user.email, 'AUTOforYOU: Telegram відв\'язано'))
        for words in ('бот заблокований', 'більше не показується', 'https://site.test/me/telegram'):
            self.assertIn(words, body)
        self.assertNotIn('Якщо це були не ви', body)

    @override_settings(SITE_URL='https://site.test')
    def test_no_phone_no_word_about_the_phone(self):
        with patch('users.emails.send_email', return_value={'queued': True}) as send:
            self._blocked()
        self.assertNotIn('телефон', send.call_args.args[2])

    @override_settings(SITE_URL='https://site.test')
    def test_an_unconfirmed_email_gets_nothing(self):
        self.user.is_email_verified = False
        self.user.save(update_fields=['is_email_verified'])
        with patch('users.emails.send_email') as send:
            self._blocked()
        send.assert_not_called()

    def test_bad_request_is_not_retried_and_keeps_binding(self):
        from aiogram.exceptions import TelegramBadRequest
        result = self._send(TelegramBadRequest(method=SendMessage(chat_id=1, text='x'),
                                               message='Bad Request: chat not found'))
        self.assertEqual(result, {'sent': False, 'reason': 'TelegramBadRequest'})
        self.user.refresh_from_db()
        self.token.refresh_from_db()
        self.assertEqual(self.user.telegram_id, 424242)
        self.assertFalse(self.token.used)


class SendNotificationRetryTest(TestCase):
    """F10 (5.5): a network failure and flood control are retried; the final failure goes to FailedTask."""

    TG_ID = 777123456

    def setUp(self):
        from tests.factories import make_user
        self.user = make_user(telegram_id=self.TG_ID)

    def _apply(self, exc, retries=0):
        from integrations.tasks import send_notification
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN, TELEGRAM_MODE='auto'), \
                patch.object(Bot, 'send_message', new_callable=AsyncMock, side_effect=exc):
            return send_notification.apply(args=(self.user.pk, 'приватний текст'), retries=retries, throw=False)

    def test_task_uses_resilient_base_and_keeps_name(self):
        from core.tasks import ResilientTask
        from integrations.tasks import send_notification
        self.assertIsInstance(send_notification, ResilientTask)
        self.assertEqual(send_notification.name, 'integrations.tasks.send_notification')

    def test_network_error_goes_to_retry_not_sent_false(self):
        from aiogram.exceptions import TelegramNetworkError
        from celery.exceptions import Retry
        exc = TelegramNetworkError(method=SendMessage(chat_id=1, text='x'), message='boom')
        with patch('core.tasks.ResilientTask.retry', side_effect=Retry('again')) as retry:
            result = self._apply(exc)
        retry.assert_called_once()
        self.assertIsInstance(retry.call_args.kwargs['exc'], ConnectionError)
        self.assertEqual(result.state, 'RETRY')

    def test_retry_after_calls_retry_with_countdown(self):
        from aiogram.exceptions import TelegramRetryAfter
        from celery.exceptions import Retry
        exc = TelegramRetryAfter(method=SendMessage(chat_id=1, text='x'), message='flood', retry_after=5)
        with patch('core.tasks.ResilientTask.retry', side_effect=Retry('again')) as retry:
            result = self._apply(exc)
        retry.assert_called_once()
        self.assertEqual(retry.call_args.kwargs['countdown'], 6)
        self.assertIsInstance(retry.call_args.kwargs['exc'], ConnectionError)
        self.assertEqual(result.state, 'RETRY')

    def _assert_record_clean(self, rec):
        blob = ' '.join([str(rec.args), str(rec.kwargs), rec.error])
        self.assertNotIn('приватний', blob)
        self.assertNotIn(str(self.TG_ID), blob)

    def test_exhausted_network_retries_create_failed_task_and_health_error(self):
        from aiogram.exceptions import TelegramNetworkError

        from integrations.models import IntegrationHealth
        from task_ledger.models import FailedTask
        exc = TelegramNetworkError(method=SendMessage(chat_id=self.TG_ID, text='приватний текст'),
                                   message=f'boom {self.TG_ID} приватний текст')
        with patch('task_ledger.signals.capture_message'):
            result = self._apply(exc, retries=3)  # RESILIENT_TASK_MAX_RETRIES=3: last attempt
        self.assertTrue(result.failed())
        rec = FailedTask.objects.get()
        self.assertEqual((rec.task_name, rec.exception_class),
                         ('integrations.tasks.send_notification', 'ConnectionError'))
        self._assert_record_clean(rec)
        self.assertIsNotNone(IntegrationHealth.objects.get(provider_key='telegram').last_error_at)

    def test_exhausted_retry_after_creates_failed_task_and_health_error(self):
        from aiogram.exceptions import TelegramRetryAfter

        from integrations.models import IntegrationHealth
        from task_ledger.models import FailedTask
        exc = TelegramRetryAfter(method=SendMessage(chat_id=self.TG_ID, text='приватний текст'),
                                 message=f'flood {self.TG_ID} приватний текст', retry_after=5)
        with patch('task_ledger.signals.capture_message'):
            result = self._apply(exc, retries=3)
        self.assertTrue(result.failed())
        rec = FailedTask.objects.get()
        self.assertEqual((rec.task_name, rec.exception_class),
                         ('integrations.tasks.send_notification', 'ConnectionError'))
        self.assertEqual(rec.error, 'TelegramRetryAfter')
        self._assert_record_clean(rec)
        self.assertIsNotNone(IntegrationHealth.objects.get(provider_key='telegram').last_error_at)

    def test_final_exception_has_no_context_with_pii(self):
        from aiogram.exceptions import TelegramRetryAfter
        exc = TelegramRetryAfter(method=SendMessage(chat_id=self.TG_ID, text='x'),
                                 message=f'flood {self.TG_ID}', retry_after=5)
        with patch('task_ledger.signals.capture_message'):
            result = self._apply(exc, retries=3)
        final = result.result
        self.assertIsNone(final.__context__)
        self.assertNotIn(str(self.TG_ID), repr(final.args))

    def test_retry_after_countdown_is_capped(self):
        from aiogram.exceptions import TelegramRetryAfter
        from celery.exceptions import Retry
        exc = TelegramRetryAfter(method=SendMessage(chat_id=1, text='x'), message='flood', retry_after=86400)
        with patch('core.tasks.ResilientTask.retry', side_effect=Retry('again')) as retry:
            self._apply(exc)
        self.assertEqual(retry.call_args.kwargs['countdown'], 600)

    def test_logs_have_no_telegram_id_or_text_on_final_attempt(self):
        from aiogram.exceptions import TelegramRetryAfter
        exc = TelegramRetryAfter(method=SendMessage(chat_id=self.TG_ID, text='приватний текст'),
                                 message=f'flood {self.TG_ID} приватний текст', retry_after=5)
        with patch('task_ledger.signals.capture_message'), self.assertLogs('', 'DEBUG') as logs:
            self._apply(exc, retries=3)
        out = '\n'.join(logs.output)
        self.assertIn('flood control', out)  # logs actually collected
        self.assertNotIn(str(self.TG_ID), out)
        self.assertNotIn('приватний', out)

    def test_retry_schedule_attributes(self):
        from integrations.tasks import send_notification
        self.assertEqual(send_notification.retry_backoff, 60)
        self.assertEqual(send_notification.retry_backoff_max, 900)
        self.assertEqual(send_notification.max_retries, 3)

    def test_telegram_server_error_is_retried_as_network(self):
        from aiogram.exceptions import TelegramServerError
        from celery.exceptions import Retry
        exc = TelegramServerError(method=SendMessage(chat_id=1, text='x'), message='Bad Gateway')
        with patch('core.tasks.ResilientTask.retry', side_effect=Retry('again')) as retry:
            result = self._apply(exc)
        retry.assert_called_once()
        self.assertIsInstance(retry.call_args.kwargs['exc'], ConnectionError)
        self.assertEqual(result.state, 'RETRY')

    def test_not_configured_returns_reason_without_retry(self):
        from integrations.tasks import send_notification
        with self.settings(TELEGRAM_BOT_TOKEN='', TELEGRAM_MODE='auto'), \
                patch('core.tasks.ResilientTask.retry') as retry:
            result = send_notification.apply(args=(self.user.pk, 'x'), throw=False)
        self.assertEqual(result.get(), {'sent': False, 'reason': 'not_configured'})
        retry.assert_not_called()


# ─── Channel posts take texts from BotText ────────────────────────────────────

class ChannelTextsFromBotTextTest(TestCase):
    def test_express_prefix_button_and_card_from_bottext(self):
        from telegram_bot.channel import request_publish
        from telegram_bot.provider import SendResult
        from tests.factories import make_listing, make_user, make_vehicle

        from .models import BotText
        BotText.objects.filter(key='channel_express_prefix').update(text='<b>СРОЧНО</b>\n')
        BotText.objects.filter(key='btn_view_listing').update(text='Відкрити')
        BotText.objects.filter(key='channel_listing').update(text='{title} за {price} {currency} {url}')
        cache.clear()
        listing = make_listing(make_vehicle(make='A&B'), make_user(), is_express_buyout=True)
        calls = []
        provider = SimpleNamespace(
            send_message=lambda chat_id, text, **kw: calls.append((text, kw)) or SendResult(ok=True, message_id=1),
            send_photo=lambda *a, **kw: SendResult(ok=False),
            resolution=lambda: SimpleNamespace(mode='real'),
        )
        with self.settings(TELEGRAM_MODE='demo', TELEGRAM_B2B_CHANNEL_ID='@b2b'), \
                patch('telegram_bot.provider.get_telegram_provider', return_value=provider), \
                self.captureOnCommitCallbacks(execute=True):
            request_publish(listing)
        [(text, kw)] = calls
        self.assertTrue(text.startswith('<b>СРОЧНО</b>\nA&amp;B '), text)
        self.assertEqual(kw['buttons'][0]['text'], 'Відкрити')


# ─── Review 5.4: attributes, service constructs, entities, lengths ──────────────

class BotTextHardenedValidationTest(TestCase):
    def _errors(self, text, key='start'):
        from .texts import validate_text
        return validate_text(key, text)

    def test_dangerous_or_unsupported_markup_rejected(self):
        bad = {
            'javascript href': '<a href="javascript:alert(1)">x</a>',
            'tg href': '<a href="tg://user?id=1">x</a>',
            'http href': '<a href="http://x.test">x</a>',
            'unquoted tg href': '<a href=tg://x>x</a>',
            'onclick on b': '<b onclick="x">x</b>',
            'placeholder in href': '<a href="{title}">x</a>',
            'href without value': '<a href>x</a>',
            'a without href attr but with id': '<a id="1">x</a>',
            'class on a': '<a href="https://x.test" class="y">x</a>',
            'bad class on code': '<code class="evil">x</code>',
            'style on pre': '<pre style="x">x</pre>',
            'nested a': '<a href="https://x.test">1<a href="https://y.test">2</a></a>',
            'comment': 'a <!-- x --> b',
            'doctype': '<!DOCTYPE x>',
            'pi': '<?pi x>',
            'cdata': '<![CDATA[x]]>',
            'nbsp entity': 'a&nbsp;b',
            'zero charref': 'a&#0;b',
            'surrogate charref': 'a&#xD800;b',
            'huge charref': 'a&#1114112;b',
        }
        for name, text in bad.items():
            with self.subTest(name):
                self.assertTrue(self._errors(text, 'latest_item' if 'title' in text else 'start'), text)

    def test_literal_https_link_and_language_class_accepted(self):
        self.assertEqual(self._errors('<a href="https://x.test/p?a=1">x</a> <code class="language-python">1</code>'), [])

    def test_allowed_entities_accepted(self):
        self.assertEqual(self._errors('&lt; &gt; &amp; &quot; &#169; &#x41;'), [])

    def test_command_description_length(self):
        self.assertEqual(len(self._errors('x' * 257, 'cmd_help')), 1)
        self.assertEqual(len(self._errors('ab', 'cmd_help')), 1)
        self.assertEqual(self._errors('x' * 256, 'cmd_help'), [])

    def test_button_text_length(self):
        self.assertEqual(len(self._errors('x' * 65, 'btn_view')), 1)
        self.assertEqual(self._errors('x' * 64, 'btn_view'), [])


class UnlinkRaceAndUsernameTest(TestCase):
    def test_blocked_old_id_does_not_unlink_new_binding(self):
        from tests.factories import make_user

        from .models import unlink_telegram
        user = make_user(telegram_id=2002)
        token = TelegramLinkToken.issue(user=user, expires_at=timezone.now() + timedelta(minutes=10))
        self.assertFalse(unlink_telegram(user.pk, only_telegram_id=1001))  # old id, the link is already new
        user.refresh_from_db()
        token.refresh_from_db()
        self.assertEqual(user.telegram_id, 2002)
        self.assertFalse(token.used)

    def test_blocked_current_id_unlinks(self):
        from tests.factories import make_user

        from .models import unlink_telegram
        user = make_user(telegram_id=1001)
        self.assertTrue(unlink_telegram(user.pk, only_telegram_id=1001))
        user.refresh_from_db()
        self.assertIsNone(user.telegram_id)

    def test_invalid_bot_username_means_not_configured(self):
        from tests.factories import make_user
        cache.clear()
        user = make_user()
        client = APIClient()
        client.force_authenticate(user)
        for name in ('ab', 'bad name', 'x' * 33, 'bot/../x'):
            with self.subTest(name), self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN, TELEGRAM_BOT_USERNAME=name):
                self.assertFalse(client.post(LINK_URL).data['configured'])
        self.assertFalse(TelegramLinkToken.objects.filter(user=user).exists())


class MigrationDefaultsFrozenTest(SimpleTestCase):
    def test_migration_does_not_import_live_registry(self):
        import importlib
        import inspect
        mod = importlib.import_module('telegram_bot.migrations.0003_bottext_defaults')
        self.assertNotIn('REGISTRY', inspect.getsource(mod))
        self.assertIn('start', mod.DEFAULTS)


class BotNoClosedSectionLinksTest(BotRuntimeTestCase):
    """10.29: with the flags off, the bot does not lead to closed sections of the site."""

    CLOSED_PATHS = ('/ua', '/local', '/listings', '/b2b', '/dealers', '/vin-check')

    def _all_urls(self) -> list[str]:
        urls = []
        for m in self.messages():
            urls += [m.text or '']
            markup = m.reply_markup
            if isinstance(markup, InlineKeyboardMarkup):
                urls += [b.url or '' for row in markup.inline_keyboard for b in row]
        return urls

    def test_commands_have_no_links_to_closed_sections(self):
        seller = User.objects.create_user(email='closed@test.com', password='pass')
        from listings.models import Listing
        from vehicles.models import Vehicle
        v = Vehicle.objects.create(
            vin='1HGCM82633A000999', make='Honda', model='Civic', year=2019,
            engine_cc=1500, fuel_type='petrol', mileage_km=30000,
        )
        Listing.objects.create(vehicle=v, seller=seller, price='12000.00', channel='retail', status='in_stock')
        with self.settings(LOTS_ENABLED=False, C2C_ENABLED=False, B2B_ENABLED=False, DEALERS_ENABLED=False):
            for i, cmd in enumerate(('/start', '/help', '/latest', '/unlink'), start=1):
                self.send(cmd, update_id=i)
        blob = '\n'.join(self._all_urls())
        self.assertEqual(len(self.messages()), 5)  # /start is a greeting and the menu
        for path in self.CLOSED_PATHS:
            self.assertNotIn(path, blob)

    def test_default_texts_have_no_links_to_closed_sections(self):
        from .text_registry import REGISTRY
        for key, definition in REGISTRY.items():
            for path in self.CLOSED_PATHS:
                self.assertNotIn(path, definition.default, f'{key} leads to {path}')
