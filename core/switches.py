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
    flags = _from_cache()
    return _remember(_from_database(refresh_cache=False) if flags is None else flags)


def refresh() -> None:
    """Take the pauses from the database now: after a change, and before showing them to an administrator."""
    if settings.SECTION_PAUSES_ACTIVE:
        _remember(_from_database(refresh_cache=True))


def forget() -> None:
    """Drop what this process remembers (tests)."""
    global _memo
    _memo = None


def _remember(flags: frozenset[str] | None) -> frozenset[str]:
    """`None` (nothing could be read) keeps the last known pauses: a paused section stays paused in an outage."""
    global _memo
    if flags is None:
        flags = _memo[1] if _memo is not None else frozenset()
    _memo = (time.monotonic() + PROCESS_TTL, flags)
    return flags


def _from_cache() -> frozenset[str] | None:
    try:
        flags = cache.get(CACHE_KEY)
    except Exception as exc:  # noqa: BLE001 - any cache failure means "ask the database"
        logger.warning('switches: cache is not readable (%s)', type(exc).__name__)
        return None
    return None if flags is None else frozenset(flags)


def _from_database(refresh_cache: bool) -> frozenset[str] | None:
    from site_settings.models import SectionPause

    try:
        flags = frozenset(SectionPause.objects.values_list('flag', flat=True))
    except Exception:  # noqa: BLE001 - a flag is read everywhere, it must not take the page down
        logger.exception('switches: pauses are not readable')
        return None
    # add(): a reader that queried just before a change must not overwrite what the change has written.
    write = cache.set if refresh_cache else cache.add
    try:
        write(CACHE_KEY, sorted(flags), CACHE_TTL)
    except Exception as exc:  # noqa: BLE001 - the answer is known, only the next reader asks again
        logger.warning('switches: cache is not writable (%s)', type(exc).__name__)
    return flags
