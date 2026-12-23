from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from .models import ProContactView


@shared_task(soft_time_limit=900, time_limit=960)
def cleanup_pro_contact_views():
    """Delete phone reveals older than CONTACT_VIEW_RETENTION_DAYS (daily)."""
    cutoff = timezone.now() - timedelta(days=settings.CONTACT_VIEW_RETENTION_DAYS)
    deleted, _ = ProContactView.objects.filter(created_at__lt=cutoff).delete()
    return {'deleted': deleted}
