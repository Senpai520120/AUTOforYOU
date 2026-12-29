"""Celery tasks for the weekly funnel report (9.50)."""
import logging

from celery import shared_task
from django.conf import settings

from core.tasks import ResilientTask

from . import reports

logger = logging.getLogger(__name__)

RETRY_AFTER_MAX_COUNTDOWN = 600


# Batch task: the global limit 120/180 s (CELERY_TASK_SOFT_TIME_LIMIT) is too small for large volumes,
# so it gets its own limit.
@shared_task(ignore_result=True, soft_time_limit=900, time_limit=960)
def send_weekly_funnel_report(days: int = 7):
    reports.dispatch_report(reports.build_report(days))


@shared_task(base=ResilientTask, bind=True, ignore_result=True)
def send_funnel_report_telegram(self, text: str):
    """Network and flood control errors are retried; a Telegram refusal is a failure that goes to FailedTask
(8.9).

    Delivery "at least once": on a timeout after the message was accepted, the owner gets a copy.
    Only counters are there.
    """
    from aiogram.exceptions import TelegramRetryAfter

    from telegram_bot import provider, sender

    if not provider.telegram_configured():
        logger.warning('funnel_report: Telegram is not configured')
        return
    retry_after = None
    try:
        result = sender.send_message(
            settings.FUNNEL_REPORT_CHAT_ID, text, parse_mode=None, demo_body='weekly funnel report')
    except TelegramRetryAfter as exc:
        retry_after = exc.retry_after  # the exception text may contain chat_id; it goes no further
    if retry_after is not None:
        if self.request.retries >= self.max_retries:
            raise ConnectionError('TelegramRetryAfter')
        raise self.retry(exc=ConnectionError('TelegramRetryAfter'),
                         countdown=min(int(retry_after) + 1, RETRY_AFTER_MAX_COUNTDOWN))
    if not result.ok:
        raise RuntimeError(f'Telegram rejected the report: {result.reason}')
