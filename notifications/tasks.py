import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from .deferred import send_due
from .models import DeliveryLog, Notification

logger = logging.getLogger(__name__)


@shared_task(name='notifications.tasks.purge_old_notifications', soft_time_limit=900, time_limit=960)
def purge_old_notifications():
    """Deletes in-app notifications older than NOTIFICATION_RETENTION_DAYS (10.27); 0 keeps them all.

    The delivery journal has a period of its own (DELIVERY_LOG_RETENTION_DAYS).
    """
    journal_cutoff = timezone.now() - timedelta(days=settings.DELIVERY_LOG_RETENTION_DAYS)
    DeliveryLog.objects.filter(created_at__lt=journal_cutoff).delete()
    days = settings.NOTIFICATION_RETENTION_DAYS
    if not days:
        return 0
    cutoff = timezone.now() - timedelta(days=days)
    deleted, _ = Notification.objects.filter(created_at__lt=cutoff).delete()
    logger.info('Notifications purged: %s', deleted)
    return deleted


@shared_task(name='notifications.tasks.send_deferred_messages', soft_time_limit=240, time_limit=270)
def send_deferred_messages():
    """Sends what the quiet hours held back (9.20)."""
    return send_due()
