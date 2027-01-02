"""Accounts: exact edges of terms, answers when a helper fails, and what a person finds in the copy of their data.
Found untested by the mutation run."""
import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework import exceptions, serializers
from rest_framework.test import APIClient
from rest_framework_simplejwt.exceptions import TokenError

from audit.models import AuditAction, AuditLog
from deals.models import Deal
from messaging.models import Conversation, Message
from site_settings.models import SiteSettings
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_broker,
    make_listing,
    make_local_listing,
    make_staff,
    make_user,
    make_vehicle,
)
from users import (
    email_change,
    emails,
    export,
    jwt,
    lockout,
    new_account,
    oidc,
    services,
    sessions,
    social,
    tasks,
    throttles,
)
from users.authentication import lock_authenticated_user
from users.consents import record_consents
from users.models import ConsentRecord
from users.serializers import _first_touch

LOGIN = '/api/v1/auth/token/'


class TermTests(CleanCacheTestCase):
    def test_a_block_cannot_end_now(self):
        now = timezone.now()
        with patch('users.services.timezone.now', return_value=now):
            services._check_term(None)
            services._check_term(now + timedelta(microseconds=1))
            for term in (now, now - timedelta(days=1)):
                with self.subTest(term=term), self.assertRaises(ValidationError):
                    services._check_term(term)

    def test_link_of_a_new_address_ends_after_it_was_made(self):
        made = timezone.now()
        with override_settings(EMAIL_CHANGE_TTL_MINUTES=30):
            self.assertEqual(email_change.expires_at(SimpleNamespace(created_at=made)), made + timedelta(minutes=30))

    def test_old_tokens_end_on_the_day(self):
        now = timezone.now()
        for shift, required in ((-1, True), (0, True), (1, False)):
            with self.subTest(shift=shift), override_settings(SID_REQUIRED_FROM=now.date() + timedelta(days=shift)):
                self.assertIs(sessions.sid_required(), required)

    def test_session_version_must_be_the_same(self):
        user = make_user()
        self.assertEqual(lock_authenticated_user(user), user)
        for version in (user.session_version - 1, user.session_version + 1):
            with self.subTest(version=version), self.assertRaises(exceptions.AuthenticationFailed):
                lock_authenticated_user(SimpleNamespace(pk=user.pk, session_version=version))
        self.assertEqual([jwt.token_session_version({jwt.SESSION_CLAIM: v}) for v in (3, '3', 'x', None)], [3, 3, -1, -1])

    def test_lost_counter_of_letters_starts_again(self):
        with patch('users.throttles.cache.incr', side_effect=ValueError), patch('users.throttles.cache.set') as store:
            self.assertIs(throttles.consume_email_slot('a@example.com'), True)
        self.assertEqual(store.call_args.args[1], 1)


class NewAccountZeroTests(TestCase):
    """Zero and a negative number switch a limit off."""

    def test_negative_limits(self):
        user = make_user()
        with override_settings(NEW_ACCOUNT_DAYS=-1):
            self.assertIs(new_account.is_restricted(user), False)
        with override_settings(NEW_ACCOUNT_DAYS=7, NEW_ACCOUNT_DIALOGS_PER_DAY=-1, NEW_ACCOUNT_ADS_PER_DAY=-1,
                               DIRECT_DIALOGS_PER_DAY=-1, NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY=-1), \
                patch('users.new_account._refuse_if_full') as refuse:
            for check in (new_account.check_new_dialog, new_account.check_new_direct_dialog, new_account.check_new_offer,
                          new_account.check_new_open_request, new_account.check_new_ad):
                with self.subTest(check=check.__name__):
                    check(user)
            refuse.assert_not_called()

    def test_same_text(self):
        user = make_user()
        dialog = SimpleNamespace(is_private=True, initiator_id=user.pk, participants=MagicMock())
        for limit, called in ((-1, False), (0, False), (1, True), (2, True)):
            with self.subTest(limit=limit), patch('users.new_account._refuse_if_full') as refuse, \
                    override_settings(NEW_ACCOUNT_DAYS=7, NEW_ACCOUNT_SAME_TEXT_RECIPIENTS=limit):
                new_account.check_same_text(user, dialog, 'Привіт')
                self.assertIs(refuse.called, called)


class FailingHelperTests(CleanCacheTestCase):
    def test_the_first_visit_never_breaks_the_registration(self):
        with patch('core.attribution.clean_attribution', side_effect=RuntimeError):
            self.assertEqual(_first_touch({}), {})

    def test_every_file_is_tried(self):
        with patch('django.core.files.storage.default_storage.delete', side_effect=OSError) as delete, \
                self.assertLogs('users', 'WARNING') as logs:
            services._delete_files(['a', 'b'])
        self.assertEqual((delete.call_count, len(logs.records)), (2, 2))

    def test_one_account_does_not_keep_the_others_banned(self):
        admin, term = make_staff(superuser=True), timezone.now() + timedelta(hours=1)
        for _ in range(2):
            services.block_user(make_user(), admin, 'x', expires_at=term)
        with patch('django.utils.timezone.now', return_value=term + timedelta(seconds=1)), \
                patch('users.services.lift_expired_ban', side_effect=[RuntimeError, True]) as lift, self.assertLogs('users', 'ERROR'):
            self.assertEqual(tasks.lift_expired_bans(), 1)
        self.assertEqual(lift.call_count, 2)

    def test_a_token_already_ended_is_a_sign_out_too(self):
        token = MagicMock()
        token.blacklist.side_effect = TokenError
        with patch('users.views.LogoutRefreshToken', return_value=token), patch('users.views.end_session_of'), \
                patch('users.views._refresh_from_request', return_value='x'):
            self.assertEqual(APIClient().post('/api/v1/auth/token/logout/', {}, format='json').status_code, 200)

    def test_no_letter_without_the_address_of_the_site(self):
        user = make_user()
        with patch('users.emails.site_url', return_value=''), patch('users.emails.send_email') as send, \
                self.assertLogs('users', 'WARNING'):
            self.assertIs(emails.send_verification_email(user), False)
            self.assertIs(emails.send_password_reset_email(user), False)
            self.assertIs(emails._send(user, 'x', 'users/email/verify_email.txt', {}, 'x'), False)
        send.assert_not_called()

    def test_a_letter_not_queued_is_logged(self):
        user = make_user()
        with patch('users.emails.site_url', return_value='https://site.test'):
            with patch('users.emails.send_email', return_value={'queued': False, 'configured': True}), \
                    self.assertLogs('users', 'WARNING'):
                self.assertIs(emails.send_verification_email(user), False)
            with patch('users.emails.send_email', return_value={'queued': True, 'configured': True}) as send, \
                    self.assertNoLogs('users', 'WARNING'):
                self.assertIs(emails.send_verification_email(user), True)
                for on, word in ((True, 'підключено'), (False, 'відключено')):
                    emails.send_sign_in_method_notice(user, 'Google', connected=on)
                    self.assertTrue(send.call_args.args[1].endswith(word))
                for replaced, word in ((True, 'змінено'), (False, "прив'язано")):
                    emails.send_telegram_linked_notice(user, replaced=replaced)
                    self.assertTrue(send.call_args.args[1].endswith(word))


class ConsentTests(TestCase):
    def test_who_agreed_and_to_what(self):
        document = ConsentRecord._meta.get_field('document').choices[0][0]
        method = ConsentRecord._meta.get_field('method').choices[0][0]
        user = make_user()
        for given, kept in ((user, user), (None, None), (SimpleNamespace(is_authenticated=False), None), (SimpleNamespace(), None)):
            with self.subTest(given=given):
                self.assertEqual(record_consents(given, [document], method)[0].user, kept)

    def test_no_version_of_the_documents_is_a_warning(self):
        settings = SiteSettings.load()
        for version, warned in (('', True), ('1.0', False)):
            with self.subTest(version=version), patch('users.consents.SiteSettings.load', return_value=settings):
                settings.legal_docs_version = version
                context = self.assertLogs if warned else self.assertNoLogs
                with context('users.consents', 'WARNING'):
                    record_consents(None, [], 'x')


class RoleTests(TestCase):
    def test_answers_and_the_journal(self):
        user, admin = make_user(), make_staff(superuser=True)
        for act, changed in ((services.revoke_role, False), (services.assign_role, True), (services.assign_role, False),
                             (services.revoke_role, True), (services.revoke_role, False)):
            with self.subTest(act=act.__name__, changed=changed):
                self.assertIs(act(user, 'moderator', actor=admin), changed)
        self.assertEqual(list(AuditLog.objects.order_by('pk').values_list('action', flat=True)),
                         [AuditAction.USER_ROLE_ASSIGN, AuditAction.USER_ROLE_REVOKE])

    def test_a_half_given_role_is_completed(self):
        user = make_user()
        services.assign_role(user, 'moderator')
        other = Group.objects.get_or_create(name=services.ROLE_GROUPS['broker'])[0]
        for spoil in (lambda: setattr(user, 'is_staff', False), lambda: setattr(user, 'role', 'buyer'),
                      lambda: user.groups.clear(), lambda: user.groups.add(other)):
            spoil()
            user.save()
            self.assertIs(services.assign_role(user, 'moderator'), True)
            user.refresh_from_db()
            self.assertEqual((user.role, user.is_staff, user.groups.count()), ('moderator', True, 1))

    def test_dialogs_of_a_former_broker(self):
        broker, buyer = make_broker(), make_user()
        dialog = Conversation.objects.create(imported_listing=make_listing(make_vehicle(), broker), initiator=buyer)
        for successor, left in ((None, {buyer.pk}), (broker, {buyer.pk}), ('new', None)):
            dialog.participants.set([broker, buyer])
            successor = make_broker() if successor == 'new' else successor
            with self.subTest(successor=successor), patch('messaging.services.import_dialog_recipient', return_value=successor):
                services._release_import_conversations(broker)
                self.assertEqual(set(dialog.participants.values_list('pk', flat=True)), left or {buyer.pk, successor.pk})


class DealerDecisionTests(TestCase):
    def test_the_answer_and_the_letter(self):
        application = SimpleNamespace(user=make_user())
        with patch('users.services._decide', side_effect=[True, False]), patch('users.services._notify') as told:
            self.assertEqual([services.reject_application(application, None, 'x') for _ in range(2)], [True, False])
            told.assert_called_once()
        with patch('users.services.send_email') as send, self.captureOnCommitCallbacks(execute=True):
            for approved in (True, False):
                services._notify(application.user, approved=approved, reason='x')
        self.assertEqual([call.args[1] for call in send.call_args_list], ['AUTOforYOU: заявку схвалено', 'AUTOforYOU: заявку відхилено'])

    def test_where_a_blocked_person_may_ask(self):
        block = SimpleNamespace(expires_at=None, reason='x')
        for contacts, shown in (([], '/contacts'), (['+380500000001'], '+380500000001')):
            with self.subTest(contacts=contacts), patch('users.emails._support_contacts', return_value=contacts), \
                    patch('users.services.send_email') as send, self.captureOnCommitCallbacks(execute=True):
                services._mail_block(make_user(), 'x', block)
            self.assertTrue(send.call_args.args[2].endswith(shown))

    def test_nothing_to_lift(self):
        for user in (None, make_user()):
            self.assertIs(services.lift_expired_ban(user), False)

    def test_deletion_is_planned_once(self):
        user = make_user()
        with self.captureOnCommitCallbacks(execute=True):
            first = services.schedule_account_deletion(user)
            planned = type(user).objects.get(pk=user.pk).deletion_scheduled_at
            second = services.schedule_account_deletion(user)
        self.assertEqual(first, second)
        self.assertEqual(type(user).objects.get(pk=user.pk).deletion_scheduled_at, planned)
        self.assertEqual([services.cancel_account_deletion(user) for _ in range(2)], [True, False])


class SignInWaysTests(TestCase):
    def test_id_of_telegram(self):
        self.assertEqual(social.subject_of('telegram', {'id': 1}), '1')
        for value in (0, -1, True, '1', None, 1.0):
            with self.subTest(value=value), self.assertRaises(oidc.OidcError):
                social.subject_of('telegram', {'id': value})

    def test_an_address_nobody_has(self):
        def attempt():
            return oidc.link_by_email('nobody@example.com', already_linked=lambda user: False, link=lambda user: None)
        with self.assertRaises(oidc.OidcError) as none:
            attempt()
        self.assertEqual(none.exception.code, 'no_account')

    def test_connected_and_removed_are_told_apart(self):
        user = make_user()
        social.ExternalIdentity.objects.create(user=user, provider='google', subject='1')
        with patch('users.social._record') as record:
            social.record_connected(user, 'google')
            self.assertIs(record.call_args.kwargs['connected'], True)
            self.assertIs(social.disconnect(user, 'google', None), True)
            self.assertIs(record.call_args.kwargs['connected'], False)
            record.reset_mock()
            self.assertIs(social.disconnect(user, 'google', None), False)
            record.assert_not_called()


class LoginTests(CleanCacheTestCase):
    def login(self, body):
        return APIClient().post(LOGIN, body, format='json')

    @override_settings(CAPTCHA_ON_LOGIN=False, CAPTCHA_LOGIN_AFTER_FAILURES=2)
    def test_captcha_from_the_set_number_of_failures(self):
        make_user(email='captcha@example.com')
        for failures, asked in ((0, False), (1, False), (2, True), (3, True)):
            with self.subTest(failures=failures), patch.object(lockout, 'failure_count', return_value=failures), \
                    patch('users.views.require_captcha') as captcha:
                self.login({'email': 'captcha@example.com', 'password': 'wrong'})
                self.assertIs(captcha.called, asked)

    @override_settings(CAPTCHA_ON_LOGIN=False, CAPTCHA_LOGIN_AFTER_FAILURES=1)
    def test_without_an_address_nothing_is_counted(self):
        with patch('users.views.require_captcha') as captcha:
            self.assertEqual(self.login({'password': 'x'}).status_code, 400)
            self.assertEqual(self.login({'email': 5, 'password': 'x'}).status_code, 401)
        captcha.assert_not_called()

    def test_confirmation_link_needs_both_parts(self):
        for body in ({'uid': 'x'}, {'token': 'x'}, {'uid': 1, 'token': 'x'}, {'uid': 'x', 'token': 1}, []):
            with self.subTest(body=body):
                self.assertEqual(APIClient().post('/api/v1/auth/verify-email/', body, format='json').status_code, 400)

    def test_mail_that_is_not_set_up(self):
        client = auth_client(make_user(password='Old-pass-2026'))
        body = {'new_email': 'fresh@example.com', 'password': 'Old-pass-2026'}
        for configured, site in ((False, 'https://site.test'), (True, '')):
            with self.subTest(configured=configured), patch('users.views.email_configured', return_value=configured), \
                    patch('users.views.site_url', return_value=site), patch('users.views.EmailChangeSerializer') as form:
                form.return_value.validated_data = body
                answer = client.post('/api/v1/auth/me/email/', body, format='json')
                self.assertEqual((answer.status_code, answer.json().get('configured')), (503, False))

    def test_links_of_the_address_change_need_a_token(self):
        for name in ('confirm', 'cancel', 'undo'):
            with self.subTest(name=name):
                self.assertEqual(APIClient().post(f'/api/v1/auth/email-change/{name}/', {}, format='json').status_code, 400)

    def test_passwords_that_differ(self):
        from users.serializers import PasswordChangeSerializer
        user = make_user(password='Old-pass-2026')
        for first, second in (('Aaaa-pass-2026', 'Bbbb-pass-2026'), ('Bbbb-pass-2026', 'Aaaa-pass-2026')):
            form = PasswordChangeSerializer(
                data={'old_password': 'Old-pass-2026', 'new_password': first, 'new_password2': second},
                context={'request': SimpleNamespace(user=user)})
            with self.subTest(first=first):
                self.assertIs(form.is_valid(), False)
                self.assertIn('new_password2', form.errors)


class DataCopyTests(TestCase):
    """The file a person downloads under the law on personal data."""

    @classmethod
    def setUpTestData(cls):
        cls.user, cls.other = make_user(), make_user()
        cls.ad = make_local_listing(cls.user)

    def test_title_of_an_ad(self):
        self.assertEqual((export._listing_title(None), export._listing_title(self.ad)), ('', 'Toyota Camry 2020'))
        self.assertEqual(export._vehicle_title(None), '')
        self.assertIn('Toyota Camry', export._vehicle_title(make_listing(make_vehicle(), self.user)))

    def test_profile(self):
        for telegram, phone in ((None, None), (77, '+380500000001')):
            self.user.telegram_id, self.user.verified_phone = telegram, phone
            data = export._profile(self.user)
            with self.subTest(telegram=telegram):
                self.assertEqual((data['telegram_linked'], data['verified_phone']), (telegram is not None, phone or ''))

    def test_deals_name_the_side(self):
        Deal.objects.create(seller=self.user, buyer=self.other, listing=self.ad)
        self.assertEqual([export._deals(user)[0]['role'] for user in (self.user, self.other)], ['seller', 'buyer'])

    def test_messages(self):
        dialog = Conversation.objects.create(local_listing=self.ad, initiator=self.other)
        dialog.participants.set([self.user, self.other])
        read = timezone.now()
        for sender in (self.user, self.other):
            Message.objects.create(conversation=dialog, sender=sender, text='x', read_at=read)
        for hidden, seen in ((None, read), (read, None), (read + timedelta(seconds=1), read), (read - timedelta(seconds=1), None)):
            with self.subTest(hidden=hidden), patch('messaging.services.hidden_reads_since', return_value=hidden):
                mine, theirs = sorted(export._conversations(self.user)[0]['messages'], key=lambda m: m['from'] != 'я')
                self.assertEqual((mine['from'], mine['read_at'], theirs['read_at']), ('я', seen, read))
                self.assertNotEqual(theirs['from'], 'я')

    def test_the_whole_file_opens(self):
        answer = auth_client(self.user).get('/api/v1/auth/me/export/')
        self.assertEqual(answer.status_code, 200)
        self.assertIsInstance(json.loads(answer.content), dict)


class AttributeTests(SimpleTestCase):
    def test_wrong_password_repeat_at_the_registration(self):
        from users.serializers import RegisterSerializer
        form = RegisterSerializer()
        for first, second in (('a', 'b'), ('b', 'a')):
            with self.subTest(first=first), self.assertRaisesMessage(serializers.ValidationError, 'не збігаються'):
                form.validate({'password': first, 'password2': second})
