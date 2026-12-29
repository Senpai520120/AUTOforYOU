"""Purge the audit log by retention period (1.13)."""
import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


# Batch task: the global limit of 120/180 s (CELERY_TASK_SOFT_TIME_LIMIT) is too small for a large
# volume, so it has its own limit.
@shared_task(name='audit.tasks.purge_audit_log', soft_time_limit=900, time_limit=960)
def purge_audit_log() -> int:
    from local_listings.models import ListingStatusChange

    from .models import AuditAction, AuditLog
    from .services import log_action

    days = int(settings.AUDIT_LOG_RETENTION_DAYS or 0)
    if days <= 0:
        return 0  # 0 = keep without limit
    cutoff = timezone.now() - timedelta(days=days)
    with transaction.atomic():
        # _base_manager: the objects manager forbids delete() (the log is append-only).
        deleted, _ = AuditLog._base_manager.filter(created_at__lt=cutoff).delete()
        # 9.5: the journal of ad statuses is an audit trail too and lives as long.
        moves, _ = ListingStatusChange.objects.filter(created_at__lt=cutoff).delete()
        log_action(None, AuditAction.AUDIT_PURGE,
                   after={'deleted': deleted, 'deleted_status_changes': moves, 'retention_days': days})
    logger.info('audit log purged: deleted=%s retention_days=%s', deleted, days)
    return deleted
