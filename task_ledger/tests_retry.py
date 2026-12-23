"""Manual retry of failed tasks from the admin (9.35)."""
from unittest import mock

from django.contrib.auth.models import Permission
from kombu.exceptions import OperationalError

from audit.models import AuditAction, AuditLog
from tests.base import CleanCacheTestCase
from tests.factories import make_admin_role, make_broker, make_moderator, make_staff

from . import retry
from .models import FailedTask
from .sanitize import safe_args, safe_kwargs

URL = '/admin/task_ledger/failedtask/'
SAFE_TASK = 'leads.tasks.notify_broker_email'


def record(task_name=SAFE_TASK, args=(7,), kwargs=None, names=('lead_id', 'force')):
    """A ledger row as the failure signal writes it."""
    return FailedTask.objects.create(
        task_name=task_name, args=safe_args(args, names), kwargs=safe_kwargs(kwargs or {}))


def grant(user):
    user.user_permissions.add(Permission.objects.get(codename='retry_failedtask'))
    return user


class RetryCase(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(retry.registered_tasks()[SAFE_TASK], 'apply_async')
        self.enqueue = patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, user, *rows):
        self.client.force_login(user)
        response = self.client.post(URL, {'action': 'retry_tasks', 'apply': '1',
                                          '_selected_action': [r.pk for r in rows]}, follow=True)
        return response


class RetryActionTests(RetryCase):
    def test_permitted_admin_enqueues_and_writes_audit(self):
        actor, row = grant(make_admin_role()), record(kwargs={'force': False})
        self.post(actor, row)
        self.enqueue.assert_called_once_with(args=[7], kwargs={'force': False})
        row.refresh_from_db()
        self.assertIsNotNone(row.retried_at)
        entry = AuditLog.objects.get()
        self.assertEqual((entry.action, entry.actor, entry.target_id, entry.after),
                         (AuditAction.TASK_RETRY, actor, str(row.pk), {'task': SAFE_TASK}))

    def test_second_click_does_not_enqueue_again(self):
        actor, row = grant(make_admin_role()), record()
        self.post(actor, row)
        response = self.post(actor, row)
        self.assertEqual(self.enqueue.call_count, 1)
        self.assertContains(response, 'вже запускалося повторно')
        self.assertEqual(AuditLog.objects.count(), 1)

    def test_admin_without_permission_cannot_retry(self):
        row = record()
        response = self.post(make_admin_role(), row)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'value="retry_tasks"')
        self.enqueue.assert_not_called()

    def test_permission_without_admin_role_gets_403(self):
        row = record()
        for user in (make_staff(), make_moderator(), make_broker()):
            self.assertEqual(self.post(grant(user), row).status_code, 403)
        self.enqueue.assert_not_called()

    def test_superuser_needs_neither_the_role_nor_the_permission(self):
        self.post(make_staff(superuser=True), record())
        self.assertEqual(self.enqueue.call_count, 1)

    def test_confirmation_page_comes_first_and_warns_about_deletion(self):
        self.client.force_login(grant(make_admin_role()))
        for name, warned in (('audit.tasks.purge_audit_log', True), (SAFE_TASK, False)):
            response = self.client.post(URL, {'action': 'retry_tasks', '_selected_action': [record(name).pk]})
            self.assertContains(response, 'name="apply"')
            check = self.assertContains if warned else self.assertNotContains
            check(response, 'видаляє дані')
        self.enqueue.assert_not_called()
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_broker_error_stops_the_batch_and_is_logged_by_type_only(self):
        rows = [record(), record()]
        self.enqueue.side_effect = OperationalError('redis://:pw@redis down')
        with self.assertLogs('task_ledger.admin', level='WARNING') as logs:
            response = self.post(grant(make_admin_role()), *rows)
        self.assertEqual(self.enqueue.call_count, 1)
        self.assertContains(response, 'решту завдань не запускали')
        self.assertIn('OperationalError', logs.output[0])
        self.assertNotIn('redis://', logs.output[0])

    def test_anonymous_is_sent_to_login(self):
        row = record()
        response = self.client.post(URL, {'action': 'retry_tasks', '_selected_action': [row.pk]})
        self.assertEqual(response.status_code, 302)
        self.enqueue.assert_not_called()

    def test_broker_failure_leaves_the_row_retryable(self):
        row = record()
        self.enqueue.side_effect = ConnectionError('redis://:pw@redis down')
        response = self.post(grant(make_admin_role()), row)
        self.assertContains(response, 'ConnectionError')
        self.assertNotContains(response, 'redis://')
        row.refresh_from_db()
        self.assertIsNone(row.retried_at)
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_refused_row_is_explained_and_others_are_retried(self):
        refused, fine = record('payments.tasks.charge'), record()
        response = self.post(grant(make_admin_role()), refused, fine)
        self.assertContains(response, 'не входить до списку безпечних')
        self.assertEqual(self.enqueue.call_count, 1)
        refused.refresh_from_db()
        self.assertIsNone(refused.retried_at)


class RefusalTests(CleanCacheTestCase):
    def test_unlisted_task_is_refused(self):
        for name in ('saved_searches.tasks.check_saved_searches', 'integrations.tasks.send_email_task'):
            self.assertIn('безпечних', retry.refusal_reason(record(name)))

    def test_masked_arguments_are_refused(self):
        for row in (record(args=('user@example.com',), names=('email',)), record(args=(5,), names=('amount',)),
                    record(kwargs={'text': 'hello'})):
            self.assertIn('приховані', retry.refusal_reason(row))

    def test_force_resend_is_refused_positionally_and_by_name(self):
        for row in (record(args=(7, True)), record(kwargs={'force': True})):
            self.assertIn('force', retry.refusal_reason(row))

    def test_every_listed_task_is_registered(self):
        self.assertEqual(sorted(retry.RETRYABLE_TASKS - set(retry.registered_tasks())), [])
