"""Account rules that the mutation run found untested: what a ban gives back, whose session it is, where a sign-in leads."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from audit.models import AuditLog
from integrations.captcha import HoneypotVerifier, issue_form_token
from telegram_bot.phone_verify import NOT_LINKED, OK, TelegramContactVerifier, mask_phone
from tests.base import CleanCacheTestCase
from tests.factories import make_broker, make_staff, make_user
from users.models import UserBlock, UserSession
from users.new_account import (
    NewAccountLimit,
    _refuse_if_full,
    check_new_ad,
    check_new_dialog,
    check_new_direct_dialog,
    check_new_offer,
    check_new_open_request,
    is_restricted,
)
from users.oidc_views import safe_next
from users.services import (
    anonymize_user,
    block_user,
    change_block_term,
    keep_disabled_after_block,
    unblock_user,
)
from users.social import current_session_id
from users.tokens import email_verification_token


class BlockEndTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_staff(superuser=True)

    def setUp(self):
        self.user = make_user()

    def state(self):
        self.user.refresh_from_db()
        return self.user.is_banned, self.user.is_active

    def test_block_and_its_end_update_the_object_in_hand(self):
        block_user(self.user, self.admin, 'spam')
        self.assertEqual((self.user.is_banned, self.user.is_active), (True, False))
        self.assertEqual(self.state(), (True, False))
        self.assertTrue(unblock_user(self.user, self.admin, 'mistake'))
        self.assertEqual((self.user.is_banned, self.user.is_active), (False, True))
        self.assertEqual(self.state(), (False, True))
        self.assertFalse(unblock_user(self.user, self.admin, 'again'))

    def test_journal_says_what_changed(self):
        block_user(self.user, self.admin, 'spam')
        unblock_user(self.user, self.admin, 'mistake')
        after = [entry.after for entry in AuditLog.objects.filter(target_type='users.customuser', target_id=str(self.user.pk)).order_by('pk')]
        self.assertEqual([(a['is_banned'], a['is_active']) for a in after if 'is_banned' in a], [(True, False), (False, True)])

    def test_ban_without_a_record_of_it_can_be_lifted(self):
        type(self.user).objects.filter(pk=self.user.pk).update(is_banned=True, is_active=False)
        self.assertTrue(unblock_user(self.user, self.admin, 'old ban'))
        self.assertEqual(self.state(), (False, True))

    def test_account_that_was_off_stays_off(self):
        self.assertFalse(keep_disabled_after_block(self.user, self.admin))  # not blocked
        block_user(self.user, self.admin, 'spam')
        self.assertTrue(keep_disabled_after_block(self.user, self.admin))
        self.assertFalse(keep_disabled_after_block(self.user, self.admin))  # it already stays off
        unblock_user(self.user, self.admin, 'mistake')
        self.assertEqual(self.state(), (False, False))

    def test_the_same_term_is_not_longer(self):
        until = timezone.now() + timedelta(days=3)
        block_user(self.user, self.admin, 'spam', expires_at=until)

        def prolong(term):
            return change_block_term(self.user, self.admin, term, 'more', only_longer=True)
        self.assertFalse(prolong(until))
        self.assertTrue(prolong(until + timedelta(seconds=1)))
        self.assertTrue(prolong(None))
        self.assertFalse(prolong(until + timedelta(days=30)))  # permanent is the longest
        self.assertTrue(UserBlock.objects.get(user=self.user).reason_shown)


class CurrentSessionTests(TestCase):
    def test_only_an_own_live_session(self):
        user, other = make_user(), make_user()
        UserSession.objects.create(user=other, sid='theirs')
        UserSession.objects.create(user=user, sid='mine')
        for auth, expected in ((None, None), ({}, None), ({'sid': 'mine'}, 'mine'), ({'sid': 'theirs'}, None), ({'sid': 'x'}, None)):
            with self.subTest(auth=auth):
                self.assertEqual(current_session_id(SimpleNamespace(auth=auth, user=user)), expected)


class SafeNextTests(SimpleTestCase):
    def test_only_a_short_path_of_this_site(self):
        longest = '/' + 'a' * 499
        for value, expected in (
            ('/me', '/me'), (longest, longest), (longest + 'a', '/'), ('//evil.test', '/'), ('https://evil.test', '/'), ('me', '/'),
            (None, '/'), (['/me'], '/'),
        ):
            with self.subTest(value=value):
                self.assertEqual(safe_next(value), expected)


class EmailTokenTests(TestCase):
    @override_settings(EMAIL_VERIFY_TTL_HOURS=2)
    def test_bad_and_late_tokens(self):
        user, start = make_user(verified=False), timezone.now().replace(tzinfo=None, microsecond=0)
        with patch.object(email_verification_token, '_now', return_value=start):
            token = email_verification_token.make_token(user)
        for later, expected in ((0, True), (7200, True), (7201, False)):
            with self.subTest(later=later), \
                    patch.object(email_verification_token, '_now', return_value=start + timedelta(seconds=later)):
                self.assertIs(email_verification_token.check_token(user, token), expected)
        for who, value in ((None, token), (user, ''), (user, None), (user, 'nodash'), (user, 'a-b-c'), (user, '!-x')):
            with self.subTest(value=value):
                self.assertIs(email_verification_token.check_token(who, value), False)


class PhoneFromTelegramTests(TestCase):
    """10.32: a banned account, a switched off one or one waiting for deletion does not confirm a phone."""

    def test_who_may_confirm(self):
        now = timezone.now()
        for number, (fields, expected) in enumerate((
            ({}, OK), ({'is_active': False}, NOT_LINKED), ({'is_banned': True}, NOT_LINKED), ({'deleted_at': now}, NOT_LINKED),
            ({'deletion_scheduled_at': now}, NOT_LINKED),
        )):
            with self.subTest(fields=fields):
                user = make_user(telegram_id=500 + number, **fields)
                answer = TelegramContactVerifier().confirm(
                    telegram_id=user.telegram_id, contact_user_id=user.telegram_id, phone_number=f'38067123450{number}')
                user.refresh_from_db()
                self.assertEqual((answer, bool(user.verified_phone)), (expected, expected == OK))

    def test_mask(self):
        self.assertEqual([mask_phone(p) for p in ('', '12345', '123456', '+380671234567')], ['***', '***', '123456', '+380*******67'])


@override_settings(CAPTCHA_MIN_FILL_SECONDS=3, CAPTCHA_FORM_TOKEN_MAX_AGE=600)
class FormTokenTests(CleanCacheTestCase):
    def check(self, age, ip='1.1.1.1'):
        with patch('time.time', return_value=1_000_000):
            token = issue_form_token('1.1.1.1')
        with patch('time.time', return_value=1_000_000 + age):
            return HoneypotVerifier().check(token, ip)

    def test_age_and_address(self):
        self.assertEqual([self.check(age).ok for age in (2, 3, 600, 601)], [False, True, True, False])
        for ip in ('0.0.0.0', '9.9.9.9', '', None):
            with self.subTest(ip=ip):
                self.assertFalse(self.check(10, ip).ok)

    def test_not_a_token(self):
        for value in (None, '', 5, ['x']):
            with self.subTest(value=value):
                self.assertEqual(HoneypotVerifier().check(value, ''), (False, 'missing'))


class DeletedAccountTests(TestCase):
    def test_nothing_of_the_person_or_their_rights_is_left(self):
        user = make_user(first_name='Олена', last_name='Тест', phone='+380671112233', verified_phone='+380671112233',
                         phone_verified_at=timezone.now(), telegram_id=77, is_staff=True, is_verified_dealer=True,
                         last_login=timezone.now())
        self.assertTrue(anonymize_user(user))
        user.refresh_from_db()
        self.assertEqual((user.first_name, user.last_name, user.phone, user.verified_phone, user.telegram_id), ('', '', '', None, None))
        self.assertEqual((user.phone_verified_at, user.last_login), (None, None))
        self.assertEqual((user.is_staff, user.is_active, user.is_verified_dealer, user.is_email_verified), (False,) * 4)
        self.assertFalse(user.has_usable_password())
        self.assertFalse(anonymize_user(user))

    def test_planned_deletion_waits_for_its_time(self):
        now = timezone.now()
        ends_now = now - timedelta(days=5)
        for planned, deleted in ((None, False), (ends_now + timedelta(seconds=1), False), (ends_now, True)):
            with self.subTest(planned=planned):
                user = make_user(deletion_scheduled_at=planned, deletion_grace_days=5)
                self.assertIs(anonymize_user(user, due_before=now), deleted)


@override_settings(NEW_ACCOUNT_DAYS=7)
class NewAccountEdgeTests(TestCase):
    def test_who_is_new(self):
        user = make_user()
        self.assertTrue(is_restricted(user))
        user.created_at = timezone.now() - timedelta(days=7)
        self.assertFalse(is_restricted(user))
        self.assertFalse(is_restricted(make_broker()))
        self.assertFalse(is_restricted(make_user(is_verified_dealer=True)))
        with override_settings(NEW_ACCOUNT_DAYS=0):
            self.assertFalse(is_restricted(make_user()))

    def test_place_is_free_when_the_oldest_one_leaves_the_day(self):
        now = timezone.now()
        times = [now - timedelta(hours=1), now - timedelta(hours=5), now - timedelta(hours=3)]
        _refuse_if_full(times, 4, '{limit} {when}')
        for limit, hours in ((3, 19), (2, 21), (1, 23)):
            with self.subTest(limit=limit), self.assertRaises(NewAccountLimit) as refused:
                _refuse_if_full(times, limit, '{limit} {when}')
            self.assertAlmostEqual(refused.exception.wait, hours * 3600, delta=5)

    def test_limit_of_direct_dialogs(self):
        """The stricter of the two limits, zero switches a limit off."""
        for general, lower, days, expected in (
            (20, 5, 7, 5), (3, 5, 7, 3), (0, 5, 7, 5), (20, 0, 7, 20), (20, 5, 0, 20), (0, 0, 7, None), (0, 5, 0, None), (1, 1, 7, 1),
        ):
            with self.subTest(general=general, lower=lower, days=days), override_settings(
                DIRECT_DIALOGS_PER_DAY=general, NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY=lower, NEW_ACCOUNT_DAYS=days,
            ), patch('users.new_account._refuse_if_full') as check:
                check_new_direct_dialog(make_user())
                self.assertEqual(check.call_args and check.call_args.args[1], expected)

    def test_zero_or_one_place(self):
        user = make_user()
        for check, setting in (
            (check_new_dialog, 'NEW_ACCOUNT_DIALOGS_PER_DAY'), (check_new_offer, 'NEW_ACCOUNT_DIALOGS_PER_DAY'),
            (check_new_open_request, 'NEW_ACCOUNT_ADS_PER_DAY'), (check_new_ad, 'NEW_ACCOUNT_ADS_PER_DAY'),
        ):
            for limit in (0, 1):
                with self.subTest(check=check.__name__, limit=limit), override_settings(**{setting: limit}), \
                        patch('users.new_account._refuse_if_full') as refuse:
                    check(user)
                    self.assertEqual(refuse.called, bool(limit))
