import logging

import httpx
from celery import shared_task

from integrations.base import RETRYABLE_EXCEPTIONS
from pricing.nbu import refresh_rates
from pricing.rates_provider import RatesUnavailable

logger = logging.getLogger(__name__)

FEE_ALERT_SUBJECT = 'AUTOforYOU: звірка зборів аукціонів'

NBU_RETRYABLE = (*RETRYABLE_EXCEPTIONS, RatesUnavailable)


@shared_task(
    bind=True,
    # Network (URLError, timeout, RemoteDisconnected, OSError) and RatesUnavailable
    # (empty answer, non-JSON, 02-Q13).
    autoretry_for=NBU_RETRYABLE,
    retry_kwargs={'max_retries': 3, 'countdown': 60},
    name='pricing.tasks.fetch_nbu_rates_task',
)
def fetch_nbu_rates_task(self):
    """Get NBU rates and reset the currency rate cache."""
    try:
        updated = refresh_rates()
    except NBU_RETRYABLE as exc:
        logger.error('NBU fetch failed: %s', type(exc).__name__)
        raise  # celery autoretry_for will catch and retry

    logger.info('NBU rates updated: %s', ', '.join(updated) if updated else 'none')
    # After a missed morning beat sends the fetch and the 09:30 recount together: the recount could take the old rate.
    from local_listings.tasks import recount_price_usd
    recount_price_usd.delay()
    return updated


# About 130 requests with a pause between them take over four minutes, hence the task's own time limits.
@shared_task(bind=True, name='pricing.tasks.check_auction_fees', max_retries=2, default_retry_delay=1800,
             soft_time_limit=900, time_limit=960, ignore_result=True)
def check_auction_fees(self):
    """Weekly comparison of the auction fees with an independent service (9.51): tells the owner, changes nothing."""
    from django.conf import settings

    from core.tasks import send_owner_alert
    from pricing import fee_watch

    if not settings.FEE_CHECK_ENABLED:
        return
    try:
        compared, differences = fee_watch.compare_with_service()
    except (httpx.HTTPError, fee_watch.FeeServiceError) as exc:
        logger.warning('Auction fee check failed: %s', type(exc).__name__)
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc)
        send_owner_alert(fee_watch.FAILURE_TEXT, FEE_ALERT_SUBJECT)
        return
    logger.info('Auction fee check: %s compared, %s differ', compared, len(differences))
    if differences:
        send_owner_alert(fee_watch.difference_text(compared, differences), FEE_ALERT_SUBJECT)


# Batch task: the global limit 120/180 s (CELERY_TASK_SOFT_TIME_LIMIT) is too small for large volumes,
# so it gets its own limit.
@shared_task(name='pricing.tasks.purge_anonymous_calculations', soft_time_limit=900, time_limit=960)
def purge_anonymous_calculations():
    """Deletes anonymous calculations older than ANON_CALCULATION_TTL_DAYS (02-S2).

    Does not touch users' calculations or those referenced by a lead (Lead) or an ad (Listing).
    The calculation counter (pricing.hooks, 8.7) is written at creation and does not depend on the
    Calculation table: the cleanup neither reads nor decreases it.
    """
    from django.conf import settings

    from pricing.models import Calculation

    return _purge(Calculation.objects.filter(user__isnull=True), settings.ANON_CALCULATION_TTL_DAYS, 'Anonymous')


@shared_task(name='pricing.tasks.purge_user_calculations', soft_time_limit=900, time_limit=960)
def purge_user_calculations():
    """Deletes users' calculations older than USER_CALCULATION_RETENTION_DAYS (10.27); 0 keeps them all."""
    from django.conf import settings

    from pricing.models import Calculation

    days = settings.USER_CALCULATION_RETENTION_DAYS
    if not days:
        return 0
    return _purge(Calculation.objects.filter(user__isnull=False), days, 'User')


def _purge(calculations, days: int, owner: str) -> int:
    """A calculation a request or a listing points at is evidence of the price shown, so it stays."""
    from datetime import timedelta

    from django.utils import timezone

    cutoff = timezone.now() - timedelta(days=days)
    deleted, _ = calculations.filter(created_at__lt=cutoff, leads__isnull=True, listings__isnull=True).delete()
    logger.info('%s calculations purged: %s', owner, deleted)
    return deleted
