import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from core.links import site_url
from core.tasks import _send_failed_task_alert

from .models import ContactMessage, MessageStatus

logger = logging.getLogger(__name__)

ALERT_SUBJECT = 'AUTOforYOU: нове звернення з сайту'


ALERT_CACHE_KEY = 'feedback:new_message_alert'


def _channel_configured() -> bool:
    return bool(settings.FAILED_TASK_ALERT_CHAT_ID or settings.FAILED_TASK_ALERT_EMAIL)


def _alert_text(waiting: list[ContactMessage]) -> str:
    """Count, number, topic and admin link only: no sender's data."""
    last = waiting[-1]
    site = site_url()
    if len(waiting) == 1:
        head = f'нове звернення №{last.pk}'
        url = site + reverse('admin:feedback_contactmessage_change', args=[last.pk])
    else:
        head = f'нових звернень: {len(waiting)}, останнє №{last.pk}'
        url = site + reverse('admin:feedback_contactmessage_changelist') + f'?status__exact={MessageStatus.NEW}'
    return f'📩 AUTOforYOU: {head}, тема «{last.get_topic_display()}».\nВідкрити: {url}'


def announce_waiting_messages() -> None:
    """One notification about all new messages not announced yet, at most one per interval.

    The alert channel also carries failure alerts, so a burst of messages must not bury them. Messages that have
    to wait stay unmarked and the periodic task picks them up. A failed delivery holds the interval too, so the
    channel is not tried every minute. The email is sent here, not queued: `announced_at` means delivered.
    """
    waiting = list(ContactMessage.objects.filter(status=MessageStatus.NEW, announced_at__isnull=True)
                   .order_by('pk').only('pk', 'topic'))
    if not waiting:
        return
    try:
        if not cache.add(ALERT_CACHE_KEY, 1, timeout=settings.FEEDBACK_ALERT_INTERVAL_MINUTES * 60):
            return
    except Exception:  # Redis is down: an extra notification is better than a silent message
        logger.warning('feedback.notify: cache unavailable, no rate limit')
    if not _send_failed_task_alert(_alert_text(waiting), ALERT_SUBJECT, sync=True):
        logger.warning('feedback.notify not delivered, waiting messages: %s', len(waiting))
        return
    ContactMessage.objects.filter(pk__in=[message.pk for message in waiting]).update(announced_at=timezone.now())


@shared_task(ignore_result=True)
def notify_owner_new_message(message_id=None):
    """Owner's alert channel (FAILED_TASK_ALERT_*), right after a message is saved.

    No retries of its own: the periodic task repeats a failed delivery. `message_id` is unused and only lets
    tasks queued by the older code run.
    """
    announce_waiting_messages()


@shared_task(name='feedback.tasks.announce_waiting', ignore_result=True)
def announce_waiting():
    """Periodic: messages held back by the rate limit or not delivered before."""
    if _channel_configured():
        announce_waiting_messages()


@shared_task(name='feedback.tasks.purge_old_messages', soft_time_limit=900, time_limit=960)
def purge_old_messages():
    """Deletes messages older than FEEDBACK_RETENTION_DAYS; 0 keeps them all."""
    days = settings.FEEDBACK_RETENTION_DAYS
    if not days:
        return 0
    deleted, _ = ContactMessage.objects.filter(created_at__lt=timezone.now() - timedelta(days=days)).delete()
    logger.info('Contact messages purged: %s', deleted)
    return deleted
