"""Whether a section works: allowed by the environment and not paused by an administrator (9.36).

The environment is the upper bound. The admin only adds a pause on top of it (`site_settings.SectionPause`), so
nothing read here, and no failure to read it, can open a section the environment keeps closed.

Flags are read many times per request, so the set of pauses is kept twice: in the memory of the process for a moment
(no Redis call per flag) and in the shared cache for a little longer (no query per process). A change is written to
the shared cache at once; the other processes notice it within PROCESS_TTL.
"""
import logging
import time

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import SynchronousOnlyOperation

logger = logging.getLogger(__name__)

CACHE_KEY = 'core:paused_sections'
CACHE_TTL = 30
PROCESS_TTL = 2

# (monotonic time it is good until, names of the paused flags); replaced whole, so threads need no lock.
_memo: tuple[float, frozenset[str]] | None = None


def allowed_by_environment(flag: str) -> bool:
    return bool(getattr(settings, flag, False))


def is_on(flag: str) -> bool:
    return allowed_by_environment(flag) and flag not in paused_flags()


def paused_flags() -> frozenset[str]:
    if not settings.SECTION_PAUSES_ACTIVE:
        return frozenset()
    if _memo is not None and time.monotonic() < _memo[0]:
        return _memo[1]
    flags, cache_works = _from_cache()
    if flags is None:
        # A cache that has just failed is not written either: a hanging one would cost a second timeout.
        flags = _from_database(cache.add if cache_works else None)
    return _remember(flags)


def refresh() -> None:
    """Take the pauses from the database now: after a change, and before showing them to an administrator."""
    if settings.SECTION_PAUSES_ACTIVE:
        _remember(_from_database(cache.set))


def forget() -> None:
    """Drop what this process remembers (tests)."""
    global _memo
    _memo = None


def _remember(flags: frozenset[str] | None) -> frozenset[str]:
    """`None` (nothing could be read) keeps the last known pauses: a paused section stays paused in an outage.

    A process that has not read them yet knows of none and goes by the environment alone until the next look.
    """
    global _memo
    if flags is None:
        flags = _memo[1] if _memo is not None else frozenset()
    _memo = (time.monotonic() + PROCESS_TTL, flags)
    return flags


def _from_cache() -> tuple[frozenset[str] | None, bool]:
    """(pauses or None if not there, whether the cache works)."""
    try:
        flags = cache.get(CACHE_KEY)
        return None if flags is None else frozenset(flags), True
    except Exception as exc:  # noqa: BLE001 - any cache failure means "ask the database"
        logger.warning('switches: cache is not readable (%s)', type(exc).__name__)
        return None, False


def _from_database(write) -> frozenset[str] | None:
    """`write`: cache.set after a change, None to leave the cache alone, cache.add for a reader: the one that queried
    just before a change must not overwrite what the change has written."""
    from site_settings.models import SectionPause

    try:
        flags = frozenset(SectionPause.objects.values_list('flag', flat=True))
    except SynchronousOnlyOperation:  # a mistake in the code (no sync_to_async), not an outage
        raise
    except Exception:  # noqa: BLE001 - a flag is read everywhere, it must not take the page down
        logger.exception('switches: pauses are not readable')
        return None
    if write is None:
        return flags
    try:
        write(CACHE_KEY, sorted(flags), CACHE_TTL)
    except Exception as exc:  # noqa: BLE001 - the answer is known, only the next reader asks again
        logger.warning('switches: cache is not writable (%s)', type(exc).__name__)
    return flags
