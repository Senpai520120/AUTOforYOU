import logging

from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded

from core.c2c import c2c_enabled

logger = logging.getLogger(__name__)


@shared_task(soft_time_limit=540, time_limit=600)
def hide_unprotected_listings():
    """9.4: paid protection ends without a new complaint, so ads left to a moderator are checked again."""
    if not c2c_enabled():
        return {'skipped': 'c2c_disabled'}
    from local_listings.models import LocalListing

    from .services import autohide_reported_listing

    hidden = 0
    deferred = LocalListing.objects.filter(status=LocalListing.Status.ACTIVE, autohide_deferred_at__isnull=False)
    for pk in list(deferred.values_list('pk', flat=True)):
        try:
            hidden += autohide_reported_listing(pk)
        except SoftTimeLimitExceeded:
            raise
        except Exception:
            logger.exception('auto-hide check failed: listing=%s', pk)
    return {'hidden': hidden}
