"""Email change with double confirmation (ROADMAP 9.15)."""
import re
from datetime import timedelta
from unittest import mock

from django.contrib import admin
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.contrib.messages.storage.cookie import CookieStorage
from django.core import mail
from django.test import Client, RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from audit.models import AuditAction, AuditLog
from integrations.models import OutboxMessage
from site_settings.models import SiteSettings
from telegram_bot.models import TelegramLinkToken
from tests.base import CleanCacheTestCase
from tests.factories import TEST_PASSWORD, auth_client, make_user

from . import email_change, views
from .export import build_user_export
from .jwt import VersionedRefreshToken
from .models import EmailChangeRequest, EmailChangeUndo, OidcIdentity, UserSession
from .oidc import find_user
from .services import anonymize_user, revoke_all_sessions
from .tasks import flush_expired_tokens
from .throttles import consume_email_slot

User = get_user_model()

URL = '/api/v1/auth/me/email/'
CONFIRM_URL = '/api/v1/auth/email-change/confirm/'
CANCEL_URL = '/api/v1/auth/email-change/cancel/'
UNDO_URL = '/api/v1/auth/email-change/undo/'
REGISTER_URL = '/api/v1/auth/register/'
THIEF = 'thief@test.com'
OLD = 'old@test.com'
NEW = 'new@test.com'
WRONG = TEST_PASSWORD[::-1]


def _save_in_admin(user, actor=None, **changed):
    """Saves `user` the way the admin does and returns the messages shown to the operator."""
    request = RequestFactory().post('/admin/')
    request.user = actor or make_user(f'support-{user.pk}@test.com', is_staff=True, is_superuser=True)
    request._messages = CookieStorage(request)
    for field, value in changed.items():
        setattr(user, field, value)
    admin.site._registry[User].save_model(request, user, mock.Mock(changed_data=list(changed)), True)
    return [str(message) for message in request._messages]


def _client(user):
    """Like `auth_client`, but carries the session version, so it survives an earlier password change."""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {VersionedRefreshToken.for_user(user).access_token}')
    return client


def _letter(to):
    letters = [m for m in mail.outbox if m.to == [to]]
    assert len(letters) == 1, (to, len(letters))
    return letters[0]


def _changed_letter(to):
    letters = [m for m in mail.outbox if m.to == [to] and m.subject.endswith('email акаунту змінено')]
    assert len(letters) == 1, (to, len(letters))
    return letters[0].body


def _token(to):
    return re.search(r'/email-change/(?:confirm|cancel|undo)\?token=([\w-]+)', _letter(to).body).group(1)


@override_settings(SITE_URL='https://site.test')
class EmailChangeTestCase(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(
            SimpleRateThrottle.THROTTLE_RATES, {'password_reset': '1000/hour', 'anon': '1000/hour'})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = make_user(OLD)
        self.client = auth_client(self.user)
        self.guest = APIClient()

    def ask(self, new_email=NEW, client=None, password=TEST_PASSWORD):
        return (client or self.client).post(URL, {'new_email': new_email, 'password': password}, format='json')

    def confirm(self, token, client=None):
        return (client or self.guest).post(CONFIRM_URL, {'token': token}, format='json')

    def cancel(self, token):
        return self.guest.post(CANCEL_URL, {'token': token}, format='json')

    def current_email(self):
        return User.objects.get(pk=self.user.pk).email


class RequestTests(EmailChangeTestCase):
    def test_link_goes_to_new_address_and_notice_to_old_without_changing_email(self):
        self.assertEqual(self.ask().status_code, 200)
        self.assertIn('https://site.test/email-change/confirm?token=', _letter(NEW).body)
        self.assertIn('https://site.test/email-change/cancel?token=', _letter(OLD).body)
        self.assertIn('n***@test.com', _letter(OLD).body)
        self.assertNotIn(NEW, _letter(OLD).body)
        self.assertEqual(self.current_email(), OLD)

    def test_answer_says_what_to_do_without_the_letter(self):
        self.assertIn('Якщо листа немає', self.ask().data['detail'])

    def test_tokens_are_stored_hashed(self):
        self.ask()
        stored = EmailChangeRequest.objects.values_list('confirm_hash', 'cancel_hash').get()
        self.assertNotIn(_token(NEW), stored)
        self.assertNotIn(_token(OLD), stored)

    def test_wrong_password_sends_nothing(self):
        self.assertEqual(self.ask(password=WRONG).status_code, 400)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(EmailChangeRequest.objects.count(), 0)

    def test_current_address_is_refused(self):
        self.assertEqual(self.ask('OLD@test.com').status_code, 400)
        self.assertEqual(EmailChangeRequest.objects.count(), 0)

    def test_guest_gets_401_on_every_method(self):
        self.assertEqual(self.guest.get(URL).status_code, 401)
        self.assertEqual(self.guest.post(URL, {}, format='json').status_code, 401)
        self.assertEqual(self.guest.delete(URL).status_code, 401)

    def test_taken_address_gets_the_same_answer_and_no_link(self):
        free = self.ask('free@test.com')
        make_user(NEW)
        mail.outbox.clear()
        taken = self.ask()
        self.assertEqual(taken.status_code, free.status_code)
        self.assertEqual(taken.data, free.data)
        self.assertNotIn('email-change', _letter(NEW).body)
        self.assertEqual(self.client.get(URL).data['pending']['new_email'], NEW)

    def test_account_without_usable_password_is_told_to_set_one(self):
        self.user.set_unusable_password()
        self.user.save()
        client = _client(self.user)
        response = self.ask(client=client)
        self.assertEqual(response.status_code, 400)
        self.assertIn('Забули пароль?', response.data['detail'])
        self.assertIs(client.get(URL).data['has_password'], False)

    def test_password_guessing_is_throttled(self):
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'password_reset': '2/hour'}):
            self.ask(password=WRONG)
            self.ask(password=WRONG)
            self.assertEqual(self.ask(password=WRONG).status_code, 429)

    def test_letters_to_one_address_are_limited_across_accounts(self):
        for n in range(4):
            self.assertEqual(self.ask(client=auth_client(make_user(f'u{n}@test.com'))).status_code, 200)
        self.assertEqual(len([m for m in mail.outbox if m.to == [NEW]]), 3)
        self.assertEqual(EmailChangeRequest.objects.count(), 3)

    def test_no_confirmation_link_when_the_notice_cannot_be_queued(self):
        with mock.patch('users.email_change.send_email_change_notice', return_value=False):
            self.assertEqual(self.ask().status_code, 503)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(EmailChangeRequest.objects.count(), 0)

    @override_settings(SITE_URL='')
    def test_without_site_url_answers_503(self):
        self.assertEqual(self.ask().status_code, 503)
        self.assertEqual(EmailChangeRequest.objects.count(), 0)

    def test_pending_request_is_visible_to_its_owner_only(self):
        other = auth_client(make_user())
        self.assertEqual(other.get(URL).data['pending'], None)
        self.ask()
        self.ask('theirs@test.com', client=other)
        self.assertEqual(self.client.get(URL).data['pending']['new_email'], NEW)
        self.assertEqual(other.get(URL).data['pending']['new_email'], 'theirs@test.com')

    def test_delete_drops_only_my_request(self):
        other = make_user()
        self.ask()
        self.ask('second@test.com', client=auth_client(other))
        self.assertEqual(self.client.delete(URL).status_code, 204)
        self.assertEqual(list(EmailChangeRequest.objects.values_list('user_id', flat=True)), [other.pk])


class ConfirmTests(EmailChangeTestCase):
    def setUp(self):
        super().setUp()
        self.ask()
        self.confirm_token = _token(NEW)
        self.cancel_token = _token(OLD)

    def assert_refused(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.current_email(), OLD)

    def test_confirmation_changes_and_verifies_the_address(self):
        User.objects.filter(pk=self.user.pk).update(is_email_verified=False)
        response = self.confirm(self.confirm_token)
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.data['signed_in'], False)
        user = User.objects.get(pk=self.user.pk)
        self.assertEqual(user.email, NEW)
        self.assertIs(user.is_email_verified, True)

    def test_other_sessions_end_after_the_change(self):
        self.confirm(self.confirm_token)
        self.assertEqual(self.client.get('/api/v1/auth/profile/').status_code, 401)

    def test_the_signed_in_owner_who_confirms_stays_signed_in(self):
        response = self.confirm(self.confirm_token, client=self.client)
        self.assertIs(response.data['signed_in'], True)
        fresh = APIClient()
        fresh.cookies['access'] = response.cookies['access'].value
        self.assertEqual(fresh.get('/api/v1/auth/profile/').status_code, 200)

    def test_another_signed_in_user_gets_no_session_of_the_owner(self):
        response = self.confirm(self.confirm_token, client=auth_client(make_user()))
        self.assertIs(response.data['signed_in'], False)
        self.assertNotIn('access', response.cookies)

    def test_token_works_once(self):
        self.confirm(self.confirm_token)
        self.assertEqual(self.confirm(self.confirm_token).status_code, 400)
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.USER_EMAIL_CHANGE).count(), 1)

    def test_parallel_confirmations_apply_once(self):
        lock_user = email_change._lock_user
        competitor = []

        def competitor_wins_first(pk):
            if not competitor:
                competitor.append(None)
                competitor[0] = email_change.confirm_email_change(self.confirm_token)
            return lock_user(pk)

        with mock.patch.object(email_change, '_lock_user', competitor_wins_first):
            late = email_change.confirm_email_change(self.confirm_token)
        self.assertEqual(competitor[0].user.email, NEW)
        self.assertIsNone(late)
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.USER_EMAIL_CHANGE).count(), 1)

    def test_request_made_while_confirming_wins(self):
        lock_user = email_change._lock_user
        competitor = []

        def newer_request_first(pk):
            if not competitor:
                competitor.append(True)
                email_change.request_email_change(User.objects.get(pk=pk), 'newer@test.com', TEST_PASSWORD)
            return lock_user(pk)

        with mock.patch.object(email_change, '_lock_user', newer_request_first):
            late = email_change.confirm_email_change(self.confirm_token)
        self.assertIsNone(late)
        self.assertEqual(self.current_email(), OLD)

    def test_expired_link_is_refused(self):
        EmailChangeRequest.objects.update(created_at=timezone.now() - timedelta(minutes=61))
        self.assert_refused(self.confirm(self.confirm_token))

    @override_settings(EMAIL_CHANGE_TTL_MINUTES=120)
    def test_lifetime_comes_from_settings(self):
        EmailChangeRequest.objects.update(created_at=timezone.now() - timedelta(minutes=61))
        self.assertEqual(self.confirm(self.confirm_token).status_code, 200)

    def test_newer_request_voids_both_old_links(self):
        mail.outbox.clear()
        self.ask('newer@test.com')
        self.assert_refused(self.confirm(self.confirm_token))
        self.assertEqual(self.cancel(self.cancel_token).status_code, 400)
        self.assertEqual(self.confirm(_token('newer@test.com')).status_code, 200)

    def test_password_change_voids_the_link(self):
        user = User.objects.get(pk=self.user.pk)
        user.set_password(TEST_PASSWORD * 2)
        user.save()
        self.assertEqual(_client(user).get(URL).data['pending'], None)
        self.assert_refused(self.confirm(self.confirm_token))

    def test_address_changed_elsewhere_voids_the_link(self):
        User.objects.filter(pk=self.user.pk).update(email='admin-set@test.com')
        self.assertEqual(self.confirm(self.confirm_token).status_code, 400)
        self.assertEqual(self.current_email(), 'admin-set@test.com')

    def test_blocked_account_cannot_confirm(self):
        User.objects.filter(pk=self.user.pk).update(is_banned=True)
        self.assert_refused(self.confirm(self.confirm_token))

    def test_account_scheduled_for_deletion_cannot_confirm(self):
        User.objects.filter(pk=self.user.pk).update(deletion_scheduled_at=timezone.now())
        self.assert_refused(self.confirm(self.confirm_token))

    def test_address_taken_meanwhile_gets_the_invalid_link_answer(self):
        make_user(NEW)
        response = self.confirm(self.confirm_token)
        self.assert_refused(response)
        self.assertEqual(response.data, self.confirm('no-such-token').data)

    def test_cancel_token_does_not_confirm_and_confirm_token_does_not_cancel(self):
        self.assert_refused(self.confirm(self.cancel_token))
        self.assertEqual(self.cancel(self.confirm_token).status_code, 400)

    def test_cancel_link_stops_the_change_and_works_once(self):
        self.assertEqual(self.cancel(self.cancel_token).status_code, 200)
        self.assertEqual(self.cancel(self.cancel_token).status_code, 400)
        self.assert_refused(self.confirm(self.confirm_token))

    def test_expired_cancel_link_is_refused(self):
        EmailChangeRequest.objects.update(created_at=timezone.now() - timedelta(minutes=61))
        self.assertEqual(self.cancel(self.cancel_token).status_code, 400)

    def test_another_users_cancel_link_leaves_my_request(self):
        mail.outbox.clear()
        self.ask('theirs@test.com', client=auth_client(make_user('other@test.com')))
        self.assertEqual(self.cancel(_token('other@test.com')).status_code, 200)
        self.assertEqual(list(EmailChangeRequest.objects.values_list('user_id', flat=True)), [self.user.pk])

    def test_cancel_works_after_the_password_limit_is_used_up(self):
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'password_reset': '1/hour'}):
            self.ask(password=WRONG)
            self.assertEqual(self.ask(password=WRONG).status_code, 429)
            response = self.client.post(CANCEL_URL, {'token': self.cancel_token}, format='json')
        self.assertEqual(response.status_code, 200)

    def test_links_are_limited_by_address_even_when_signed_in(self):
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'email_link': '1/hour'}):
            self.cancel('no-such-token')
            response = auth_client(make_user()).post(CANCEL_URL, {'token': self.cancel_token}, format='json')
        self.assertEqual(response.status_code, 429)

    def test_link_routes_reject_get(self):
        self.assertEqual(self.guest.get(CONFIRM_URL).status_code, 405)
        self.assertEqual(self.guest.get(CANCEL_URL).status_code, 405)

    def test_audit_entry_has_no_addresses(self):
        self.confirm(self.confirm_token)
        entry = AuditLog.objects.get(action=AuditAction.USER_EMAIL_CHANGE)
        self.assertEqual(entry.target_repr, f'customuser#{self.user.pk}')
        self.assertEqual((entry.reason, entry.before, entry.after), ('', None, None))

    def test_old_address_leaves_the_admin_history(self):
        entry = LogEntry.objects.create(
            user=make_user(), content_type=ContentType.objects.get_for_model(User),
            object_id=str(self.user.pk), object_repr=OLD, action_flag=CHANGE,
        )
        self.confirm(self.confirm_token)
        entry.refresh_from_db()
        self.assertEqual(entry.object_repr, f'customuser#{self.user.pk}')

    def test_sso_link_stays_and_still_finds_the_account(self):
        OidcIdentity.objects.create(user=self.user, sub='kc-1')
        self.confirm(self.confirm_token)
        self.assertEqual(find_user({'sub': 'kc-1'}).email, NEW)

    def test_export_shows_the_pending_request(self):
        rows = build_user_export(self.user)['email_change_requests']
        self.assertEqual([row['new_email'] for row in rows], [NEW])

    def test_anonymization_drops_the_pending_request(self):
        anonymize_user(self.user)
        self.assertEqual(EmailChangeRequest.objects.count(), 0)

    def test_daily_cleanup_drops_expired_requests_only(self):
        fresh = make_user()
        self.ask('fresh@test.com', client=auth_client(fresh))
        EmailChangeRequest.objects.filter(user=self.user).update(created_at=timezone.now() - timedelta(minutes=61))
        flush_expired_tokens()
        self.assertEqual(list(EmailChangeRequest.objects.values_list('user_id', flat=True)), [fresh.pk])


class UndoTestCase(EmailChangeTestCase):
    def change(self, new_email=NEW, old_email=OLD):
        """Changes the address of `self.user` and returns the undo token the previous one received."""
        mail.outbox.clear()
        self.assertEqual(self.ask(new_email, client=_client(self.fresh_user())).status_code, 200)
        self.assertEqual(self.confirm(_token(new_email)).status_code, 200)
        letter = [m for m in mail.outbox if m.to == [old_email] and 'undo?token=' in m.body]
        self.assertEqual(len(letter), 1)
        return re.search(r'undo\?token=([\w-]+)', letter[0].body).group(1)

    def undo(self, token, client=None):
        return (client or self.guest).post(UNDO_URL, {'token': token}, format='json')

    def fresh_user(self):
        return User.objects.get(pk=self.user.pk)

    def age_undo(self, days):
        EmailChangeUndo.objects.update(created_at=timezone.now() - timedelta(days=days))


class UndoTests(UndoTestCase):
    def test_previous_address_gets_a_link_and_the_token_is_stored_hashed(self):
        token = self.change()
        letter = mail.outbox[-1]
        self.assertEqual(letter.to, [OLD])
        self.assertIn('https://site.test/email-change/undo?token=', letter.body)
        self.assertNotIn(NEW, letter.body)
        self.assertNotEqual(EmailChangeUndo.objects.get().token_hash, token)

    def test_undo_restores_the_address_and_locks_out_the_password_and_sessions(self):
        token = self.change(THIEF)
        thief = _client(self.fresh_user())
        self.assertEqual(self.undo(token).status_code, 200)
        user = self.fresh_user()
        self.assertEqual(user.email, OLD)
        self.assertIs(user.has_usable_password(), False)
        self.assertEqual(thief.get('/api/v1/auth/profile/').status_code, 401)

    def test_link_survives_a_new_password_of_the_thief(self):
        token = self.change(THIEF)
        user = self.fresh_user()
        user.set_password(TEST_PASSWORD * 2)
        user.save()
        self.assertEqual(self.undo(token).status_code, 200)
        self.assertEqual(self.current_email(), OLD)

    def test_link_works_once(self):
        token = self.change()
        self.undo(token)
        self.assertEqual(self.undo(token).status_code, 400)

    def test_expired_link_is_refused(self):
        token = self.change()
        self.age_undo(8)
        self.assertEqual(self.undo(token).status_code, 400)
        self.assertEqual(self.current_email(), NEW)

    @override_settings(EMAIL_CHANGE_UNDO_DAYS=30)
    def test_lifetime_comes_from_settings(self):
        token = self.change()
        self.age_undo(8)
        self.assertEqual(self.undo(token).status_code, 200)

    def test_oldest_address_wins_over_further_changes(self):
        owner_link = self.change(THIEF)
        thief_link = self.change('thief2@test.com', old_email=THIEF)
        self.assertEqual(self.undo(owner_link).status_code, 200)
        self.assertEqual(self.current_email(), OLD)
        self.assertEqual(self.undo(thief_link).status_code, 400)

    def test_undo_of_a_later_change_keeps_the_earlier_link(self):
        owner_link = self.change(THIEF)
        thief_link = self.change('thief2@test.com', old_email=THIEF)
        self.assertEqual(self.undo(thief_link).status_code, 200)
        self.assertEqual(self.current_email(), THIEF)
        self.assertEqual(self.undo(owner_link).status_code, 200)
        self.assertEqual(self.current_email(), OLD)

    def test_link_voided_while_it_is_being_used_does_nothing(self):
        owner_link = self.change(THIEF)
        thief_link = self.change('thief2@test.com', old_email=THIEF)
        lock_user = email_change._lock_user
        competitor = []

        def owner_first(pk):
            if not competitor:
                competitor.append(None)
                email_change.undo_email_change(owner_link)
            return lock_user(pk)

        with mock.patch.object(email_change, '_lock_user', owner_first):
            late = email_change.undo_email_change(thief_link)
        self.assertIsNone(late)
        self.assertEqual(self.current_email(), OLD)

    def test_undo_drops_pending_request_and_telegram_link_token(self):
        token = self.change(THIEF)
        self.ask('next@test.com', client=_client(self.fresh_user()))
        TelegramLinkToken.objects.create(user=self.user, token_hash='x', expires_at=timezone.now())
        self.undo(token)
        self.assertEqual(EmailChangeRequest.objects.count(), 0)
        self.assertEqual(TelegramLinkToken.objects.count(), 0)

    def test_undo_drops_an_sso_link_added_since_the_change(self):
        token = self.change(THIEF)
        OidcIdentity.objects.create(user=self.user, sub='thief-kc')
        self.undo(token)
        self.assertEqual(OidcIdentity.objects.count(), 0)

    def test_undo_keeps_an_sso_link_made_before_the_change(self):
        OidcIdentity.objects.create(user=self.user, sub='owner-kc')
        self.undo(self.change(THIEF))
        self.assertEqual(list(OidcIdentity.objects.values_list('sub', flat=True)), ['owner-kc'])

    def test_undo_cancels_a_deletion_asked_for_since_the_change(self):
        token = self.change(THIEF)
        User.objects.filter(pk=self.user.pk).update(deletion_scheduled_at=timezone.now())
        self.undo(token)
        self.assertIsNone(self.fresh_user().deletion_scheduled_at)

    def test_deleted_account_is_not_restored(self):
        token = self.change()
        User.objects.filter(pk=self.user.pk).update(deleted_at=timezone.now())
        self.assertEqual(self.undo(token).status_code, 400)
        self.assertEqual(self.current_email(), NEW)

    def test_address_given_away_by_hand_answers_as_an_invalid_link(self):
        token = self.change()
        make_user(OLD)
        self.assertEqual(self.undo(token).status_code, 400)
        self.assertEqual(self.current_email(), NEW)

    def test_signed_in_holder_loses_the_cookies(self):
        token = self.change(THIEF)
        response = self.undo(token, client=_client(self.fresh_user()))
        self.assertEqual(response.cookies['refresh'].value, '')

    def test_another_signed_in_user_keeps_the_cookies(self):
        response = self.undo(self.change(), client=auth_client(make_user()))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('refresh', response.cookies)

    def test_undo_lifts_the_login_lockout_of_the_address(self):
        token = self.change()
        with mock.patch('users.views.lockout.reset') as reset:
            self.undo(token)
        reset.assert_called_once_with(OLD)

    def test_owner_sets_a_new_password_through_the_reset(self):
        self.undo(self.change(THIEF))
        mail.outbox.clear()
        response = self.guest.post('/api/v1/auth/password-reset/', {'email': OLD}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertIn('password-reset/confirm', _letter(OLD).body)

    def test_audit_entry_has_no_addresses(self):
        self.undo(self.change())
        entry = AuditLog.objects.get(action=AuditAction.USER_EMAIL_RESTORE)
        self.assertEqual(entry.target_repr, f'customuser#{self.user.pk}')
        self.assertEqual((entry.reason, entry.before, entry.after), ('', None, None))

    def test_replaced_address_leaves_the_admin_history(self):
        token = self.change(THIEF)
        entry = LogEntry.objects.create(
            user=make_user(), content_type=ContentType.objects.get_for_model(User),
            object_id=str(self.user.pk), object_repr=THIEF, action_flag=CHANGE,
        )
        self.undo(token)
        entry.refresh_from_db()
        self.assertEqual(entry.object_repr, f'customuser#{self.user.pk}')

    def test_link_route_rejects_get(self):
        self.assertEqual(self.guest.get(UNDO_URL).status_code, 405)


class OldAddressTests(UndoTestCase):
    def register(self, email):
        data = {
            'email': email, 'password': TEST_PASSWORD, 'password2': TEST_PASSWORD,
            'agreed_to_terms': True, 'confirmed_age_18': True,
        }
        with mock.patch('users.views.require_captcha'):
            return APIClient().post(REGISTER_URL, data, format='json')

    def accounts_at(self, email):
        return User.objects.filter(email=email).count()

    def test_registration_cannot_take_it_and_answers_as_usual(self):
        free = self.register('free@test.com')
        self.change()
        mail.outbox.clear()
        reserved = self.register(OLD)
        self.assertEqual(reserved.status_code, free.status_code)
        self.assertEqual(reserved.data, {**free.data, 'email': OLD})
        self.assertEqual(self.accounts_at(OLD), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_registration_can_take_it_after_the_period(self):
        self.change()
        self.age_undo(8)
        self.register(OLD)
        self.assertEqual(self.accounts_at(OLD), 1)

    def test_another_account_gets_no_link_and_the_same_answer(self):
        self.change()
        mail.outbox.clear()
        client = auth_client(make_user('other@test.com'))
        response = self.ask(OLD, client=client)
        free = self.ask('free@test.com', client=client)
        self.assertEqual((response.status_code, response.data), (free.status_code, free.data))
        self.assertEqual([m for m in mail.outbox if m.to == [OLD]], [])

    def test_request_made_before_the_reservation_cannot_be_confirmed(self):
        other = make_user('other@test.com')
        EmailChangeUndo.objects.create(user=self.user, old_email='held@test.com', token_hash='h')
        EmailChangeUndo.objects.update(created_at=timezone.now() - timedelta(days=8))
        self.ask('held@test.com', client=auth_client(other))
        token = _token('held@test.com')
        EmailChangeUndo.objects.update(created_at=timezone.now())
        self.assertEqual(self.confirm(token).status_code, 400)

    def test_the_account_itself_can_change_back(self):
        self.change()
        mail.outbox.clear()
        self.assertEqual(self.ask(OLD, client=_client(self.fresh_user())).status_code, 200)
        self.assertEqual(self.confirm(_token(OLD)).status_code, 200)
        self.assertEqual(self.current_email(), OLD)

    def test_export_has_it(self):
        self.change()
        rows = build_user_export(self.fresh_user())['previous_emails']
        self.assertEqual([row['old_email'] for row in rows], [OLD])

    def test_anonymization_removes_it_and_the_letters_to_it(self):
        self.change()
        OutboxMessage.objects.create(provider='email', recipient=OLD, subject='s', body='b')
        anonymize_user(self.fresh_user())
        self.assertEqual(EmailChangeUndo.objects.count(), 0)
        self.assertEqual(OutboxMessage.objects.filter(recipient=OLD).count(), 0)

    def test_daily_cleanup_removes_it_after_the_period_only(self):
        self.change()
        flush_expired_tokens()
        self.assertEqual(EmailChangeUndo.objects.count(), 1)
        self.age_undo(8)
        flush_expired_tokens()
        self.assertEqual(EmailChangeUndo.objects.count(), 0)


class ReturningAddressTests(UndoTestCase):
    def test_return_to_the_previous_address_leaves_no_link_to_the_address_in_between(self):
        owner_link = self.change(THIEF)
        mail.outbox.clear()
        self.assertEqual(self.ask(OLD, client=_client(self.fresh_user())).status_code, 200)
        self.assertEqual(self.confirm(_token(OLD)).status_code, 200)
        self.assertEqual(EmailChangeUndo.objects.count(), 0)
        self.assertNotIn('undo?token=', _changed_letter(THIEF))
        self.assertIn('зверніться до підтримки', _changed_letter(THIEF))
        self.assertEqual(self.undo(owner_link).status_code, 400)
        self.assertEqual(self.current_email(), OLD)

    def test_later_links_die_and_earlier_ones_stay(self):
        first = self.change(THIEF)
        middle = self.change('thief2@test.com', old_email=THIEF)
        last = self.change('thief3@test.com', old_email='thief2@test.com')
        mail.outbox.clear()
        self.assertEqual(self.ask(THIEF, client=_client(self.fresh_user())).status_code, 200)
        self.assertEqual(self.confirm(_token(THIEF)).status_code, 200)
        self.assertEqual(self.undo(middle).status_code, 400)
        self.assertEqual(self.undo(last).status_code, 400)
        self.assertEqual(self.undo(first).status_code, 200)

    def test_an_expired_link_does_not_count_as_a_return(self):
        self.change(THIEF)
        self.age_undo(8)
        self.change(OLD, old_email=THIEF)


class ReturnNeedsNewPasswordTests(UndoTestCase):
    def ask_to_return(self):
        self.change(THIEF)
        mail.outbox.clear()
        self.assertEqual(self.ask(OLD, client=_client(self.fresh_user())).status_code, 200)
        return _token(OLD)

    def test_password_and_sessions_end_and_the_opening_browser_gets_no_new_one(self):
        token = self.ask_to_return()
        client = _client(self.fresh_user())
        response = self.confirm(token, client=client)
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.data['signed_in'], False)
        self.assertIs(response.data['password_reset_required'], True)
        self.assertEqual(response.cookies['refresh'].value, '')
        self.assertIs(self.fresh_user().has_usable_password(), False)
        self.assertEqual(client.get('/api/v1/auth/profile/').status_code, 401)

    def test_the_letter_to_the_restored_address_says_so(self):
        self.ask_to_return()
        body = _letter(OLD).body
        self.assertIn('старий пароль перестане діяти', body)
        self.assertIn('https://site.test/password-reset', body)

    def test_privileged_accounts_too(self):
        User.objects.filter(pk=self.user.pk).update(is_staff=True, is_superuser=True)
        self.assertEqual(self.ask(THIEF, client=_client(self.fresh_user())).status_code, 200)
        self.assertEqual(self.confirm(_token(THIEF)).status_code, 200)
        mail.outbox.clear()
        self.assertEqual(self.ask(OLD, client=_client(self.fresh_user())).status_code, 200)
        self.assertEqual(self.confirm(_token(OLD)).status_code, 200)
        self.assertIs(self.fresh_user().has_usable_password(), False)

    def test_an_ordinary_change_keeps_the_password(self):
        self.ask()
        self.assertNotIn('пароль перестане', _letter(NEW).body)
        response = self.confirm(_token(NEW))
        self.assertIs(response.data['password_reset_required'], False)
        self.assertIs(self.fresh_user().has_usable_password(), True)


class UndoDropsBindingsTests(UndoTestCase):
    def bind(self, **fields):
        User.objects.filter(pk=self.user.pk).update(**fields)

    def test_telegram_is_unlinked_with_the_phone_resting_on_it(self):
        token = self.change(THIEF)
        self.bind(telegram_id=7001, verified_phone='+380670000001', phone_verified_at=timezone.now())
        self.assertEqual(self.undo(token).status_code, 200)
        user = self.fresh_user()
        self.assertEqual((user.telegram_id, user.verified_phone, user.phone_verified_at), (None, None, None))

    def test_phone_verified_since_the_change_is_dropped_without_telegram(self):
        token = self.change(THIEF)
        self.bind(verified_phone='+380670000001', phone_verified_at=timezone.now())
        self.undo(token)
        user = self.fresh_user()
        self.assertEqual((user.verified_phone, user.phone_verified_at), (None, None))

    def test_phone_verified_before_the_change_stays_without_telegram(self):
        self.bind(verified_phone='+380670000001', phone_verified_at=timezone.now() - timedelta(days=1))
        self.undo(self.change(THIEF))
        self.assertEqual(self.fresh_user().verified_phone, '+380670000001')

    def test_the_letter_with_the_link_warns_about_telegram_and_phone(self):
        self.change()
        self.assertIn('Telegram буде відв\'язано разом із підтвердженням телефону', mail.outbox[-1].body)


class UndoNoticeTests(UndoTestCase):
    def restore(self):
        token = self.change(THIEF)
        mail.outbox.clear()
        self.assertEqual(self.undo(token).status_code, 200)
        return _letter(THIEF).body

    def test_replaced_address_is_told_with_the_support_contacts(self):
        SiteSettings.objects.update_or_create(
            pk=1, defaults={'support_email': 'help@site.test', 'phone': '+380440000000'})
        body = self.restore()
        self.assertIn('повернуто на попередній email', body)
        self.assertIn('help@site.test', body)
        self.assertIn('+380440000000', body)
        self.assertNotIn(OLD, body)

    def test_no_support_block_without_contacts(self):
        self.assertNotIn('зверніться до підтримки', self.restore())


class PrivilegedAccountTests(UndoTestCase):
    def test_staff_and_superuser_get_a_letter_without_a_link(self):
        for field in ('is_staff', 'is_superuser'):
            with self.subTest(field=field):
                self.user = make_user(f'{field}@test.com', **{field: True})
                mail.outbox.clear()
                self.ask(f'moved-{field}@test.com', client=_client(self.user))
                self.assertEqual(self.confirm(_token(f'moved-{field}@test.com')).status_code, 200)
                body = _changed_letter(f'{field}@test.com')
                self.assertNotIn('undo?token=', body)

    def test_a_link_issued_earlier_answers_as_an_invalid_one(self):
        for field in ('is_staff', 'is_superuser'):
            with self.subTest(field=field):
                EmailChangeUndo.objects.all().delete()
                User.objects.filter(pk=self.user.pk).update(email=OLD, is_staff=False, is_superuser=False)
                token = self.change()
                User.objects.filter(pk=self.user.pk).update(**{field: True})
                response = self.undo(token)
                self.assertEqual(
                    (response.status_code, response.data), (400, self.undo('no-such-token').data))
                self.assertEqual(self.current_email(), NEW)


class UnsentNoticeTests(EmailChangeTestCase):
    def test_nothing_changes_when_the_letter_with_the_link_cannot_be_queued(self):
        self.ask()
        token = _token(NEW)
        with mock.patch('users.email_change.send_email_changed_notice', return_value=False):
            self.assertEqual(self.confirm(token).status_code, 503)
        self.assertEqual(self.current_email(), OLD)
        self.assertEqual(EmailChangeUndo.objects.count(), 0)
        self.assertEqual(self.client.get('/api/v1/auth/profile/').status_code, 200)
        self.assertEqual(self.confirm(token).status_code, 200)


class SupportChangesEmailTests(UndoTestCase):
    def save_in_admin(self, actor=None, **changed):
        return _save_in_admin(self.fresh_user(), actor, **changed)

    def test_links_and_sessions_of_the_account_end(self):
        token = self.change(THIEF)
        self.ask('next@test.com', client=_client(self.fresh_user()))
        session = _client(self.fresh_user())
        self.save_in_admin(email='support-set@test.com')
        self.assertEqual(EmailChangeUndo.objects.count(), 0)
        self.assertEqual(EmailChangeRequest.objects.count(), 0)
        self.assertEqual(session.get('/api/v1/auth/profile/').status_code, 401)
        self.assertEqual(self.undo(token).status_code, 400)
        self.assertEqual(self.current_email(), 'support-set@test.com')

    def test_another_edit_keeps_them(self):
        self.change(THIEF)
        session = _client(self.fresh_user())
        self.save_in_admin(first_name='Name')
        self.assertEqual(EmailChangeUndo.objects.count(), 1)
        self.assertEqual(session.get('/api/v1/auth/profile/').status_code, 200)

    def test_another_accounts_links_stay(self):
        self.change(THIEF)
        EmailChangeUndo.objects.create(user=make_user(), old_email='theirs@test.com', token_hash='theirs')
        self.save_in_admin(email='support-set@test.com')
        self.assertEqual(list(EmailChangeUndo.objects.values_list('token_hash', flat=True)), ['theirs'])

    def test_nothing_is_saved_when_the_clean_up_fails(self):
        with mock.patch('users.admin.drop_email_changes', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.save_in_admin(email='support-set@test.com')
        self.assertEqual(self.current_email(), OLD)


class GiveAccountBackTests(UndoTestCase):
    """Every way back to the owner leaves the thief with nothing."""

    def bind_as_thief(self, when=None):
        User.objects.filter(pk=self.user.pk).update(
            telegram_id=7001, verified_phone='+380670000001', phone_verified_at=when or timezone.now())
        OidcIdentity.objects.create(user=self.user, sub='thief-kc')
        TelegramLinkToken.objects.create(user=self.user, token_hash='thief', expires_at=timezone.now())

    def by_link(self, owner_link):
        self.assertEqual(self.undo(owner_link).status_code, 200)

    def by_return(self, owner_link):
        mail.outbox.clear()
        self.assertEqual(self.ask(OLD, client=_client(self.fresh_user())).status_code, 200)
        self.assertEqual(self.confirm(_token(OLD)).status_code, 200)

    def by_support(self, owner_link):
        _save_in_admin(self.fresh_user(), email=OLD)

    def test_nothing_of_the_thief_is_left(self):
        for way in (self.by_link, self.by_return, self.by_support):
            with self.subTest(way=way.__name__):
                User.objects.all().delete()
                self.user = make_user(OLD)
                owner_link = self.change(THIEF)
                thief_link = self.change('thief2@test.com', old_email=THIEF)
                self.bind_as_thief()
                self.ask('next@test.com', client=_client(self.fresh_user()))
                # A return cannot be confirmed while a deletion is scheduled.
                if way != self.by_return:
                    User.objects.filter(pk=self.user.pk).update(deletion_scheduled_at=timezone.now())
                thief = _client(self.fresh_user())
                UserSession.objects.create(user=self.user, sid='thief', device='d')
                mail.outbox.clear()

                way(owner_link)

                user = self.fresh_user()
                self.assertEqual(user.email, OLD)
                self.assertIs(user.has_usable_password(), False)
                self.assertEqual((user.telegram_id, user.verified_phone, user.phone_verified_at), (None, None, None))
                self.assertIsNone(user.deletion_scheduled_at)
                for model in (OidcIdentity, TelegramLinkToken, EmailChangeRequest, EmailChangeUndo, UserSession):
                    self.assertEqual(model.objects.filter(user=user).count(), 0, model.__name__)
                self.assertEqual(thief.get('/api/v1/auth/profile/').status_code, 401)
                self.assertEqual(self.undo(thief_link).status_code, 400)

    def test_what_was_bound_before_the_change_survives_a_return_by_the_owner(self):
        for way in (self.by_link, self.by_return):
            with self.subTest(way=way.__name__):
                User.objects.all().delete()
                self.user = make_user(OLD)
                User.objects.filter(pk=self.user.pk).update(
                    verified_phone='+380670000002', phone_verified_at=timezone.now() - timedelta(days=1))
                OidcIdentity.objects.create(user=self.user, sub='owner-kc')
                way(self.change(THIEF))
                self.assertEqual(self.fresh_user().verified_phone, '+380670000002')
                self.assertEqual(OidcIdentity.objects.filter(user=self.user).count(), 1)

    def test_support_drops_what_was_bound_at_any_time(self):
        self.bind_as_thief(when=timezone.now() - timedelta(days=30))
        User.objects.filter(pk=self.user.pk).update(telegram_id=None)
        self.change(THIEF)
        _save_in_admin(self.fresh_user(), email=OLD)
        self.assertEqual(self.fresh_user().verified_phone, None)
        self.assertEqual(OidcIdentity.objects.count(), 0)

    def test_support_is_told_to_send_the_user_to_the_password_reset(self):
        shown = _save_in_admin(self.fresh_user(), email='support-set@test.com')
        self.assertEqual(len(shown), 1)
        self.assertIn('Забули пароль?', shown[0])

    def test_an_admin_changing_their_own_email_keeps_the_password_and_the_links(self):
        self.bind_as_thief()
        User.objects.filter(pk=self.user.pk).update(is_staff=True, is_superuser=True)
        session = _client(self.fresh_user())
        shown = _save_in_admin(self.fresh_user(), actor=self.fresh_user(), email='mine@test.com')
        user = self.fresh_user()
        self.assertEqual(shown, [])
        self.assertIs(user.check_password(TEST_PASSWORD), True)
        self.assertEqual(user.telegram_id, 7001)
        self.assertEqual(OidcIdentity.objects.count(), 1)
        self.assertEqual(session.get('/api/v1/auth/profile/').status_code, 401)

    def test_the_letter_about_a_return_names_what_is_dropped(self):
        self.change(THIEF)
        mail.outbox.clear()
        self.ask(OLD, client=_client(self.fresh_user()))
        body = _letter(OLD).body
        self.assertIn('Telegram буде відв\'язано разом із підтвердженням телефону', body)
        self.assertIn('вхід через SSO', body)


@override_settings(TELEGRAM_BOT_USERNAME='autoforyou_bot')
class StaleRequestTests(EmailChangeTestCase):
    """A request authenticated before the account was given back, reaching the lock after it."""

    def setUp(self):
        super().setUp()
        self.stale = APIClient()
        self.stale.force_authenticate(User.objects.get(pk=self.user.pk))

    def give_back(self):
        revoke_all_sessions(User.objects.get(pk=self.user.pk))

    def test_cannot_ask_for_an_email_change(self):
        self.give_back()
        self.assertEqual(self.ask(client=self.stale).status_code, 401)
        self.assertEqual(EmailChangeRequest.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_the_password_is_checked_again_under_the_lock(self):
        User.objects.filter(pk=self.user.pk).update(password=make_password(WRONG))
        self.assertEqual(self.ask(client=self.stale).status_code, 400)
        self.assertEqual(EmailChangeRequest.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_cannot_get_a_telegram_link_token(self):
        self.give_back()
        with mock.patch('telegram_bot.views.telegram_real_ready', return_value=True):
            self.assertEqual(self.stale.post('/api/v1/telegram/link-token/').status_code, 401)
        self.assertEqual(TelegramLinkToken.objects.count(), 0)

    def test_cannot_schedule_the_deletion_of_the_account(self):
        self.give_back()
        response = self.stale.delete('/api/v1/auth/profile/', {'password': TEST_PASSWORD}, format='json')
        self.assertEqual(response.status_code, 401)
        self.assertIsNone(User.objects.get(pk=self.user.pk).deletion_scheduled_at)

    def test_cannot_end_the_other_sessions_and_get_a_new_one(self):
        refresh = VersionedRefreshToken.for_user(self.user)
        refresh['sid'] = 'mine'
        UserSession.objects.create(user=self.user, sid='mine', device='d')
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh.access_token}')
        proven = views._holds_refresh_of_this_session

        def given_back_after_the_check(request):
            held = proven(request)
            self.give_back()
            return held

        with mock.patch.object(views, '_holds_refresh_of_this_session', given_back_after_the_check):
            response = client.post('/api/v1/auth/me/sessions/end-others/', {'refresh': str(refresh)}, format='json')
        self.assertEqual(response.status_code, 401)
        self.assertNotIn('access', response.cookies)
        self.assertEqual(User.objects.get(pk=self.user.pk).session_version, self.user.session_version + 1)


class StaleAdminPageTests(UndoTestCase):
    """The change page posts every field back, so an old page must not undo what happened since it was opened."""

    def setUp(self):
        super().setUp()
        self.undo_token = self.change(THIEF)
        self.support = make_user('support@test.com', is_staff=True, is_superuser=True)
        self.browser = Client()
        self.browser.force_login(self.support)

    def open_page(self, user=None):
        """The fields as a browser would post them back."""
        page = self.browser.get(self.page_url(user))
        form = page.context['adminform'].form
        self.assertContains(page, 'type="hidden" name="seen_state"')
        return {name: form[name].value() or '' for name in ('email', 'seen_state', 'first_name', 'is_active')}

    def page_url(self, user=None):
        return reverse('admin:users_customuser_change', args=[(user or self.user).pk])

    def test_page_opened_before_the_undo_does_not_return_the_account_to_the_thief(self):
        data = self.open_page()
        self.assertEqual(self.undo(self.undo_token).status_code, 200)
        response = self.browser.post(self.page_url(), {**data, 'first_name': 'Olena'})
        self.assertContains(response, 'Акаунт змінився, поки сторінка була відкрита.')
        user = self.fresh_user()
        self.assertEqual((user.email, user.first_name), (OLD, ''))
        self.assertFalse(user.has_usable_password())

    def test_page_without_the_mark_is_refused(self):
        data = self.open_page()
        del data['seen_state']
        self.assertEqual(self.browser.post(self.page_url(), {**data, 'email': OLD}).status_code, 200)
        self.assertEqual(self.current_email(), THIEF)

    def test_fresh_page_saves_and_support_gives_the_account_back(self):
        response = self.browser.post(self.page_url(), {**self.open_page(), 'email': OLD})
        self.assertRedirects(response, reverse('admin:users_customuser_changelist'))
        user = self.fresh_user()
        self.assertEqual(user.email, OLD)
        self.assertFalse(user.has_usable_password())

    def test_staff_who_may_only_view_can_open_the_page(self):
        viewer = make_user('viewer@test.com', is_staff=True)
        viewer.user_permissions.add(Permission.objects.get(codename='view_customuser'))
        self.browser.force_login(viewer)
        page = self.browser.get(self.page_url())
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'seen_state')


class ResetLimitTests(UndoTestCase):
    def test_resets_asked_for_before_the_return_do_not_block_the_one_after_it(self):
        token = self.change()
        while consume_email_slot(OLD):
            pass
        self.assertEqual(self.undo(token).status_code, 200)
        self.assertTrue(consume_email_slot(OLD))
