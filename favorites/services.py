"""Telling the savers of an ad that its price went down (9.20)."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from core.c2c import c2c_enabled
from local_listings.models import LocalListing
from local_listings.services import is_price_reduced, public_price_rows
from notifications.services import notify

from .models import Favorite, PriceDropAlert

QUIET_PERIOD = timedelta(days=1)
BATCH_SIZE = 200


def notify_price_drop(listing_id: int) -> int:
    """Notify about the latest public price of the ad. Returns how many savers will be told."""
    from .tasks import send_price_drop_batch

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
            Favorite.objects.filter(
                local_listing=listing, created_at__lt=history[0].published_at,
                user__is_active=True, user__is_banned=False, user__deleted_at__isnull=True,
                user__deletion_scheduled_at__isnull=True,
            ).exclude(user_id=listing.owner_id).values_list('user_id', flat=True))
        if not savers:
            return 0
        context = {
            'listing': f'{listing.make} {listing.model} {listing.year}',
            # The lowest price it has had, not the previous one: a price raised on the way is no discount.
            'old_price': f'{min(row.price for row in history[1:]):.2f}', 'new_price': f'{listing.price:.2f}',
            'currency': listing.currency,
        }
        # The mark first: a repeated task must not tell the same people again.
        PriceDropAlert.objects.update_or_create(listing=listing, defaults={'notified_at': now})
    # Outside the lock, in separate tasks: many savers do not hold the ad and do not share one time limit.
    for start in range(0, len(savers), BATCH_SIZE):
        send_price_drop_batch.delay(listing_id, savers[start:start + BATCH_SIZE], context)
    return len(savers)


def send_price_drop(listing_id: int, user_ids: list[int], context: dict) -> None:
    for user_id in user_ids:
        notify(user_id, 'favorite_price_drop', context, f'/local/{listing_id}', listing_id=listing_id)
