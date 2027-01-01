"""Temporary login lock per account (01-S2).

All in django.cache, no DB. The key is sha256 of the normalized email; the counter is shared across all IPs.
Works the same for existing and non-existing addresses (no address brute force).
Only the hash (prefix) and the IP go into the log, never the email.
"""
import hashlib
import hmac
import logging
import time
import unicodedata

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)


def _digest(email):
    # The account is looked up with iexact, which compares UPPER() of both sides: the key starts from the
    # same operation, so that one account has one counter. NFKC as in the UsernameField of the admin.
    # HMAC with SECRET_KEY: the hash from the log/cache cannot be matched against a dictionary of addresses.
    normalized = unicodedata.normalize('NFKC', (email or '').upper()).casefold().strip()
    return hmac.new(
        settings.SECRET_KEY.encode('utf-8'), normalized.encode('utf-8'), hashlib.sha256,
    ).hexdigest()


def _fail_key(email):
    return f'login-fail:{_digest(email)}'


def _lock_key(email):
    return f'login-lock:{_digest(email)}'


def failure_count(email):
    """How many failed logins in the current window (for the captcha threshold, task 1.6)."""
    return cache.get(_fail_key(email), 0)


def is_locked(email):
    """Seconds until unlock, or None if the account is not locked."""
    until = cache.get(_lock_key(email))
    if until is None:
        return None
    remaining = int(until - time.time())
    return remaining if remaining > 0 else None


def count_attempt(key, window):
    """One more attempt in a fixed window of `window` seconds; returns how many there are now."""
    # add + incr: atomic on Redis, without the race "read — write".
    cache.add(key, 0, timeout=window)
    try:
        return cache.incr(key)
    except ValueError:  # the key expired between add and incr
        cache.set(key, 1, timeout=window)
        return 1


def reserve_attempt(email, ip):
    """Take a login attempt BEFORE the password check (otherwise parallel requests bypass the threshold).

    Returns (count, retry_after). retry_after not None — an attempt over the limit: the account
    is locked, the password must not be checked. A successful login calls reset().
    """
    window = settings.LOGIN_FAILURE_WINDOW_MINUTES * 60
    key = _fail_key(email)
    count = count_attempt(key, window)
    if count <= settings.LOGIN_MAX_FAILURES:
        return count, None
    lockout = settings.LOGIN_LOCKOUT_MINUTES * 60
    cache.set(_lock_key(email), time.time() + lockout, timeout=lockout)
    cache.delete(key)
    logger.warning('login lockout: account=%s ip=%s', _digest(email)[:12], ip)
    return count, lockout


def reset(email):
    cache.delete_many([_fail_key(email), _lock_key(email)])
