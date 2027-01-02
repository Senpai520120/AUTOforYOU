"""Account rules that the mutation run found untested: what a ban gives back, whose session it is, where a sign-in leads."""
import os
import shutil
import tempfile
import time
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.conf import settings
from django.core import mail
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, default_storage
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from audit.models import AuditLog
from integrations.captcha import HoneypotVerifier, issue_form_token
from local_listings.models import DealerPage
from messaging.models import Conversation
from services.models import RequestOffer
from telegram_bot.phone_verify import NOT_LINKED, OK, TelegramContactVerifier, mask_phone
from tests.base import CleanCacheTestCase
from tests.factories import (
    TEST_PASSWORD,
    auth_client,
    make_broker,
    make_offer,
    make_open_request,
    make_pro,
    make_region_city,
    make_staff,
    make_user,
)
from users.avatars import delete_orphan_files
from users.emails import send_email_change_confirmation
from users.export import build_user_export
from users.jwt import VersionedRefreshToken
from users.models import CustomUser, EmailChangeUndo, UserBlock, UserSession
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
    schedule_account_deletion,
    unblock_user,
)
from users.social import current_session_id
from users.tasks import anonymize_due_accounts
from users.tests_email_change import THIEF, UndoTestCase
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


LOGIN_URL = '/api/v1/auth/token/'
REFRESH_URL = '/api/v1/auth/token/refresh/'


class DeletionScheduleTests(CleanCacheTestCase):
    def scheduled(self, since, days=30):
        user = make_user()
        CustomUser.objects.filter(pk=user.pk).update(deletion_scheduled_at=since, deletion_grace_days=days)
        return user

    def test_an_account_still_inside_its_term_does_not_stop_the_later_ones(self):
        waiting = self.scheduled(timezone.now())
        due = self.scheduled(timezone.now() - timedelta(days=31))
        self.assertEqual(anonymize_due_accounts(), 1)
        self.assertIsNotNone(CustomUser.objects.get(pk=due.pk).deleted_at)
        self.assertIsNone(CustomUser.objects.get(pk=waiting.pk).deleted_at)

    def test_the_term_is_over_at_its_exact_end(self):
        now = timezone.now()
        self.scheduled(now - timedelta(days=30))
        with patch('django.utils.timezone.now', return_value=now):
            self.assertEqual(anonymize_due_accounts(), 1)

    def test_a_repeated_request_sends_no_second_letter(self):
        user = make_user()
        for _ in range(2):
            with self.captureOnCommitCallbacks(execute=True):
                schedule_account_deletion(user)
        self.assertEqual(len(mail.outbox), 1)


class OrphanPhotoCleanUpTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.enterContext(override_settings(MEDIA_ROOT=media))

    def old_file(self, name):
        default_storage.save(name, ContentFile(b'x'))
        moment = time.time() - timedelta(days=2).total_seconds()
        os.utime(default_storage.path(name), (moment, moment))
        return name

    def test_a_missing_first_folder_does_not_hide_the_second(self):
        orphan = self.old_file('avatars/thumbs/lost.jpg')
        listdir = FileSystemStorage.listdir

        def only_thumbs_exist(storage, path):
            if path == 'avatars':
                raise FileNotFoundError(path)
            return listdir(storage, path)

        with patch.object(FileSystemStorage, 'listdir', only_thumbs_exist):
            self.assertEqual(delete_orphan_files(), 1)
        self.assertFalse(default_storage.exists(orphan))

    def test_a_photo_in_use_does_not_stop_the_files_listed_after_it(self):
        used, orphan = self.old_file('avatars/used.jpg'), self.old_file('avatars/lost.jpg')
        CustomUser.objects.filter(pk=make_user().pk).update(avatar=used)

        def used_first(storage, path):
            return [], ['used.jpg', 'lost.jpg'] if path == 'avatars' else []

        with patch.object(FileSystemStorage, 'listdir', used_first):
            self.assertEqual(delete_orphan_files(), 1)
        self.assertFalse(default_storage.exists(orphan))
        self.assertTrue(default_storage.exists(used))


class SessionEdgeTests(CleanCacheTestCase):
    def sign_in(self):
        user = make_user()
        client = APIClient()
        response = client.post(LOGIN_URL, {'email': user.email, 'password': TEST_PASSWORD}, format='json')
        self.assertEqual(response.status_code, 200)
        return client.cookies[settings.AUTH_COOKIE_REFRESH_NAME].value

    def refresh(self, token):
        return APIClient().post(REFRESH_URL, {'refresh': token}, format='json')

    @override_settings(SID_REQUIRED_FROM=timezone.localdate().max)
    def test_the_first_refresh_of_an_old_token_records_the_rotation_of_its_new_session(self):
        user = make_user()
        response = self.refresh(str(VersionedRefreshToken.for_user(user)))
        self.assertEqual(response.status_code, 200)
        issued = VersionedRefreshToken(response.cookies[settings.AUTH_COOKIE_REFRESH_NAME].value)
        self.assertEqual(UserSession.objects.get(user=user).refresh_jti, issued['jti'])

    def test_no_second_chance_when_the_replacing_token_is_revoked_too(self):
        first = self.sign_in()
        second = self.refresh(first).cookies[settings.AUTH_COOKIE_REFRESH_NAME].value
        VersionedRefreshToken(second).blacklist()
        self.assertEqual(self.refresh(first).status_code, 401)

    def test_a_refresh_without_any_token_is_401(self):
        self.assertEqual(APIClient().post(REFRESH_URL, {}, format='json').status_code, 401)

    @override_settings(CAPTCHA_LOGIN_AFTER_FAILURES=1)
    def test_captcha_stays_required_after_the_threshold_is_passed(self):
        body = {'email': 'nobody@test.com', 'password': 'wrong'}
        APIClient().post(LOGIN_URL, body, format='json')
        response = APIClient().post(LOGIN_URL, body, format='json')
        self.assertIs(response.json()['captcha_required'], True)


class RehashFlagTests(CleanCacheTestCase):
    def test_an_account_created_without_a_password_starts_with_no_revocation(self):
        user = CustomUser.objects.create_user_without_email()
        self.assertEqual(user.session_version, 0)

    def test_a_password_change_after_an_async_check_still_ends_sessions(self):
        user = make_user()
        async_to_sync(user.acheck_password)(TEST_PASSWORD)
        user.set_password('another-pass-123')
        user.save()
        user.refresh_from_db()
        self.assertEqual(user.session_version, 1)


class NewAccountBoundaryTests(CleanCacheTestCase):
    @override_settings(NEW_ACCOUNT_DAYS=7)
    def test_the_account_is_not_new_at_the_exact_end_of_the_period(self):
        user = make_user()
        with patch('django.utils.timezone.now', return_value=user.created_at + timedelta(days=7)):
            self.assertIs(is_restricted(user), False)

    def started_direct(self):
        user = make_user()
        Conversation.objects.create(initiator=user, direct_key=f'{user.pk}:999999')
        return user

    @override_settings(DIRECT_DIALOGS_PER_DAY=1, NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY=-1)
    def test_a_negative_new_account_limit_keeps_the_common_one(self):
        with self.assertRaises(NewAccountLimit):
            check_new_direct_dialog(self.started_direct())

    @override_settings(DIRECT_DIALOGS_PER_DAY=1, NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY=3)
    def test_a_new_account_never_gets_more_than_the_common_limit(self):
        with self.assertRaises(NewAccountLimit):
            check_new_direct_dialog(self.started_direct())

    @override_settings(DIRECT_DIALOGS_PER_DAY=-1, NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY=1)
    def test_the_new_account_limit_works_when_the_common_one_is_off(self):
        with self.assertRaises(NewAccountLimit):
            check_new_direct_dialog(self.started_direct())

    @override_settings(NEW_ACCOUNT_DIALOGS_PER_DAY=1)
    def test_offers_made_today_count_against_the_daily_limit(self):
        master = make_pro()
        make_offer(make_open_request(), master)
        self.assertEqual(RequestOffer.objects.count(), 1)
        with self.assertRaises(NewAccountLimit):
            check_new_offer(master.user)


class EmailLetterAndExportTests(CleanCacheTestCase):
    def test_the_first_address_is_not_called_a_new_one(self):
        send_email_change_confirmation('first@test.com', 'token', first_email=True)
        self.assertEqual(mail.outbox[0].subject, 'AUTOforYOU: підтвердіть email')

    def test_the_export_names_the_city_of_the_dealer_page(self):
        user = make_user()
        city = make_region_city()[1]
        DealerPage.objects.create(user=user, name='Салон', slug='salon', city=city)
        self.assertEqual(build_user_export(user)['dealer_page']['city'], city.name)


@override_settings(GOOGLE_LOGIN_ENABLED=True, GOOGLE_CLIENT_ID='google-client', GOOGLE_CLIENT_SECRET='google-secret')
class ConnectedSignInProofTests(CleanCacheTestCase):
    def test_connecting_without_a_password_field_is_400(self):
        response = auth_client(make_user()).post('/api/v1/auth/me/identities/google/connect/', {}, format='json')
        self.assertEqual(response.status_code, 400)


class UndoEdgeTests(UndoTestCase):
    def test_the_restored_address_counts_as_verified(self):
        token = self.change(THIEF)
        self.assertEqual(self.undo(token).status_code, 200)
        self.assertIs(self.fresh_user().is_email_verified, True)

    def test_a_phone_verified_at_the_moment_of_the_change_is_dropped(self):
        token = self.change(THIEF)
        CustomUser.objects.filter(pk=self.user.pk).update(
            verified_phone='+380501234567', phone_verified_at=EmailChangeUndo.objects.get().created_at)
        self.assertEqual(self.undo(token).status_code, 200)
        self.assertIsNone(self.fresh_user().phone_verified_at)
