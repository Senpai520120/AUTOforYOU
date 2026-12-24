"""Signed one-click unsubscribe tokens (task 4.9).

The token carries only the user id and the email kind (no email, no other personal data) and is signed with a
dedicated salt, so a login or any other signed value cannot be replayed here and vice versa.
`UNSUBSCRIBE_TOKEN_MAX_AGE_DAYS=0` means the link never expires (a link from an old email must still work).
"""
from django.conf import settings
from django.core import signing

from .email_kinds import is_unsubscribable

SALT = 'notifications.unsubscribe'
# Mailing consent of a request sender (10.14): may be a guest, so the token names the request, not a user.
LEAD_SALT = 'notifications.unsubscribe.lead'
# E-mail of one saved search (11.10): names the search and its owner.
SEARCH_SALT = 'notifications.unsubscribe.search'


def make_token(user_id: int, kind: str) -> str:
    return signing.dumps({'u': int(user_id), 'k': kind}, salt=SALT, compress=True)


def _max_age():
    days = int(getattr(settings, 'UNSUBSCRIBE_TOKEN_MAX_AGE_DAYS', 0) or 0)
    return days * 86400 if days > 0 else None


def parse_token(token: str):
    """Return (user_id, kind), or None for any problem: bad signature, expired, wrong shape, unknown kind."""
    try:
        data = signing.loads(token, salt=SALT, max_age=_max_age())
    except Exception:  # BadSignature, SignatureExpired, malformed base64/zlib, over-long input
        return None
    if not isinstance(data, dict):
        return None
    user_id, kind = data.get('u'), data.get('k')
    if isinstance(user_id, bool) or not isinstance(user_id, int) or not isinstance(kind, str):
        return None
    if not is_unsubscribable(kind):
        return None
    return user_id, kind


def make_lead_token(lead_id: int) -> str:
    return signing.dumps({'l': int(lead_id)}, salt=LEAD_SALT, compress=True)


def parse_lead_token(token: str) -> int | None:
    try:
        data = signing.loads(token, salt=LEAD_SALT, max_age=_max_age())
    except Exception:  # same failures as in parse_token
        return None
    lead_id = data.get('l') if isinstance(data, dict) else None
    return lead_id if isinstance(lead_id, int) and not isinstance(lead_id, bool) else None


def make_search_token(search_id: int, user_id: int) -> str:
    return signing.dumps({'s': int(search_id), 'u': int(user_id)}, salt=SEARCH_SALT, compress=True)


def parse_search_token(token: str) -> tuple[int, int] | None:
    """Return (search_id, user_id), or None for any problem."""
    try:
        data = signing.loads(token, salt=SEARCH_SALT, max_age=_max_age())
    except Exception:  # same failures as in parse_token
        return None
    if not isinstance(data, dict):
        return None
    ids = data.get('s'), data.get('u')
    return ids if all(type(i) is int for i in ids) else None
