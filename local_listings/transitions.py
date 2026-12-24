"""Status changes an ad owner can make: the only place with these rules (B8).

Which moves exist at all is in ``status.TRANSITIONS``; here are the conditions and the texts of the owner's ones.
The serializer checks the fields and turns ``ListingActionError`` into the API answer.
"""
from django.db import transaction
from django.utils import timezone

from users.new_account import lock_users

from .models import LocalListing, SoldChannel
from .phone import PHONE_NEEDED, can_publish
from .services import (
    BLOCKED_BY_MODERATOR_TEXT,
    EXPIRED_TEXT,
    PLACE_STATUSES,
    REMODERATED_STATUSES,
    _normalized,
    active_ad_with_vin,
    claim_own_vin,
    is_substantive_change,
    lock_vin,
    min_photos,
    needs_remoderation,
    no_place_error,
    notify_pending,
    record_price_change,
)
from .status import STATUS_CHANGED_TEXT, ListingActionError, Trigger, change_status, sources

Status = LocalListing.Status

# Requested status -> statuses it is allowed from, and the text for the others (05-Q7, B11). Sold is final.
# Pending and rejected ads cannot become sold: that would take them out of the moderation queue.
OWNER_TRANSITIONS = {
    Status.HIDDEN: (
        sources(Trigger.OWNER_HIDE),
        'Приховати можна лише оголошення, що ще не продане.',
    ),
    Status.SOLD: (
        sources(Trigger.OWNER_SOLD),
        'Позначити проданим можна лише опубліковане оголошення.',
    ),
    Status.ACTIVE: (
        sources(Trigger.OWNER_SHOW),
        'Повернути в каталог можна лише приховане оголошення.',
    ),
}

# What an edit that moves the ad to a status is called in the journal.
_EDIT_TRIGGERS = {
    Status.HIDDEN: Trigger.OWNER_HIDE,
    Status.SOLD: Trigger.OWNER_SOLD,
    Status.ACTIVE: Trigger.OWNER_SHOW,
    Status.PENDING: Trigger.OWNER_EDIT,
}

# Fields that may accompany status=sold (survey and the phone the server substitutes).
SOLD_SIDE_FIELDS = frozenset({'status', 'sold_channel', 'sold_where', 'contact_phone'})


def check_requested_status(listing: LocalListing | None, target: str, *, by_moderator: bool) -> None:
    """Statuses that may be asked for at all: moderation and blocking are not the owner's."""
    if listing is not None and listing.status == Status.BLOCKED and not by_moderator:
        raise ListingActionError(BLOCKED_BY_MODERATOR_TEXT, 403)
    if target == Status.BLOCKED:
        raise ListingActionError('Статус «заблоковано» встановлює лише модератор.', 403)
    if target not in OWNER_TRANSITIONS:
        raise ListingActionError('Можна встановити: hidden, sold, active.')


def check_owner_edit(listing: LocalListing, data: dict, *, by_moderator: bool) -> None:
    """Is the edit in ``data`` (changed fields and, maybe, the requested status) allowed for the current status."""
    target = data.get('status')
    if target is not None and target != listing.status:
        _check_transition(listing, target, data, by_moderator)
    if listing.status == Status.SOLD and not by_moderator and is_substantive_change(listing, data):
        raise ListingActionError('Продане оголошення не можна редагувати.')


def _check_transition(listing: LocalListing, target: str, data: dict, by_moderator: bool) -> None:
    sources, refusal = OWNER_TRANSITIONS[target]
    if target == Status.ACTIVE and listing.status == Status.EXPIRED:
        raise ListingActionError(EXPIRED_TEXT)
    if listing.status not in sources:
        raise ListingActionError(refusal)
    if target == Status.SOLD:
        if listing.status == Status.HIDDEN and listing.moderated_at is None:
            # pending -> hidden -> sold would publish unapproved content on the public «Продано» page
            raise ListingActionError('Оголошення не пройшло модерацію.')
        changed = any(
            _normalized(f, value) != _normalized(f, getattr(listing, f))
            for f, value in data.items() if f not in SOLD_SIDE_FIELDS
        )
        if changed and not by_moderator:
            # the «Продано» page is public: text and price do not change together with the status
            raise ListingActionError('Позначте проданим без зміни інших полів.')
    if target == Status.ACTIVE and listing.expires_at is not None and listing.expires_at <= timezone.now():
        raise ListingActionError(EXPIRED_TEXT)


def resolve_owner_edit(listing: LocalListing, data: dict, *, by_moderator: bool, actor=None) -> dict:
    """``data`` plus the status the edit really leads to: changed content goes back to moderation.

    An empty ``moderated_at`` means the current content is not approved; hidden -> active depends on it.
    """
    data = dict(data)
    current, requested = listing.status, data.get('status')
    if current == Status.BLOCKED and not by_moderator:
        # otherwise unapproved content would come back after unblocking (G1.3)
        raise ListingActionError(BLOCKED_BY_MODERATOR_TEXT, 403)

    if requested == Status.SOLD:
        # No moderation: the content is unchanged. A deal sets its own channel in the deal service.
        data.setdefault('sold_channel', SoldChannel.OFF_SITE)
        if listing.sold_at is None:
            data['sold_at'] = timezone.now()
    elif current in REMODERATED_STATUSES and needs_remoderation(listing, data):
        # Expired and hidden too (B1): edit + renewal or edit + hidden -> active would skip moderation.
        data.update(moderated_at=None, rejection_reason='')
        # 9.19: without a free place a hidden ad is saved hidden; not approved, it is moderated when shown again.
        if data.get('status', current) != Status.HIDDEN or not no_place_error(listing, actor):
            data['status'] = Status.PENDING
    elif current in (Status.REJECTED, Status.PENDING) and requested == Status.HIDDEN:
        data['moderated_at'] = None  # not approved: the way back to active goes through moderation (B11)
    elif current == Status.REJECTED:
        # Any edit of a rejected ad is a new submission. 10.30: its photos may already be purged.
        need = min_photos()
        if need and listing.images.count() < need:
            raise ListingActionError(
                f'Фото цього оголошення видалено. Завантажте фото заново: потрібно щонайменше {need}.', field='images',
            )
        data.update(status=Status.PENDING, moderated_at=None, rejection_reason='')
    elif current == Status.HIDDEN and requested == Status.ACTIVE and (
        listing.moderated_at is None or (listing.vin and active_ad_with_vin(listing.vin, listing.pk))
    ):
        # 4.11: with two listings of one VIN the moderator decides which one is public.
        data.update(status=Status.PENDING, rejection_reason='')

    # 10.23 (F4): only an owner with a confirmed phone sends an ad to moderation.
    if data.get('status') == Status.PENDING and not can_publish(listing.owner):
        raise ListingActionError(PHONE_NEEDED, field='contact_phone')
    return data


def _take_vin(listing: LocalListing, data: dict) -> None:
    """The VIN rules at the moment an edit changes the VIN or brings the ad into the queue or the catalog.

    Nothing is checked otherwise, so an old duplicate stays editable. A VIN active at another seller is left to the
    moderator (4.11): only the seller's own second ad is refused here.
    """
    vin = data.get('vin', listing.vin)
    status = data.get('status', listing.status)
    changed = vin != listing.vin
    if changed or (status in PLACE_STATUSES and listing.status not in PLACE_STATUSES):
        claim_own_vin(listing.owner, vin, listing.pk)
    if status == Status.ACTIVE and (changed or listing.status != Status.ACTIVE):
        lock_vin(vin)
        # published by somebody else between the choice of the status and this lock
        if vin and active_ad_with_vin(vin, listing.pk):
            raise ListingActionError(STATUS_CHANGED_TEXT)


def save_owner_edit(listing: LocalListing, data: dict, save, *, actor=None) -> LocalListing:
    """Saves the resolved edit with ``save(listing, data)`` and does what the status change requires.

    ``save`` writes the whole row, so the ad is read again under a lock: a parallel block, approval, renewal or deal
    must not be overwritten by the values this request has read before. The edit view already locks the row before
    reading it (10.26); this is the second line of defence, for callers that do not.
    """
    from deals.models import CancelReason
    from deals.services import cancel_open_deals

    before, approved_at = listing.status, listing.moderated_at
    to_sold = data.get('status') == Status.SOLD
    with transaction.atomic():
        lock_users(listing.owner_id)  # before the ad, see no_place_error
        listing.refresh_from_db(from_queryset=LocalListing.objects.select_for_update())
        already_sold = listing.status == Status.SOLD
        if to_sold and already_sold:
            # Race with confirm_deal: the ad sold meanwhile keeps its channel and date.
            data = {k: v for k, v in data.items() if k not in ('sold_channel', 'sold_at')}
        elif (listing.status, listing.moderated_at) != (before, approved_at):
            raise ListingActionError(STATUS_CHANGED_TEXT)
        target = data.get('status', listing.status)
        if target in PLACE_STATUSES and (limit_error := no_place_error(listing, actor)):
            raise ListingActionError(limit_error, field='non_field_errors')
        _take_vin(listing, data)
        if target == listing.status:
            listing = save(listing, data)
        else:
            listing = change_status(
                listing, target, _EDIT_TRIGGERS[target], actor=actor, save=lambda: save(listing, data))
        if to_sold and not already_sold:
            cancel_open_deals(listing, CancelReason.SOLD_ELSEWHERE)  # 4.6: open proposals are void, buyers are told
    if 'price' in data or 'currency' in data:
        record_price_change(listing)  # 8.6: writes only a real change
    if listing.status == Status.PENDING and before != Status.PENDING:
        notify_pending(listing)  # 4.5b (05-Q9)
    return listing
