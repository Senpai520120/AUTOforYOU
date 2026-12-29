"""Email limit per address (D4, task 1.17).

A limit by IP does not protect someone else's mailbox from an attack from a pool of addresses. The counter
lives in django.cache,
the key is HMAC of the normalized address (as in lockout): the address is not in the cache or logs. The slot
is taken
regardless of whether an account exists, so by behavior one cannot learn about its existence.
"""
from django.conf import settings
from django.core.cache import cache
from rest_framework.throttling import SimpleRateThrottle

from . import lockout

SCOPE = 'password_reset_email'

_PERIODS = {'s': 1, 'm': 60, 'h': 3600, 'd': 86400}


def _parse_rate(rate):
    num, period = rate.split('/')
    return int(num), _PERIODS[period[0]]


def consume_email_slot(email, kind='reset') -> bool:
    """True — the email to this address may be sent; False — the limit is used up (the email is not sent).

    kind separates the counters by purpose ('reset' — password reset, 'exists' — "an account already exists"):
    registrations to someone else's address must not use up the reset-email limit. The limit is one for both.
    """
    limit, window = _parse_rate(settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'][SCOPE])
    key = f'{SCOPE}:{kind}:{lockout._digest(email)}'
    cache.add(key, 0, timeout=window)
    try:
        count = cache.incr(key)
    except ValueError:  # key expired between add and incr
        cache.set(key, 1, timeout=window)
        count = 1
    return count <= limit


def clear_email_slot(email, kind='reset'):
    cache.delete(f'{SCOPE}:{kind}:{lockout._digest(email)}')


class EmailLinkThrottle(SimpleRateThrottle):
    """Links from letters, by IP even when signed in: nothing done with a session may use up this limit."""
    scope = 'email_link'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}
