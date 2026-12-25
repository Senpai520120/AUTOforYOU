"""The question before a chat is linked, the password for an account of value, the letter and the journal entry."""
from datetime import timedelta

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from audit.models import AuditAction, AuditLog
from telegram_bot.models import TelegramLinkToken
from telegram_bot.tests import BOT_NAME, BOT_TOKEN, LINK_URL, SITE_URL, TG_USER_ID, BotRuntimeTestCase
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_user
from users.social_views import NO_PASSWORD_DETAIL, WRONG_PASSWORD_DETAIL

PASSWORD = 'Correct-horse-1'
CONFIGURED = dict(SITE_URL=SITE_URL, TELEGRAM_BOT_TOKEN=BOT_TOKEN, TELEGRAM_BOT_USERNAME=BOT_NAME)


@override_settings(SITE_URL=SITE_URL)
class LinkQuestionTest(BotRuntimeTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user('attacker@test.com')
        self.token = TelegramLinkToken.issue(user=self.user, expires_at=timezone.now() + timedelta(minutes=10))

    def linked_id(self):
        self.user.refresh_from_db()
        return self.user.telegram_id

    def test_link_alone_changes_nothing_and_names_the_account(self):
        self.send(f'/start link_{self.token.raw_token}')
        [question] = self.messages()
        self.assertIn('a***@test.com', question.text)
        self.assertNotIn('attacker', question.text)
        [[yes, no]] = question.reply_markup.inline_keyboard
        self.assertEqual((yes.callback_data, no.callback_data), (f'lk:yes:{self.token.raw_token}', 'lk:no:'))
        self.assertLessEqual(len(yes.callback_data.encode()), 64)
        self.assertIsNone(self.linked_id())
        self.token.refresh_from_db()
        self.assertFalse(self.token.used)

    def test_no_leaves_the_chat_unlinked(self):
        self.press('lk:no:')
        self.assertIn("Telegram не прив'язано", self.replies()[-1])
        self.assertIsNone(self.linked_id())

    def test_group_gets_neither_the_question_nor_the_link(self):
        self.send(f'/start link_{self.token.raw_token}', chat_type='group')
        self.press(f'lk:yes:{self.token.raw_token}', chat_type='group')
        self.assertNotIn('a***@test.com', ''.join(self.replies()))
        self.assertIsNone(self.linked_id())

    def test_second_tap_says_already_linked(self):
        for _ in range(2):
            self.press(f'lk:yes:{self.token.raw_token}')
        self.assertIn("уже прив'язано до вашого", self.replies()[-2])  # [-1] asks for the contact

    def test_token_expired_after_the_question(self):
        self.send(f'/start link_{self.token.raw_token}')
        TelegramLinkToken.objects.update(expires_at=timezone.now())
        self.press(f'lk:yes:{self.token.raw_token}')
        self.assertIn('застаріло', self.replies()[-1])
        self.assertIsNone(self.linked_id())

    def test_owner_gets_a_letter_and_the_journal_an_entry_without_the_chat_id(self):
        for old_id, text in ((None, "прив'язано Telegram"), (TG_USER_ID + 5, "змінено прив'язаний Telegram")):
            with self.subTest(old_id):
                type(self.user).objects.filter(pk=self.user.pk).update(telegram_id=old_id)
                token = TelegramLinkToken.issue(user=self.user, expires_at=timezone.now() + timedelta(minutes=10))
                mail.outbox.clear()
                with self.captureOnCommitCallbacks(execute=True):
                    self.press(f'lk:yes:{token.raw_token}')
                [letter] = mail.outbox
                self.assertEqual(letter.to, ['attacker@test.com'])
                self.assertIn(text, letter.body)
                self.assertIn(f'{SITE_URL}/me/security', letter.body)
                self.assertNotIn(str(TG_USER_ID), letter.body)
                entry = AuditLog.objects.filter(action=AuditAction.USER_TELEGRAM_LINK).latest('pk')
                self.assertEqual((entry.actor, entry.after), (self.user, {'replaced': old_id is not None}))
                self.assertNotIn(str(TG_USER_ID), str(AuditLog.objects.filter(pk=entry.pk).values().get()))

    def test_refused_link_sends_no_letter(self):
        make_user(telegram_id=TG_USER_ID)
        with self.captureOnCommitCallbacks(execute=True):
            self.press(f'lk:yes:{self.token.raw_token}')
        self.assertEqual(mail.outbox, [])
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.USER_TELEGRAM_LINK).exists())


@override_settings(**CONFIGURED)
class LinkPasswordTest(CleanCacheTestCase):
    def ask(self, user, body=None):
        return auth_client(user).post(LINK_URL, body, format='json')

    def account(self, **kw):
        user = make_user(**kw)
        user.set_password(PASSWORD)
        user.save()
        return user

    def test_first_link_of_a_buyer_needs_no_password(self):
        self.assertEqual(self.ask(self.account()).status_code, 200)

    def test_staff_and_replacement_need_the_password(self):
        for change in ({'is_staff': True}, {'telegram_id': TG_USER_ID}):
            user = self.account(**change)
            with self.subTest(change):
                missing = self.ask(user)
                self.assertEqual((missing.status_code, list(missing.json())), (400, ['password']))
                wrong = self.ask(user, {'password': 'wrong'})
                self.assertEqual((wrong.status_code, wrong.json()), (400, {'password': [WRONG_PASSWORD_DETAIL]}))
                self.assertFalse(TelegramLinkToken.objects.filter(user=user).exists())
                self.assertEqual(self.ask(user, {'password': PASSWORD}).status_code, 200)
                self.assertTrue(TelegramLinkToken.objects.filter(user=user).exists())

    def test_refusal_keeps_the_previous_link(self):
        user = self.account(is_staff=True)
        token = TelegramLinkToken.issue(user=user, expires_at=timezone.now() + timedelta(minutes=10))
        self.assertEqual(self.ask(user, {'password': 'wrong'}).status_code, 400)
        token.refresh_from_db()
        self.assertFalse(token.used)

    def test_account_without_a_password_is_told_to_set_one(self):
        user = self.account(telegram_id=TG_USER_ID)
        user.set_unusable_password()
        user.save()
        response = self.ask(user, {'password': PASSWORD})
        self.assertEqual((response.status_code, response.json()), (400, {'detail': NO_PASSWORD_DETAIL}))
