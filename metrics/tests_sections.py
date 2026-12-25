"""Switching a section off and back from the dashboard (9.36): rights, the bound of the environment, the journal."""
from unittest import mock

from django.core.cache import cache
from django.test import Client, override_settings

from audit.models import AuditAction, AuditLog
from core import switches
from core.modules import module_enabled
from site_settings.models import SectionPause
from tests.base import SectionPausesTestCase
from tests.factories import make_admin_role, make_broker, make_moderator, make_staff, make_user

DASHBOARD = '/admin/dashboard/'
FLAG = 'LOTS_ENABLED'


def url(flag=FLAG):
    return f'{DASHBOARD}sections/{flag}/'


def journal():
    return AuditLog.objects.filter(target_type='site_settings.sectionpause')


class SwitchTestCase(SectionPausesTestCase):
    def send(self, user=None, action='pause', reason='Збій джерела лотів', flag=FLAG, client=None):
        client = client or self.client
        if user:
            client.force_login(user)
        with self.captureOnCommitCallbacks(execute=True):
            return client.post(url(flag), {'action': action, 'reason': reason})


class SwitchAccessTests(SwitchTestCase):
    def assert_nothing_changed(self):
        self.assertFalse(SectionPause.objects.exists())
        self.assertFalse(journal().exists())
        self.assertTrue(module_enabled('lots'))

    def test_without_admin_access_it_is_the_login_page(self):
        for user in (None, make_user(), make_user(role='admin')):
            with self.subTest(user=user and user.role):
                self.client.logout()
                self.assertRedirects(self.send(user), f'/admin/login/?next={url()}', fetch_redirect_response=False)
                self.assert_nothing_changed()

    def test_staff_without_the_admin_role_is_refused(self):
        for user in (make_staff(), make_broker(), make_moderator()):
            with self.subTest(role=user.role):
                self.assertEqual(self.send(user).status_code, 403)
                self.assertEqual(self.client.get(url()).status_code, 403)
                self.assert_nothing_changed()

    def test_staff_cannot_resume_either(self):
        SectionPause.objects.create(flag=FLAG, reason='test')
        self.assertEqual(self.send(make_moderator(), action='resume').status_code, 403)
        self.assertTrue(SectionPause.objects.exists())

    def test_admin_role_and_superuser_may(self):
        for user in (make_admin_role(), make_staff(superuser=True)):
            with self.subTest(superuser=user.is_superuser):
                self.assertRedirects(self.send(user), DASHBOARD)
                self.assertFalse(module_enabled('lots'))
                self.assertRedirects(self.send(user, action='resume'), DASHBOARD)
                self.assertTrue(module_enabled('lots'))

    def test_csrf_token_is_required(self):
        response = self.send(make_admin_role(), client=Client(enforce_csrf_checks=True))
        self.assertEqual(response.status_code, 403)
        self.assert_nothing_changed()

    def test_opening_the_page_changes_nothing(self):
        self.client.force_login(make_admin_role())
        self.assertContains(self.client.get(url(), {'action': 'pause', 'reason': 'x'}), 'Вимкнути розділ')
        self.assert_nothing_changed()


class SwitchTests(SwitchTestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_admin_role()

    def test_every_change_is_in_the_journal(self):
        self.send(self.admin)
        self.send(self.admin, action='resume', reason='Джерело працює')
        resumed, paused = journal().all()
        self.assertEqual(
            (paused.action, paused.actor, paused.reason, paused.target_repr, paused.before, paused.after),
            (AuditAction.SECTION_PAUSE, self.admin, 'Збій джерела лотів', 'sectionpause#LOTS_ENABLED',
             {'paused': False}, {'paused': True}))
        self.assertEqual(
            (resumed.action, resumed.actor, resumed.reason, resumed.target_repr, resumed.before, resumed.after),
            (AuditAction.SECTION_RESUME, self.admin, 'Джерело працює', 'sectionpause#LOTS_ENABLED',
             {'paused': True}, {'paused': False}))
        self.assertTrue(paused.ip_hash)

    def test_reason_is_required(self):
        for action in ('pause', 'resume'):
            for reason in ('', '   ', 'x' * 301):
                with self.subTest(action=action, reason=reason[:4]):
                    self.assertEqual(self.send(self.admin, action=action, reason=reason).status_code, 400)
        self.assertFalse(SectionPause.objects.exists())
        self.assertFalse(journal().exists())

    def test_repeat_changes_nothing(self):
        self.send(self.admin)
        self.send(self.admin, reason='Ще раз')
        self.assertEqual(SectionPause.objects.get().reason, 'Збій джерела лотів')
        self.send(self.admin, action='resume')
        self.send(self.admin, action='resume')
        self.assertEqual(journal().count(), 2)

    def test_failed_journal_undoes_the_change(self):

        self.client.raise_request_exception = False
        with mock.patch('site_settings.sections.log_action', side_effect=RuntimeError), \
                self.assertLogs('django.request', level='ERROR'):
            self.assertEqual(self.send(self.admin).status_code, 500)
        self.assertFalse(SectionPause.objects.exists())

    def test_only_sections_of_the_dashboard(self):
        for flag in ('DEBUG', 'OIDC_ENABLED', 'LEGACY_CARS_API_ENABLED', 'NOPE'):
            with self.subTest(flag):
                self.assertEqual(self.send(self.admin, flag=flag).status_code, 404)
        self.assertFalse(SectionPause.objects.exists())

    @override_settings(LOTS_ENABLED=False)
    def test_section_closed_by_the_environment_cannot_be_switched(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(url()), 'З адмінки його увімкнути не можна')
        self.assertEqual(self.send(self.admin).status_code, 409)
        self.assertFalse(SectionPause.objects.exists())
        self.send(self.admin, action='resume')
        self.assertFalse(module_enabled('lots'))
        self.assertFalse(journal().exists())

    def test_removing_a_pause_does_not_open_what_the_environment_closed_since(self):
        self.send(self.admin)
        with self.settings(LOTS_ENABLED=False):
            response = self.send(self.admin, action='resume')
            self.assertContains(self.client.get(response.url), 'але він не працює: LOTS_ENABLED вимкнено у файлі .env')
            self.assertFalse(module_enabled('lots'))
        self.assertFalse(SectionPause.objects.exists())


class DashboardTableTests(SwitchTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(make_admin_role())

    def row(self, flag=FLAG):
        return next(r for r in self.client.get(DASHBOARD).context['sections'] if r['flag'] == flag)

    def test_working_section_offers_to_switch_it_off(self):
        self.assertContains(self.client.get(DASHBOARD), f'<a href="{url()}">Вимкнути')

    def test_paused_section_shows_the_reason_and_the_way_back(self):
        self.send()
        response = self.client.get(DASHBOARD)
        self.assertContains(response, 'Збій джерела лотів')
        self.assertContains(response, f'<a href="{url()}">Повернути')
        self.assertEqual((self.row()['enabled'], self.row()['blocked']), (False, False))

    @override_settings(LOTS_ENABLED=False)
    def test_section_closed_by_the_environment_has_no_switch(self):
        response = self.client.get(DASHBOARD)
        self.assertNotContains(response, url())
        self.assertContains(response, 'Лише у файлі .env')

    def test_part_of_a_paused_section_is_blocked_by_it(self):
        self.send(flag='SERVICES_ENABLED')
        self.assertEqual((self.row('SERVICE_FEED_ENABLED')['enabled'], self.row('SERVICE_FEED_ENABLED')['blocked']),
                         (False, True))

    def test_table_does_not_lag_behind_a_change_of_another_process(self):
        self.assertTrue(self.row()['enabled'])
        SectionPause.objects.create(flag=FLAG, reason='test')
        self.assertFalse(self.row()['enabled'])
        self.assertEqual(cache.get(switches.CACHE_KEY), [FLAG])
