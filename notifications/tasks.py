import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from .models import Notification

logger = logging.getLogger(__name__)


@shared_task(name='notifications.tasks.purge_old_notifications', soft_time_limit=900, time_limit=960)
def purge_old_notifications():
    """Deletes in-app notifications older than NOTIFICATION_RETENTION_DAYS (10.27); 0 keeps them all."""
    days = settings.NOTIFICATION_RETENTION_DAYS
    if not days:
        return 0
    deleted, _ = Notification.objects.filter(created_at__lt=timezone.now() - timedelta(days=days)).delete()
    logger.info('Notifications purged: %s', deleted)
    return deleted
