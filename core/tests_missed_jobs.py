"""A daily job must run even if the machine is always off at its hour."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone
from django_celery_beat.models import CrontabSchedule, PeriodicTask
from django_celery_beat.schedulers import ModelEntry

from core.celery import _give_new_jobs_a_starting_point, app


class MissedDailyJobTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        missed = timezone.localtime(self.now - timedelta(hours=10))
        crontab = CrontabSchedule.objects.create(hour=missed.hour, minute=missed.minute, timezone=missed.tzinfo)
        self.job = PeriodicTask.objects.create(name='daily', task='core.tasks.nothing', crontab=crontab)

    def _start_beat(self, at):
        with mock.patch('django.utils.timezone.now', return_value=at):
            _give_new_jobs_a_starting_point()

    def _is_due_now(self):
        return ModelEntry(PeriodicTask.objects.get(pk=self.job.pk), app=app).is_due().is_due

    def test_job_that_never_ran_is_caught_up_after_a_night_off(self):
        self._start_beat(self.now - timedelta(hours=20))
        self._start_beat(self.now)
        self.assertTrue(self._is_due_now())

    def test_job_is_not_started_at_once_on_a_new_site(self):
        self._start_beat(self.now)
        self.assertFalse(self._is_due_now())

    def test_disabled_job_is_left_without_a_starting_point(self):
        PeriodicTask.objects.filter(pk=self.job.pk).update(enabled=False)
        self._start_beat(self.now)
        self.job.refresh_from_db()
        self.assertIsNone(self.job.last_run_at)

    def test_known_time_of_the_last_run_is_kept(self):
        last_run = self.now - timedelta(days=3)
        PeriodicTask.objects.filter(pk=self.job.pk).update(last_run_at=last_run)
        self._start_beat(self.now)
        self.job.refresh_from_db()
        self.assertEqual(self.job.last_run_at, last_run)
