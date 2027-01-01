"""Sign-in through Google and Telegram (9.68). No network: the RSA key is made here, token and keys are mocked."""

import base64
import hashlib
import os
import subprocess
import sys
import time
from datetime import timedelta
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.contrib.auth.tokens import default_token_generator
from django.core import mail, signing
from django.db import IntegrityError
from django.test import Client, SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.throttling import SimpleRateThrottle

from audit.models import AuditAction, AuditLog
from telegram_bot.models import TelegramLinkToken
from tests.base import CleanCacheTestCase
from tests.factories import TEST_PASSWORD, make_admin_role, make_moderator, make_staff, make_user

from . import social
from .cookies import SIGNUP_COOKIE
from .email_change import drop_email_changes
from .export import build_user_export
from .models import ConsentRecord, CustomUser, EmailChangeUndo, ExternalIdentity, OidcIdentity, UserSession
from .services import anonymize_user, assign_role, revoke_all_sessions
from .social_views import FLOW_COOKIE, FLOW_SALT, SIGNUP_SALT
from .tokens import email_verification_token

CONFIG = '/api/v1/auth/config/'
IDENTITIES = '/api/v1/auth/me/identities/'
SIGNUP = '/api/v1/auth/external/google/signup/'
LOGIN = '/api/v1/auth/token/'

ALICE = 'alice@gmail.com'
GOOGLE_SUB = '108000000000000000001'
TELEGRAM_ID = 987654321
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
DROP = object()

ENABLED = {
    'GOOGLE_LOGIN_ENABLED': True,
    'GOOGLE_CLIENT_ID': 'google-client',
    'GOOGLE_CLIENT_SECRET': 'google-secret',
    'TELEGRAM_LOGIN_ENABLED': True,
    'TELEGRAM_LOGIN_CLIENT_ID': '123456789',
    'TELEGRAM_LOGIN_CLIENT_SECRET': 'telegram-secret',
    'SITE_URL': 'http://localhost',
}


def url(provider, name):
    return f'/api/v1/auth/external/{provider}/{name}/'


def make_token(provider, nonce, *, key=KEY, **overrides):
    now = int(time.time())
    claims = {'iat': now, 'exp': now + 300, 'nonce': nonce}
    if provider == 'google':
        claims.update(
            iss='https://accounts.google.com',
            aud='google-client',
            sub=GOOGLE_SUB,
            email=ALICE,
            email_verified=True,
            given_name='Alice',
        )
    else:
        claims.update(iss='https://oauth.telegram.org', aud='123456789', sub='9000000000000000001', id=TELEGRAM_ID)
    claims.update(overrides)
    return jwt.encode({k: v for k, v in claims.items() if v is not DROP}, key, algorithm='RS256')


@override_settings(**ENABLED)
class SocialTestCase(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        jwks = mock.Mock()
        jwks.get_signing_key_from_jwt.return_value = mock.Mock(key=KEY.public_key())
        patcher = mock.patch('users.oidc._jwk_client', return_value=jwks)
        self.jwk_client = patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch('users.oidc.httpx.post')
        self.token_post = patcher.start()
        self.addCleanup(patcher.stop)

    def read_cookie(self, name, salt, client=None):
        return signing.loads((client or self.client).cookies[name].value, salt=salt)

    def answer_token(self, token):
        self.token_post.return_value = mock.Mock(status_code=200, json=mock.Mock(return_value={'id_token': token}))

    def come_back(self, provider, flow, *, state=None, token=None, client=None, **claims):
        """The provider answers with an id_token for this flow and sends the browser to the callback."""
        self.answer_token(token or make_token(provider, **{'nonce': flow['nonce'], **claims}))
        return (client or self.client).get(
            url(provider, 'callback'), {'code': 'auth-code', 'state': state or flow['state']}
        )

    def sign_in(self, provider='google', next_path='/me', **kwargs):
        self.client.get(url(provider, 'start'), {'next': next_path})
        return self.come_back(provider, self.read_cookie(FLOW_COOKIE, FLOW_SALT), **kwargs)

    def assertSignedIn(self, response, user, next_path='/me'):
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], next_path)
        access = response.cookies[settings.AUTH_COOKIE_ACCESS_NAME].value
        self.assertEqual(jwt.decode(access, options={'verify_signature': False})['user_id'], str(user.pk))
        self.assertEqual(response.cookies[FLOW_COOKIE].value, '')
        # The Keycloak hint would send the logout of this session to Keycloak.
        self.assertNotIn(settings.AUTH_COOKIE_SSO_HINT_NAME, response.cookies)

    def assertNoSession(self, response):
        self.assertNotIn(settings.AUTH_COOKIE_ACCESS_NAME, response.cookies)
        self.assertNotIn(settings.AUTH_COOKIE_REFRESH_NAME, response.cookies)

    def assertOffersSignup(self, response):
        """An unknown Telegram is only offered the sign-up page: no session, no account yet."""
        self.assertEqual((response.status_code, response['Location']), (302, '/register/telegram'))
        self.assertNoSession(response)

    def assertRefused(self, response, code, provider='google', page='/login'):
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], f'{page}?auth_error={code}&provider={provider}')
        self.assertNoSession(response)


class StartTests(SocialTestCase):
    def test_google_start_asks_for_a_code_with_pkce_and_keeps_the_flow_in_a_signed_cookie(self):
        response = self.client.get(url('google', 'start'), {'next': '/calculator'})
        flow = self.read_cookie(FLOW_COOKIE, FLOW_SALT)
        target = urlsplit(response['Location'])
        query = parse_qs(target.query)
        self.assertEqual(
            f'{target.scheme}://{target.netloc}{target.path}', 'https://accounts.google.com/o/oauth2/v2/auth'
        )
        self.assertEqual(query['redirect_uri'], ['http://localhost/api/v1/auth/external/google/callback/'])
        self.assertEqual(query['scope'], ['openid email profile'])
        self.assertEqual((query['state'], query['nonce']), ([flow['state']], [flow['nonce']]))
        self.assertEqual(query['code_challenge_method'], ['S256'])
        self.assertNotIn(flow['code_verifier'], response['Location'])
        cookie = response.cookies[FLOW_COOKIE]
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')

    def test_telegram_start_asks_for_no_phone(self):
        response = self.client.get(url('telegram', 'start'))
        query = parse_qs(urlsplit(response['Location']).query)
        self.assertEqual(query['client_id'], ['123456789'])
        self.assertEqual(query['scope'], ['openid profile'])

    def test_token_request_authenticates_the_client_and_sends_the_verifier(self):
        make_user(ALICE, password=None)
        self.client.get(url('google', 'start'))
        flow = self.read_cookie(FLOW_COOKIE, FLOW_SALT)
        self.come_back('google', flow)
        (address,), kwargs = self.token_post.call_args
        self.assertEqual(address, 'https://oauth2.googleapis.com/token')
        self.assertEqual(kwargs['auth'], ('google-client', 'google-secret'))
        self.assertEqual(kwargs['data']['code_verifier'], flow['code_verifier'])
        self.jwk_client.assert_called_with('https://www.googleapis.com/oauth2/v3/certs')

    def test_foreign_next_is_dropped(self):
        make_user(ALICE, password=None)
        self.assertEqual(self.sign_in(next_path='https://evil.test/x')['Location'], '/')

    def test_unknown_provider_is_404(self):
        for name in ('start', 'callback'):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(url('facebook', name)).status_code, 404)

    def test_config_lists_the_start_urls(self):
        data = self.client.get(CONFIG).json()
        self.assertEqual(data['google_login_url'], url('google', 'start'))
        self.assertEqual(data['telegram_login_url'], url('telegram', 'start'))


class FlagOffTests(CleanCacheTestCase):
    def test_routes_are_404_and_config_has_no_urls(self):
        client = Client()
        client.force_login(make_user())
        for method, address in (
            (client.get, url('google', 'start')),
            (client.get, url('google', 'callback')),
            (client.get, url('telegram', 'start')),
            (client.get, url('telegram', 'callback')),
            (client.get, SIGNUP),
            (client.post, SIGNUP),
        ):
            with self.subTest(address=address, method=method.__name__):
                self.assertEqual(method(address).status_code, 404)
        data = client.get(CONFIG).json()
        self.assertIsNone(data['google_login_url'])
        self.assertIsNone(data['telegram_login_url'])

    def test_cabinet_routes_are_404(self):
        user = make_user()
        token = self.client.post(
            LOGIN, {'email': user.email, 'password': TEST_PASSWORD}, content_type='application/json'
        )
        self.assertEqual(token.status_code, 200)
        for address in (f'{IDENTITIES}google/connect/', f'{IDENTITIES}telegram/disconnect/'):
            with self.subTest(address=address):
                response = self.client.post(address, {'password': TEST_PASSWORD}, content_type='application/json')
                self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.get(IDENTITIES).status_code, 404)


class SettingsTests(SimpleTestCase):
    def test_enabled_without_keys_stops_the_server(self):
        env = {**os.environ, 'DEBUG': 'true', 'DATABASE_URL': '', 'REDIS_URL': ''}
        for name in (
            'GOOGLE_CLIENT_ID',
            'GOOGLE_CLIENT_SECRET',
            'TELEGRAM_LOGIN_CLIENT_ID',
            'TELEGRAM_LOGIN_CLIENT_SECRET',
            'GOOGLE_LOGIN_ENABLED',
            'TELEGRAM_LOGIN_ENABLED',
        ):
            env[name] = ''
        for flag, missing in (
            ('GOOGLE_LOGIN_ENABLED', 'GOOGLE_CLIENT_ID'),
            ('TELEGRAM_LOGIN_ENABLED', 'TELEGRAM_LOGIN_CLIENT_SECRET'),
        ):
            with self.subTest(flag=flag):
                result = subprocess.run(
                    [sys.executable, '-c', 'import core.settings'],
                    env={**env, flag: 'true'},
                    cwd=settings.BASE_DIR,
                    capture_output=True,
                    text=True,
                    encoding='utf-8',
                    errors='replace',
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f'{flag}=true', result.stderr)
                self.assertIn(missing, result.stderr)


class CallbackProofTests(SocialTestCase):
    """state, nonce, audience, issuer, expiry and signature."""

    def test_bad_id_token_is_refused(self):
        make_user(ALICE)
        cases = {
            'foreign audience': {'aud': 'someone-else'},
            'foreign issuer': {'iss': 'https://evil.test'},
            'expired': {'exp': int(time.time()) - 60},
            'no expiry': {'exp': DROP},
            'wrong nonce': {'nonce': 'another'},
            'no nonce': {'nonce': DROP},
            'foreign azp': {'azp': 'someone-else'},
            'foreign signature': {'key': OTHER_KEY},
        }
        for name, overrides in cases.items():
            with self.subTest(name):
                self.assertRefused(self.sign_in(**overrides), 'failed')
        self.assertFalse(ExternalIdentity.objects.exists())

    def test_google_accepts_both_spellings_of_its_issuer(self):
        user = make_user(ALICE, password=None)
        self.assertSignedIn(self.sign_in(iss='accounts.google.com'), user)

    def test_state_mismatch_is_refused_before_the_token_request(self):
        make_user(ALICE)
        self.assertRefused(self.sign_in(state='forged'), 'failed')
        self.token_post.assert_not_called()

    def test_callback_without_the_cookie_is_refused(self):
        response = self.client.get(url('google', 'callback'), {'code': 'x', 'state': 'y'})
        self.assertRefused(response, 'failed')
        self.token_post.assert_not_called()

    def test_expired_flow_cookie_is_refused(self):
        make_user(ALICE)
        self.client.get(url('google', 'start'))
        flow = self.read_cookie(FLOW_COOKIE, FLOW_SALT)
        with mock.patch('django.core.signing.time') as fake_time:
            fake_time.time.return_value = time.time() + 601
            response = self.come_back('google', flow)
        self.assertRefused(response, 'failed')

    def test_flow_of_one_provider_does_not_finish_at_the_other(self):
        make_user(ALICE, telegram_id=TELEGRAM_ID)
        self.client.get(url('google', 'start'))
        response = self.come_back('telegram', self.read_cookie(FLOW_COOKIE, FLOW_SALT))
        self.assertRefused(response, 'failed', 'telegram')

    def test_cancel_at_the_provider(self):
        self.client.get(url('google', 'start'))
        flow = self.read_cookie(FLOW_COOKIE, FLOW_SALT)
        response = self.client.get(url('google', 'callback'), {'error': 'access_denied', 'state': flow['state']})
        self.assertRefused(response, 'cancelled')
        self.token_post.assert_not_called()

    def test_callback_is_rate_limited_like_sign_in(self):
        make_user(ALICE, password=None)
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'login': '1/min'}):
            self.sign_in()
            self.assertRefused(self.sign_in(), 'throttled')

    def test_refusal_log_has_no_token_subject_or_email(self):
        with self.assertLogs('users', level='INFO') as logs:
            self.sign_in(email_verified=False)
            make_user(ALICE, verified=False, password=None)
            self.sign_in()
            CustomUser.objects.filter(email=ALICE).update(is_email_verified=True)
            self.sign_in()
            self.sign_in(aud='someone-else')
        text = '\n'.join(logs.output)
        for secret in (GOOGLE_SUB, ALICE, 'auth-code', 'eyJ', 'google-secret'):
            with self.subTest(secret=secret):
                self.assertNotIn(secret, text)


class GoogleSignInTests(SocialTestCase):
    def test_known_subject_signs_in_even_when_the_address_differs(self):
        user = make_user('other@example.test')
        ExternalIdentity.objects.create(user=user, provider='google', subject=GOOGLE_SUB)
        self.assertSignedIn(self.sign_in(), user)
        user.refresh_from_db()
        self.assertIsNotNone(user.last_login)

    def test_known_subject_of_an_account_that_may_not_sign_in_is_refused(self):
        user = make_user(ALICE)
        ExternalIdentity.objects.create(user=user, provider='google', subject=GOOGLE_SUB)
        for name, fields in (
            ('inactive', {'is_active': False}),
            ('banned', {'is_banned': True}),
            ('deleted', {'deleted_at': timezone.now()}),
            ('deletion scheduled', {'deletion_scheduled_at': timezone.now()}),
        ):
            with self.subTest(name):
                CustomUser.objects.filter(pk=user.pk).update(**fields)
                self.assertRefused(self.sign_in(), 'not_allowed')
                CustomUser.objects.filter(pk=user.pk).update(
                    is_active=True,
                    is_banned=False,
                    deleted_at=None,
                    deletion_scheduled_at=None,
                )

    def test_both_verified_emails_link_and_tell_the_owner(self):
        user = make_user(ALICE, password=None)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertSignedIn(self.sign_in(email=ALICE.upper()), user)
        self.assertEqual(
            list(ExternalIdentity.objects.values_list('user_id', 'provider', 'subject')),
            [(user.pk, 'google', GOOGLE_SUB)],
        )
        entry = AuditLog.objects.get(action=AuditAction.USER_IDENTITY_LINK)
        self.assertEqual((entry.actor_id, entry.after), (user.pk, {'provider': 'google'}))
        self.assertEqual([m.to for m in mail.outbox], [[ALICE]])
        self.assertIn('Google', mail.outbox[0].body)

    def test_unverified_google_email_is_refused(self):
        make_user(ALICE)
        for value in (False, DROP, 'true'):
            with self.subTest(email_verified=value):
                self.assertRefused(self.sign_in(email_verified=value), 'not_allowed')
        self.assertFalse(ExternalIdentity.objects.exists())

    def test_unverified_local_email_is_not_linked_even_without_a_password(self):
        for name, password in (('with password', TEST_PASSWORD), ('without password', None)):
            with self.subTest(name):
                make_user(ALICE, verified=False, password=password)
                self.assertRefused(self.sign_in(), 'not_allowed')
                self.assertFalse(ExternalIdentity.objects.exists())
                CustomUser.objects.all().delete()

    def test_privileged_account_is_never_linked_by_email(self):
        for factory in (make_staff, make_moderator, make_admin_role):
            with self.subTest(factory=factory.__name__):
                factory(ALICE, password=None)
                self.assertRefused(self.sign_in(), 'not_allowed')
                self.assertFalse(ExternalIdentity.objects.exists())
                CustomUser.objects.all().delete()

    def test_account_connected_to_another_google_is_not_relinked(self):
        user = make_user(ALICE, password=None)
        ExternalIdentity.objects.create(user=user, provider='google', subject='another-subject')
        self.assertRefused(self.sign_in(), 'not_allowed')

    def test_parallel_link_is_refused(self):
        make_user(ALICE, password=None)
        with mock.patch.object(ExternalIdentity.objects, 'create', side_effect=IntegrityError):
            self.assertRefused(self.sign_in(), 'not_allowed')

    def test_account_given_back_during_sign_in_gets_no_link(self):
        user = make_user(ALICE, password=None)

        def give_back(found):
            CustomUser.objects.filter(pk=found.pk).update(session_version=found.session_version + 1)

        with mock.patch('users.oidc._ensure_can_sign_in', side_effect=give_back):
            self.assertRefused(self.sign_in(), 'not_allowed')
        self.assertFalse(ExternalIdentity.objects.filter(user=user).exists())


    def test_account_with_a_password_is_not_linked_by_email(self):
        make_user(ALICE)
        self.assertRefused(self.sign_in(), 'not_allowed')
        self.assertFalse(ExternalIdentity.objects.exists())

    def test_rights_granted_during_sign_in_stop_the_link(self):
        user = make_user(ALICE, password=None)

        def appoint(found):
            CustomUser.objects.filter(pk=found.pk).update(is_staff=True)

        with mock.patch('users.oidc._ensure_can_sign_in', side_effect=appoint):
            self.assertRefused(self.sign_in(), 'not_allowed')
        self.assertFalse(ExternalIdentity.objects.filter(user=user).exists())


class TelegramSignInTests(SocialTestCase):
    def connect_in_db(self, user):
        ExternalIdentity.objects.create(user=user, provider='telegram', subject=str(TELEGRAM_ID))

    def test_chat_linked_through_the_bot_does_not_sign_in(self):
        make_user(telegram_id=TELEGRAM_ID)
        self.assertOffersSignup(self.sign_in('telegram'))
        self.assertFalse(ExternalIdentity.objects.exists())

    def test_telegram_connected_in_the_cabinet_signs_in(self):
        user = make_user(verified=False)
        self.connect_in_db(user)
        make_user(telegram_id=TELEGRAM_ID)  # somebody else's notifications chat changes nothing
        self.assertSignedIn(self.sign_in('telegram', email=user.email, email_verified=True, hd='test.com'), user)
        user.refresh_from_db()
        self.assertFalse(user.is_email_verified)

    def test_unknown_telegram_is_offered_signup_and_creates_nothing(self):
        self.assertOffersSignup(self.sign_in('telegram', email=ALICE, email_verified=True))
        self.assertFalse(CustomUser.objects.exists())

    def test_email_claim_never_leads_to_an_account(self):
        make_user(ALICE)
        self.assertOffersSignup(self.sign_in('telegram', email=ALICE, email_verified=True))
        self.assertIsNone(self.client.get('/api/v1/auth/external/telegram/signup/').json()['email'])

    def test_token_without_the_numeric_id_is_refused(self):
        self.connect_in_db(make_user())
        for value in (DROP, str(TELEGRAM_ID), 0, True):
            with self.subTest(id=value):
                self.assertRefused(self.sign_in('telegram', id=value), 'failed', 'telegram')

    def test_banned_account_is_refused(self):
        self.connect_in_db(make_user(is_banned=True))
        self.assertRefused(self.sign_in('telegram'), 'not_allowed', 'telegram')


class GoogleSignupTests(SocialTestCase):
    CONSENTS = {'agreed_to_terms': True, 'confirmed_age_18': True}

    def offer(self, **claims):
        response = self.sign_in(next_path='/sell', **claims)
        self.assertEqual((response.status_code, response['Location']), (302, '/register/google'))
        return response

    def post(self, data=None, client=None):
        return (client or self.client).post(
            SIGNUP, self.CONSENTS if data is None else data, content_type='application/json'
        )

    def test_callback_creates_nothing_and_keeps_the_claims_in_a_signed_cookie(self):
        response = self.offer()
        self.assertNoSession(response)
        self.assertFalse(CustomUser.objects.exists())
        cookie = response.cookies[SIGNUP_COOKIE]
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['path'], '/api/v1/auth/external/')
        self.assertEqual(self.client.get(SIGNUP).json(), {'email': ALICE, 'first_name': 'Alice', 'next': '/sell'})

    def test_post_creates_a_verified_buyer_without_a_password(self):
        self.offer(email='Alice@Gmail.com')
        with self.captureOnCommitCallbacks(execute=True):
            response = self.post({**self.CONSENTS, 'first_name': 'Оля', 'role': 'admin', 'email': 'x@evil.test'})
        self.assertEqual((response.status_code, response.json()), (201, {'next': '/sell'}))
        user = CustomUser.objects.get()
        self.assertEqual((user.email, user.first_name, user.role), (ALICE, 'Оля', 'buyer'))
        self.assertTrue(user.is_email_verified)
        self.assertFalse(user.has_usable_password())
        self.assertIsNotNone(user.agreed_to_terms_at)
        self.assertEqual(
            sorted(ConsentRecord.objects.filter(user=user, method='register').values_list('document', flat=True)),
            ['age_18', 'privacy', 'terms'],
        )
        self.assertEqual(user.external_identities.get().subject, GOOGLE_SUB)
        self.assertTrue(response.cookies[settings.AUTH_COOKIE_ACCESS_NAME].value)
        self.assertEqual(response.cookies[SIGNUP_COOKIE].value, '')

    def test_consents_are_required(self):
        self.offer()
        for name in self.CONSENTS:
            with self.subTest(name):
                response = self.post({**self.CONSENTS, name: False})
                self.assertEqual(response.status_code, 400)
                self.assertIn(name, response.json())
        self.assertFalse(CustomUser.objects.exists())

    def test_second_submit_makes_no_second_account(self):
        self.offer()
        saved = self.client.cookies[SIGNUP_COOKIE].value
        self.assertEqual(self.post().status_code, 201)
        replay = Client()
        replay.cookies[SIGNUP_COOKIE] = saved
        response = self.post(client=replay)
        self.assertEqual(response.status_code, 400)
        self.assertNoSession(response)
        self.assertEqual(CustomUser.objects.count(), 1)

    def test_email_taken_meanwhile(self):
        self.offer()
        make_user(ALICE)
        response = self.post()
        self.assertEqual(response.status_code, 400)
        self.assertNoSession(response)
        self.assertFalse(ExternalIdentity.objects.exists())

    def test_race_on_the_unique_constraint_rolls_the_account_back(self):
        self.offer()
        ExternalIdentity.objects.create(user=make_user(), provider='google', subject=GOOGLE_SUB)
        self.assertEqual(self.post().status_code, 400)
        self.assertEqual(CustomUser.objects.count(), 1)

    def test_address_a_previous_owner_can_take_back_is_not_given_away(self):
        EmailChangeUndo.objects.create(user=make_user(), old_email=ALICE, token_hash='h')
        response = self.sign_in()
        self.assertEqual(response['Location'], '/register/google')
        self.assertEqual(self.post().status_code, 400)
        self.assertEqual(CustomUser.objects.count(), 1)

    def test_unverified_google_email_offers_no_signup(self):
        response = self.sign_in(email_verified=False)
        self.assertRefused(response, 'not_allowed')
        self.assertNotIn(SIGNUP_COOKIE, response.cookies)

    def test_without_or_with_a_foreign_cookie(self):
        self.assertEqual(self.client.get(SIGNUP).status_code, 400)
        self.client.cookies[SIGNUP_COOKIE] = signing.dumps({'sub': '1', 'email': ALICE}, salt=FLOW_SALT)
        self.assertEqual(self.post().status_code, 400)
        self.assertFalse(CustomUser.objects.exists())

    def test_expired_cookie(self):
        self.offer()
        with mock.patch('django.core.signing.time') as fake_time:
            fake_time.time.return_value = time.time() + 601
            self.assertEqual(self.post().status_code, 400)

    def test_cross_site_post_is_refused(self):
        client = Client(enforce_csrf_checks=True)
        client.cookies[SIGNUP_COOKIE] = signing.dumps(
            {'sub': GOOGLE_SUB, 'email': ALICE, 'first_name': '', 'next': '/me'},
            salt=SIGNUP_SALT,
        )
        self.assertEqual(self.post(client=client).status_code, 403)
        self.assertFalse(CustomUser.objects.exists())

    def test_registration_antispam_and_limit_apply(self):
        self.offer()
        with mock.patch('users.social_views.require_captcha') as captcha:
            self.post({})
        self.assertEqual(captcha.call_args.kwargs['point'], 'register')
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'register': '1/hour'}):
            self.post({})
            self.assertEqual(self.post().status_code, 429)


class CabinetTestCase(SocialTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user(ALICE)
        self.sign_in_by_password(self.client, self.user)

    def sign_in_by_password(self, client, user, password=TEST_PASSWORD):
        response = client.post(LOGIN, {'email': user.email, 'password': password}, content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def request_connect(self, provider='google', password=TEST_PASSWORD):
        return self.client.post(
            f'{IDENTITIES}{provider}/connect/', {'password': password}, content_type='application/json'
        )

    def connect(self, provider='google', password=TEST_PASSWORD, **claims):
        response = self.request_connect(provider, password)
        self.assertEqual(response.status_code, 200)
        flow = self.read_cookie(FLOW_COOKIE, FLOW_SALT)
        self.assertIn(flow['state'], response.json()['redirect_url'])
        with self.captureOnCommitCallbacks(execute=True):
            return self.come_back(provider, flow, **claims)

    def disconnect(self, provider='google', password=TEST_PASSWORD):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                f'{IDENTITIES}{provider}/disconnect/', {'password': password}, content_type='application/json'
            )

    def assertCabinetRefusal(self, response, code, provider='google'):
        self.assertRefused(response, code, provider, page='/me/security')


class CabinetAccessTests(SocialTestCase):
    def test_anonymous_gets_401(self):
        self.assertEqual(self.client.get(IDENTITIES).status_code, 401)
        for address in (f'{IDENTITIES}google/connect/', f'{IDENTITIES}google/disconnect/'):
            with self.subTest(address=address):
                response = self.client.post(address, {'password': 'x'}, content_type='application/json')
                self.assertEqual(response.status_code, 401)

    def test_cookie_session_needs_csrf(self):
        client = Client(enforce_csrf_checks=True)
        user = make_user()
        client.post(LOGIN, {'email': user.email, 'password': TEST_PASSWORD}, content_type='application/json')
        response = client.post(
            f'{IDENTITIES}google/connect/', {'password': TEST_PASSWORD}, content_type='application/json'
        )
        self.assertEqual(response.status_code, 403)


class ConnectTests(CabinetTestCase):
    def test_privileged_account_connects_from_its_session_any_google_address(self):
        CustomUser.objects.filter(pk=self.user.pk).update(is_staff=True)
        response = self.connect(email='private@gmail.test')
        self.assertEqual(response['Location'], '/me/security?connected=google')
        self.assertEqual(self.user.external_identities.get().subject, GOOGLE_SUB)
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.USER_IDENTITY_LINK, actor=self.user).exists())
        self.assertEqual([m.to for m in mail.outbox], [[ALICE]])
        data = self.client.get(IDENTITIES).json()
        self.assertEqual(data['methods'][0], {'provider': 'google', 'connected': True})
        self.assertNotIn(GOOGLE_SUB, str(data))

    def test_connecting_twice_is_quiet(self):
        self.connect()
        mail.outbox.clear()
        self.assertEqual(self.connect()['Location'], '/me/security?connected=google')
        self.assertEqual((ExternalIdentity.objects.count(), mail.outbox), (1, []))

    def test_wrong_password_starts_nothing(self):
        response = self.request_connect(password='wrong')
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(FLOW_COOKIE, response.cookies)

    def test_account_without_password_is_told_to_set_one(self):
        self.user.set_unusable_password()
        self.user.save()
        ExternalIdentity.objects.create(user=self.user, provider='google', subject=GOOGLE_SUB)
        self.client.cookies.clear()
        self.assertSignedIn(self.sign_in(), self.user)
        for response in (self.request_connect('telegram'), self.disconnect()):
            self.assertEqual(response.status_code, 400)
            self.assertIn('Забули пароль', response.json()['detail'])
        self.assertTrue(ExternalIdentity.objects.exists())

    def test_password_guessing_is_limited(self):
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'password_reset': '1/hour'}):
            self.request_connect(password='wrong')
            self.assertEqual(self.request_connect().status_code, 429)

    def test_identity_of_another_account_is_refused_without_saying_whose(self):
        owner = make_user('owner@example.test')
        ExternalIdentity.objects.create(user=owner, provider='google', subject=GOOGLE_SUB)
        response = self.connect()
        self.assertCabinetRefusal(response, 'taken')
        self.assertEqual(ExternalIdentity.objects.get().user, owner)

    def test_telegram_connect_keeps_the_bot_link_untouched(self):
        self.assertEqual(self.connect('telegram')['Location'], '/me/security?connected=telegram')
        self.user.refresh_from_db()
        self.assertIsNone(self.user.telegram_id)
        self.assertEqual(self.user.external_identities.get().subject, str(TELEGRAM_ID))

    def test_unverified_address_starts_nothing(self):
        CustomUser.objects.filter(pk=self.user.pk).update(is_email_verified=False)
        response = self.request_connect('telegram')
        self.assertEqual(response.status_code, 400)
        self.assertIn('підтвердіть email', response.json()['detail'])
        self.assertNotIn(FLOW_COOKIE, response.cookies)

    def test_address_unverified_meanwhile_is_refused_at_the_callback(self):
        response = self._finish_after(
            lambda: CustomUser.objects.filter(pk=self.user.pk).update(is_email_verified=False))
        self.assertCabinetRefusal(response, 'email_not_verified')

    def test_second_google_account_needs_a_disconnect_first(self):
        ExternalIdentity.objects.create(user=self.user, provider='google', subject='another-subject')
        self.assertCabinetRefusal(self.connect(), 'already_connected')

    def test_parallel_connect(self):
        with mock.patch.object(ExternalIdentity.objects, 'create', side_effect=IntegrityError):
            self.assertCabinetRefusal(self.connect(), 'taken')

    def _finish_after(self, change):
        self.request_connect()
        flow = self.read_cookie(FLOW_COOKIE, FLOW_SALT)
        change()
        response = self.come_back('google', flow)
        self.assertFalse(ExternalIdentity.objects.exists())
        return response

    def test_connection_started_before_a_logout_everywhere_is_dead(self):
        response = self._finish_after(lambda: CustomUser.objects.filter(pk=self.user.pk).update(session_version=9))
        self.assertCabinetRefusal(response, 'failed')

    def test_connection_started_in_an_ended_session_is_dead(self):
        self.assertCabinetRefusal(self._finish_after(lambda: UserSession.objects.all().delete()), 'failed')

    def test_banned_meanwhile(self):
        response = self._finish_after(lambda: CustomUser.objects.filter(pk=self.user.pk).update(is_banned=True))
        self.assertCabinetRefusal(response, 'not_allowed')

    def test_cancel_returns_to_the_cabinet(self):
        self.request_connect()
        flow = self.read_cookie(FLOW_COOKIE, FLOW_SALT)
        response = self.client.get(url('google', 'callback'), {'error': 'access_denied', 'state': flow['state']})
        self.assertCabinetRefusal(response, 'cancelled')


class DisconnectTests(CabinetTestCase):
    def test_disconnect_with_the_password_is_audited_and_mailed(self):
        ExternalIdentity.objects.create(user=self.user, provider='google', subject=GOOGLE_SUB)
        self.assertEqual(self.disconnect().status_code, 204)
        self.assertFalse(ExternalIdentity.objects.exists())
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.USER_IDENTITY_UNLINK, actor=self.user).exists())
        self.assertEqual([m.to for m in mail.outbox], [[ALICE]])

    def test_wrong_password_keeps_the_identity(self):
        ExternalIdentity.objects.create(user=self.user, provider='google', subject=GOOGLE_SUB)
        self.assertEqual(self.disconnect(password='wrong').status_code, 400)
        self.assertTrue(ExternalIdentity.objects.exists())

    def test_someone_elses_identity_is_404_and_stays(self):
        ExternalIdentity.objects.create(user=make_user(), provider='google', subject=GOOGLE_SUB)
        self.assertEqual(self.disconnect().status_code, 404)
        self.assertTrue(ExternalIdentity.objects.exists())
        self.assertFalse(self.client.get(IDENTITIES).json()['methods'][0]['connected'])

    def test_bot_link_is_not_shown_as_a_way_to_sign_in(self):
        CustomUser.objects.filter(pk=self.user.pk).update(telegram_id=TELEGRAM_ID)
        entry = self.client.get(IDENTITIES).json()['methods'][1]
        self.assertEqual(entry, {'provider': 'telegram', 'connected': False})
        self.assertEqual(self.disconnect('telegram').status_code, 404)
        self.user.refresh_from_db()
        self.assertEqual(self.user.telegram_id, TELEGRAM_ID)


class CleanUpTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user(ALICE)
        ExternalIdentity.objects.create(user=self.user, provider='google', subject=GOOGLE_SUB)
        self.other = ExternalIdentity.objects.create(user=make_user(), provider='google', subject='other')

    def assertOnlyOtherLeft(self):
        self.assertEqual(list(ExternalIdentity.objects.all()), [self.other])

    def test_anonymising_removes_identities(self):
        CustomUser.objects.filter(pk=self.user.pk).update(deletion_scheduled_at=timezone.now() - timedelta(days=40))
        anonymize_user(self.user)
        self.assertOnlyOtherLeft()

    def test_giving_the_account_back_removes_identities(self):
        drop_email_changes(self.user, by_owner=False)
        self.assertOnlyOtherLeft()

    def test_export_names_providers_without_the_subject(self):
        data = build_user_export(self.user)
        self.assertEqual([row['provider'] for row in data['sign_in_providers']], ['google'])
        self.assertNotIn(GOOGLE_SUB, str(data))


def reset_password(client, user, password='Zw9!brand-new-passphrase'):
    return client.post('/api/v1/auth/password-reset/confirm/', {
        'uid': urlsafe_base64_encode(force_bytes(user.pk)), 'token': default_token_generator.make_token(user),
        'new_password': password, 'new_password2': password,
    }, content_type='application/json')


class PreHijackTests(CabinetTestCase):
    """Somebody registers the victim's address; the victim later takes the account over by a password reset."""

    def test_unverified_registration_cannot_connect_anything(self):
        CustomUser.objects.filter(pk=self.user.pk).update(is_email_verified=False)
        for provider in ('google', 'telegram'):
            with self.subTest(provider):
                self.assertEqual(self.request_connect(provider).status_code, 400)
        self.assertFalse(ExternalIdentity.objects.exists())

    def test_connection_made_after_the_victim_clicked_the_link_dies_with_the_reset(self):
        CustomUser.objects.filter(pk=self.user.pk).update(is_email_verified=False)
        self.client.post('/api/v1/auth/verify-email/', {
            'uid': urlsafe_base64_encode(force_bytes(self.user.pk)),
            'token': email_verification_token.make_token(CustomUser.objects.get(pk=self.user.pk)),
        }, content_type='application/json')
        self.assertEqual(self.connect('telegram')['Location'], '/me/security?connected=telegram')
        self.assertEqual(self.connect('google', email='attacker@gmail.com')['Location'],
                         '/me/security?connected=google')

        self.assertEqual(reset_password(Client(), CustomUser.objects.get(pk=self.user.pk)).status_code, 200)

        attacker = Client()
        self.client = attacker
        self.assertOffersSignup(self.sign_in('telegram'))
        response = self.sign_in('google', email='attacker@gmail.com')
        self.assertEqual(response['Location'], '/register/google')
        self.assertNoSession(response)


class PreRegisteredAddressTests(CabinetTestCase):
    """Attacker registers the address, the victim confirms the letter, then comes with Google."""

    def test_google_is_refused_until_the_owner_has_the_password(self):
        CustomUser.objects.filter(pk=self.user.pk).update(is_email_verified=False)
        self.client.post('/api/v1/auth/verify-email/', {
            'uid': urlsafe_base64_encode(force_bytes(self.user.pk)),
            'token': email_verification_token.make_token(CustomUser.objects.get(pk=self.user.pk)),
        }, content_type='application/json')

        attacker, self.client = self.client, Client()
        self.assertRefused(self.sign_in(), 'not_allowed')
        self.assertFalse(ExternalIdentity.objects.exists())

        self.assertEqual(reset_password(self.client, CustomUser.objects.get(pk=self.user.pk)).status_code, 200)
        self.assertEqual(attacker.get('/api/v1/auth/profile/').status_code, 401)
        self.sign_in_by_password(
            self.client, mock.Mock(email=ALICE), password='Zw9!brand-new-passphrase')
        response = self.connect(password='Zw9!brand-new-passphrase')
        self.assertEqual(response['Location'], '/me/security?connected=google')


class PasswordResetCleanUpTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user(
            ALICE, telegram_id=TELEGRAM_ID, verified_phone='+380670000099', phone_verified_at=timezone.now())
        for provider in ('google', 'telegram'):
            ExternalIdentity.objects.create(user=self.user, provider=provider, subject=f'{provider}-subject')
        OidcIdentity.objects.create(user=self.user, sub='keycloak-sub')
        self.other = ExternalIdentity.objects.create(user=make_user(), provider='google', subject='other')
        TelegramLinkToken.issue(user=self.user, expires_at=timezone.now() + timedelta(minutes=10))
        TelegramLinkToken.issue(user=self.user, expires_at=timezone.now() + timedelta(minutes=10), used=True)

    def test_reset_removes_external_sign_ins_and_tells_the_owner(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = reset_password(self.client, self.user)
        self.assertEqual((response.status_code, response.json()), (200, {'ok': True, 'telegram_unlinked': True}))
        self.assertEqual(list(ExternalIdentity.objects.all()), [self.other])
        self.assertEqual(list(TelegramLinkToken.objects.values_list('used', flat=True)), [True])
        self.assertTrue(OidcIdentity.objects.filter(user=self.user).exists())
        self.user.refresh_from_db()
        self.assertEqual(
            (self.user.telegram_id, self.user.verified_phone, self.user.phone_verified_at), (None, None, None))
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.USER_IDENTITY_UNLINK).count(), 2)
        (letter,) = mail.outbox
        self.assertEqual(letter.to, [ALICE])
        self.assertIn('Пароль вашого акаунту', letter.body)
        self.assertIn('Google, Telegram', letter.body)
        self.assertIn('Підключіть Telegram знову', letter.body)

    def test_reset_of_an_account_without_them_sends_no_letter(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = reset_password(self.client, make_user())
        self.assertEqual((response.status_code, response.json()), (200, {'ok': True, 'telegram_unlinked': False}))
        self.assertEqual((ExternalIdentity.objects.count(), mail.outbox), (3, []))

    def test_reset_of_an_account_with_only_the_chat_tells_to_connect_it_again(self):
        user = make_user('bot@example.test', telegram_id=TELEGRAM_ID + 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(reset_password(self.client, user).status_code, 200)
        (letter,) = mail.outbox
        self.assertEqual(letter.subject, "AUTOforYOU: Telegram відв'язано")
        self.assertIn('Підключіть Telegram знову', letter.body)
        self.assertNotIn('Вхід через', letter.body)

    def test_failed_removal_keeps_the_old_password(self):
        with mock.patch('users.social.log_action', side_effect=IntegrityError), self.assertRaises(IntegrityError):
            reset_password(self.client, self.user)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(TEST_PASSWORD))
        self.assertEqual(self.user.telegram_id, TELEGRAM_ID)
        self.assertEqual(ExternalIdentity.objects.count(), 3)

    def test_ending_all_sessions_revokes_the_unused_link_token_and_keeps_identities(self):
        revoke_all_sessions(self.user)  # ordinary password change, sign out everywhere
        self.assertEqual(list(TelegramLinkToken.objects.values_list('used', flat=True)), [True])
        self.assertEqual(ExternalIdentity.objects.count(), 3)

    def test_privileged_role_removes_identities(self):
        with self.captureOnCommitCallbacks(execute=True):
            assign_role(self.user, 'moderator')
        self.assertEqual(list(ExternalIdentity.objects.all()), [self.other])
        self.assertIn('нову роль', mail.outbox[0].body)
        ExternalIdentity.objects.create(user=self.user, provider='google', subject='connected-as-moderator')
        assign_role(self.user, 'moderator')  # nothing changes, nothing is removed
        self.assertTrue(ExternalIdentity.objects.filter(subject='connected-as-moderator').exists())


class AppointmentTests(CabinetTestCase):
    def test_new_role_ends_every_session(self):
        assign_role(CustomUser.objects.get(pk=self.user.pk), 'moderator')
        self.assertEqual(self.client.get(IDENTITIES).status_code, 401)
        self.assertFalse(UserSession.objects.filter(user=self.user).exists())

    def test_unchanged_role_keeps_the_sessions(self):
        user = CustomUser.objects.get(pk=self.user.pk)
        assign_role(user, 'moderator')
        client = Client()
        self.sign_in_by_password(client, user)
        assign_role(user, 'moderator')
        self.assertEqual(client.get(IDENTITIES).status_code, 200)

    def test_connect_started_before_the_appointment_does_not_finish(self):
        self.request_connect()
        flow = self.read_cookie(FLOW_COOKIE, FLOW_SALT)
        assign_role(CustomUser.objects.get(pk=self.user.pk), 'moderator')
        self.assertCabinetRefusal(self.come_back('google', flow), 'failed')
        self.assertFalse(ExternalIdentity.objects.exists())


class AdminFormRightsTests(CabinetTestCase):
    """Rights granted by editing the account in Django admin, without the role actions."""

    def setUp(self):
        super().setUp()
        ExternalIdentity.objects.create(user=self.user, provider='google', subject=GOOGLE_SUB)
        self.boss = make_user('boss@example.test', is_staff=True, is_superuser=True)
        self.admin = Client()
        self.admin.force_login(self.boss)

    def save(self, user, **changes):
        address = reverse('admin:users_customuser_change', args=[user.pk])
        form = self.admin.get(address).context['adminform'].form
        data = {name: form[name].value() for name in form.fields}
        data.update(changes)
        data = {name: value for name, value in data.items() if value not in (None, False)}
        with self.captureOnCommitCallbacks(execute=True):
            response = self.admin.post(address, data)
        self.assertEqual(response.status_code, 302)

    def test_every_privilege_field_removes_identities_and_ends_sessions(self):
        permission = Permission.objects.get(codename='change_customuser')
        group = Group.objects.create(name='any')
        for name, value in (
            ('is_staff', 'on'),
            ('is_superuser', 'on'),
            ('groups', [group.pk]),
            ('user_permissions', [permission.pk]),
        ):
            with self.subTest(name):
                user = make_user(f'{name}@example.test', telegram_id=len(name))
                identity = ExternalIdentity.objects.create(user=user, provider='google', subject=name)
                version = user.session_version
                mail.outbox.clear()
                self.save(user, **{name: value})
                self.assertFalse(ExternalIdentity.objects.filter(pk=identity.pk).exists())
                user.refresh_from_db()
                self.assertEqual(user.session_version, version + 1)
                self.assertIsNone(user.telegram_id)
                self.assertIn('нову роль або права', mail.outbox[0].body)
                entry = AuditLog.objects.filter(action=AuditAction.USER_IDENTITY_UNLINK).latest('pk')
                self.assertEqual(entry.actor, self.boss)

    def test_an_edit_that_grants_nothing_keeps_identities_and_sessions(self):
        CustomUser.objects.filter(pk=self.user.pk).update(is_staff=True)
        self.user.groups.add(Group.objects.create(name='any'))
        for changes in ({'first_name': 'Оля'}, {'is_staff': False, 'groups': []}):
            with self.subTest(changes):
                self.save(self.user, **changes)
                self.assertTrue(ExternalIdentity.objects.exists())
                self.assertEqual(self.client.get(IDENTITIES).status_code, 200)

    def test_rights_added_to_oneself_keep_the_admin_session(self):
        ExternalIdentity.objects.create(user=self.boss, provider='google', subject='boss')
        self.save(self.boss, groups=[Group.objects.create(name='any').pk])
        self.assertFalse(ExternalIdentity.objects.filter(user=self.boss).exists())
        self.assertEqual(self.admin.get(reverse('admin:index')).status_code, 200)

    def set_password(self, **data):
        with self.captureOnCommitCallbacks(execute=True):
            return self.admin.post(reverse('admin:auth_user_password_change', args=[self.user.pk]), data)

    def test_password_set_by_support_removes_identities(self):
        response = self.set_password(password1='Zw9!brand-new-passphrase', password2='Zw9!brand-new-passphrase')
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ExternalIdentity.objects.exists())
        self.assertIn('Адміністратор задав новий пароль', mail.outbox[0].body)

    def test_password_set_by_support_unlinks_the_bot_chat(self):
        CustomUser.objects.filter(pk=self.user.pk).update(telegram_id=TELEGRAM_ID)
        self.set_password(password1='Zw9!brand-new-passphrase', password2='Zw9!brand-new-passphrase')
        self.user.refresh_from_db()
        self.assertIsNone(self.user.telegram_id)

    def test_refused_password_keeps_identities(self):
        response = self.set_password(password1='Zw9!brand-new-passphrase', password2='different')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(ExternalIdentity.objects.exists())


class PasswordChangeDisconnectTests(CabinetTestCase):
    NEW = 'Zw9!brand-new-passphrase'

    def setUp(self):
        super().setUp()
        CustomUser.objects.filter(pk=self.user.pk).update(telegram_id=TELEGRAM_ID)
        ExternalIdentity.objects.create(user=self.user, provider='google', subject=GOOGLE_SUB)
        self.other = ExternalIdentity.objects.create(user=make_user(), provider='google', subject='other')

    def change(self, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post('/api/v1/auth/password-change/', {
                'old_password': TEST_PASSWORD, 'new_password': self.NEW, 'new_password2': self.NEW, **extra,
            }, content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_identities_stay_unless_asked(self):
        for extra in ({}, {'disconnect_sign_in_methods': False}):
            with self.subTest(extra):
                self.change(**extra)
                self.assertEqual(ExternalIdentity.objects.count(), 2)
                user = CustomUser.objects.get(pk=self.user.pk)
                user.set_password(TEST_PASSWORD)
                user.save()
                self.sign_in_by_password(self.client, user)

    def test_asked_removes_own_identities_only_and_keeps_the_chat(self):
        self.change(disconnect_sign_in_methods=True)
        self.assertEqual(list(ExternalIdentity.objects.all()), [self.other])
        self.assertIn('ви обрали відключити', mail.outbox[0].body)
        self.assertEqual(CustomUser.objects.get(pk=self.user.pk).telegram_id, TELEGRAM_ID)


class OneProviderOnTests(SocialTestCase):
    """Every route with one provider switched on and the other off, both ways."""

    def test_routes_of_the_disabled_provider_are_404(self):
        user = make_user()
        self.client.post(LOGIN, {'email': user.email, 'password': TEST_PASSWORD}, content_type='application/json')
        for on, off in (('google', 'telegram'), ('telegram', 'google')):
            with self.subTest(on=on), override_settings(**{f'{off.upper()}_LOGIN_ENABLED': False}):
                self.assertEqual(self.client.get(url(on, 'start')).status_code, 302)
                self.assertEqual(self.client.get(url(on, 'callback')).status_code, 302)
                self.assertEqual(self.client.get(url(off, 'start')).status_code, 404)
                self.assertEqual(self.client.get(url(off, 'callback')).status_code, 404)
                for name, expected in (('connect', 200), ('disconnect', 404)):  # nothing is connected
                    response = self.client.post(
                        f'{IDENTITIES}{on}/{name}/', {'password': TEST_PASSWORD}, content_type='application/json')
                    self.assertEqual(response.status_code, expected)
                ExternalIdentity.objects.create(user=user, provider=off, subject=off)
                for name in ('connect', 'disconnect'):
                    response = self.client.post(
                        f'{IDENTITIES}{off}/{name}/', {'password': TEST_PASSWORD}, content_type='application/json')
                    self.assertEqual(response.status_code, 404)
                self.assertTrue(ExternalIdentity.objects.filter(provider=off).delete()[0])
                methods = self.client.get(IDENTITIES).json()['methods']
                self.assertEqual([method['provider'] for method in methods], [on])
                config = self.client.get(CONFIG).json()
                self.assertEqual(config[f'{on}_login_url'], url(on, 'start'))
                self.assertIsNone(config[f'{off}_login_url'])
                signup = {'google': 400, 'telegram': 404}[on]  # 400: enabled, but nothing to sign up
                self.assertEqual(self.client.get(SIGNUP).status_code, signup)
                self.assertEqual(self.client.post(SIGNUP, {}, content_type='application/json').status_code, signup)


class AddressOwnershipTests(SocialTestCase):
    FOREIGN = 'alice@company.test'

    def test_who_google_is_authoritative_for(self):
        for claims, expected in (
            ({'email': ALICE, 'email_verified': True}, True),
            ({'email': 'A@GMAIL.COM', 'email_verified': True}, True),
            ({'email': self.FOREIGN, 'email_verified': True, 'hd': 'company.test'}, True),
            ({'email': self.FOREIGN, 'email_verified': True}, False),
            ({'email': self.FOREIGN, 'email_verified': True, 'hd': ''}, False),
            ({'email': self.FOREIGN, 'email_verified': True, 'hd': True}, False),
            ({'email': 'x@notgmail.com', 'email_verified': True}, False),
            ({'email': ALICE, 'email_verified': False}, False),
            ({'email_verified': True, 'hd': 'company.test'}, False),
        ):
            with self.subTest(claims=claims):
                self.assertIs(social.google_owns_address(claims), expected)

    def test_foreign_address_is_not_linked_but_a_workspace_one_is(self):
        user = make_user(self.FOREIGN, password=None)
        self.assertRefused(self.sign_in(email=self.FOREIGN), 'not_allowed')
        self.assertFalse(ExternalIdentity.objects.exists())
        self.assertSignedIn(self.sign_in(email=self.FOREIGN, hd='company.test'), user)

    def test_known_subject_with_a_foreign_address_does_not_confirm_it(self):
        user = make_user(self.FOREIGN, verified=False)
        ExternalIdentity.objects.create(user=user, provider='google', subject=GOOGLE_SUB)
        self.assertSignedIn(self.sign_in(email=self.FOREIGN), user)
        user.refresh_from_db()
        self.assertFalse(user.is_email_verified)
        self.assertSignedIn(self.sign_in(email=self.FOREIGN, hd='company.test'), user)
        user.refresh_from_db()
        self.assertTrue(user.is_email_verified)

    def test_sign_up_with_a_foreign_address_waits_for_the_letter(self):
        self.assertEqual(self.sign_in(email=self.FOREIGN)['Location'], '/register/google')
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(SIGNUP, {'agreed_to_terms': True, 'confirmed_age_18': True},
                                        content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertFalse(CustomUser.objects.get().is_email_verified)
        (letter,) = mail.outbox
        self.assertEqual(letter.to, [self.FOREIGN])
        self.assertIn('/verify-email?', letter.body)

    def test_sign_up_with_an_owned_address_sends_no_confirmation(self):
        self.sign_in()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(SIGNUP, {'agreed_to_terms': True, 'confirmed_age_18': True},
                             content_type='application/json')
        self.assertTrue(CustomUser.objects.get().is_email_verified)
        self.assertEqual(mail.outbox, [])


class PendingSignupTests(SocialTestCase):
    """A sign-up left open in a shared browser must not survive someone signing in or out."""

    def setUp(self):
        super().setUp()
        self.user = make_user()

    def assertSignupCookieDropped(self, response):
        cookie = response.cookies[SIGNUP_COOKIE]
        self.assertEqual((cookie.value, cookie['path'], cookie['max-age']), ('', '/api/v1/auth/external/', 0))

    def log_in(self):
        return self.client.post(LOGIN, {'email': self.user.email, 'password': TEST_PASSWORD},
                                content_type='application/json')

    def test_password_sign_in(self):
        self.assertSignupCookieDropped(self.log_in())

    def test_external_sign_in(self):
        ExternalIdentity.objects.create(user=self.user, provider='telegram', subject=str(TELEGRAM_ID))
        self.assertSignupCookieDropped(self.sign_in('telegram'))

    def test_logout_and_logout_everywhere(self):
        for address in ('/api/v1/auth/token/logout/', '/api/v1/auth/token/logout-all/'):
            with self.subTest(address):
                self.log_in()
                self.assertSignupCookieDropped(self.client.post(address, content_type='application/json'))

    def test_password_reset_and_a_dead_refresh_token(self):
        self.assertSignupCookieDropped(reset_password(Client(), self.user))
        self.client.cookies[settings.AUTH_COOKIE_REFRESH_NAME] = 'dead'
        response = self.client.post('/api/v1/auth/token/refresh/', content_type='application/json')
        self.assertEqual(response.status_code, 401)
        self.assertSignupCookieDropped(response)

    def test_logout_of_an_ended_session(self):
        self.assertSignupCookieDropped(self.client.post('/api/v1/auth/token/logout/', content_type='application/json'))

    @override_settings(OIDC_ENABLED=True, OIDC_BROWSER_URL='http://sso.test/realms/x', OIDC_CLIENT_ID='c')
    def test_sso_logout(self):
        self.assertSignupCookieDropped(
            self.client.post('/api/v1/auth/oidc/logout/', content_type='application/json'))


class NewProviderProofTests(SocialTestCase):
    def test_code_challenge_belongs_to_the_verifier_sent_for_the_token(self):
        for provider in ('google', 'telegram'):
            with self.subTest(provider):
                response = self.client.get(url(provider, 'start'))
                challenge = parse_qs(urlsplit(response['Location']).query)['code_challenge'][0]
                self.come_back(provider, self.read_cookie(FLOW_COOKIE, FLOW_SALT))
                verifier = self.token_post.call_args.kwargs['data']['code_verifier']
                digest = hashlib.sha256(verifier.encode()).digest()
                self.assertEqual(challenge, base64.urlsafe_b64encode(digest).rstrip(b'=').decode())

    def _refuse_token(self, provider, algorithm, key):
        """`key` is also what the JWKS lookup returns: only the algorithm list stands in the way."""
        self.jwk_client.return_value.get_signing_key_from_jwt.return_value = mock.Mock(key=key)
        self.client.get(url(provider, 'start'))
        flow = self.read_cookie(FLOW_COOKIE, FLOW_SALT)
        claims = jwt.decode(make_token(provider, flow['nonce']), options={'verify_signature': False})
        token = jwt.encode(claims, key, algorithm=algorithm)
        self.assertRefused(self.come_back(provider, flow, token=token), 'failed', provider)

    def test_only_rs256_is_accepted(self):
        """PyJWT refuses `none` with our key anyway, so the list itself is checked."""
        make_user(ALICE, password=None)
        for provider in ('google', 'telegram'):
            with self.subTest(provider), mock.patch('users.oidc.jwt.decode', wraps=jwt.decode) as decode:
                self.sign_in(provider)
                (call,) = [call for call in decode.call_args_list if 'audience' in call.kwargs]
                self.assertEqual(call.kwargs['algorithms'], ['RS256'])

    def test_token_signed_with_the_client_secret_is_refused(self):
        make_user(ALICE)
        for provider in ('google', 'telegram'):
            with self.subTest(provider):
                self._refuse_token(provider, 'HS256', 'shared-client-secret-of-32-bytes-or-more')

    def test_google_asks_which_account(self):
        query = parse_qs(urlsplit(self.client.get(url('google', 'start'))['Location']).query)
        self.assertEqual(query['prompt'], ['select_account'])
        query = parse_qs(urlsplit(self.client.get(url('telegram', 'start'))['Location']).query)
        self.assertNotIn('prompt', query)


class ProviderTableTests(SimpleTestCase):
    def test_every_provider_of_the_model_is_configured(self):
        self.assertEqual(set(social.PROVIDERS), {'google', 'telegram'})
