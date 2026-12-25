"""Messages held back by the quiet hours until they end (9.20).

A table and a periodic task, not a Celery eta: the broker redelivers long-delayed messages and would send twice.
"""

import logging
from datetime import timedelta

from celery.exceptions import SoftTimeLimitExceeded
from django.db import transaction
from django.utils import timezone

from integrations.email import send_email
from local_listings.models import LocalListing

from .email_kinds import get_kind
from .models import DeferredMessage, DeliveryLog, Notification
from .preferences import EMAIL, SAVED_SEARCHES, log_delivery, quiet_until

logger = logging.getLogger(__name__)

BATCH_SIZE = 500
# Quiet hours end at least once a day, so anything older is stale news that could not be sent.
MAX_AGE = timedelta(days=2)


def deliver_or_defer_email(
    user, subject: str, text: str, headers: dict | None = None, *, kind: str, listing_id: int | None = None,
) -> bool:
    """Queue an e-mail that is not urgent, or keep it until the quiet hours end. True - it will be sent.

    `listing_id`: the letter is about this ad being in the catalog. Never raises: the action that caused the
    letter must not fail because of it.
    """
    # Named in the journal for match letters only: their daily limit counts these rows.
    group = SAVED_SEARCHES if kind == 'saved_search' else ''
    try:
        with transaction.atomic():
            until = quiet_until(user.pk)
            if until is not None:
                DeferredMessage.objects.create(
                    user=user, channel=EMAIL, kind=kind, listing_id=listing_id, subject=subject[:255], text=text,
                    headers=headers, send_after=until,
                )
    except SoftTimeLimitExceeded:
        raise
    except Exception as exc:  # sent at once rather than lost; the class only, the text may hold the message
        logger.error("email %s was not held for the quiet hours: %s", kind, type(exc).__name__)
        until = None
    if until is not None:
        log_delivery(user.pk, EMAIL, DeliveryLog.Status.DEFERRED, group)
        return True
    extra = {"headers": headers} if headers else {}
    queued = send_email(user.email, subject, text, **extra)["queued"]
    log_delivery(user.pk, EMAIL, DeliveryLog.Status.QUEUED if queued else DeliveryLog.Status.FAILED, group)
    return queued


def send_due(now=None) -> int:
    """Hand every due message to its queue. A message that was not accepted stays for the next run."""
    now = now or timezone.now()
    dropped, _ = DeferredMessage.objects.filter(created_at__lt=now - MAX_AGE).delete()
    if dropped:
        logger.warning("%s deferred messages were too old to send and are dropped", dropped)
    due = DeferredMessage.objects.filter(send_after__lte=now)
    sent = 0
    for pk in list(due.order_by("send_after", "pk").values_list("pk", flat=True)[:BATCH_SIZE]):
        try:
            sent += _send_one(pk)
        except SoftTimeLimitExceeded:
            raise
        except Exception as exc:  # one broken message does not stop the others; its text stays out of the log
            logger.error("deferred message pk=%s was not queued: %s", pk, type(exc).__name__)
    return sent


def _still_wanted(message) -> bool:
    """What held on the day of writing may not hold any more."""
    from local_listings.services import is_price_reduced, public_price_rows  # it imports notifications

    from .email import may_receive  # email.py imports this module

    user = message.user
    if not user.is_active or user.is_banned or user.deleted_at is not None:
        return False
    if message.listing_id:
        listing = LocalListing.objects.filter(
            pk=message.listing_id, status=LocalListing.Status.ACTIVE,
        ).exclude(expires_at__lte=timezone.now()).first()
        if listing is None:
            return False
        if message.kind == Notification.Type.FAVORITE_PRICE_DROP and not is_price_reduced(listing, public_price_rows(listing)):
            return False
    if message.channel == EMAIL:
        if message.kind == 'saved_search':
            from saved_searches.emails import is_still_asked_for  # it imports email.py

            if not is_still_asked_for(user.pk, message.headers):
                return False
        return may_receive(user, get_kind(message.kind))
    return user.deletion_scheduled_at is None


def _send_one(pk: int) -> int:
    from integrations.tasks import send_notification

    with transaction.atomic():
        message = (
            DeferredMessage.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("user")
            .filter(pk=pk)
            .first()
        )
        if message is None:
            return 0
        if not _still_wanted(message):
            message.delete()
            return 0
        if message.channel == EMAIL:
            extra = {"headers": message.headers} if message.headers else {}
            result = send_email(message.user.email, message.subject, message.text, **extra)
            if result["configured"] and not result["queued"]:
                return 0
            status = DeliveryLog.Status.QUEUED if result["queued"] else DeliveryLog.Status.FAILED
            log_delivery(message.user_id, EMAIL, status)
        else:
            # The task checks the settings again: the channel may have been switched off meanwhile.
            about = {"listing_id": message.listing_id} if message.listing_id else {}
            if message.kind:
                about["kind"] = message.kind  # kept if the message is held once more
            send_notification.delay(
                message.user_id, message.text, buttons=message.buttons, group=message.group, **about)
        message.delete()
    return 1
