"""9.96: after the password the admin asks for a one-time code sent to the account's email."""
import io
import re
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from django.contrib.sessions.backends.db import SessionStore
from django.core import mail
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import RequestFactory, override_settings
from django.urls import URLResolver, get_resolver
from django_redis.exceptions import ConnectionInterrupted
from rest_framework import status

from audit.models import AuditAction, AuditLog
from core import admin_code
from core.admin_code import CheckResult
from tests.base import CleanCacheTestCase
from tests.factories import TEST_PASSWORD, auth_client, make_staff, make_user
from users.models import EmailChangeRequest

CODE_URL = '/admin/code/'
LOGIN_URL = '/admin/login/'
EMAIL_CHANGE_URL = '/api/v1/auth/me/email/'
CONFIRM_URL = '/api/v1/auth/email-change/confirm/'


def admin_patterns(patterns=None, prefix=''):
    """Every URL pattern under admin/, the project's own views included."""
    for pattern in get_resolver().url_patterns if patterns is None else patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            yield from admin_patterns(pattern.url_patterns, route)
        elif route.startswith('admin/'):
            yield route, pattern


def wrong(code):
    return f'{(int(code) + 1) % 1000000:06d}'


def sent_code():
    return re.search(r'\b\d{6}\b', mail.outbox[-1].body).group()


@override_settings(ADMIN_EMAIL_CODE_ENABLED=True)
class AdminCodeTestCase(CleanCacheTestCase):

    @classmethod
    def setUpTestData(cls):
        cls.user = make_staff('karina@test.com', superuser=True)

    def password_login(self, user=None, next_url='/admin/'):
        return self.client.post(
            LOGIN_URL, {'username': (user or self.user).email, 'password': TEST_PASSWORD, 'next': next_url})

    def enter(self, code, **extra):
        return self.client.post(CODE_URL, {'code': code, **extra})

    def assert_closed(self, url='/admin/'):
        self.assertRedirects(self.client.get(url), f'{CODE_URL}?next={url}', fetch_redirect_response=False)

    def assert_open(self):
        self.assertEqual(self.client.get('/admin/').status_code, status.HTTP_200_OK)


class GateTests(AdminCodeTestCase):

    def test_every_admin_view_asks_for_the_code(self):
        exempt = {LOGIN_URL.lstrip('/'), CODE_URL.lstrip('/'), 'admin/logout/'}
        checked = []
        for route, pattern in admin_patterns():
            if route in exempt:
                continue
            request = RequestFactory().get('/admin/some-page/')
            request.user, request.session = self.user, SessionStore()
            with self.subTest(route=route):
                response = pattern.callback(request)
                self.assertEqual(response.status_code, status.HTTP_302_FOUND)
                self.assertEqual(response['Location'], f'{CODE_URL}?next=/admin/some-page/')
                checked.append(route)
        self.assertIn('admin/dashboard/', checked)
        self.assertIn('admin/dashboard/sections/<str:flag>/', checked)
        self.assertIn('admin/autocomplete/', checked)
        self.assertIn('admin/jsi18n/', checked)
        self.assertIn('admin/password_change/', checked)
        self.assertGreater(len(checked), 100)

    def test_password_alone_opens_no_page(self):
        self.password_login()
        for url in (
            '/admin/', '/admin/dashboard/', '/admin/password_change/', '/admin/users/customuser/?_popup=1',
            '/admin/autocomplete/?app_label=audit&model_name=auditlog&field_name=actor',
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, status.HTTP_302_FOUND)
                self.assertTrue(response['Location'].startswith(f'{CODE_URL}?next='))
                self.assertEqual(response.content, b'')

    def test_no_menu_before_the_code(self):
        self.password_login()
        response = self.client.post(LOGIN_URL, {'username': self.user.email, 'password': 'bad'})
        self.assertEqual(response.context['available_apps'], [])
        self.assertFalse(response.context['has_permission'])
        self.assertFalse(self.client.get(CODE_URL).context['has_permission'])

    def test_session_made_without_the_password_form_is_gated_too(self):
        self.client.force_login(self.user)  # as SSO or any future way of signing in would
        self.assert_closed()

    def test_right_code_opens_the_admin(self):
        self.password_login()
        page = self.client.get(f'{CODE_URL}?next=/admin/dashboard/')
        self.assertContains(page, 'k•••@test.com')
        self.assertIn('no-cache', page['Cache-Control'])
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        self.assertNotIn('http', mail.outbox[0].body)
        key_before = self.client.session.session_key
        response = self.enter(sent_code(), next='/admin/dashboard/')
        self.assertRedirects(response, '/admin/dashboard/', fetch_redirect_response=False)
        self.assertNotEqual(self.client.session.session_key, key_before)
        self.assert_open()
        self.assertEqual(self.client.get('/admin/dashboard/').status_code, status.HTTP_200_OK)

    def test_anonymous_is_sent_to_the_password_form(self):
        response = self.client.get(CODE_URL)
        self.assertRedirects(response, f'{LOGIN_URL}?next={CODE_URL}', fetch_redirect_response=False)
        self.assertEqual(mail.outbox, [])

    def test_not_staff_gets_no_code(self):
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(CODE_URL).status_code, status.HTTP_302_FOUND)
        self.assertEqual(mail.outbox, [])

    def test_next_outside_the_site_is_ignored(self):
        for target in ('https://evil.example/', '//evil.example/x', 'javascript:alert(1)', CODE_URL):
            with self.subTest(target=target):
                cache.clear()
                mail.outbox.clear()
                self.client.logout()
                self.password_login()
                self.client.get(CODE_URL)
                response = self.enter(sent_code(), next=target)
                self.assertEqual(response['Location'], '/admin/')

    def test_password_change_voids_the_passed_step(self):
        self.password_login()
        self.client.get(CODE_URL)
        self.enter(sent_code())
        self.client.post('/admin/password_change/', {
            'old_password': TEST_PASSWORD, 'new_password1': 'another-Pass-123', 'new_password2': 'another-Pass-123'})
        self.assert_closed()

    def test_mark_of_another_user_does_not_open(self):
        other = make_staff(superuser=True)
        self.password_login()
        self.client.get(CODE_URL)
        self.enter(sent_code())
        session = self.client.session
        mark = session[admin_code.SESSION_KEY]
        self.client.logout()
        self.client.force_login(other)
        session = self.client.session
        session[admin_code.SESSION_KEY] = mark
        session.save()
        self.assert_closed()

    def test_logout_works_without_the_code_and_ends_the_passed_step(self):
        self.password_login()
        self.assertEqual(self.client.post('/admin/logout/').status_code, status.HTTP_200_OK)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.password_login()
        self.client.get(CODE_URL)
        self.enter(sent_code())
        self.client.post('/admin/logout/')
        self.password_login()
        self.assert_closed()

    @override_settings(ADMIN_EMAIL_CODE_ENABLED=False)
    def test_flag_off_password_is_enough(self):
        self.password_login()
        self.assert_open()
        self.assertRedirects(self.client.get(CODE_URL), '/admin/', fetch_redirect_response=False)
        self.assertEqual(mail.outbox, [])


class ExpiryTests(AdminCodeTestCase):

    def test_passed_code_expires(self):
        self.password_login()
        self.client.get(CODE_URL)
        self.enter(sent_code())
        passed_at = time.time()
        with patch('core.admin_code.time.time', return_value=passed_at + 12 * 3600 - 60):
            self.assert_open()
        with patch('core.admin_code.time.time', return_value=passed_at + 12 * 3600 + 1):
            self.assert_closed()


class CacheDownTests(AdminCodeTestCase):

    def test_page_says_so_and_stays_closed(self):
        self.password_login()
        code = admin_code.issue_code(self.user)
        down = ConnectionInterrupted(None)
        backend = 'django.core.cache.backends.locmem.LocMemCache'
        with patch(f'{backend}.get', side_effect=down), patch(f'{backend}.add', side_effect=down):
            for name, send in (
                ('open', lambda: self.client.get(CODE_URL)),
                ('enter', lambda: self.enter(code)),
                ('resend', lambda: self.client.post(CODE_URL, {'resend': '1'})),
            ):
                with self.subTest(name):
                    response = send()
                    self.assertContains(response, 'тимчасово недоступна', status_code=503)
                    self.assertNotContains(response, 'name="code"', status_code=503)
            self.assert_closed()


class CodeRefusalTests(AdminCodeTestCase):

    def setUp(self):
        super().setUp()
        self.password_login()

    def refused(self, code, message):
        response = self.enter(code)
        self.assertContains(response, message)
        self.assert_closed()

    def test_wrong_code(self):
        self.client.get(CODE_URL)
        self.refused(wrong(sent_code()), 'Неправильний код')

    def test_empty_code_is_not_a_try(self):
        self.client.get(CODE_URL)
        for _ in range(admin_code.MAX_TRIES_PER_CODE):
            self.refused(' ', 'Введіть код із листа')
        self.assertEqual(self.enter(sent_code()).status_code, status.HTTP_302_FOUND)

    def test_expired_code(self):
        self.client.get(CODE_URL)
        code = sent_code()
        later = time.time() + admin_code.CODE_TTL + 1
        with patch('django.core.cache.backends.locmem.time.time', return_value=later):
            self.refused(code, 'Код більше не діє')

    def test_code_works_once(self):
        self.client.get(CODE_URL)
        code = sent_code()
        self.enter(code)
        self.client.logout()
        self.password_login()
        self.refused(code, 'Код більше не діє')

    def test_used_code_is_dropped_so_the_next_sign_in_gets_a_letter(self):
        self.client.get(CODE_URL)
        self.enter(sent_code())
        self.client.logout()
        self.password_login()
        cache.delete(f'admin-code-pause:{self.user.pk}')
        self.client.get(CODE_URL)
        self.assertEqual(len(mail.outbox), 2)

    def stale_read(self):
        """A parallel request that has read the code before another one used it up."""
        return patch.object(admin_code, '_pending', return_value=admin_code._pending(self.user))

    def test_request_that_read_a_used_code_does_not_get_in(self):
        code = admin_code.issue_code(self.user)
        with self.stale_read():
            self.assertIs(admin_code.check_code(self.user, code), CheckResult.OK)
            self.assertIs(admin_code.check_code(self.user, code), CheckResult.NO_CODE)

    def test_request_that_read_a_spent_code_gets_no_sixth_try(self):
        code = admin_code.issue_code(self.user)
        with self.stale_read():
            for _ in range(admin_code.MAX_TRIES_PER_CODE):
                admin_code.check_code(self.user, wrong(code))
            self.assertIs(admin_code.check_code(self.user, code), CheckResult.SPENT)

    def test_code_of_another_user(self):
        other = make_staff(superuser=True)
        theirs = admin_code.issue_code(other)
        mine = admin_code.issue_code(self.user)
        while mine == theirs:
            mine = admin_code.issue_code(self.user)
        self.refused(theirs, 'Неправильний код')

    def test_sixth_try_is_refused_even_with_the_right_code(self):
        self.client.get(CODE_URL)
        code = sent_code()
        for _ in range(admin_code.MAX_TRIES_PER_CODE - 1):
            self.refused(wrong(code), 'Неправильний код')
        self.refused(wrong(code), 'Цей код скасовано')
        self.refused(code, 'Код більше не діє')

    def test_hourly_limit_survives_new_codes(self):
        for _ in range(3):
            code = admin_code.issue_code(self.user)
            for _ in range(admin_code.MAX_TRIES_PER_CODE):
                self.enter(wrong(code))
        self.refused(admin_code.issue_code(self.user), 'Спробуйте за годину')

    def test_wrong_code_and_block_are_logged_without_code_or_email(self):
        code = admin_code.issue_code(self.user)
        with self.assertLogs('core.admin_code', 'WARNING') as logs:
            admin_code.check_code(self.user, wrong(code))
        self.assertEqual(logs.output, [f'WARNING:core.admin_code:admin code wrong: user={self.user.pk}'])
        cache.set(f'admin-code-wrong:{self.user.pk}', admin_code.MAX_WRONG_PER_HOUR)
        with self.assertLogs('core.admin_code', 'WARNING') as logs:
            admin_code.check_code(self.user, code)
        self.assertEqual(logs.output, [f'WARNING:core.admin_code:admin code blocked: user={self.user.pk}'])

    def test_right_codes_do_not_use_up_the_hourly_limit(self):
        for _ in range(admin_code.MAX_WRONG_PER_HOUR + 1):
            self.assertIs(admin_code.check_code(self.user, admin_code.issue_code(self.user)), CheckResult.OK)

    def test_parallel_wrong_tries_are_counted(self):
        code = admin_code.issue_code(self.user)
        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(lambda _: admin_code.check_code(self.user, wrong(code)), range(40)))
        self.assertEqual(results.count(CheckResult.WRONG), admin_code.MAX_TRIES_PER_CODE - 1)
        self.assertIs(admin_code.check_code(self.user, code), CheckResult.NO_CODE)

    def test_parallel_right_code_gets_in_once(self):
        code = admin_code.issue_code(self.user)
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(lambda _: admin_code.check_code(self.user, code), range(5)))
        self.assertEqual(results.count(CheckResult.OK), 1)

    def test_code_is_not_kept_in_the_clear(self):
        code = admin_code.issue_code(self.user)
        self.assertNotIn(code, str(cache.get(f'admin-code:{self.user.pk}')))


class SendingTests(AdminCodeTestCase):

    def setUp(self):
        super().setUp()
        self.password_login()

    def resend(self):
        return self.client.post(CODE_URL, {'resend': '1'})

    def end_pause(self):
        cache.delete(f'admin-code-pause:{self.user.pk}')

    def test_opening_the_page_again_sends_nothing(self):
        self.client.get(CODE_URL)
        self.client.get(CODE_URL)
        self.assertEqual(len(mail.outbox), 1)

    def test_one_letter_a_minute(self):
        self.client.get(CODE_URL)
        self.assertContains(self.resend(), 'через хвилину')
        self.assertEqual(len(mail.outbox), 1)
        self.end_pause()
        self.resend()
        self.assertEqual(len(mail.outbox), 2)

    def test_five_letters_an_hour(self):
        for _ in range(admin_code.MAX_SENDS_PER_HOUR):
            self.resend()
            self.end_pause()
        self.assertContains(self.resend(), 'Забагато листів')
        self.assertEqual(len(mail.outbox), admin_code.MAX_SENDS_PER_HOUR)

    def test_failed_letter_is_said_and_can_be_sent_again_at_once(self):
        with patch('integrations.email.EmailMessage.send', side_effect=OSError('smtp is down')):
            response = self.client.get(CODE_URL)
        self.assertContains(response, 'Не вдалося надіслати лист')
        self.assertFalse(admin_code.has_pending_code(self.user))
        self.assertContains(self.resend(), 'Код надіслано')
        self.assertEqual(len(mail.outbox), 1)

    def test_failed_resend_keeps_the_pending_code(self):
        code = admin_code.issue_code(self.user)
        with patch('integrations.email.EmailMessage.send', side_effect=OSError('smtp is down')):
            self.resend()
        self.assertIs(admin_code.check_code(self.user, code), CheckResult.OK)

    def test_mail_not_configured_keeps_the_admin_closed(self):
        for mode in ('off', 'demo'):
            with self.subTest(mode=mode), override_settings(EMAIL_MODE=mode):
                self.assertContains(self.client.get(CODE_URL), 'Пошта на сервері не налаштована')
                self.assertEqual(mail.outbox, [])
                self.assert_closed()

    def test_account_without_email_keeps_the_admin_closed(self):
        type(self.user).objects.filter(pk=self.user.pk).update(email='')
        self.assertContains(self.client.get(CODE_URL), 'В акаунта немає email')
        self.assertEqual(mail.outbox, [])
        self.assert_closed()


class CommandTests(AdminCodeTestCase):

    def run_command(self, email):
        out = io.StringIO()
        call_command('admin_login_code', email, stdout=out)
        return re.search(r'Code: (\d{6})', out.getvalue()).group(1)

    def test_printed_code_opens_the_admin_without_mail(self):
        code = self.run_command('KARINA@test.com')
        self.password_login()
        with override_settings(EMAIL_MODE='off'):
            self.assertNotContains(self.client.get(CODE_URL), 'не налаштована')
            self.assertEqual(self.enter(code).status_code, status.HTTP_302_FOUND)
        self.assert_open()
        row = AuditLog.objects.get(action=AuditAction.ADMIN_CODE_ISSUED)
        self.assertEqual((row.actor, row.target_id, row.reason), (None, str(self.user.pk), ''))
        self.assertNotIn(code, f'{row.before}{row.after}{row.target_repr}')

    def test_command_lifts_the_block(self):
        cache.set(f'admin-code-wrong:{self.user.pk}', admin_code.MAX_WRONG_PER_HOUR + 5)
        code = self.run_command(self.user.email)
        self.assertIs(admin_code.check_code(self.user, code), CheckResult.OK)

    def test_only_active_staff(self):
        make_user('buyer@test.com')
        make_staff('gone@test.com', is_active=False)
        for email in ('buyer@test.com', 'gone@test.com', 'nobody@test.com'):
            with self.subTest(email=email), self.assertRaisesMessage(CommandError, 'No active staff'):
                self.run_command(email)
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.ADMIN_CODE_ISSUED).exists())

    def test_refused_when_the_site_would_not_see_the_code(self):
        with override_settings(IS_TESTING=False), self.assertRaisesMessage(CommandError, 'not shared'):
            self.run_command(self.user.email)


class StaffEmailChangeTests(AdminCodeTestCase):
    """The password alone must not move the address the code goes to."""

    def request_change(self, user):
        return auth_client(user).post(
            EMAIL_CHANGE_URL, {'new_email': 'thief@test.com', 'password': TEST_PASSWORD}, format='json')

    def test_staff_cannot_ask_for_a_change(self):
        response = self.request_change(self.user)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(EmailChangeRequest.objects.exists())

    def test_link_asked_for_earlier_does_not_work(self):
        with override_settings(ADMIN_EMAIL_CODE_ENABLED=False):
            self.request_change(self.user)
        token = re.search(r'confirm\?token=([\w-]+)', ''.join(m.body for m in mail.outbox)).group(1)
        response = self.client.post(CONFIRM_URL, {'token': token}, content_type='application/json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'karina@test.com')

    def test_others_change_their_email_as_before(self):
        response = self.request_change(make_user())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(EmailChangeRequest.objects.exists())

    @override_settings(ADMIN_EMAIL_CODE_ENABLED=False)
    def test_flag_off_staff_changes_email_as_before(self):
        self.assertEqual(self.request_change(self.user).status_code, status.HTTP_200_OK)
