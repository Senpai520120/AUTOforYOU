"""Signed one-click unsubscribe tokens (task 4.9).

The token carries only the user id and the email kind (no email, no other personal data) and is signed with a
dedicated salt, so a login or any other signed value cannot be replayed here and vice versa.
`UNSUBSCRIBE_TOKEN_MAX_AGE_DAYS=0` means the link never expires (a link from an old email must still work).
"""
from django.conf import settings
from django.core import signing

from .email_kinds import is_unsubscribable

SALT = 'notifications.unsubscribe'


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
