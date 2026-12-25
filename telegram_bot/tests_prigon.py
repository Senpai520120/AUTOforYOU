"""9.42: `/prigon` in the bot creates an import lead. No network."""
import json
from datetime import timedelta
from unittest import mock

from aiogram.types import ReplyKeyboardMarkup
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from leads.models import Lead
from leads.services import PARTNER_CONSENT_TEMPLATE, PartnerChanged, create_lead
from site_settings.models import SiteSettings
from tests.factories import make_user
from users.models import ConsentRecord, CustomUser
from users.services import anonymize_user

from . import prigon_state
from .models import BotText, TelegramLinkToken, unlink_telegram
from .tests import BOT_TOKEN, WEBHOOK_SECRET, BotRuntimeTestCase

TG = 555000111
PARTNER = 'ФОП Партнер'
PHONE = '380671234567'
REQUEST = 'Toyota Camry, до 15000 $, за два місяці'


def set_partner(name: str) -> None:
    site = SiteSettings.load()
    site.partner_name = name
    site.save()


class PrigonCase(BotRuntimeTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        set_partner(PARTNER)
        self.updates = 0
        patcher = mock.patch('aiogram.client.session.aiohttp.ssl.create_default_context')
        patcher.start()
        self.addCleanup(patcher.stop)

    def push(self, chat_type='private', **update) -> str:
        self.updates += 1
        chat = {'id': TG, 'type': chat_type}
        sender = {'id': TG, 'is_bot': False, 'first_name': 'Іван\n', 'last_name': 'Тест'}
        message = {'message_id': self.updates, 'date': 1_700_000_000, 'chat': chat}
        if 'press' in update:
            body = {'callback_query': {'id': '1', 'from': sender, 'chat_instance': '1', 'data': update['press'],
                                       'message': {**message, 'text': 'x'}}}
        else:
            body = {'message': {**message, 'from': sender, **update}}
        self.sent.clear()
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET=WEBHOOK_SECRET,
                           SITE_URL='https://site.test'), self.assertNoLogs('telegram_bot.views', 'ERROR'):
            self.client.post(self.URL, data=json.dumps({'update_id': self.updates, **body}),
                             content_type='application/json', HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=WEBHOOK_SECRET)
        return '\n'.join(getattr(m, 'text', None) or '' for m in self.sent)

    def say(self, text, **kw) -> str:
        length = len(text.split()[0])
        entities = [{'type': 'bot_command', 'offset': 0, 'length': length}] if text.startswith('/') else []
        return self.push(text=text, entities=entities, **kw)

    def consent_button(self, name, on=True) -> str:
        token = cache.get(f'tg:prigon:{TG}')['token']
        return f'pg:{token}:{name}:{int(on)}'

    def tick(self, name, on=True) -> str:
        return self.push(press=self.consent_button(name, on))

    def contact(self, user_id=TG, phone=PHONE, **kw) -> str:
        contact = {'phone_number': phone, 'first_name': 'Іван'}
        if user_id is not None:
            contact['user_id'] = user_id
        return self.push(contact=contact, **kw)

    def fill(self) -> None:
        self.say('/prigon')
        self.say(REQUEST)
        self.tick('data')
        self.tick('partner')

    def markups(self) -> list:
        return [m.reply_markup for m in self.sent if getattr(m, 'reply_markup', None) is not None]

    def asks_contact(self) -> bool:
        return any(isinstance(m, ReplyKeyboardMarkup) and m.keyboard[0][0].request_contact for m in self.markups())


class DialogueTest(PrigonCase):
    def test_lead_from_the_whole_dialogue(self):
        self.fill()
        answer = self.contact()

        lead = Lead.objects.get()
        self.assertEqual(
            (lead.source, lead.contact_method, lead.name, lead.phone, lead.comment, lead.user),
            ('telegram', 'telegram', 'Іван Тест', '+380671234567', REQUEST, None))
        self.assertEqual(lead.partner_name, PARTNER)
        self.assertEqual(lead.partner_consent_text, PARTNER_CONSENT_TEMPLATE.format(partner=PARTNER))
        self.assertEqual(
            sorted(ConsentRecord.objects.values_list('document', 'method', 'partner_name', 'lead_id')),
            [('lead_processing', 'telegram', '', lead.pk), ('partner_transfer', 'telegram', PARTNER, lead.pk)])
        self.assertIn(lead.public_id, answer)
        self.assertEqual(self.markups()[-1].keyboard[0][0].text, '🏠 Меню')  # in place of the contact button

    def test_linked_account_is_attached(self):
        user = make_user(telegram_id=TG)
        self.fill()
        self.contact()
        self.assertEqual(Lead.objects.get().user, user)

    def test_banned_account_is_not_attached(self):
        make_user(telegram_id=TG, is_banned=True)
        self.fill()
        self.contact()
        self.assertIsNone(Lead.objects.get().user)

    def test_deep_link_opens_the_dialogue(self):
        self.assertIn('яке авто шукаєте', self.say('/start prigon'))

    def test_consents_are_unticked_and_show_the_stored_text(self):
        self.say('/prigon')
        text = self.say(REQUEST)
        self.assertIn(PARTNER_CONSENT_TEMPLATE.format(partner=PARTNER), text)
        keyboard = self.markups()[-1].inline_keyboard
        self.assertEqual([row[0].text[0] for row in keyboard[:2]], ['☐', '☐'])
        self.assertEqual(keyboard[2][0].url, 'https://site.test/privacy')

    def test_contact_button_only_after_both_ticks(self):
        self.say('/prigon')
        self.say(REQUEST)
        self.tick('data')
        self.assertFalse(self.asks_contact())
        self.tick('partner')
        self.assertTrue(self.asks_contact())

    def test_one_consent_makes_no_lead(self):
        for name in ('data', 'partner'):
            with self.subTest(name):
                self.say('/prigon')
                self.say(REQUEST)
                self.tick(name)
                self.assertIn('Без обох згод', self.contact())
                self.assertFalse(Lead.objects.exists())

    def test_unticked_again_makes_no_lead(self):
        self.fill()
        self.tick('data', on=False)
        self.contact()
        self.assertFalse(Lead.objects.exists())

    def test_foreign_contact_is_refused(self):
        self.fill()
        answer = self.contact(user_id=TG + 1)
        self.assertIn('ваш власний контакт', answer)
        self.assertFalse(Lead.objects.exists())

    def test_contact_without_user_id_is_refused(self):
        self.fill()
        answer = self.contact(user_id=None)
        self.assertIn('ваш власний контакт', answer)
        self.assertFalse(Lead.objects.exists())

    def test_group_chat_is_ignored(self):
        self.assertEqual(self.say('/prigon', chat_type='group'), '')
        self.assertFalse(prigon_state.has_request(TG))

    def test_no_partner(self):
        set_partner('')
        self.assertIn('тимчасово не приймаються', self.say('/prigon'))
        self.assertFalse(prigon_state.has_request(TG))

    def test_partner_renamed_before_the_contact(self):
        self.fill()
        set_partner('ТОВ Інший')
        answer = self.contact()
        self.assertFalse(Lead.objects.exists())
        self.assertIn(PARTNER_CONSENT_TEMPLATE.format(partner='ТОВ Інший'), answer)
        self.assertFalse(self.asks_contact())

        self.tick('data')
        self.tick('partner')
        self.contact()
        self.assertEqual(Lead.objects.get().partner_name, 'ТОВ Інший')

    def test_partner_renamed_before_the_second_tick(self):
        self.say('/prigon')
        self.say(REQUEST)
        self.tick('data')
        set_partner('ТОВ Інший')
        self.tick('partner')
        self.assertFalse(self.asks_contact())

    def test_repeated_contact_makes_one_lead(self):
        self.fill()
        self.contact()
        self.contact()
        self.assertEqual(Lead.objects.count(), 1)

    def test_request_is_gone_before_the_lead_is_written(self):
        seen = []

        def spy(**kwargs):
            seen.append((prigon_state.has_request(TG), cache.get(f'tg:prigon:{TG}:lock')))
            return create_lead(**kwargs)

        self.fill()
        with mock.patch('telegram_bot.prigon.create_lead', spy):
            self.contact()
        self.assertEqual(seen, [(False, 1)])

    def test_ad_button_drops_the_request(self):
        for data in ('ad:resume::', 'my:list:0:'):
            with self.subTest(data):
                user = make_user(telegram_id=TG)
                self.fill()
                self.push(press=data)
                self.contact()
                user.refresh_from_db()
                self.assertFalse(Lead.objects.exists())
                self.assertEqual(user.verified_phone, '+380671234567')
                user.delete()

    def test_button_of_an_old_request_is_stale(self):
        self.say('/prigon')
        self.say(REQUEST)
        old = self.consent_button('data')
        self.say('/prigon')
        self.say(REQUEST)
        self.assertIn('неактуальна', self.push(press=old))
        self.assertEqual(cache.get(f'tg:prigon:{TG}')['consents'], [])

    def test_old_off_button_does_not_tick_again(self):
        self.fill()
        off = self.consent_button('data', on=False)
        self.push(press=off)
        self.push(press=off)
        self.assertEqual(cache.get(f'tg:prigon:{TG}')['consents'], ['partner'])

    def test_partner_change_retires_the_buttons(self):
        self.say('/prigon')
        self.say(REQUEST)
        old = self.consent_button('data')
        set_partner('ТОВ Інший')
        self.push(press=old)
        self.assertIn('неактуальна', self.push(press=old))

    def test_callback_data_fits_telegram(self):
        self.say('/prigon')
        self.say(REQUEST)
        for row in self.markups()[-1].inline_keyboard[:2]:
            self.assertLessEqual(len(row[0].callback_data.encode()), 64)

    def test_partner_name_is_escaped(self):
        set_partner('<A & B>')
        self.say('/prigon')
        self.assertIn('&lt;A &amp; B&gt;', self.say(REQUEST))

    def test_broken_cache_does_not_break_other_commands(self):
        make_user(telegram_id=TG)
        broken = mock.Mock(**{name: mock.Mock(side_effect=ConnectionError) for name in ('get', 'add', 'set', 'delete')})
        with mock.patch.object(prigon_state, 'cache', broken):
            self.say('/unlink')
            self.assertFalse(CustomUser.objects.filter(telegram_id=TG).exists())
            token = TelegramLinkToken.issue(CustomUser.objects.get(), timezone.now() + timedelta(minutes=10))
            self.push(press=f'lk:yes:{token.raw_token}')
            self.assertTrue(CustomUser.objects.filter(telegram_id=TG).exists())
            self.contact()
            self.assertEqual(CustomUser.objects.get().verified_phone, '+380671234567')

    def test_unlink_drops_the_request(self):
        user = make_user(telegram_id=TG)
        self.fill()
        with self.captureOnCommitCallbacks(execute=True):
            unlink_telegram(user.pk)
        self.assertFalse(prigon_state.has_request(TG))

    def test_account_deletion_drops_the_request(self):
        user = make_user(telegram_id=TG)
        self.fill()
        with self.captureOnCommitCallbacks(execute=True):
            anonymize_user(user)
        self.assertFalse(prigon_state.has_request(TG))

    @override_settings(LEAD_TELEGRAM_DAILY_LIMIT=1)
    def test_daily_limit(self):
        self.fill()
        self.contact()
        self.assertIn('максимальну кількість', self.say('/prigon'))
        self.assertFalse(prigon_state.has_request(TG))

    @override_settings(LEAD_TELEGRAM_DAILY_LIMIT=1)
    def test_refused_phone_is_not_counted(self):
        self.fill()
        self.contact(phone='79161234567')
        self.assertIn('яке авто шукаєте', self.say('/prigon'))

    def test_another_command_drops_the_request(self):
        for command in ('/help', '/latest', '/sell', '/unknown'):
            with self.subTest(command):
                self.fill()
                self.say(command)
                self.assertFalse(prigon_state.has_request(TG))

    def test_phone_of_another_country(self):
        self.fill()
        self.contact(phone='48512345678')
        self.assertEqual(Lead.objects.get().phone, '+48512345678')

    def test_phone_of_a_country_not_accepted(self):
        self.fill()
        answer = self.contact(phone='79161234567')
        self.assertIn('номери з таким кодом країни не приймаємо', answer)
        self.assertFalse(Lead.objects.exists())

    def test_text_over_the_site_limit_is_asked_again(self):
        self.say('/prigon')
        self.assertIn('не більше 1000', self.say('a' * 1001))
        self.assertEqual(cache.get(f'tg:prigon:{TG}')['step'], 'text')

    def test_control_characters_are_refused(self):
        self.say('/prigon')
        self.assertIn('не більше 1000', self.say('Camry\x01'))

    def test_old_button_without_a_request(self):
        self.assertIn('неактуальна', self.push(press='pg:deadbeef:data:1'))

    def test_contact_without_a_request_still_verifies_the_phone(self):
        user = make_user(telegram_id=TG)
        self.contact()
        user.refresh_from_db()
        self.assertEqual(user.verified_phone, '+380671234567')

    def test_start_and_help_mention_the_command(self):
        self.assertIn('/prigon', BotText.objects.get(key='help').text)
        self.say('/start')
        self.assertEqual(self.sent[-1].reply_markup.inline_keyboard[0][0].callback_data, 'mn:prigon')


class PublicApiTest(PrigonCase):
    def test_changed_partner_writes_nothing(self):
        with self.assertRaises(PartnerChanged):
            create_lead(user=None, data={'name': 'Тест', 'phone': '+380671234567'}, expected_partner='ТОВ Інший')
        self.assertFalse(Lead.objects.exists())
        self.assertFalse(ConsentRecord.objects.exists())

    def test_source_telegram_is_refused(self):
        response = APIClient().post('/api/v1/leads/', {
            'name': 'Тест', 'phone': '+380671234567', 'source': 'telegram',
            'consent': True, 'partner_consent': True,
        }, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('source', response.json())
        self.assertFalse(Lead.objects.exists())


