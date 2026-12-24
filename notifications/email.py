"""Emails to a user with the one-click unsubscribe (task 4.9).

`send_user_email` is the only way to send a user a mailing-type email (kinds in `email_kinds.py`). It goes through
`integrations.email.send_email` (queue, mode, sender `DEFAULT_FROM_EMAIL`). For unsubscribable kinds it skips opted-out
users and adds the unsubscribe link to the body plus RFC 8058 headers; transactional kinds are always sent as is.
"""
import logging

from django.conf import settings

from integrations.email import send_email

from .deferred import deliver_or_defer_email
from .email_kinds import get_kind
from .models import EmailUnsubscribe
from .tokens import make_token

logger = logging.getLogger(__name__)

UNSUBSCRIBE_LINE = 'Відписатися від таких листів'


def _site_url() -> str:
    return (settings.SITE_URL or '').rstrip('/')


def is_unsubscribed(user_id: int, kind: str) -> bool:
    return EmailUnsubscribe.objects.filter(user_id=user_id, kind=kind).exists()


def _can_receive(user, unsubscribable: bool) -> bool:
    """Active, not banned, not deleted or being deleted; mailings also need a confirmed address."""
    if not user.email or not user.is_active or user.deleted_at is not None:
        return False
    if not unsubscribable:
        return True
    return user.is_email_verified and not user.is_banned and user.deletion_scheduled_at is None


def may_receive(user, email_kind) -> bool:
    """Eligible and not opted out, at this moment."""
    if not _can_receive(user, email_kind.unsubscribable):
        return False
    return not (email_kind.unsubscribable and is_unsubscribed(user.pk, email_kind.code))


def send_user_email(user, kind: str, subject: str, text: str, *, token: str | None = None) -> bool:
    """Queue an email of `kind` to `user`. True if it was queued, False if skipped or not queued.

    `token`: an unsubscribe link narrower than the whole kind (one saved search). Default: the kind.

    Never raises on mail problems (the caller's business action must not fail because of mail). Unknown `kind`
    is a programming error and raises ValueError.
    """
    email_kind = get_kind(kind)
    if email_kind is None:
        raise ValueError(f'unknown email kind: {kind}')
    if not may_receive(user, email_kind):
        logger.info('email %s skipped: not eligible or opted out', kind)
        return False
    if not email_kind.unsubscribable:
        return send_email(user.email, subject, text)['queued']
    site = _site_url()
    token = token or make_token(user.pk, kind)
    page_url = f'{site}/unsubscribe/{token}'
    # RFC 8058: the one-click POST goes to the API (the frontend page only handles browsers).
    api_url = f'{site}/api/v1/notifications/unsubscribe/{token}/'
    body = f'{text}\n\n{UNSUBSCRIBE_LINE}: {page_url}\n'
    headers = {'List-Unsubscribe': f'<{api_url}>', 'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click'}
    return deliver_or_defer_email(user, subject, body, headers, kind=kind)
