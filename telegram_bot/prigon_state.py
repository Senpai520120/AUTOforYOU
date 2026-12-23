"""The pending `/prigon` request of one chat, in the cache and behind a lock.

Kept apart from ``prigon`` so that unlinking and account deletion can drop it without importing the bot's handlers.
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


@dataclass
class Pending:
    data: dict | None = None


def _key(telegram_id: int) -> str:
    return f'tg:prigon:{telegram_id}'


def has_request(telegram_id: int) -> bool:
    """A cache failure reads as "nothing is pending": the message goes on to the other handlers."""
    try:
        return cache.get(_key(telegram_id)) is not None
    except Exception as exc:  # noqa: BLE001
        logger.error('prigon request was not read: %s', type(exc).__name__)
        return False


def delete_request(telegram_id: int) -> None:
    """For a caller that already holds the lock."""
    cache.delete(_key(telegram_id))


@contextmanager
def locked_request(telegram_id: int) -> Iterator[Pending]:
    """Every read and write goes through here, so a late save cannot bring a dropped request back."""
    lock, deadline = f'{_key(telegram_id)}:lock', time.monotonic() + LOCK_WAIT_SECONDS
    while not cache.add(lock, 1, LOCK_SECONDS):
        if time.monotonic() > deadline:
            raise TimeoutError('prigon request is locked')
        time.sleep(0.05)
    try:
        pending = Pending(cache.get(_key(telegram_id)))
        yield pending
        if pending.data is None:
            cache.delete(_key(telegram_id))
        else:
            cache.set(_key(telegram_id), pending.data, STATE_SECONDS)
    finally:
        cache.delete(lock)


def drop_request(telegram_id: int) -> None:
    """Never raises: it runs in front of other commands and after a committed account change."""
    try:
        with locked_request(telegram_id) as pending:
            pending.data = None
    except Exception as exc:  # noqa: BLE001
        logger.error('prigon request was not dropped: %s', type(exc).__name__)
