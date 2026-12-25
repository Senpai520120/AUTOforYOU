"""The one pending dialogue of a chat outside the ad form, in the cache and behind a lock.

A chat has at most one: a `/prigon` request, a car search or a master's offer (``kind``), so a message never answers
two questions. Kept apart from the handlers so that unlinking and account deletion can drop it without importing them.
"""
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from django.core.cache import cache

logger = logging.getLogger(__name__)

STATE_SECONDS = 30 * 60
LOCK_SECONDS = 30
LOCK_WAIT_SECONDS = 10
PRIGON, SEARCH, OFFER = 'prigon', 'search', 'offer'


@dataclass
class Pending:
    data: dict | None = None


def _key(telegram_id: int) -> str:
    return f'tg:prigon:{telegram_id}'


def _kind(stored: dict | None) -> str | None:
    return None if stored is None else stored.get('kind', PRIGON)


def pending_kind(telegram_id: int) -> str | None:
    """A cache failure reads as "nothing is pending": the message goes on to the other handlers."""
    try:
        return _kind(cache.get(_key(telegram_id)))
    except Exception as exc:  # noqa: BLE001
        logger.error('prigon request was not read: %s', type(exc).__name__)
        return None


def has_request(telegram_id: int, kind: str = PRIGON) -> bool:
    return pending_kind(telegram_id) == kind


def delete_request(telegram_id: int) -> None:
    """For a caller that already holds the lock."""
    cache.delete(_key(telegram_id))


@contextmanager
def _lock(telegram_id: int) -> Iterator[None]:
    lock, deadline = f'{_key(telegram_id)}:lock', time.monotonic() + LOCK_WAIT_SECONDS
    while not cache.add(lock, 1, LOCK_SECONDS):
        if time.monotonic() > deadline:
            raise TimeoutError('prigon request is locked')
        time.sleep(0.05)
    try:
        yield
    finally:
        cache.delete(lock)


@contextmanager
def locked_request(telegram_id: int, kind: str = PRIGON) -> Iterator[Pending]:
    """Every read and write goes through here, so a late save cannot bring a dropped request back.

    A dialogue of another kind is not seen; it is replaced only when this one is started.
    """
    with _lock(telegram_id):
        stored = cache.get(_key(telegram_id))
        mine = _kind(stored) == kind
        pending = Pending(stored if mine else None)
        yield pending
        if pending.data is not None:
            cache.set(_key(telegram_id), {**pending.data, 'kind': kind}, STATE_SECONDS)
        elif mine:
            cache.delete(_key(telegram_id))


def drop_request(telegram_id: int) -> None:
    """Whatever is pending. Never raises: it runs in front of other commands and after a committed account change."""
    try:
        with _lock(telegram_id):
            cache.delete(_key(telegram_id))
    except Exception as exc:  # noqa: BLE001
        logger.error('prigon request was not dropped: %s', type(exc).__name__)
