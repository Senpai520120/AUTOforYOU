from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from local_listings.antispam import contacts_error, detect_contacts
from users.display import public_display_name
from users.new_account import lock_users

from .models import CancelReason, Deal, Review

ALREADY_REVIEWED = 'Відгук на цю угоду вже залишено.'


def _listing_label(listing) -> str:
    return f'{listing.make} {listing.model} {listing.year}'


def _ensure_not_blocked(actor_id: int, other_id: int):
    """A block stops new offers only: deals already made go on and their events are always delivered."""
    from messaging.services import block_refusal, lock_contact
    lock_contact(other_id)  # held until the deal row is written; the listing is locked before it
    refusal = block_refusal(actor_id, other_id)
    if refusal:
        raise ValueError(refusal)


def _notify(user_id: int, ntype: str, context: dict):
    # Texts - in NotificationTemplate (4.7, 06-C5); Telegram after commit, errors into the log (06-Q5, 06-Q7).
    from notifications.services import notify
    notify(user_id, ntype, context, '/me/deals')


# The single place that defines deal status transitions (06-Q12, F13): confirmed and cancelled are final.
ALLOWED_TRANSITIONS = {
    Deal.Status.PROPOSED: {Deal.Status.CONFIRMED, Deal.Status.CANCELLED},
    Deal.Status.CONFIRMED: set(),
    Deal.Status.CANCELLED: set(),
}

_NOT_PROPOSED_TEXT = 'Угода не в статусі «Запропоновано».'
_ALREADY_SOLD_TEXT = 'Оголошення вже продано'
_SELLER_GONE_TEXT = 'Продавець зараз недоступний, угоду підтвердити не можна.'
_BUYER_GONE_TEXT = 'Покупець зараз недоступний, запропонувати угоду не можна.'
_CANCEL_NOTE = {
    CancelReason.SOLD_TO_OTHER: 'Продавець уклав угоду з іншим покупцем',
    CancelReason.SOLD_ELSEWHERE: 'Оголошення продано поза сайтом',
    CancelReason.ACCOUNT_CLOSED: 'Акаунт іншої сторони недоступний',
}


def _lock_listing(listing_id: int):
    """Lock the listing row. Lock order everywhere in this module: listing first, then deals."""
    from local_listings.models import LocalListing
    return LocalListing.objects.select_for_update().get(pk=listing_id)


def _can_transition(deal: Deal, target: str) -> bool:
    return target in ALLOWED_TRANSITIONS.get(deal.status, set())


def cancel_open_deals(listing, reason: str, exclude_deal_id: int | None = None) -> int:
    """Cancel every still-proposed deal of the listing (it was sold to someone else or off-site) and notify buyers.

    The caller is expected to hold the listing lock when it matters (confirm_deal does). Returns the count.
    """
    note = _CANCEL_NOTE[reason]
    with transaction.atomic():
        open_deals = Deal.objects.select_for_update().filter(listing=listing, status=Deal.Status.PROPOSED)
        if exclude_deal_id is not None:
            open_deals = open_deals.exclude(pk=exclude_deal_id)
        count = 0
        for other in open_deals:
            other.status = Deal.Status.CANCELLED
            other.cancel_reason = reason
            other.save(update_fields=['status', 'cancel_reason'])
            _notify(other.buyer_id, 'deal_cancelled', {'listing': f'{_listing_label(listing)} ({note})'})
            count += 1
    return count


@transaction.atomic
def cancel_deals_of(user_id: int) -> int:
    """Cancel the proposed deals of an account that is blocked or erased, on both sides, and tell the others.

    The caller holds the account lock; then listings and their deals are locked, as everywhere.
    """
    open_deals = Deal.objects.filter(Q(seller_id=user_id) | Q(buyer_id=user_id), status=Deal.Status.PROPOSED)
    count = 0
    for listing_id in sorted(set(open_deals.values_list('listing_id', flat=True))):
        listing = _lock_listing(listing_id)
        note = _CANCEL_NOTE[CancelReason.ACCOUNT_CLOSED]
        for deal in open_deals.select_for_update().filter(listing=listing):
            deal.status = Deal.Status.CANCELLED
            deal.cancel_reason = CancelReason.ACCOUNT_CLOSED
            deal.save(update_fields=['status', 'cancel_reason'])
            other_id = deal.buyer_id if deal.seller_id == user_id else deal.seller_id
            _notify(other_id, 'deal_cancelled', {'listing': f'{_listing_label(listing)} ({note})'})
            count += 1
    return count


def _is_active_account(user_id: int) -> bool:
    return get_user_model().objects.filter(
        pk=user_id, is_active=True, is_banned=False, deletion_scheduled_at__isnull=True, deleted_at__isnull=True,
    ).exists()


@transaction.atomic
def propose_deal(listing, seller, buyer_id: int) -> Deal:
    """
    Seller proposes a deal. Buyer must have a conversation about this listing.
    The listing must be active, or hidden by its owner after moderation.
    Returns the created Deal.
    Raises ValueError on validation errors.
    """
    from local_listings.models import LocalListing
    from messaging.models import Conversation

    if listing.owner_id != seller.pk:
        raise ValueError('Тільки власник оголошення може запропонувати угоду.')
    if listing.owner_id == buyer_id:
        raise ValueError('Продавець і покупець не можуть бути однією особою.')

    listing = _lock_listing(listing.pk)  # status is checked on the locked row (sold between request and write)
    Status = LocalListing.Status
    proposable = listing.status == Status.ACTIVE or (
        listing.status == Status.HIDDEN and listing.moderated_at is not None)
    if not proposable:
        raise ValueError('Угоду можна запропонувати лише за активним або прихованим оголошенням')

    # Buyer must have written about this listing
    buyer_talked = Conversation.objects.filter(
        local_listing=listing,
        initiator_id=buyer_id,
    ).exists()
    if not buyer_talked:
        raise ValueError('Покупець не писав по цьому оголошенню.')
    _ensure_not_blocked(seller.pk, buyer_id)
    # Read under the buyer's row lock taken above: a ban or an erasure being saved is seen.
    if not _is_active_account(buyer_id):
        raise ValueError(_BUYER_GONE_TEXT)

    # A cancelled deal does not block a new proposal to the same buyer (06-Q4).
    if Deal.objects.filter(listing=listing, buyer_id=buyer_id).exclude(status=Deal.Status.CANCELLED).exists():
        raise ValueError('Угода з цим покупцем вже існує для цього оголошення.')

    try:
        with transaction.atomic():
            deal = Deal.objects.create(
                listing=listing,
                seller=seller,
                buyer_id=buyer_id,
            )
    except IntegrityError:
        raise ValueError('Угода з цим покупцем вже існує для цього оголошення.') from None

    _notify(buyer_id, 'deal_proposed', {'sender': public_display_name(seller), 'listing': _listing_label(listing)})
    return deal


@transaction.atomic
def confirm_deal(deal: Deal, buyer) -> Deal:
    """Buyer confirms the deal. Sets listing -> sold and cancels the listing's other proposed deals."""
    from local_listings.models import LocalListing, SoldChannel
    from local_listings.services import mark_sold

    if deal.buyer_id != buyer.pk:
        raise ValueError('Тільки покупець може підтвердити угоду.')
    # Lock order: seller account (a block holds it), listing, deal. Statuses are checked on the locked rows.
    lock_users(deal.seller_id)
    listing = _lock_listing(deal.listing_id)
    locked = Deal.objects.select_for_update().get(pk=deal.pk)
    if not _can_transition(locked, Deal.Status.CONFIRMED):
        raise ValueError(_NOT_PROPOSED_TEXT)
    if not _is_active_account(locked.seller_id):
        raise ValueError(_SELLER_GONE_TEXT)

    Status = LocalListing.Status
    if listing.status == Status.SOLD or Deal.objects.filter(
            listing=listing, status=Deal.Status.CONFIRMED).exists():
        raise ValueError(_ALREADY_SOLD_TEXT)
    # 4.3a: blocked, deleted, unapproved listings are not published by a confirmation.
    sellable = listing.status in (Status.ACTIVE, Status.EXPIRED) or (
        listing.status == Status.HIDDEN and listing.moderated_at is not None)
    if not sellable:
        raise ValueError('Оголошення недоступне для продажу.')

    locked.status = Deal.Status.CONFIRMED
    locked.confirmed_at = timezone.now()
    locked.save(update_fields=['status', 'confirmed_at'])

    mark_sold(listing, SoldChannel.ON_SITE, actor=buyer)
    cancel_open_deals(listing, CancelReason.SOLD_TO_OTHER, exclude_deal_id=locked.pk)

    _notify(locked.seller_id, 'deal_confirmed', {'listing': _listing_label(listing)})
    return locked


@transaction.atomic
def cancel_deal(deal: Deal, user) -> Deal:
    """Seller or buyer cancels a proposed deal."""
    if user.pk not in (deal.seller_id, deal.buyer_id):
        raise ValueError('Тільки учасник угоди може її скасувати.')
    listing = _lock_listing(deal.listing_id)  # same order as confirm_deal: no cancel/confirm deadlock
    locked = Deal.objects.select_for_update().get(pk=deal.pk)
    if locked.status == Deal.Status.CONFIRMED:
        raise ValueError('Підтверджену угоду не можна скасувати.')
    if not _can_transition(locked, Deal.Status.CANCELLED):
        raise ValueError('Угоду вже скасовано.')

    locked.status = Deal.Status.CANCELLED
    locked.save(update_fields=['status'])

    other_id = locked.seller_id if user.pk == locked.buyer_id else locked.buyer_id
    _notify(other_id, 'deal_cancelled', {'listing': _listing_label(listing)})
    return locked


@transaction.atomic
def cancel_deal_by_admin(deal: Deal) -> bool:
    """Admin action: cancel a proposed deal and tell both sides. Returns False when the deal is final (skipped)."""
    listing = _lock_listing(deal.listing_id)
    locked = Deal.objects.select_for_update().get(pk=deal.pk)
    if not _can_transition(locked, Deal.Status.CANCELLED):
        return False
    locked.status = Deal.Status.CANCELLED
    locked.cancel_reason = CancelReason.BY_ADMIN
    locked.save(update_fields=['status', 'cancel_reason'])
    for user_id in (locked.seller_id, locked.buyer_id):
        _notify(user_id, 'deal_cancelled', {'listing': _listing_label(listing)})
    return True


@transaction.atomic
def create_review(deal: Deal, author, rating: int, text: str = '') -> Review:
    """Buyer leaves a review after confirmed deal."""
    if deal.buyer_id != author.pk:
        raise ValueError('Залишити відгук може тільки покупець.')
    if deal.status != Deal.Status.CONFIRMED:
        raise ValueError('Відгук можна залишити тільки після підтвердженої угоди.')
    if hasattr(deal, 'review'):
        raise ValueError(ALREADY_REVIEWED)
    # The text is public and not moderated, so contacts are refused whatever ANTISPAM_MODE says (10.32).
    contacts = detect_contacts(text)
    if contacts:
        raise ValueError(contacts_error(contacts))

    try:
        with transaction.atomic():
            review = Review.objects.create(
                deal=deal,
                author=author,
                target_id=deal.seller_id,
                rating=rating,
                text=text,
            )
    except IntegrityError:
        # Two parallel submits: the one-to-one constraint decides.
        raise ValueError(ALREADY_REVIEWED) from None

    _notify(deal.seller_id, 'review_received', {'rating': rating})
    return review


def seller_rating(seller_id: int) -> dict:
    """Returns seller rating info."""
    from django.db.models import Avg, Count
    threshold = getattr(settings, 'SELLER_BADGE_THRESHOLD', 3)

    confirmed_count = Deal.objects.filter(
        seller_id=seller_id, status=Deal.Status.CONFIRMED
    ).count()

    agg = Review.objects.filter(target_id=seller_id).aggregate(
        avg=Avg('rating'), cnt=Count('pk')
    )

    return {
        'confirmed_deal_count': confirmed_count,
        'review_count': agg['cnt'] or 0,
        'avg_rating': round(agg['avg'], 1) if agg['avg'] else None,
        'has_badge': confirmed_count >= threshold,
        'badge_threshold': threshold,
    }
