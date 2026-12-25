from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core.modules import module_enabled
from core.tasks import ResilientTask

from . import booking, feed, notify, workflow
from .models import OpenRequest, ProContactView


@shared_task(soft_time_limit=900, time_limit=960)
def cleanup_pro_contact_views():
    """Delete phone reveals older than CONTACT_VIEW_RETENTION_DAYS (daily)."""
    cutoff = timezone.now() - timedelta(days=settings.CONTACT_VIEW_RETENTION_DAYS)
    deleted, _ = ProContactView.objects.filter(created_at__lt=cutoff).delete()
    return {'deleted': deleted}


@shared_task(base=ResilientTask, ignore_result=True, soft_time_limit=300, time_limit=360)
def notify_masters_of_open_request(request_id):
    """Tell the suitable masters about a new request; a repeated delivery of the task tells nobody again."""
    if not module_enabled('service_feed'):
        return
    with transaction.atomic():
        claimed = feed.live_requests().filter(pk=request_id, masters_notified_at__isnull=True)
        if not claimed.update(masters_notified_at=timezone.now()):
            return
        open_request = OpenRequest.objects.select_related('category', 'city').get(pk=request_id)
        notify.open_request_published(open_request, feed.masters_to_notify(open_request))


@shared_task(base=ResilientTask, ignore_result=True, soft_time_limit=600, time_limit=660)
def maintain_open_requests():
    """Close requests whose time is over, warn their authors in advance, erase old texts (every 15 minutes).

    With the flag off nothing is sent, but requests still close and the retention of data still holds.
    """
    enabled = module_enabled('service_feed')
    feed.expire_due(quiet=not enabled)
    if enabled:
        feed.warn_closing()
        feed.remind_without_offers()
        feed.announce_new_offers()
    feed.erase_old_texts()
    workflow.erase_phone_marks()
    booking.expire_unanswered()
    booking.erase_old()
