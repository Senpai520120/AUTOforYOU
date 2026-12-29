"""Single write point for counters (8.7).

Accepts only a key and a count: no user, IP or other identifiers.
The write happens after the transaction is committed (a rolled-back operation is not counted),
any error is logged without data and is not propagated to the business operation.
"""
import logging

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from .models import DailyMetric, MetricKey

logger = logging.getLogger(__name__)

_ATTEMPTS = 3


def _increment(key: str, amount: int, day) -> None:
    try:
        for _ in range(_ATTEMPTS):
            try:
                with transaction.atomic():
                    DailyMetric.objects.get_or_create(date=day, key=key, defaults={'value': 0})
                    DailyMetric.objects.filter(date=day, key=key).update(value=F('value') + amount)
                return
            except IntegrityError:
                continue  # race on row creation: retry, the row already exists
        logger.warning('metrics.record_failed key=%s reason=integrity', key)
    except Exception:
        logger.warning('metrics.record_failed key=%s', key, exc_info=True)


def record_metric(key, amount: int = 1, day=None) -> None:
    """Increments the counter `key` for a day (by default today in TIME_ZONE, Europe/Kyiv). Does not raise."""
    try:
        key = str(key)
        if key not in MetricKey.values:
            logger.warning('metrics.unknown_key key=%s', key)
            return
        day = day or timezone.localdate()
        transaction.on_commit(lambda: _increment(key, amount, day))
    except Exception:
        logger.warning('metrics.record_failed', exc_info=True)
