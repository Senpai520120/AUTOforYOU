"""Registration through Telegram, an address added later, deletion without one (9.94). No network."""

import time
from datetime import timedelta
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.contrib import admin
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth import authenticate
from django.contrib.contenttypes.models import ContentType
from django.contrib.messages.storage.cookie import CookieStorage
from django.core import mail, signing
from django.db.models import F
from django.test import Client, RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.throttling import SimpleRateThrottle

from integrations.email import send_email
from integrations.models import IntegrationHealth, OutboxMessage
from integrations.privacy import erase_letters
from notifications.deferred import deliver_or_defer_email
from notifications.models import DeliveryLog
from telegram_bot import linking
from telegram_bot.models import TelegramLinkToken
from tests.factories import TEST_PASSWORD, make_admin_role, make_staff, make_telegram_account, make_user

from . import oidc
from .admin import EMAIL_REQUIRED_TO_STAY, NO_EMAIL_PASSWORD, AccountAddForm, AccountChangeForm
from .cookies import SIGNUP_COOKIE
from .emails import send_verification_email
from .jwt import TokenObtainPairSerializer
from .models import (
    ConsentRecord,
    CustomUser,
    EmailChangeRequest,
    EmailChangeUndo,
    ExternalIdentity,
    UserBlock,
    UserSession,
)
from .services import (
    NO_EMAIL_RIGHTS,
    RoleGrantError,
    anonymize_user,
    assign_role,
    block_user,
    forget_email_in_admin_history,
    revoke_all_sessions,
)
from .social_views import FLOW_COOKIE, FLOW_SALT
from .tasks import send_password_reset_email_task
from .tests_social import ALICE, DROP, GOOGLE_SUB, LOGIN, TELEGRAM_ID, SocialTestCase, reset_password, url

SIGNUP = "/api/v1/auth/external/telegram/signup/"
GOOGLE_SIGNUP = "/api/v1/auth/external/google/signup/"
EMAIL_URL = "/api/v1/auth/me/email/"
DELETE_URL = "/api/v1/auth/me/delete/telegram/"
CANCEL_DELETION_URL = "/api/v1/auth/profile/cancel-deletion/"
CONFIRM_URL = "/api/v1/auth/email-change/confirm/"
PROFILE_URL = "/api/v1/auth/profile/"
NEW = "new@test.com"
CONSENTS = {"agreed_to_terms": True, "confirmed_age_18": True}


def post_json(client, address, data=None):
    return client.post(address, data or {}, content_type="application/json")


class TelegramSignupTests(SocialTestCase):
    def offer(self, **claims):
        response = self.sign_in("telegram", next_path="/sell", **claims)
        self.assertOffersSignup(response)
        return response

    def post(self, data=None, client=None):
        return post_json(client or self.client, SIGNUP, CONSENTS if data is None else data)

    def test_cookie_keeps_the_name_and_next_and_no_address(self):
        response = self.offer(name="Olha Petrenko", email=ALICE)
        self.assertTrue(response.cookies[SIGNUP_COOKIE]["httponly"])
        self.assertEqual(
            self.client.get(SIGNUP).json(), {"email": None, "first_name": "Olha Petrenko", "next": "/sell"}
        )
        self.assertFalse(CustomUser.objects.exists())

    def test_given_name_wins_over_the_full_name(self):
        self.offer(given_name="Olha", name="Olha Petrenko")
        self.assertEqual(self.client.get(SIGNUP).json()["first_name"], "Olha")

    def test_post_creates_an_account_without_email_and_password(self):
        self.offer(name="Olha")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.post({**CONSENTS, "first_name": "Оля", "email": "x@evil.test", "role": "admin"})
        self.assertEqual((response.status_code, response.json()), (201, {"next": "/sell"}))
        user = CustomUser.objects.get()
        self.assertEqual((user.email, user.first_name, user.role, user.telegram_id), (None, "Оля", "buyer", None))
        self.assertFalse(user.is_email_verified)
        self.assertFalse(user.has_usable_password())
        self.assertIsNotNone(user.agreed_to_terms_at)
        self.assertEqual(
            sorted(ConsentRecord.objects.filter(user=user, method="register").values_list("document", flat=True)),
            ["age_18", "privacy", "terms"],
        )
        self.assertEqual(user.external_identities.get().subject, str(TELEGRAM_ID))
        self.assertTrue(response.cookies[settings.AUTH_COOKIE_ACCESS_NAME].value)
        self.assertEqual(mail.outbox, [])

    def test_next_sign_in_opens_the_same_account(self):
        self.offer()
        self.post()
        self.client.cookies.clear()
        self.assertSignedIn(self.sign_in("telegram"), CustomUser.objects.get())

    def test_two_accounts_without_email_coexist(self):
        make_telegram_account(1)
        self.offer()
        self.assertEqual(self.post().status_code, 201)
        self.assertEqual(CustomUser.objects.filter(email=None).count(), 2)

    def test_terms_are_required(self):
        self.offer()
        response = self.post({**CONSENTS, "agreed_to_terms": False})
        self.assertEqual(response.status_code, 400)
        self.assertIn("agreed_to_terms", response.json())
        self.assertFalse(CustomUser.objects.exists())

    def test_age_is_required(self):
        self.offer()
        response = self.post({**CONSENTS, "confirmed_age_18": False})
        self.assertEqual(response.status_code, 400)
        self.assertIn("confirmed_age_18", response.json())
        self.assertFalse(CustomUser.objects.exists())

    def test_captcha_and_register_limit_apply(self):
        self.offer()
        with mock.patch("users.social_views.require_captcha") as captcha:
            self.post({})
        self.assertEqual(captcha.call_args.kwargs["point"], "register")
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {"register": "1/hour"}):
            self.post({})
            self.assertEqual(self.post().status_code, 429)

    def test_cross_site_post_is_refused(self):
        client = Client(enforce_csrf_checks=True)
        self.offer()
        client.cookies[SIGNUP_COOKIE] = self.client.cookies[SIGNUP_COOKIE].value
        self.assertEqual(self.post(client=client).status_code, 403)
        self.assertFalse(CustomUser.objects.exists())

    def test_expired_cookie(self):
        self.offer()
        with mock.patch("django.core.signing.time") as fake_time:
            fake_time.time.return_value = time.time() + 601
            self.assertEqual(self.post().status_code, 400)
        self.assertFalse(CustomUser.objects.exists())

    def test_a_google_cookie_is_not_accepted_by_the_telegram_route(self):
        self.sign_in("google")
        self.assertEqual(self.client.get(SIGNUP).status_code, 400)
        self.assertEqual(self.post().status_code, 400)
        self.assertFalse(CustomUser.objects.exists())

    def test_a_telegram_cookie_is_not_accepted_by_the_google_route(self):
        self.offer()
        self.assertEqual(self.client.get(GOOGLE_SIGNUP).status_code, 400)
        self.assertEqual(post_json(self.client, GOOGLE_SIGNUP, CONSENTS).status_code, 400)
        self.assertFalse(CustomUser.objects.exists())

    def test_second_submit_makes_no_second_account(self):
        self.offer()
        saved = self.client.cookies[SIGNUP_COOKIE].value
        self.assertEqual(self.post().status_code, 201)
        replay = Client()
        replay.cookies[SIGNUP_COOKIE] = saved
        response = self.post(client=replay)
        self.assertEqual(response.status_code, 400)
        self.assertIn("Telegram", response.json()["detail"])
        self.assertNoSession(response)
        self.assertEqual(CustomUser.objects.count(), 1)

    def test_telegram_connected_meanwhile(self):
        self.offer()
        ExternalIdentity.objects.create(user=make_user(), provider="telegram", subject=str(TELEGRAM_ID))
        self.assertEqual(self.post().status_code, 400)
        self.assertEqual(CustomUser.objects.count(), 1)

    def test_a_chat_linked_through_the_bot_neither_blocks_nor_joins_the_signup(self):
        other = make_user(telegram_id=TELEGRAM_ID)
        self.offer()
        self.assertEqual(self.post().status_code, 201)
        created = CustomUser.objects.get(email=None)
        self.assertIsNone(created.telegram_id)
        self.assertFalse(other.external_identities.exists())

    def test_flag_off(self):
        self.offer()
        with override_settings(TELEGRAM_LOGIN_ENABLED=False):
            self.assertEqual(self.client.get(SIGNUP).status_code, 404)
            self.assertEqual(self.post().status_code, 404)


class NoAddressLookupTests(SocialTestCase):
    """`email__iexact=None` is IS NULL: no lookup by address may reach an account without one."""

    def setUp(self):
        super().setUp()
        self.account = make_telegram_account(TELEGRAM_ID)

    def test_natural_key(self):
        for value in (None, ""):
            with self.subTest(value=value), self.assertRaises(CustomUser.DoesNotExist):
                CustomUser.objects.get_by_natural_key(value)

    def test_password_sign_in(self):
        self.account.set_password(TEST_PASSWORD)
        self.account.save()
        for email in ("", None):
            with self.subTest(email=email):
                response = post_json(self.client, LOGIN, {"email": email, "password": TEST_PASSWORD})
                self.assertEqual(response.status_code, 400)
                self.assertNoSession(response)
        self.assertIsNone(authenticate(email="", password=TEST_PASSWORD))

    def test_password_reset_task(self):
        CustomUser.objects.filter(pk=self.account.pk).update(is_banned=True, is_active=False)
        with mock.patch("users.services.lift_expired_ban_of") as lift:
            send_password_reset_email_task(None)
        lift.assert_not_called()
        self.assertEqual(mail.outbox, [])

    def test_password_reset_request(self):
        make_telegram_account(1)
        self.assertEqual(post_json(self.client, "/api/v1/auth/password-reset/", {"email": ""}).status_code, 400)

    def test_sso(self):
        with self.assertRaises(oidc.OidcError) as refused:
            oidc.link_by_email(None, already_linked=mock.Mock(), link=mock.Mock())
        self.assertEqual(refused.exception.code, "no_account")

    def test_token_serializer_called_directly_lifts_no_ban(self):
        # Past the field validation: `email__iexact=None` would find the account without an address.
        block_user(self.account, make_admin_role(), "test", expires_at=timezone.now() + timedelta(days=1))
        UserBlock.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        for email in (None, ""):
            with self.subTest(email=email):
                serializer = TokenObtainPairSerializer(context={"request": RequestFactory().post(LOGIN)})
                with self.assertRaises(AuthenticationFailed):
                    serializer.validate({"email": email, "password": TEST_PASSWORD})
                self.account.refresh_from_db()
                self.assertTrue(self.account.is_banned)

    def test_registration_still_requires_an_address(self):
        data = {"password": "Zw9!brand-new-passphrase", "password2": "Zw9!brand-new-passphrase", **CONSENTS}
        for extra in ({}, {"email": None}, {"email": ""}):
            with self.subTest(extra=extra):
                response = post_json(self.client, "/api/v1/auth/register/", {**data, **extra})
                self.assertEqual(response.status_code, 400)
                self.assertIn("email", response.json())

    def test_empty_value_is_stored_as_null(self):
        self.account.email = ""
        self.account.save()
        self.assertIsNone(CustomUser.objects.get(pk=self.account.pk).email)
        self.assertEqual(str(self.account), f"Користувач №{self.account.pk}")


class StepUpTestCase(SocialTestCase):
    """An account without email and password, signed in through its Telegram."""

    def setUp(self):
        super().setUp()
        self.user = make_telegram_account(TELEGRAM_ID, first_name="Оля")
        self.assertSignedIn(self.sign_in("telegram"), self.user)

    def start_email(self, email=NEW):
        return post_json(self.client, EMAIL_URL, {"new_email": email})

    def start_delete(self):
        return post_json(self.client, DELETE_URL)

    def flow(self, response):
        self.assertEqual(response.status_code, 200)
        flow = self.read_cookie(FLOW_COOKIE, FLOW_SALT)
        self.assertEqual(parse_qs(urlsplit(response.json()["redirect_url"]).query)["state"], [flow["state"]])
        return flow

    def confirm_in_telegram(self, flow, **claims):
        with self.captureOnCommitCallbacks(execute=True):
            return self.come_back("telegram", flow, **claims)

    def assertEmailRefused(self, response, code):
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], f"/me/security?action=email&auth_error={code}&provider=telegram")
        self.assertFalse(EmailChangeRequest.objects.exists())
        self.assertEqual(mail.outbox, [])

    def assertDeletionRefused(self, response, code):
        self.assertRefused(response, code, "telegram", page="/me/data")
        self.assertFalse(CustomUser.objects.filter(deletion_scheduled_at__isnull=False).exists())


class HijackedAddressTestCase(SocialTestCase):
    """Somebody signs up through their Telegram and adds the victim's address; the victim opens the letter."""

    VICTIM = "victim@gmail.com"

    def setUp(self):
        super().setUp()
        self.attacker = self.client
        self.assertOffersSignup(self.sign_in("telegram"))
        self.assertEqual(post_json(self.attacker, SIGNUP, CONSENTS).status_code, 201)
        response = post_json(self.attacker, EMAIL_URL, {"new_email": self.VICTIM})
        self.assertEqual(response.status_code, 200)
        with self.captureOnCommitCallbacks(execute=True):
            self.come_back("telegram", self.read_cookie(FLOW_COOKIE, FLOW_SALT))
        self.client = Client()
        token = mail.outbox[-1].body.split("confirm?token=")[1].split()[0]
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(post_json(self.client, CONFIRM_URL, {"token": token}).status_code, 200)
        self.account = CustomUser.objects.get(email=self.VICTIM)


class HijackedAddressTests(HijackedAddressTestCase):
    def test_google_does_not_link_the_victim_into_the_account(self):
        self.assertRefused(self.sign_in(email=self.VICTIM), "not_allowed")
        self.assertFalse(ExternalIdentity.objects.filter(provider="google").exists())

    def test_after_a_password_reset_the_account_is_not_shared(self):
        self.assertEqual(reset_password(self.client, self.account).status_code, 200)
        self.assertFalse(ExternalIdentity.objects.exists())
        self.assertEqual(self.attacker.get(PROFILE_URL).status_code, 401)
        self.client = self.attacker
        self.assertOffersSignup(self.sign_in("telegram"))


class AddEmailTests(StepUpTestCase):
    def request_address(self, email=NEW):
        response = self.confirm_in_telegram(self.flow(self.start_email(email)))
        self.assertEqual(response["Location"], "/me/security?email_requested=1")
        return response

    def token(self):
        return mail.outbox[-1].body.split("confirm?token=")[1].split()[0]

    def confirm(self, client=None):
        with self.captureOnCommitCallbacks(execute=True):
            return post_json(client or self.client, CONFIRM_URL, {"token": self.token()})

    def test_anonymous_gets_401(self):
        self.assertEqual(post_json(Client(), EMAIL_URL, {"new_email": NEW}).status_code, 401)

    def test_start_sends_nothing(self):
        flow = self.flow(self.start_email(" New@Test.com "))
        self.assertEqual((flow["purpose"], flow["new_email"], flow["user"]), ("email", NEW, self.user.pk))
        self.assertEqual(mail.outbox, [])
        self.assertFalse(EmailChangeRequest.objects.exists())

    def test_profile_says_to_confirm_in_telegram(self):
        data = self.client.get(PROFILE_URL).json()
        self.assertEqual((data["email"], data["has_password"], data["telegram_confirmation"]), (None, False, True))
        with override_settings(TELEGRAM_LOGIN_ENABLED=False):
            self.assertFalse(self.client.get(PROFILE_URL).json()["telegram_confirmation"])

    def test_confirmed_in_telegram_writes_only_to_the_new_address(self):
        self.request_address()
        self.assertEqual([message.to for message in mail.outbox], [[NEW]])
        self.assertIn("ще немає email", mail.outbox[0].body)
        self.assertEqual(self.client.get(EMAIL_URL).json()["pending"]["new_email"], NEW)
        self.assertIsNone(CustomUser.objects.get().email)

    def test_confirmed_address_keeps_the_session_and_telegram(self):
        self.request_address()
        mail.outbox.clear()
        self.request_address()  # a newer request replaces the first
        response = self.confirm()
        self.assertEqual(response.json(), {"ok": True, "signed_in": True, "password_reset_required": False})
        self.assertEqual(self.client.get(PROFILE_URL).status_code, 200)
        user = CustomUser.objects.get()
        self.assertEqual((user.email, user.is_email_verified), (NEW, True))
        self.assertEqual(user.external_identities.get().subject, str(TELEGRAM_ID))
        self.assertFalse(EmailChangeUndo.objects.exists())
        self.client.cookies.clear()
        self.assertSignedIn(self.sign_in("telegram"), user)
        self.assertEqual(reset_password(Client(), CustomUser.objects.get()).status_code, 200)

    def test_confirmed_on_another_device_signs_nobody_in(self):
        self.request_address()
        response = self.confirm(Client())
        self.assertEqual(response.json(), {"ok": True, "signed_in": False, "password_reset_required": False})

    def test_another_telegram(self):
        flow = self.flow(self.start_email())
        self.assertEmailRefused(self.confirm_in_telegram(flow, id=TELEGRAM_ID + 1), "wrong_account")

    def test_telegram_connected_to_somebody_else(self):
        make_telegram_account(TELEGRAM_ID + 1)
        flow = self.flow(self.start_email())
        self.assertEmailRefused(self.confirm_in_telegram(flow, id=TELEGRAM_ID + 1), "wrong_account")

    def test_chat_linked_through_the_bot_does_not_confirm(self):
        CustomUser.objects.filter(pk=self.user.pk).update(telegram_id=TELEGRAM_ID + 1)
        flow = self.flow(self.start_email())
        self.assertEmailRefused(self.confirm_in_telegram(flow, id=TELEGRAM_ID + 1), "wrong_account")

    def test_token_without_the_telegram_id(self):
        flow = self.flow(self.start_email())
        self.assertEmailRefused(self.confirm_in_telegram(flow, id=DROP), "failed")

    def test_all_sessions_ended(self):
        flow = self.flow(self.start_email())
        revoke_all_sessions(self.user)
        self.assertEmailRefused(self.confirm_in_telegram(flow), "failed")

    def test_account_version_moved_on(self):
        flow = self.flow(self.start_email())
        CustomUser.objects.update(session_version=F('session_version') + 1)
        self.assertEmailRefused(self.confirm_in_telegram(flow), 'failed')

    def test_this_session_ended(self):
        flow = self.flow(self.start_email())
        UserSession.objects.all().delete()
        self.assertEmailRefused(self.confirm_in_telegram(flow), "failed")

    def test_banned_meanwhile(self):
        flow = self.flow(self.start_email())
        CustomUser.objects.update(is_banned=True)
        self.assertEmailRefused(self.confirm_in_telegram(flow), "not_allowed")

    def test_password_set_meanwhile(self):
        flow = self.flow(self.start_email())
        CustomUser.objects.update(password=make_user().password)
        self.assertEmailRefused(self.confirm_in_telegram(flow), "not_allowed")

    def test_address_set_meanwhile(self):
        flow = self.flow(self.start_email())
        CustomUser.objects.update(email="support@test.com")
        self.assertEmailRefused(self.confirm_in_telegram(flow), "not_allowed")

    def test_taken_address_gets_the_same_answer_and_only_its_owner_a_letter(self):
        make_user(NEW)
        self.request_address()
        self.assertEqual([message.to for message in mail.outbox], [[NEW]])
        self.assertIn("акаунт уже існує", mail.outbox[0].body)
        self.assertNotIn("confirm?token=", mail.outbox[0].body)
        self.assertIsNone(CustomUser.objects.get(pk=self.user.pk).email)

    def test_address_a_previous_owner_can_take_back(self):
        EmailChangeUndo.objects.create(user=make_user(), old_email=NEW, token_hash="h")
        self.request_address()
        self.assertEqual(mail.outbox, [])

    def test_over_the_limit_per_address_the_answer_is_the_same(self):
        flow = self.flow(self.start_email())
        with mock.patch("users.email_change.consume_email_slot", return_value=False):
            response = self.confirm_in_telegram(flow)
        self.assertEqual(response["Location"], "/me/security?email_requested=1")
        self.assertEqual(mail.outbox, [])
        self.assertFalse(EmailChangeRequest.objects.exists())

    def test_address_taken_between_the_request_and_the_confirmation(self):
        self.request_address()
        make_user(NEW)
        self.assertEqual(self.confirm().status_code, 400)
        self.assertIsNone(CustomUser.objects.get(pk=self.user.pk).email)

    def test_expired_link(self):
        self.request_address()
        EmailChangeRequest.objects.update(created_at=timezone.now() - timedelta(minutes=61))
        self.assertEqual(self.confirm().status_code, 400)
        self.assertIsNone(CustomUser.objects.get().email)

    def test_letter_that_cannot_be_queued_keeps_nothing(self):
        flow = self.flow(self.start_email())
        with mock.patch("users.email_change.send_email_change_confirmation", return_value=False):
            self.assertEmailRefused(self.confirm_in_telegram(flow), "mail_unavailable")

    def test_mail_not_configured(self):
        with mock.patch("users.views.email_configured", return_value=False):
            self.assertEqual(self.start_email().status_code, 503)
        flow = self.flow(self.start_email())
        with mock.patch("users.social_views.email_configured", return_value=False):
            self.assertEmailRefused(self.confirm_in_telegram(flow), "mail_unavailable")

    def test_cancelled_in_telegram(self):
        flow = self.flow(self.start_email())
        response = self.client.get(url("telegram", "callback"), {"error": "access_denied", "state": flow["state"]})
        self.assertEmailRefused(response, "cancelled")

    def test_throttled_return_goes_back_to_the_cabinet(self):
        flow = self.flow(self.start_email())
        with (
            mock.patch("rest_framework.throttling.ScopedRateThrottle.allow_request", return_value=False),
            mock.patch("rest_framework.throttling.ScopedRateThrottle.wait", return_value=1),
        ):
            response = self.come_back("telegram", flow)
        self.assertEmailRefused(response, "throttled")

    def test_bad_address(self):
        response = self.start_email("not-an-address")
        self.assertEqual(response.status_code, 400)
        self.assertIn("new_email", response.json())

    def test_without_a_connected_telegram(self):
        ExternalIdentity.objects.all().delete()
        response = self.start_email()
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(FLOW_COOKIE, response.cookies)

    def test_passwordless_account_with_an_address_gets_the_usual_answer(self):
        CustomUser.objects.update(email="have@test.com")
        response = self.start_email()
        self.assertEqual(response.status_code, 400)
        self.assertIn("Забули пароль", response.json()["detail"])

    def test_connect_asks_for_an_address_first(self):
        response = post_json(self.client, "/api/v1/auth/me/identities/google/connect/", {"password": "x"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("додайте email", response.json()["detail"])


class DeletionTests(StepUpTestCase):
    def delete_account(self):
        return self.confirm_in_telegram(self.flow(self.start_delete()))

    def test_anonymous_gets_401(self):
        self.assertEqual(post_json(Client(), DELETE_URL).status_code, 401)

    def test_deletion_and_cancellation(self):
        response = self.delete_account()
        self.assertEqual(response["Location"], "/login?deletion=scheduled")
        self.assertEqual(response.cookies[settings.AUTH_COOKIE_ACCESS_NAME].value, "")
        self.assertIsNotNone(CustomUser.objects.get().deletion_scheduled_at)
        self.assertFalse(UserSession.objects.exists())
        self.assertEqual(mail.outbox, [])

        self.client.cookies.clear()
        response = self.sign_in("telegram", next_path="/sell")
        self.assertSignedIn(response, self.user, next_path="/me/data")
        self.assertEqual(post_json(self.client, CANCEL_DELETION_URL).status_code, 200)
        self.assertIsNone(CustomUser.objects.get().deletion_scheduled_at)

    def test_another_telegram(self):
        flow = self.flow(self.start_delete())
        self.assertDeletionRefused(self.confirm_in_telegram(flow, id=TELEGRAM_ID + 1), "wrong_account")

    def test_ended_session(self):
        flow = self.flow(self.start_delete())
        UserSession.objects.all().delete()
        self.assertDeletionRefused(self.confirm_in_telegram(flow), "failed")

    def test_password_set_meanwhile(self):
        flow = self.flow(self.start_delete())
        CustomUser.objects.update(password=make_user().password)
        self.assertDeletionRefused(self.confirm_in_telegram(flow), "not_allowed")

    def test_not_available_to_an_account_with_a_password(self):
        CustomUser.objects.update(password=make_user().password)
        # The session token stays valid: the password changed behind the API.
        self.assertEqual(self.start_delete().status_code, 400)

    def test_superuser_is_not_deleted(self):
        flow = self.flow(self.start_delete())
        CustomUser.objects.update(is_superuser=True)
        self.assertDeletionRefused(self.confirm_in_telegram(flow), "not_allowed")

    def test_deletion_with_a_password_sends_to_telegram(self):
        response = self.client.delete(PROFILE_URL, {"password": "x"}, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Telegram", response.json()["detail"])

    def test_a_sign_in_flow_deletes_nothing(self):
        self.assertSignedIn(self.sign_in("telegram"), self.user)
        self.assertIsNone(CustomUser.objects.get().deletion_scheduled_at)

    def test_a_deletion_flow_neither_signs_in_nor_connects(self):
        flow = self.flow(self.start_delete())
        other = make_telegram_account(TELEGRAM_ID + 1)
        response = self.confirm_in_telegram(flow, id=TELEGRAM_ID + 1)
        self.assertDeletionRefused(response, "wrong_account")
        self.assertEqual(other.external_identities.count(), 1)

    def test_a_flow_without_a_purpose_is_refused(self):
        flow = self.flow(self.start_delete())
        del flow["purpose"]
        self.client.cookies[FLOW_COOKIE] = signing.dumps(flow, salt=FLOW_SALT)
        self.assertRefused(self.confirm_in_telegram(flow), "failed", "telegram")
        self.assertIsNone(CustomUser.objects.get().deletion_scheduled_at)

    def test_google_does_not_open_an_account_being_deleted(self):
        user = make_user(ALICE, password=None, deletion_scheduled_at=timezone.now())
        ExternalIdentity.objects.create(user=user, provider="google", subject=GOOGLE_SUB)
        self.assertRefused(self.sign_in("google"), "not_allowed")

    def test_account_with_a_password_being_deleted_is_not_opened_by_telegram(self):
        CustomUser.objects.update(password=make_user().password, deletion_scheduled_at=timezone.now())
        self.assertRefused(self.sign_in("telegram"), "not_allowed", "telegram")

    def test_anonymisation_touches_nobody_else(self):
        other = make_user()
        entry = LogEntry.objects.create(
            user=other,
            content_type=ContentType.objects.get_for_model(other),
            object_id=str(other.pk),
            object_repr=other.email,
            action_flag=CHANGE,
        )
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(anonymize_user(self.user))
        entry.refresh_from_db()
        self.assertEqual(entry.object_repr, other.email)
        self.assertEqual(mail.outbox, [])


class NoAddressSideEffectTests(SocialTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_telegram_account(TELEGRAM_ID, first_name="Оля")

    def test_nothing_is_sent_and_nothing_is_reported_broken(self):
        self.assertFalse(send_email(None, "subject", "body")["queued"])
        self.assertFalse(send_email("", "subject", "body")["queued"])
        self.assertFalse(send_verification_email(self.user))
        self.assertFalse(deliver_or_defer_email(self.user, "subject", "body", kind="moderation_decision"))
        self.assertEqual(mail.outbox, [])
        self.assertFalse(IntegrationHealth.objects.filter(provider_key="email").exclude(last_error="").exists())
        self.assertFalse(DeliveryLog.objects.exists())

    def test_erasing_letters_of_no_address_erases_nothing(self):
        OutboxMessage.objects.create(provider="telegram", recipient="", subject="s", body="b")
        erase_letters((None, ""))
        self.assertEqual(OutboxMessage.objects.count(), 1)

    def test_admin_history_of_others_is_not_searched(self):
        other = make_user()
        entry = LogEntry.objects.create(
            user=other,
            content_type=ContentType.objects.get_for_model(other),
            object_id=str(other.pk),
            object_repr="abc",
            action_flag=CHANGE,
        )
        forget_email_in_admin_history(self.user, None)
        entry.refresh_from_db()
        self.assertEqual(entry.object_repr, "abc")

    def test_bot_question_names_the_account(self):
        TelegramLinkToken.issue(self.user, timezone.now() + timedelta(minutes=5))
        token = TelegramLinkToken.issue(self.user, timezone.now() + timedelta(minutes=5))
        screen = linking.ask(555, token.raw_token)
        self.assertIn(f"без email, №{self.user.pk}, ім&#x27;я «Оля»", screen.text)

    def test_bot_question_says_there_is_no_email_whatever_the_name(self):
        for name, shown in (("v***@gmail.com", "v***@gmail.com"), ("<a>", "&lt;a&gt;")):
            with self.subTest(name=name):
                CustomUser.objects.filter(pk=self.user.pk).update(first_name=name)
                token = TelegramLinkToken.issue(self.user, timezone.now() + timedelta(minutes=5))
                screen = linking.ask(555, token.raw_token)
                self.assertIn(f"<b>без email, №{self.user.pk}, ім&#x27;я «{shown}»</b>", screen.text)

    @override_settings(EMAIL_VERIFICATION_REQUIRED=True, SERVICES_ENABLED=True)
    def test_acting_towards_others_needs_a_confirmed_address(self):
        self.assertSignedIn(self.sign_in("telegram"), self.user)
        for address in (reverse("msg-start"), reverse("report-create"), reverse("service-offer-create", args=[1])):
            with self.subTest(address=address):
                response = post_json(self.client, address)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.json()["code"], "email_not_verified")


class NoAddressAdminTests(SocialTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_telegram_account(TELEGRAM_ID)
        self.operator = make_staff(superuser=True)
        self.model_admin = admin.site._registry[CustomUser]

    def request(self):
        request = RequestFactory().post("/admin/")
        request.user = self.operator
        request._messages = CookieStorage(request)
        return request

    def messages(self, request):
        return " ".join(str(message) for message in request._messages)

    def form(self, user, **data):
        form_class = self.model_admin.get_form(self.request(), user)
        initial = AccountChangeForm._state_of(user)
        return form_class(
            data={"seen_state": initial, "account_types": '["private"]', "import_regions": "[]", **data},
            instance=CustomUser.objects.get(pk=user.pk),
        )

    def errors(self, form):
        form.is_valid()
        return form.non_field_errors()

    def test_role_is_refused(self):
        with self.assertRaisesMessage(RoleGrantError, NO_EMAIL_RIGHTS):
            assign_role(self.user, "broker")
        request = self.request()
        self.model_admin.assign_broker(request, CustomUser.objects.filter(pk=self.user.pk))
        self.assertIn(NO_EMAIL_RIGHTS, self.messages(request))
        self.user.refresh_from_db()
        self.assertEqual((self.user.role, self.user.is_staff), ("buyer", False))
        self.assertEqual(self.user.external_identities.count(), 1)

    def test_rights_in_the_form_are_refused(self):
        self.assertIn(NO_EMAIL_RIGHTS, self.errors(self.form(self.user, is_staff="on")))

    def test_an_address_cannot_be_emptied(self):
        user = make_user()
        self.assertIn(EMAIL_REQUIRED_TO_STAY, self.errors(self.form(user, email="")))

    def test_an_account_without_address_can_be_saved(self):
        self.assertEqual(self.errors(self.form(self.user, email="")), [])

    def test_a_new_account_needs_an_address(self):
        form_class = self.model_admin.get_form(self.request(), None)
        self.assertTrue(issubclass(form_class, AccountAddForm))
        self.assertIn("email", form_class(data={}).errors)

    def test_support_cannot_set_a_password(self):
        client = Client()
        client.force_login(self.operator)
        address = reverse("admin:auth_user_password_change", args=[self.user.pk])
        password = "Zw9!brand-new-passphrase"
        response = client.post(
            address, {"password1": password, "password2": password, "usable_password": "true"}, follow=True
        )
        self.assertContains(response, NO_EMAIL_PASSWORD.split(":")[0])
        self.user.refresh_from_db()
        self.assertFalse(self.user.has_usable_password())
        self.assertEqual(self.user.external_identities.count(), 1)
