"""
Lot availability (11.3): what the source says about a lot, apart from our own sale `status`.

Every change is a conditional UPDATE, so two runs cannot both make (and announce) the same transition.
"""
from functools import partial

from django.db import transaction
from django.utils import timezone

from notifications.models import Notification
from notifications.preferences import FAVORITES
from notifications.services import create_notification

from .models import Listing, ListingAvailability


def mark_unavailable(listing_id: int, state: str) -> bool:
    """active -> removed/sold. True only for the call that made the change."""
    changed = bool(Listing.objects.filter(pk=listing_id, availability=ListingAvailability.ACTIVE).update(
        availability=state, unavailable_since=timezone.now(), updated_at=timezone.now(),
    ))
    if changed:
        transaction.on_commit(partial(_notify_favorites, listing_id), robust=True)
    return changed


def _notify_favorites(listing_id: int) -> None:
    """In-site note to those who saved the lot; only for sources where the owner switched it on (11.8)."""
    listing = Listing.objects.select_related('vehicle', 'lot_source').get(pk=listing_id)
    if listing.is_hidden or not (listing.lot_source and listing.lot_source.notify_favorites):
        return
    vehicle = listing.vehicle
    for user_id in listing.favorited_by.values_list('user_id', flat=True):
        create_notification(
            user_id, Notification.Type.LISTING_EXPIRED,
            title=f'Авто з обраного: {listing.get_availability_display().lower()}',
            text=f'{vehicle.make} {vehicle.model} {vehicle.year}',
            link=f'/listings/{listing.pk}',
            group=FAVORITES,
        )


def mark_active(listing_id: int) -> bool:
    """Bring a removed lot back; a sold one stays sold unless a person says otherwise."""
    return bool(Listing.objects.filter(pk=listing_id, availability=ListingAvailability.REMOVED).update(
        availability=ListingAvailability.ACTIVE, unavailable_since=None, updated_at=timezone.now(),
    ))
