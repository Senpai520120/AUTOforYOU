"""The admin action «Анонімізувати» asks for a reason first and leaves an audit record."""
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME

from audit.models import AuditAction, AuditLog
from tests.base import CleanCacheTestCase
from tests.factories import make_staff, make_user

URL = '/admin/users/customuser/'


class AnonymizeActionTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.root = make_staff('root@test.com', superuser=True)
        self.target = make_user('victim@test.com', first_name='Іра')
        self.client.force_login(self.root)

    def act(self, **extra):
        return self.client.post(URL, {'action': 'anonymize', ACTION_CHECKBOX_NAME: [self.target.pk], **extra})

    def assertUntouched(self):
        self.target.refresh_from_db()
        self.assertIsNone(self.target.deleted_at)
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.USER_ANONYMIZE).exists())

    def test_first_click_only_asks_to_confirm(self):
        response = self.act()
        self.assertContains(response, 'Дію не можна скасувати')
        self.assertContains(response, 'name="reason"')
        self.assertUntouched()

    def test_empty_reason_changes_nothing(self):
        response = self.act(apply='1', reason='  ')
        self.assertContains(response, 'Причину анонімізації вказати')
        self.assertUntouched()

    def test_confirmed_action_is_recorded_without_personal_data(self):
        self.assertEqual(self.act(apply='1', reason='Запит особи').status_code, 302)
        self.target.refresh_from_db()
        self.assertIsNotNone(self.target.deleted_at)
        entry = AuditLog.objects.get(action=AuditAction.USER_ANONYMIZE)
        self.assertEqual(
            (entry.actor_id, entry.target_repr, entry.reason, entry.before, entry.after),
            (self.root.pk, f'customuser#{self.target.pk}', 'Запит особи', None, None),
        )

    def test_already_deleted_account_gets_no_second_record(self):
        self.act(apply='1', reason='Запит особи')
        self.act(apply='1', reason='Ще раз')
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.USER_ANONYMIZE).count(), 1)

    def test_anonymous_and_non_superuser_cannot(self):
        self.client.logout()
        self.assertEqual(self.act(apply='1', reason='x').status_code, 302)  # to the admin login
        self.assertUntouched()
        self.client.force_login(make_staff('staff@test.com'))
        self.assertEqual(self.act(apply='1', reason='x').status_code, 403)
        self.assertUntouched()
