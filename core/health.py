"""Liveness check for container healthchecks and the external uptime monitor (task 7.3).

No authentication and no throttling: the monitor comes every minute, the healthcheck every few
seconds. The response contains only dependency statuses: no versions, hosts or exception texts.
"""
import logging
import os

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from core import watchdog

logger = logging.getLogger(__name__)

_CACHE_KEY = 'healthz:probe'


def _check_db() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except Exception as exc:  # noqa: BLE001 - any driver error = database unavailable; we do not return the text outside
        logger.warning('healthz: database not responding (%s)', type(exc).__name__)
        return False
    return True


def _check_cache() -> bool:
    try:
        cache.set(_CACHE_KEY, '1', timeout=10)
        return cache.get(_CACHE_KEY) == '1'
    except Exception as exc:  # noqa: BLE001
        logger.warning('healthz: cache not responding (%s)', type(exc).__name__)
        return False


def _beat_state() -> str:
    try:
        return 'ok' if watchdog.beat_is_fresh() else 'stale'
    except Exception as exc:  # noqa: BLE001
        logger.warning('healthz: beat stamp not read (%s)', type(exc).__name__)
        return 'unknown'


@require_safe
@never_cache
def healthz(request):
    """GET /healthz: 200 if the database answers SELECT 1 and (when REDIS_URL is set) the cache answers.

    `beat` (9.34) does not change the status code: restarting the backend cannot revive Celery,
    an uptime monitor watches the field by keyword.
    """
    db_ok = _check_db()
    if os.environ.get('REDIS_URL', '').strip():
        cache_ok = _check_cache()
        cache_state = 'ok' if cache_ok else 'error'
        beat_state = _beat_state() if cache_ok else 'unknown'  # no second wait on a dead Redis
    else:
        cache_ok = True
        cache_state = beat_state = 'skipped'
    ok = db_ok and cache_ok
    response = JsonResponse(
        {'status': 'ok' if ok else 'error', 'db': 'ok' if db_ok else 'error', 'cache': cache_state, 'beat': beat_state},
        status=200 if ok else 503,
    )
    response['Cache-Control'] = 'no-store'
    return response
