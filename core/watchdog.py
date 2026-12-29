"""Internal watchdog checks (9.34): last backup, Celery queue length, beat liveness.

A check returns None when all is well, otherwise a Problem whose text holds no personal data.
The periodic task core.tasks.run_watchdog sends the alerts. A dead beat cannot run that task, so beat is
checked from outside: the heartbeat task stamps the cache and GET /healthz reads the stamp.
Unanswered and undelivered leads have their own alerts in leads.tasks (10.6, 2.12).
"""
import logging
import time
from dataclasses import dataclass
from pathlib import Path

import redis
from django.conf import settings
from django.core.cache import cache
from django.db.models import Max
from django.utils import timezone

logger = logging.getLogger(__name__)

BEAT_SEEN_KEY = 'core:beat_seen'
BEAT_SEEN_TTL = 7 * 24 * 3600
CELERY_QUEUE = 'celery'  # Celery default queue: the project routes no task elsewhere
REDIS_TIMEOUT_SECONDS = 5
# A queue hovering around the limit is one problem: it is over only below this share of the limit.
QUEUE_RECOVERY_SHARE = 0.8
BACKUP_MISSING_SINCE_KEY = 'core:watchdog:backup_missing_since'
# The pairs the calculator reads, as stored (pricing.calculator.select_rates and pick_eur_to_uah).
USED_RATE_PAIRS = (('USD', 'UAH'), ('EUR', 'UAH'), ('USD', 'EUR'))
PROBLEM_CODES = ('dir_missing', 'mark_missing', 'stale', 'unavailable', 'too_long', 'delayed', 'rate_stale', 'check_failed')


@dataclass(frozen=True)
class Problem:
    code: str  # a new code means a new alert
    text: str


# The check is neither failing nor recovered: the alert state stays as it is.
HOLD = Problem('hold', '')


def mark_beat_seen() -> None:
    try:
        cache.set(BEAT_SEEN_KEY, time.time(), BEAT_SEEN_TTL)
    except Exception as exc:  # the external heartbeat ping must still be sent
        logger.warning('watchdog: beat stamp not saved (%s)', type(exc).__name__)


def beat_is_fresh() -> bool:
    seen = cache.get(BEAT_SEEN_KEY)
    return seen is not None and time.time() - seen <= settings.WATCHDOG_BEAT_MAX_AGE_MINUTES * 60


def _check_missing_mark() -> Problem | None:
    """Before the first nightly backup there is no mark: alarm only if none appears within the allowed age."""
    since = cache.get_or_set(BACKUP_MISSING_SINCE_KEY, time.time, timeout=None)
    max_hours = settings.WATCHDOG_BACKUP_MAX_AGE_HOURS
    if time.time() - since <= max_hours * 3600:
        return None
    return Problem('mark_missing', f'мітки успішного бекапу немає вже понад {max_hours} год.')


def check_backup() -> Problem | None:
    path = Path(settings.BACKUP_STATUS_FILE)
    try:
        modified = path.stat().st_mtime
    except FileNotFoundError:
        if not path.parent.is_dir():
            return Problem('dir_missing', 'каталог статусу бекапу недоступний.')
        return _check_missing_mark()
    cache.delete(BACKUP_MISSING_SINCE_KEY)
    max_hours = settings.WATCHDOG_BACKUP_MAX_AGE_HOURS
    if time.time() - modified > max_hours * 3600:
        return Problem('stale', f'останній успішний бекап старший за {max_hours} год.')
    return None


def check_queue() -> Problem | None:
    url = settings.CELERY_BROKER_URL
    if not url.startswith(('redis://', 'rediss://')):
        return None  # eager mode: there is no queue
    try:
        with redis.Redis.from_url(url, socket_timeout=REDIS_TIMEOUT_SECONDS,
                                  socket_connect_timeout=REDIS_TIMEOUT_SECONDS) as client:
            length = client.llen(CELERY_QUEUE)
    except redis.RedisError as exc:  # the text may hold the URL with the password
        return Problem('unavailable', f'Redis недоступний, чергу Celery не перевірено ({type(exc).__name__}).')
    limit = settings.WATCHDOG_QUEUE_MAX_LENGTH
    if length >= limit:
        return Problem('too_long', f'черга Celery: {length} завдань (поріг {limit}).')
    return HOLD if length >= limit * QUEUE_RECOVERY_SHARE else None


def check_delay(enqueued_at: float) -> Problem | None:
    """How long the watchdog itself waited in the queue: a burst is seen even after it has drained."""
    delay = time.time() - enqueued_at
    limit = settings.WATCHDOG_MAX_DELAY_SECONDS
    if delay <= limit:
        return None
    return Problem('delayed', f'черга Celery запізнюється: завдання чекало {delay:.0f} с (поріг {limit} с).')


def check_exchange_rates() -> Problem | None:
    """Prices are still shown with an old rate, so nobody notices that the daily download stopped."""
    from pricing.models import ExchangeRate

    if not ExchangeRate.objects.exists():
        return None  # an empty table is reported by launch_check
    today = timezone.localdate()
    # A rate dated ahead is not applied yet, so it does not make the pair fresh.
    rows = ExchangeRate.objects.filter(date__lte=today).values('from_currency', 'to_currency').annotate(
        newest=Max('date')).order_by()
    newest = {(row['from_currency'], row['to_currency']): row['newest'] for row in rows}
    max_days = settings.EXCHANGE_RATE_MAX_AGE_DAYS
    outdated = []
    for pair in USED_RATE_PAIRS:
        date = newest.get(pair)
        if date is None:
            outdated.append(f'{"/".join(pair)} (немає)')
        elif (today - date).days > max_days:
            outdated.append(f'{"/".join(pair)} (останній {date:%d.%m.%Y})')
    if not outdated:
        return None
    return Problem('rate_stale', f'курс валют не оновлювався понад {max_days} дн.: {", ".join(outdated)}.')


CHECKS = {'backup': check_backup, 'queue': check_queue, 'rates': check_exchange_rates}
