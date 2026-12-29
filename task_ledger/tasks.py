"""Cleanup of the journal of failed tasks (8.9)."""
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone


# Batch task: the global limit 120/180 s (CELERY_TASK_SOFT_TIME_LIMIT) is too small for large volumes,
# so it gets its own limit.
@shared_task(name='task_ledger.tasks.purge_failed_tasks', soft_time_limit=900, time_limit=960)
def purge_failed_tasks() -> int:
    from .models import FailedTask

    cutoff = timezone.now() - timedelta(days=int(settings.FAILED_TASK_RETENTION_DAYS))
    deleted, _ = FailedTask.objects.filter(failed_at__lt=cutoff).delete()
    return deleted
