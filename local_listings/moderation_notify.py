"""Moderation notifications (4.5b, 05-Q9): new pending listing, new report, owner and reporter follow-ups.

Everything is queued with ``transaction.on_commit`` so a rolled-back action sends nothing, and every
failure is logged (05-Q15) instead of swallowed. In-app notices go to each moderator; Telegram is a
single digest per ``MODERATION_DIGEST_MINUTES`` window so a stream of listings does not spam the chat.
"""
import logging

from django.conf import settings
from django.core.cache import cache
from django.db import transaction

from integrations.email import send_email
from notifications.services import notify

from .services import moderator_ids

logger = logging.getLogger(__name__)

PENDING = 'pending'
REPORT = 'report'
DEFERRED = 'deferred'  # many complaints on an ad that is not hidden automatically
QUEUE_LINK = '/admin/local_listings/pendinglocallistingproxy/'
REPORTS_LINK = '/admin/reports/report/?status__exact=new'
_KINDS = {
    PENDING: ('moderation_pending', QUEUE_LINK),
    REPORT: ('report_new', REPORTS_LINK),
    DEFERRED: ('autohide_deferred', REPORTS_LINK),
}
_DIGEST_TEXT = {
    PENDING: 'Нові оголошення в черзі модерації.',
    REPORT: 'Нові скарги на оголошення.',
    DEFERRED: 'Оголошення з багатьма скаргами не приховано і чекає вашого рішення.',
}


def digest_minutes() -> int:
    return max(0, int(settings.MODERATION_DIGEST_MINUTES))


def listing_title(listing) -> str:
    return f'{listing.make} {listing.model} {listing.year}'


def _send_digest(kind: str, recipients: list[int]) -> None:
    """One Telegram message per kind per window (``cache.add`` is an atomic mark)."""
    window = digest_minutes()
    if window and not cache.add(f'moderation_digest:{kind}', 1, timeout=window * 60):
        return
    from integrations.tasks import send_notification
    for user_id in recipients:
        try:
            send_notification.delay(user_id, _DIGEST_TEXT[kind])
        except Exception:
            logger.exception('moderation digest failed: kind=%s user=%s', kind, user_id)


def notify_moderators(kind: str, obj) -> None:
    """Tell everyone with ``moderate_locallisting`` (and superusers). ``obj``: the report for ``REPORT``, else the ad."""
    ntype, link = _KINDS[kind]
    listing = obj.listing if kind == REPORT else obj
    context = {'listing': listing_title(listing) if listing is not None else '-'}

    def _run():
        try:
            recipients = moderator_ids()
            for user_id in recipients:
                notify(user_id, ntype, context, link, telegram=False)
            _send_digest(kind, recipients)
        except Exception:
            logger.exception('moderator notification failed: kind=%s', kind)

    transaction.on_commit(_run)


def notify_listing_hidden(listing, reason: str) -> None:
    """Owner: in-app + Telegram + email «Оголошення приховано за скаргою» with the moderator's reason."""
    owner = listing.owner
    context = {'listing': listing_title(listing), 'reason': reason}

    def _run():
        try:
            notify(owner.pk, 'listing_hidden', context, f'/local/{listing.pk}')
            send_email(
                owner.email, 'AUTOforYOU: оголошення приховано за скаргою',
                f'Оголошення «{listing_title(listing)}» приховано за скаргою.\nПричина: {reason}',
            )
        except Exception:
            logger.exception('listing_hidden notification failed: listing=%s', listing.pk)

    transaction.on_commit(_run)


def notify_report_reviewed(report) -> None:
    """Reporter: in-app «Вашу скаргу розглянуто», no details about the other party."""
    reporter_id = report.reporter_id

    def _run():
        try:
            notify(reporter_id, 'report_reviewed', {}, '', telegram=False)
        except Exception:
            logger.exception('report_reviewed notification failed: report=%s', report.pk)

    transaction.on_commit(_run)
