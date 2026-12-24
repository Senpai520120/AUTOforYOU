"""Telling the savers of an ad that its price went down (9.20)."""
import logging
from datetime import timedelta
from decimal import Decimal

from celery.exceptions import SoftTimeLimitExceeded
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from core.c2c import c2c_enabled
from local_listings.models import LocalListing
from local_listings.services import is_price_reduced, public_price_rows
from notifications.services import notify

from .models import Favorite, PriceDropAlert, PriceDropNotice

logger = logging.getLogger(__name__)

QUIET_PERIOD = timedelta(days=1)
BATCH_SIZE = 200
# A price older than this is stale news; the rows, sent or not, are deleted then.
NOTICE_TTL = timedelta(days=2)


def notify_price_drop(listing_id: int) -> int:
    """Notify about the latest public price of the ad. Returns how many savers will be told."""
    if not c2c_enabled():
        return 0
    now = timezone.now()
    with transaction.atomic():
        # The lock makes a parallel copy of the task wait and then see the alert.
        listing = LocalListing.objects.select_for_update().filter(
            pk=listing_id, status=LocalListing.Status.ACTIVE).first()
        if listing is None or (listing.expires_at is not None and listing.expires_at <= now):
            return 0
        history = public_price_rows(listing)
        # The rule of the "price reduced" badge: raising a price and taking it back is not a drop.
        if not is_price_reduced(listing, history, now):
            return 0
        if PriceDropAlert.objects.filter(listing=listing, notified_at__gt=now - QUIET_PERIOD).exists():
            return 0
        savers = list(
            _savers(listing).filter(created_at__lt=history[0].published_at)
            .exclude(user_id=listing.owner_id).values_list('user_id', flat=True))
        if not savers:
            return 0
        context = {
            'listing': f'{listing.make} {listing.model} {listing.year}',
            # The lowest price it has had, not the previous one: a price raised on the way is no discount.
            'old_price': f'{min(row.price for row in history[1:]):.2f}', 'new_price': f'{listing.price:.2f}',
            'currency': listing.currency,
        }
        # With the mark, so that a lost broker message or a dead worker loses nobody.
        PriceDropAlert.objects.update_or_create(listing=listing, defaults={'notified_at': now})
        PriceDropNotice.objects.bulk_create(
            [PriceDropNotice(listing=listing, user_id=user_id, drop_at=history[0].published_at, context=context)
             for user_id in savers],
            batch_size=BATCH_SIZE, ignore_conflicts=True,
        )
        # Sent outside the lock; if the queue is down now, the periodic run sends them.
        transaction.on_commit(_queue_notices, robust=True)
    return len(savers)


def _queue_notices() -> None:
    from .tasks import send_price_drop_notices

    send_price_drop_notices.delay()


def _savers(listing):
    """Favorites of the ad whose owners may still be written to."""
    return Favorite.objects.filter(
        local_listing=listing, user__is_active=True, user__is_banned=False, user__deleted_at__isnull=True,
        user__deletion_scheduled_at__isnull=True,
    )


def send_price_drop_notices() -> int:
    """Send a portion of the waiting notices, queue the next one if more are left. Returns how many were handled."""
    from .tasks import send_price_drop_notices as task

    PriceDropNotice.objects.filter(created_at__lt=timezone.now() - NOTICE_TTL).delete()
    waiting = PriceDropNotice.objects.filter(sent_at__isnull=True)
    pks = list(waiting.order_by('pk').values_list('pk', flat=True)[:BATCH_SIZE])
    handled = 0
    for pk in pks:
        try:
            handled += _send_notice(pk)
        except SoftTimeLimitExceeded:
            raise
        except Exception as exc:  # one broken row does not stop the others
            logger.error('price drop notice pk=%s was not sent: %s', pk, type(exc).__name__)
    if handled and len(pks) == BATCH_SIZE:
        task.delay()
    return handled


def _send_notice(pk: int) -> int:
    # The notification and the mark commit together; the row lock keeps a second copy of the task away.
    with transaction.atomic():
        # The person first, as in anonymize_user: the notification locks them anyway, and the other order deadlocks.
        get_user_model().objects.select_for_update(no_key=True).filter(
            pk__in=PriceDropNotice.objects.filter(pk=pk).values('user_id')).first()
        notice = (
            PriceDropNotice.objects.select_for_update(skip_locked=True, of=('self',))
            .select_related('listing').filter(pk=pk, sent_at__isnull=True).first()
        )
        if notice is None:
            return 0
        listing = notice.listing
        # The price may have changed again and the saver may have left while the notice waited.
        if (listing.status == LocalListing.Status.ACTIVE
                and listing.currency == notice.context['currency']
                and listing.price <= Decimal(notice.context['new_price'])
                and _savers(listing).filter(user_id=notice.user_id).exists()):
            # Lowered once more while waiting: the quiet period lets no second notice out, so this one tells it.
            context = {**notice.context, 'new_price': f'{listing.price:.2f}'}
            notify(notice.user_id, 'favorite_price_drop', context, f'/local/{listing.pk}',
                   listing_id=listing.pk)
        notice.sent_at = timezone.now()
        notice.save(update_fields=['sent_at'])
    return 1
