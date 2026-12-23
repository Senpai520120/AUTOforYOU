"""9.15: a request of the thief that arrives while the account is being given back must not outlive it."""
import re
from unittest import mock, skipUnless

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.db import connection
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from telegram_bot.models import TelegramLinkToken
from tests.factories import TEST_PASSWORD, make_user
from tests.races import overtaken

from . import oidc
from .email_change import undo_email_change
from .jwt import VersionedRefreshToken
from .models import EmailChangeRequest, EmailChangeUndo, OidcIdentity

User = get_user_model()

OWNER = 'owner@test.com'
THIEF = 'thief@test.com'
NEW_PASSWORD = f'{TEST_PASSWORD}-of-the-thief'


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
class GiveBackRaceTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = make_user(OWNER)
        self.confirm(self.ask(THIEF))
        self.undo_token = self.token_for(OWNER, 'undo')

    def signed_in(self):
        client = APIClient()
        user = User.objects.get(pk=self.user.pk)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {VersionedRefreshToken.for_user(user).access_token}')
        return client

    def token_for(self, email, kind):
        found = [re.search(rf'/email-change/{kind}\?token=([\w-]+)', m.body) for m in mail.outbox if m.to == [email]]
        return [match.group(1) for match in found if match][-1]

    def ask(self, new_email):
        response = self.signed_in().post(
            '/api/v1/auth/me/email/', {'new_email': new_email, 'password': TEST_PASSWORD}, format='json')
        self.assertEqual(response.status_code, 200)
        return self.token_for(new_email, 'confirm')

    def confirm(self, token):
        return APIClient().post('/api/v1/auth/email-change/confirm/', {'token': token}, format='json')

    def during_the_undo(self, thief):
        restored, result = overtaken('users.email_change.log_action', lambda: undo_email_change(self.undo_token), thief)
        self.assertIsNotNone(restored)
        user = User.objects.get(pk=self.user.pk)
        self.assertEqual(user.email, OWNER)
        self.assertFalse(user.has_usable_password())
        return result

    def test_password_change(self):
        client = self.signed_in()
        response = self.during_the_undo(lambda: client.post('/api/v1/auth/password-change/', {
            'old_password': TEST_PASSWORD, 'new_password': NEW_PASSWORD, 'new_password2': NEW_PASSWORD,
        }, format='json'))
        self.assertEqual(response.status_code, 401)

    def test_new_email_change(self):
        client = self.signed_in()
        response = self.during_the_undo(lambda: client.post(
            '/api/v1/auth/me/email/', {'new_email': 'thief2@test.com', 'password': TEST_PASSWORD}, format='json'))
        self.assertEqual(response.status_code, 401)
        self.assertFalse(EmailChangeRequest.objects.exists())

    def test_confirmation_of_a_pending_email_change(self):
        token = self.ask('thief2@test.com')
        self.assertEqual(self.during_the_undo(lambda: self.confirm(token)).status_code, 400)

    def test_telegram_link(self):
        client = self.signed_in()
        with (override_settings(TELEGRAM_BOT_USERNAME='race_test_bot'),
              mock.patch('telegram_bot.views.telegram_real_ready', return_value=True)):
            response = self.during_the_undo(lambda: client.post('/api/v1/telegram/link-token/'))
        self.assertEqual(response.status_code, 401)
        self.assertFalse(TelegramLinkToken.objects.exists())

    def test_sso_sign_in(self):
        def sign_in():
            try:
                return oidc.find_user({'sub': 'sub-of-the-thief', 'email': THIEF, 'email_verified': True})
            except oidc.OidcError as exc:
                return exc.code

        self.assertEqual(self.during_the_undo(sign_in), 'not_allowed')
        self.assertFalse(OidcIdentity.objects.exists())

    def test_admin_page_opened_before_the_undo(self):
        browser = Client()
        browser.force_login(make_user('support@test.com', is_staff=True, is_superuser=True))
        url = reverse('admin:users_customuser_change', args=[self.user.pk])
        form = browser.get(url).context['adminform'].form
        data = {name: form[name].value() or '' for name in ('email', 'seen_state', 'is_active')}
        response = self.during_the_undo(lambda: browser.post(url, {**data, 'first_name': 'Olena'}))
        self.assertContains(response, 'Акаунт змінився, поки сторінка була відкрита.')

    def test_undo_while_the_thief_confirms_one_more_change(self):
        token = self.ask('thief2@test.com')
        confirmed, restored = overtaken(
            'users.email_change.log_action', lambda: self.confirm(token), lambda: undo_email_change(self.undo_token))
        self.assertEqual(confirmed.status_code, 200)
        self.assertIsNotNone(restored)
        user = User.objects.get(pk=self.user.pk)
        self.assertEqual(user.email, OWNER)
        self.assertFalse(user.has_usable_password())
        self.assertFalse(EmailChangeUndo.objects.filter(user=user).exists())
