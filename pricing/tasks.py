import logging

from celery import shared_task

from integrations.base import RETRYABLE_EXCEPTIONS
from pricing.nbu import refresh_rates
from pricing.rates_provider import RatesUnavailable

logger = logging.getLogger(__name__)

NBU_RETRYABLE = (*RETRYABLE_EXCEPTIONS, RatesUnavailable)


@shared_task(
    bind=True,
    # Сеть (URLError, таймаут, RemoteDisconnected, OSError) и RatesUnavailable (пустой ответ, не-JSON, 02-Q13).
    autoretry_for=NBU_RETRYABLE,
    retry_kwargs={'max_retries': 3, 'countdown': 60},
    name='pricing.tasks.fetch_nbu_rates_task',
)
def fetch_nbu_rates_task(self):
    """Получить курсы НБУ и сбросить кэш курсов валют."""
    try:
        updated = refresh_rates()
    except NBU_RETRYABLE as exc:
        logger.error('NBU fetch failed: %s', type(exc).__name__)
        raise  # celery autoretry_for поймает и повторит

    logger.info('NBU rates updated: %s', ', '.join(updated) if updated else 'none')
    return updated


# Пакетная задача: глобальный лимит 120/180 с (CELERY_TASK_SOFT_TIME_LIMIT) мал для большого объёма, поэтому свой лимит.
@shared_task(name='pricing.tasks.purge_anonymous_calculations', soft_time_limit=900, time_limit=960)
def purge_anonymous_calculations():
    """Удаляет анонимные расчёты старше ANON_CALCULATION_TTL_DAYS (02-S2).

    Не трогает расчёты пользователей и те, на которые ссылается заявка (Lead) или объявление (Listing).
    Счётчик расчётов (pricing.hooks, 8.7) пишется при создании и от таблицы Calculation не зависит:
    очистка его не читает и не уменьшает.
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
