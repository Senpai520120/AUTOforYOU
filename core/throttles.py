"""A throttle that survives a cache failure (task 10.16, E3).

Decision of the orchestrator (an assumption, the owner may change it, see LAUNCH_CHECKLIST "Redis"): when the
cache is unavailable, the lead and calculator limits, the default anon/user limits and the page data limit let the
request THROUGH (fail-open). The lead is still protected by captcha and idempotency (10.13), and refusing a lead
or the public pages because of a Redis failure would cost the client. Other throttles (login, phones, codes) are
not affected and stay strict.

Failure: ``logger.warning`` without personal data and an alert to the owner via
``core.tasks._send_failed_task_alert``.
Alert dedup - a marker file in the temp folder (not Redis, it is down): not more often than once every
``ALERT_INTERVAL`` seconds per container.
"""
import functools
import hmac
import logging
import tempfile
import threading
import time
from pathlib import Path

import redis
from django.conf import settings
from django_redis.exceptions import ConnectionInterrupted
from rest_framework.permissions import SAFE_METHODS
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle, SimpleRateThrottle, UserRateThrottle

logger = logging.getLogger(__name__)

ALERT_INTERVAL = 3600
CACHE_ALERT_SUBJECT = 'AUTOforYOU: кеш (Redis) недоступний, ліміти запитів пропускаються'

def cache_errors() -> tuple[type[BaseException], ...]:
    """Errors of an unavailable cache: raw redis, builtin and django_redis.ConnectionInterrupted (DefaultClient
raises it)."""
    return (ConnectionError, TimeoutError, redis.exceptions.RedisError, ConnectionInterrupted)


def _notify_owner() -> None:
    from core.tasks import _send_failed_task_alert
    _send_failed_task_alert(
        'Кеш (Redis) недоступний: ліміти заявок, калькулятора і читання сайту тимчасово не діють (fail-open), '
        'а заявки з капчею не приймаються. Перевірте контейнер redis, docs/RUNBOOK.md.',
        CACHE_ALERT_SUBJECT,
    )


def _marker_path() -> Path:
    return Path(tempfile.gettempdir()) / 'autoforyou_cache_down_alert'


def _alert_once() -> None:
    """Not more often than once per ALERT_INTERVAL per container: a marker file by mtime (Redis is down,
and each worker's memory is its own)."""
    marker = _marker_path()
    try:
        if marker.exists() and time.time() - marker.stat().st_mtime < ALERT_INTERVAL:
            return
        marker.touch()
    except OSError:
        pass  # no marker - better an extra alert than silence
    threading.Thread(target=_notify_owner, daemon=True).start()


def _open_on_cache_failure(throttle, check, request, view) -> bool:
    try:
        return check(request, view)
    except cache_errors() as exc:
        logger.warning('throttle %s: cache unavailable (%s), request let through', throttle.scope, type(exc).__name__)
        _alert_once()
        return True


class FailOpenScopedRateThrottle(ScopedRateThrottle):
    """ScopedRateThrottle that lets the request through when the cache fails."""

    def allow_request(self, request, view):
        return _open_on_cache_failure(self, super().allow_request, request, view)


INTERNAL_SSR_HEADER = 'X-Internal-SSR-Key'
INTERNAL_SSR_META = 'HTTP_X_INTERNAL_SSR_KEY'
# Keys shorter than this never grant the exemption (a weak key is as good as none).
MIN_INTERNAL_SSR_KEY_LENGTH = 32


def is_internal_ssr_request(request) -> bool:
    """True only if the request carries the configured internal SSR key (task 12.4).

    The Next.js server reaches the backend directly (not via nginx), so every visitor looks like one client IP.
    The key lets those server-side requests skip the default anonymous limit. nginx strips the header from
    external requests (nginx/snippets/proxy-common.conf). The comparison is constant-time and done on bytes.
    """
    configured = str(getattr(settings, 'INTERNAL_SSR_KEY', '') or '')
    if len(configured) < MIN_INTERNAL_SSR_KEY_LENGTH:
        return False
    provided = request.META.get(INTERNAL_SSR_META, '')
    if not provided:
        return False
    return hmac.compare_digest(str(provided).encode('utf-8'), configured.encode('utf-8'))


class InternalSsrAnonRateThrottle(AnonRateThrottle):
    """Default ``anon`` throttle that trusts the internal SSR key and is open when the cache fails.

    Only the default anonymous limit is skipped: ``UserRateThrottle`` and scoped throttles (login, calculator, ...)
    are separate classes and still count requests that carry the key.
    """

    def allow_request(self, request, view):
        if is_internal_ssr_request(request):
            return True
        return _open_on_cache_failure(self, super().allow_request, request, view)


class InternalSsrUserRateThrottle(UserRateThrottle):
    """Default ``user`` throttle; DRF keys *anonymous* requests by IP here too, so SSR would hit this counter next.

    The exemption applies to anonymous requests only: an authenticated user is still counted by user id, even
    if the request carries the key.
    """

    def allow_request(self, request, view):
        user = getattr(request, 'user', None)
        if not (user and user.is_authenticated) and is_internal_ssr_request(request):
            return True
        return _open_on_cache_failure(self, super().allow_request, request, view)


class PageDataThrottle(ScopedRateThrottle):
    """Reference lists and counters that every page asks for by itself.

    Under the default limits they used up the hour of an ordinary visitor: a dozen of catalogue pages for a guest,
    half an hour with an open dialogue (polled every 15 seconds) for a signed-in person.
    """
    scope = 'page_data'

    def __init__(self):
        self.rate = self.get_rate()
        self.num_requests, self.duration = self.parse_rate(self.rate)

    def allow_request(self, request, view):
        if not request.user.is_authenticated and is_internal_ssr_request(request):
            return True
        check = functools.partial(SimpleRateThrottle.allow_request, self)
        return _open_on_cache_failure(self, check, request, view)


class PageDataMixin:
    """Reading goes under `page_data`, everything else keeps the limits of the view."""

    def get_throttles(self):
        if self.request.method in SAFE_METHODS:
            return [PageDataThrottle()]
        return super().get_throttles()
