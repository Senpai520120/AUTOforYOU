"""Retention of notifications (10.27)."""
from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from notifications.models import Notification
from notifications.tasks import purge_old_notifications
from tests.factories import make_user


class PurgeNotificationsTests(TestCase):
    def setUp(self):
        user = make_user()
        self.old, self.fresh = (Notification.objects.create(user=user, type='new_message', title='t') for _ in range(2))
        Notification.objects.filter(pk=self.old.pk).update(created_at=timezone.now() - timedelta(days=40))

    def test_nothing_is_deleted_without_a_period(self):
        purge_old_notifications()
        self.assertEqual(Notification.objects.count(), 2)

    @override_settings(NOTIFICATION_RETENTION_DAYS=30)
    def test_only_older_than_the_period_is_deleted(self):
        self.assertEqual(purge_old_notifications(), 1)
        self.assertEqual(list(Notification.objects.all()), [self.fresh])
