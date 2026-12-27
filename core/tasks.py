"""Базовый класс Celery-задач с повторами (задача 8.9).

Для сетевых задач, где потеря недопустима (письма, Telegram, алерты). Подключается явно:
`@shared_task(base=ResilientTask)`. Глобальная подмена task_cls не используется.
Параметры читаются из settings при каждом обращении (RESILIENT_TASK_MAX_RETRIES, RESILIENT_TASK_ACKS_LATE;
не CELERY_*: такие имена Celery применил бы ко всем задачам).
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
    def max_retries(self, value):  # Celery присваивает атрибут при создании класса задачи
        pass

    @property
    def acks_late(self):
        return bool(getattr(settings, 'RESILIENT_TASK_ACKS_LATE', True))

    @acks_late.setter
    def acks_late(self, value):
        pass


@shared_task(ignore_result=True)
def send_celery_heartbeat():
    """Пинг внешнего сервиса-сторожа (9.55): доходит, только если живы beat, Redis и worker.

    Нет пинга - сторож сам шлёт оповещение. Повторов нет: следующий пинг придёт по расписанию.
    Адрес содержит секрет, поэтому в лог идёт только тип ошибки.
    """
    watchdog.mark_beat_seen()
    url = settings.CELERY_HEARTBEAT_URL
    if not url:
        return
    try:
        httpx.get(url, timeout=10).raise_for_status()
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        logger.warning('Celery heartbeat: сторож не ответил (%s)', type(exc).__name__)


# Имя задачи - путь вида `app.tasks.name`; всё остальное в алерт не попадает (защита от мусора и ПДн в имени).
_TASK_NAME_RE = re.compile(r'^[A-Za-z0-9_.]{1,100}$')
ALERT_MAX_NAMES = 10


def _build_failed_task_alert(total: int, window_minutes: int, per_task) -> str:
    """Текст алерта: счётчик и имена задач. Без текста ошибок, аргументов, id и ПДн."""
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
    """Шлёт во все настроенные каналы. True - дошло хотя бы в один. Сбой канала не роняет задачу.

    sync=True: the email is delivered now, not queued. Needed when the caller remembers the alert as sent: a queued
    email may still fail, and an alert about the queue must not wait in it.
    """
    delivered = False
    chat_id = settings.FAILED_TASK_ALERT_CHAT_ID
    if chat_id:
        try:
            from telegram_bot import sender
            delivered |= bool(sender.send_message(chat_id, text, parse_mode=None, demo_body='failed task alert').ok)
        except Exception as exc:  # сеть, flood control: текст исключения может содержать chat_id
            logger.warning('failed_task_alert: Telegram не доставлено (%s)', type(exc).__name__)
    email = settings.FAILED_TASK_ALERT_EMAIL
    if email:
        try:
            from integrations.email import send_email
            result = send_email(email, subject, text, sync=sync)
            delivered |= bool(result.get('queued'))
        except Exception as exc:
            logger.warning('failed_task_alert: email не поставлено (%s)', type(exc).__name__)
    return delivered


def send_owner_alert(text: str, subject: str) -> bool:
    """One message to the owner's alert channels (FAILED_TASK_ALERT_*). False: no channel, or not delivered."""
    if not (settings.FAILED_TASK_ALERT_CHAT_ID or settings.FAILED_TASK_ALERT_EMAIL):
        logger.warning('owner_alert: канал алерта не настроен (%s)', subject)
        return False
    return _send_failed_task_alert(text, subject, sync=True)


@shared_task(ignore_result=True)
def alert_failed_task_growth():
    """Алерт владельцу, если за окно накопилось >= порога окончательно упавших задач (9.55).

    Окно и порог - FAILED_TASK_ALERT_WINDOW_MINUTES / _THRESHOLD. Тот же набор задач не шлётся чаще, чем раз
    в FAILED_TASK_ALERT_COOLDOWN_MINUTES (кэш). Без настроенного канала задача только пишет предупреждение.
    """
    from task_ledger.models import FailedTask

    window = int(settings.FAILED_TASK_ALERT_WINDOW_MINUTES)
    since = timezone.now() - timedelta(minutes=window)
    rows = FailedTask.objects.filter(failed_at__gte=since)
    total = rows.count()
    if total < int(settings.FAILED_TASK_ALERT_THRESHOLD):
        return
    per_task = list(rows.values_list('task_name').annotate(n=Count('id')).order_by('-n', 'task_name')[:ALERT_MAX_NAMES])
    # Ключ: все имена упавших задач (не только топ-10) и порядок величины счётчика: рост 5 -> 500 даёт новый алерт.
    all_names = sorted(rows.order_by('task_name').values_list('task_name', flat=True).distinct())
    names_key = hashlib.sha256(f"{'|'.join(all_names)}#{len(str(total))}".encode()).hexdigest()[:16]
    cache_key = f'core:failed_task_alert:{names_key}'
    cooldown = int(settings.FAILED_TASK_ALERT_COOLDOWN_MINUTES) * 60
    try:
        if not cache.add(cache_key, 1, timeout=cooldown):
            return  # такой алерт уже отправлен недавно
    except Exception:  # Redis недоступен: лучше повторить алерт, чем промолчать
        logger.warning('failed_task_alert: кэш недоступен, дедупликации нет')
    if not (settings.FAILED_TASK_ALERT_CHAT_ID or settings.FAILED_TASK_ALERT_EMAIL):
        logger.warning('failed_task_alert: упавших задач %s за %s хв, но канал алерта не настроен', total, window)
        return
    if not _send_failed_task_alert(_build_failed_task_alert(total, window, per_task), sync=True):
        try:
            cache.delete(cache_key)  # не дошло ни в один канал: следующий запуск попробует снова
        except Exception:
            logger.warning('failed_task_alert: кэш недоступен')


def _build_disk_alert(used_percent: float, free_gb: float, threshold: int) -> str:
    """Текст алерта о диске: только проценты и свободные ГБ, без путей, имён и ПДн."""
    return (f'⚠ AUTOforYOU: диск заповнено на {used_percent:.0f}% (поріг {threshold}%), '
            f'вільно {free_gb:.1f} ГБ.\nЩо робити: docs/RUNBOOK.md, розділ «Закінчився диск».')


@shared_task(ignore_result=True)
def alert_disk_usage():
    """Алерт владельцу, если диск по пути DISK_ALERT_PATH заполнен на >= DISK_ALERT_THRESHOLD_PERCENT (10.20).

    Каналы те же, что у alert_failed_task_growth (FAILED_TASK_ALERT_CHAT_ID / _EMAIL). Повтор не чаще, чем раз
    в DISK_ALERT_COOLDOWN_MINUTES (кэш).
    """
    try:
        usage = shutil.disk_usage(settings.DISK_ALERT_PATH)
    except OSError as exc:
        logger.warning('disk_alert: не удалось проверить диск (%s)', type(exc).__name__)
        return
    used_percent = usage.used / (usage.used + usage.free) * 100 if (usage.used + usage.free) else 0  # без резерва ext4
    threshold = int(settings.DISK_ALERT_THRESHOLD_PERCENT)
    if used_percent < threshold:
        return
    if not (settings.FAILED_TASK_ALERT_CHAT_ID or settings.FAILED_TASK_ALERT_EMAIL):
        # До cache.add: иначе пауза включилась бы без отправки и алерт после настройки канала задержался бы.
        logger.warning('disk_alert: диск заполнен на %.0f%%, но канал алерта не настроен', used_percent)
        return
    cache_key = 'core:disk_alert'
    cooldown = int(settings.DISK_ALERT_COOLDOWN_MINUTES) * 60
    try:
        if not cache.add(cache_key, 1, timeout=cooldown):
            return
    except Exception:
        logger.warning('disk_alert: кэш недоступен, дедупликации нет')
    text = _build_disk_alert(used_percent, usage.free / 1024 ** 3, threshold)
    if not _send_failed_task_alert(text, DISK_ALERT_SUBJECT):
        try:
            cache.delete(cache_key)
        except Exception:
            logger.warning('disk_alert: кэш недоступен')


def _report_watchdog(name: str, problem: watchdog.Problem | None) -> None:
    """One alert per problem, repeated every WATCHDOG_REMIND_HOURS while it lasts; recovery resets it."""
    if problem is watchdog.HOLD:
        return
    if problem is None:
        try:
            cache.delete_many([f'core:watchdog:{name}:{code}' for code in watchdog.PROBLEM_CODES])
        except Exception:
            logger.warning('watchdog: кэш недоступен')
        return
    logger.warning('watchdog: %s - %s', name, problem.code)
    if not (settings.FAILED_TASK_ALERT_CHAT_ID or settings.FAILED_TASK_ALERT_EMAIL):
        logger.warning('watchdog: канал алерта не настроен')
        return
    key = f'core:watchdog:{name}:{problem.code}'
    try:
        if not cache.add(key, 1, timeout=settings.WATCHDOG_REMIND_HOURS * 3600):
            return
    except Exception:  # Redis is down: a repeated alert is better than silence
        logger.warning('watchdog: кэш недоступен, дедупликации нет')
    text = f'⚠ AUTOforYOU: {problem.text}\nЩо робити: docs/RUNBOOK.md, розділ «Внутрішній сторож».'
    if not _send_failed_task_alert(text, WATCHDOG_ALERT_SUBJECT, sync=True):
        try:
            cache.delete(key)  # not delivered anywhere: the next run tries again
        except Exception:
            logger.warning('watchdog: кэш недоступен')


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
