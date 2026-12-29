"""The final date named at the deletion request stays when the setting changes later."""
from datetime import timedelta

from django.utils import timezone

from site_settings.models import SiteSettings
from tests.base import CleanCacheTestCase
from tests.factories import make_user

from .models import CustomUser
from .services import deletion_due_at, schedule_account_deletion
from .tasks import anonymize_due_accounts


def set_grace_days(days):
    settings_row = SiteSettings.load()
    settings_row.account_deletion_grace_days = days
    settings_row.save()


class PromisedDateTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        set_grace_days(30)
        self.user = make_user()
        self.promised = schedule_account_deletion(self.user)

    def requested_days_ago(self, days):
        CustomUser.objects.filter(pk=self.user.pk).update(
            deletion_scheduled_at=timezone.now() - timedelta(days=days))

    def anonymized(self) -> bool:
        anonymize_due_accounts()
        self.user.refresh_from_db()
        return self.user.deleted_at is not None

    def test_shorter_setting_does_not_move_the_date(self):
        set_grace_days(10)
        self.user.refresh_from_db()
        self.assertEqual(deletion_due_at(self.user), self.promised)
        self.requested_days_ago(29)
        self.assertFalse(self.anonymized())
        self.requested_days_ago(31)
        self.assertTrue(self.anonymized())

    def test_longer_setting_does_not_delay_the_date(self):
        set_grace_days(60)
        self.requested_days_ago(31)
        self.assertTrue(self.anonymized())

    def test_request_made_before_the_term_was_stored_follows_the_setting(self):
        CustomUser.objects.filter(pk=self.user.pk).update(deletion_grace_days=None)
        set_grace_days(10)
        self.requested_days_ago(11)
        self.assertTrue(self.anonymized())
