"""Base class of Celery tasks with retries (task 8.9).

For network tasks where loss is unacceptable (emails, Telegram, alerts). It is attached explicitly:
`@shared_task(base=ResilientTask)`. A global replacement of task_cls is not used.
Parameters are read from settings on every access (RESILIENT_TASK_MAX_RETRIES, RESILIENT_TASK_ACKS_LATE;
not CELERY_*: Celery would apply such names to all tasks).
"""
import hashlib
import logging
import re
import shutil
from datetime import timedelta
from functools import partial

import httpx
from celery import Task, shared_task
from django.conf import settings
from django.core.cache import cache
from django.db.models import Count
from django.utils import timezone

from core import watchdog

logger = logging.getLogger(__name__)


class ResilientTask(Task):
    abstract = True
    autoretry_for = (OSError, ConnectionError)
    retry_backoff = True
    retry_backoff_max = 600
    retry_jitter = True

    @property
    def max_retries(self):
        return int(getattr(settings, 'RESILIENT_TASK_MAX_RETRIES', 3))

    @max_retries.setter
    def max_retries(self, value):  # Celery assigns the attribute when the task class is created
        pass

    @property
    def acks_late(self):
        return bool(getattr(settings, 'RESILIENT_TASK_ACKS_LATE', True))

    @acks_late.setter
    def acks_late(self, value):
        pass


@shared_task(ignore_result=True)
def send_celery_heartbeat():
    """Ping of the external watchdog service (9.55): it arrives only if beat, Redis and the worker are alive.

    No ping - the watchdog sends the alert itself. There are no retries: the next ping comes on schedule.
    The address contains a secret, so only the error type goes into the log.
    """
    watchdog.mark_beat_seen()
    url = settings.CELERY_HEARTBEAT_URL
    if not url:
        return
    try:
        httpx.get(url, timeout=10).raise_for_status()
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        logger.warning('Celery heartbeat: watchdog did not respond (%s)', type(exc).__name__)


# Task name - a path like `app.tasks.name`; nothing else goes into the alert
# (protection against junk and personal data in the name).
_TASK_NAME_RE = re.compile(r'^[A-Za-z0-9_.]{1,100}$')
ALERT_MAX_NAMES = 10
# A person waits for these letters and nobody repeats them: one failure is enough for an alert.
CRITICAL_LETTER_TASKS = (
    'users.tasks.send_password_reset_email_task',
    'integrations.tasks.send_lead_code_email_task',
)


def _alert_at_once_names() -> set:
    """Periodic tasks and critical letters. A daily task would never reach the threshold within the window."""
    return {entry['task'] for entry in settings.CELERY_BEAT_SCHEDULE.values()} | set(CRITICAL_LETTER_TASKS)


def _build_failed_task_alert(total: int, window_minutes: int, per_task) -> str:
    """Alert text: counter and task names. No error texts, arguments, ids or personal data."""
    lines = [f'⚠ AUTOforYOU: упавших Celery-задач за {window_minutes} хв: {total}.']
    for name, count in per_task:
        shown = name if _TASK_NAME_RE.fullmatch(name) else '(назву приховано)'
        lines.append(f'• {shown}: {count}')
    lines.append('Деталі: адмінка, «Невдалі завдання»; що робити: docs/RUNBOOK.md.')
    return '\n'.join(lines)


FAILED_TASK_ALERT_SUBJECT = 'AUTOforYOU: ростуть невдалі завдання'
DISK_ALERT_SUBJECT = 'AUTOforYOU: закінчується місце на диску'
WATCHDOG_ALERT_SUBJECT = 'AUTOforYOU: сторож виявив проблему'


def _send_failed_task_alert(text: str, subject: str = FAILED_TASK_ALERT_SUBJECT, *, sync: bool = False) -> bool:
    """Sends to all configured channels. True - delivered to at least one. A channel failure does not fail the
task.

    sync=True: the email is delivered now, not queued. Needed when the caller remembers the alert as sent: a
    queued
    email may still fail, and an alert about the queue must not wait in it.
    """
    delivered = False
    chat_id = settings.FAILED_TASK_ALERT_CHAT_ID
    if chat_id:
        try:
            from telegram_bot import sender
            delivered |= bool(sender.send_message(chat_id, text, parse_mode=None, demo_body='failed task alert').ok)
        except Exception as exc:  # network, flood control: the exception text may contain chat_id
            logger.warning('failed_task_alert: Telegram not delivered (%s)', type(exc).__name__)
    email = settings.FAILED_TASK_ALERT_EMAIL
    if email:
        try:
            from integrations.email import send_email
            result = send_email(email, subject, text, sync=sync)
            delivered |= bool(result.get('queued'))
        except Exception as exc:
            logger.warning('failed_task_alert: email not queued (%s)', type(exc).__name__)
    return delivered


def send_owner_alert(text: str, subject: str) -> bool:
    """One message to the owner's alert channels (FAILED_TASK_ALERT_*). False: no channel, or not delivered."""
    if not (settings.FAILED_TASK_ALERT_CHAT_ID or settings.FAILED_TASK_ALERT_EMAIL):
        logger.warning('owner_alert: alert channel not configured (%s)', subject)
        return False
    return _send_failed_task_alert(text, subject, sync=True)


def send_owner_alert_once(key: str, text: str, subject: str, cooldown_seconds: int) -> bool:
    """One owner alert per key and pause. Does not raise; an undelivered alert gives the key back."""
    try:
        if not cache.add(key, 1, timeout=cooldown_seconds):
            return False
    except Exception:  # Redis unavailable: better to repeat the alert than to stay silent
        logger.warning('owner_alert: cache unavailable, no deduplication')
    try:
        delivered = send_owner_alert(text, subject)
    except Exception as exc:
        logger.warning('owner_alert: not sent (%s)', type(exc).__name__)
        delivered = False
    if not delivered:
        try:
            cache.delete(key)
        except Exception:
            logger.warning('owner_alert: cache unavailable')
    return delivered


@shared_task(ignore_result=True)
def send_owner_alert_task(key: str, text: str, subject: str, cooldown_seconds: int):
    """For web requests: the visitor must not wait for Telegram and SMTP."""
    send_owner_alert_once(key, text, subject, cooldown_seconds)


@shared_task(ignore_result=True)
def alert_failed_task_growth():
    """Alert to the owner if >= threshold of permanently failed tasks accumulated within the window (9.55),
    or at least one of a periodic task or a critical letter. A letter refused because of its own address waits
    for the threshold.

    Window and threshold - FAILED_TASK_ALERT_WINDOW_MINUTES / _THRESHOLD. The same set of tasks is not sent
    more
    often than once per FAILED_TASK_ALERT_COOLDOWN_MINUTES (cache). Without a configured channel the task only
    writes a warning.
    """
    from integrations.email import EmailRecipientRefused
    from task_ledger.models import FailedTask

    window = int(settings.FAILED_TASK_ALERT_WINDOW_MINUTES)
    since = timezone.now() - timedelta(minutes=window)
    rows = FailedTask.objects.filter(failed_at__gte=since)
    total = rows.count()
    by_threshold = total >= int(settings.FAILED_TASK_ALERT_THRESHOLD)
    urgent = rows.filter(task_name__in=_alert_at_once_names()).exclude(
        task_name__in=CRITICAL_LETTER_TASKS, exception_class=EmailRecipientRefused.__name__)
    if not by_threshold and not urgent.exists():
        return
    per_task = list(rows.values_list('task_name').annotate(n=Count('id')).order_by('-n', 'task_name')[:ALERT_MAX_NAMES])
    # Key: names of all failed tasks (not only the top 10), the order of magnitude of the counter (growth from 5
    # to 500 gives a new alert) and the reason: an early urgent alert must not swallow the threshold one.
    all_names = sorted(rows.order_by('task_name').values_list('task_name', flat=True).distinct())
    names_key = hashlib.sha256(f"{'|'.join(all_names)}#{len(str(total))}#{by_threshold}".encode()).hexdigest()[:16]
    cache_key = f'core:failed_task_alert:{names_key}'
    cooldown = int(settings.FAILED_TASK_ALERT_COOLDOWN_MINUTES) * 60
    try:
        if not cache.add(cache_key, 1, timeout=cooldown):
            return  # such an alert was already sent recently
    except Exception:  # Redis unavailable: better to repeat the alert than to stay silent
        logger.warning('failed_task_alert: cache unavailable, no deduplication')
    if not (settings.FAILED_TASK_ALERT_CHAT_ID or settings.FAILED_TASK_ALERT_EMAIL):
        logger.warning('failed_task_alert: %s failed tasks in %s min, but the alert channel is not configured', total, window)
        return
    if not _send_failed_task_alert(_build_failed_task_alert(total, window, per_task), sync=True):
        try:
            cache.delete(cache_key)  # did not reach any channel: the next run will try again
        except Exception:
            logger.warning('failed_task_alert: cache unavailable')


def _build_disk_alert(used_percent: float, free_gb: float, threshold: int) -> str:
    """Disk alert text: only percentages and free GB, without paths, names or personal data."""
    return (f'⚠ AUTOforYOU: диск заповнено на {used_percent:.0f}% (поріг {threshold}%), '
            f'вільно {free_gb:.1f} ГБ.\nЩо робити: docs/RUNBOOK.md, розділ «The disk is full».')


@shared_task(ignore_result=True)
def alert_disk_usage():
    """Alert to the owner if the disk at DISK_ALERT_PATH is filled to >= DISK_ALERT_THRESHOLD_PERCENT (10.20).

    The channels are the same as for alert_failed_task_growth (FAILED_TASK_ALERT_CHAT_ID / _EMAIL).
    Repeats no more often than once per DISK_ALERT_COOLDOWN_MINUTES (cache).
    """
    try:
        usage = shutil.disk_usage(settings.DISK_ALERT_PATH)
    except OSError as exc:
        logger.warning('disk_alert: could not check the disk (%s)', type(exc).__name__)
        return
    used_percent = usage.used / (usage.used + usage.free) * 100 if (usage.used + usage.free) else 0  # no ext4 reserve
    threshold = int(settings.DISK_ALERT_THRESHOLD_PERCENT)
    if used_percent < threshold:
        return
    if not (settings.FAILED_TASK_ALERT_CHAT_ID or settings.FAILED_TASK_ALERT_EMAIL):
        # Before cache.add: otherwise the pause would be switched on without sending, and the alert
        # after the channel is configured would be delayed.
        logger.warning('disk_alert: disk is %.0f%% full, but the alert channel is not configured', used_percent)
        return
    cache_key = 'core:disk_alert'
    cooldown = int(settings.DISK_ALERT_COOLDOWN_MINUTES) * 60
    try:
        if not cache.add(cache_key, 1, timeout=cooldown):
            return
    except Exception:
        logger.warning('disk_alert: cache unavailable, no deduplication')
    text = _build_disk_alert(used_percent, usage.free / 1024 ** 3, threshold)
    if not _send_failed_task_alert(text, DISK_ALERT_SUBJECT):
        try:
            cache.delete(cache_key)
        except Exception:
            logger.warning('disk_alert: cache unavailable')


def _report_watchdog(name: str, problem: watchdog.Problem | None) -> None:
    """One alert per problem, repeated every WATCHDOG_REMIND_HOURS while it lasts; recovery resets it."""
    if problem is watchdog.HOLD:
        return
    if problem is None:
        try:
            cache.delete_many([f'core:watchdog:{name}:{code}' for code in watchdog.PROBLEM_CODES])
        except Exception:
            logger.warning('watchdog: cache unavailable')
        return
    logger.warning('watchdog: %s - %s', name, problem.code)
    if not (settings.FAILED_TASK_ALERT_CHAT_ID or settings.FAILED_TASK_ALERT_EMAIL):
        logger.warning('watchdog: alert channel not configured')
        return
    key = f'core:watchdog:{name}:{problem.code}'
    try:
        if not cache.add(key, 1, timeout=settings.WATCHDOG_REMIND_HOURS * 3600):
            return
    except Exception:  # Redis is down: a repeated alert is better than silence
        logger.warning('watchdog: cache unavailable, no deduplication')
    text = f'⚠ AUTOforYOU: {problem.text}\nЩо робити: docs/RUNBOOK.md, розділ «Internal watchdog».'
    if not _send_failed_task_alert(text, WATCHDOG_ALERT_SUBJECT, sync=True):
        try:
            cache.delete(key)  # not delivered anywhere: the next run tries again
        except Exception:
            logger.warning('watchdog: cache unavailable')


@shared_task(bind=True, ignore_result=True)
def run_watchdog(self):
    """Runs every watchdog check (9.34); a crashed check is reported and does not stop the others."""
    checks = dict(watchdog.CHECKS)
    enqueued_at = self.request.get('enqueued_at')  # stamped on publish, see core.celery
    if enqueued_at is not None:
        checks['delay'] = partial(watchdog.check_delay, enqueued_at)
    for name, check in checks.items():
        try:
            problem = check()
        except Exception as exc:
            problem = watchdog.Problem('check_failed', f'перевірка «{name}» не виконалась ({type(exc).__name__}).')
        _report_watchdog(name, problem)
