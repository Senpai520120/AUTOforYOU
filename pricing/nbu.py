"""
Loads rates into ExchangeRate through the provider (`pricing/rates_provider.py`, mode `NBU_MODE`).
Used by the management command, the Celery task and the button in the admin.

A network failure (URLError) and an empty/unreadable answer (RatesUnavailable) are propagated:
the caller decides whether to retry or log. The error is written to IntegrationHealth.
"""
import logging
from datetime import date

from django.db import transaction
from django.utils import timezone

from integrations.base import MODE_DEMO, record_error, record_success
from pricing import cache as pricing_cache
from pricing.models import ExchangeRate, RateSource
from pricing.rates_provider import (
    SOURCE_DEMO,
    NbuRateProvider,
    RatesUnavailable,
    get_rate_provider,
)

logger = logging.getLogger(__name__)


def _save(quote, rate_date: date) -> bool:
    """Saves the rate; True if the row was created or changed. A manual rate (manual) is not overwritten (A7)."""
    keys = dict(from_currency=quote.from_currency, to_currency=quote.to_currency, date=rate_date)
    row, created = ExchangeRate.objects.get_or_create(**keys, defaults={'rate': quote.rate, 'source': quote.source})
    if created:
        return True
    if quote.source == SOURCE_DEMO or row.source == RateSource.MANUAL:
        # Demo and auto-load never overwrite a real (nbu) or manually entered rate for the same date.
        return False
    if row.rate == quote.rate and row.source == quote.source:
        return False
    row.rate, row.source = quote.rate, quote.source
    row.save(update_fields=['rate', 'source'])
    return True


def fetch_and_save_rates(rate_date: date | None = None) -> list[str]:
    """
    Gets the rates from the provider (NBU or demo) and saves them with the source mark.

    The write is atomic: on an error for any currency all are rolled back (no mix of dates).

    Returns:
        A list of strings like 'USD/UAH = 41.5' only for the really created or changed rates;
        empty if NBU_MODE=off or everything is already up to date.

    Raises:
        URLError: network error. RatesUnavailable: empty or unreadable answer.
    """
    if rate_date is None:
        rate_date = timezone.localdate()
    provider = get_rate_provider()
    if provider is None:
        logger.info('NBU: rate loading skipped (NBU_MODE turns the provider off)')
        return []
    try:
        quotes = provider.fetch(rate_date)
        if not quotes:
            raise RatesUnavailable('источник курсов вернул пустой список')
        with transaction.atomic():
            changed = [q for q in quotes if _save(q, rate_date)]
    except Exception as exc:
        record_error('nbu', exc)
        raise
    if NbuRateProvider().resolution().mode != MODE_DEMO:
        record_success('nbu')
    return [f'{q.from_currency}/{q.to_currency} = {q.rate}' for q in changed]


def refresh_rates(rate_date: date | None = None) -> list[str]:
    """Rate loading + cache reset: a single point for the task, the command and the admin button."""
    updated = fetch_and_save_rates(rate_date)
    if updated:
        pricing_cache.invalidate('exchange')
    return updated
