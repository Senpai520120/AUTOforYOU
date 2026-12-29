"""
Service layer for moderation of local listings.

Essential fields (editing → re-moderation):
  make_ref, model_ref (make and model from the reference), year, price, currency, description,
  customs_cleared, accident,
  import_origin, vin, auction_history_url, plate_number, was_taxi, owners_count, exchange_note
Non-essential (editing without re-moderation):
  price_type, contact_phone, mileage_km, engine_cc, engine_power_hp, exchange, show_vin, show_plate,
  fuel_type, transmission, body_type, doors, condition, region, city

9.4: a small change of the price of a published ad may skip moderation, see needs_remoderation().
"""
import hashlib
import json
import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from audit.models import AuditAction
from audit.services import log_action
from core.links import site_url
from integrations.email import send_email
from notifications.deferred import deliver_or_defer_email
from notifications.preferences import MY_ADS
from users.new_account import lock_users

from .dealer_limits import active_listing_limit
from .models import BlockedSource, ListingPriceHistory, LocalListing, ModerationThresholds, SoldWhereOption
from .permissions import is_staff_or_admin
from .stats import record_listing_event
from .status import ListingActionError, Trigger, change_status, sources

logger = logging.getLogger(__name__)

# Fields whose editing returns an active listing to pending (re-moderation)
# currency too: 15000 UAH -> 15000 USD changes the price about 40 times (review 4.2).
SUBSTANTIVE_FIELDS = frozenset({'make_ref', 'model_ref', 'year', 'price', 'currency', 'description',
                                'customs_cleared', 'accident',
                                # 4.11: a link or VIN swapped after approval must be looked at again
                                'import_origin', 'vin', 'auction_history_url',
                                'plate_number', 'was_taxi', 'owners_count', 'exchange_note'})


def _normalized(field, value):
    if value is None:
        return None
    if field == 'price':
        return Decimal(str(value))
    if isinstance(value, str):
        return value.strip()
    return value


def is_substantive_change(instance: LocalListing, validated_data: dict) -> bool:
    """Substantive edit — the value of a field from SUBSTANTIVE_FIELDS really changed (10-Q3).

    Values are compared, not the presence of keys: the form may send a field with the same value
    (price `15000` and `15000.00`, text with spaces at the edges).
    """
    return bool(_substantive_changes(instance, validated_data))


def _substantive_changes(instance: LocalListing, validated_data: dict) -> set[str]:
    return {
        field for field in SUBSTANTIVE_FIELDS
        if field in validated_data
        # withdrawing the exchange wish puts nothing new in front of visitors
        and not (field == 'exchange_note' and not validated_data[field])
        and _normalized(field, validated_data[field]) != _normalized(field, getattr(instance, field))
    }


def needs_remoderation(listing: LocalListing, data: dict) -> bool:
    """Whether the owner's edit has to be looked at again: any substantive change but a small one of the price."""
    changed = _substantive_changes(listing, data)
    if changed != {'price'}:
        return bool(changed)
    percent = free_price_change_percent(listing)
    if not percent or data.get('status', listing.status) != listing.status:
        return True
    return abs(_normalized('price', data['price']) - listing.approved_price) * 100 > listing.approved_price * percent


def free_price_change_percent(listing: LocalListing) -> int:
    """How far the price of this ad may move from the approved one without a moderator; 0 - not at all.

    Only a published ad has this freedom: a price of any other one would become public later without a check.
    """
    published = listing.status == LocalListing.Status.ACTIVE and listing.moderated_at is not None
    if not published or listing.approved_price is None or listing.approved_currency != listing.currency:
        return 0
    return ModerationThresholds.load().price_free_change_percent


# Everything of an ad a moderator looks at; the photos are added by listing_version().
MODERATED_FIELDS = (
    'owner_id', 'make', 'model', 'year', 'mileage_km', 'engine_cc', 'fuel_type', 'transmission', 'body_type',
    'doors', 'condition', 'drive_type', 'color', 'customs_cleared', 'accident', 'import_origin', 'vin',
    'auction_history_url', 'price', 'currency', 'price_type', 'region_id', 'city_id', 'description', 'contact_phone',
    'seller_type', 'plate_number', 'show_vin', 'show_plate', 'engine_power_hp', 'was_taxi', 'owners_count',
    'exchange', 'exchange_note',
)


def listing_version(listing: LocalListing) -> str:
    """A fingerprint of what the moderator sees: it differs after any change of the content or the photos.

    Computed instead of stored: a timestamp or a counter would have to be moved by every writer, and photo
    changes of a pending ad do not touch the ad row at all. ``listing`` must be as loaded from the database.
    """
    photos = sorted((img.pk, img.image.name, img.position, img.is_primary) for img in listing.images.all())
    content = [getattr(listing, field) for field in MODERATED_FIELDS]
    return hashlib.sha256(json.dumps([content, photos], default=str).encode()).hexdigest()[:16]


def _lock_unchanged(listing: LocalListing):
    """The row under lock; None if the status changed since the selection (race with block_user, review 1.13)."""
    fresh = LocalListing.objects.select_for_update(of=('self',)).select_related('owner').get(pk=listing.pk)
    return None if fresh.status != listing.status else fresh


class ListingNotReadyError(ValueError):
    """8.4: the listing cannot be approved (for example, fewer photos than LOCAL_LISTING_MIN_PHOTOS)."""


def min_photos() -> int:
    from django.conf import settings
    return max(0, int(settings.LOCAL_LISTING_MIN_PHOTOS))


def not_enough_photos_text(n: int) -> str:
    return f'Недостатньо фото: потрібно щонайменше {n}.'


VIN_TAKEN = 'Оголошення з таким VIN уже активне'
# Only ever about the seller's own ad: nothing is told about ads of other people.
VIN_OWN_DUPLICATE = (
    'У вас уже є оголошення з цим VIN (активне або на модерації): №{}. Відредагуйте його або спочатку зніміть.'
)
_VIN_LOCK_SPACE = 9101  # the first key of the advisory lock: keeps VIN locks apart from any other ones
CHANGED_SINCE_SEEN = (
    'Оголошення змінилося після того, як ви його переглянули. '
    'Відкрийте картку, перевірте зміни і схваліть ще раз.'
)


NOT_SEEN = (
    'Ви не переглядали ці оголошення. Відкрийте список або картки, перевірте їх і схваліть ще раз.'
)


class ListingChangedError(ListingNotReadyError):
    """The content or the photos differ from the version the moderator has seen."""


def active_ad_with_vin(vin: str, exclude_pk=None) -> int | None:
    """4.11: one active listing per VIN (duplicates and someone else's car). The id of the one that has it."""
    active = LocalListing.objects.filter(vin=vin, status=LocalListing.Status.ACTIVE).exclude(pk=exclude_pk)
    return active.values_list('pk', flat=True).first()


def _check_vin_not_active(listing: LocalListing) -> None:
    """The refusal a moderator gets names the other ad, so that one of the two can be taken down."""
    other = active_ad_with_vin(listing.vin, listing.pk) if listing.vin else None
    if other:
        raise ListingNotReadyError(f'{VIN_TAKEN}: №{other}. Щоб опублікувати це, спочатку зніміть те.')


def lock_vin(vin: str) -> None:
    """Makes everybody who takes this VIN wait for the end of the transaction (PostgreSQL).

    A lock and not a unique constraint: the data may already hold duplicates that a moderator has to sort out.
    SQLite writes one transaction at a time anyway.
    """
    if vin and connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s, hashtext(%s))', [_VIN_LOCK_SPACE, vin])


def claim_own_vin(owner, vin: str, exclude_pk=None) -> None:
    """Refuses a second ad of the same seller for one VIN. Call inside the saving transaction.

    A VIN another seller has is accepted without a word: an answer would confirm a guess of the hidden number, and
    whoever published a stranger's VIN first would lock the real owner out. The moderator gets a hint and decides.
    """
    if not vin:
        return
    lock_vin(vin)
    holders = (LocalListing.Status.ACTIVE, LocalListing.Status.PENDING)
    own = (LocalListing.objects.filter(owner=owner, vin=vin, status__in=holders)
           .exclude(pk=exclude_pk).values_list('pk', flat=True).first())
    if own:
        raise ListingActionError(VIN_OWN_DUPLICATE.format(own), field='vin')


def check_ready_for_approval(listing: LocalListing) -> None:
    need = min_photos()
    if need and listing.images.count() < need:
        raise ListingNotReadyError(not_enough_photos_text(need))
    _check_vin_not_active(listing)


def approve_listing(listing: LocalListing, admin_user, request=None, seen_versions=()) -> LocalListing:
    """Move the listing to active + record the moderator + audit log + notify the owner.

    Does nothing if the status changed in parallel or the owner is blocked.
    8.4: fewer photos than LOCAL_LISTING_MIN_PHOTOS - ListingNotReadyError, the status does not change.
    ``seen_versions``: listing_version() of the pages the moderator has seen; any other than the current one -
    ListingChangedError.
    """
    from reports.services import close_listing_reports

    check_ready_for_approval(listing)
    with transaction.atomic():
        fresh = _lock_unchanged(listing)
        if fresh is None or fresh.owner.is_banned:
            return listing
        # Under the row lock: owner edits and photo writes wait for it, so nothing changes after the comparison.
        if seen_versions and set(seen_versions) != {listing_version(fresh)}:
            raise ListingChangedError(CHANGED_SINCE_SEEN)
        # Again under the VIN lock: two moderators may approve two ads of one car at the same moment.
        lock_vin(fresh.vin)
        _check_vin_not_active(fresh)
        before = {'status': fresh.status}
        now = timezone.now()
        listing.moderated_by = admin_user
        listing.moderated_at = now
        listing.rejection_reason = ''
        listing.approved_price, listing.approved_currency = fresh.price, fresh.currency
        # 20-G2 / Q9: the term runs from approval, not from submission; both reminders start over.
        listing.expires_at = now + timedelta(days=expiry_days())
        listing.expiry_warned = False
        listing.expiry_final_warned = False
        change_status(listing, LocalListing.Status.ACTIVE, Trigger.APPROVE, actor=admin_user, update_fields=[
            'moderated_by', 'moderated_at', 'rejection_reason',
            'expires_at', 'expiry_warned', 'expiry_final_warned', 'approved_price', 'approved_currency',
        ])
        publish_price(fresh, now)  # 9.7: from this moment visitors see the price
        close_listing_reports(listing, admin_user, request)  # the owner may have fixed what was complained about
        log_action(
            admin_user, AuditAction.LISTING_APPROVE, listing, request=request,
            before=before, after={'status': listing.status},
        )
    _notify_owner(listing, approved=True)
    # 5.3/5.3b: the Telegram channel post is handled by the status-change signal (telegram_bot.signals).
    return listing


def reject_listing(listing: LocalListing, admin_user, reason: str = '', request=None) -> LocalListing:
    """Reject the listing, save the reason, audit log, notify the owner.

    Does nothing if the status changed in parallel.
    """
    from reports.services import close_listing_reports

    with transaction.atomic():
        if _lock_unchanged(listing) is None:
            return listing
        before = {'status': listing.status}
        listing.moderated_by = admin_user
        listing.moderated_at = timezone.now()
        listing.rejection_reason = reason or 'Не відповідає правилам розміщення.'
        change_status(
            listing, LocalListing.Status.REJECTED, Trigger.REJECT, actor=admin_user, reason=listing.rejection_reason,
            update_fields=['moderated_by', 'moderated_at', 'rejection_reason'],
        )
        log_action(
            admin_user, AuditAction.LISTING_REJECT, listing, request=request, reason=listing.rejection_reason,
            before=before, after={'status': listing.status},
        )
        close_listing_reports(listing, admin_user, request, action_taken=True)
    _notify_owner(listing, approved=False, reason=listing.rejection_reason)
    return listing


# ─── Lifecycle settings (4.3a) ───────────────────────────────────────────────

def expiry_days() -> int:
    """Lifetime from approval and the length of one renewal, in days (LOCAL_LISTING_EXPIRY_DAYS)."""
    return max(1, int(settings.LOCAL_LISTING_EXPIRY_DAYS))


def free_renewals_limit() -> int:
    """How many times it can be renewed for free; 0 — no limit (LISTING_FREE_RENEWALS)."""
    return max(0, int(settings.LISTING_FREE_RENEWALS))


def _site_value(field: str, default):
    from site_settings.models import SiteSettings
    value = getattr(SiteSettings.load(), field)
    return default if value is None else value


def expiry_warn_days() -> int:
    """
    How many days before the end to remind, and from which moment manual renewal of active is allowed
    (admin).
"""
    return max(0, int(_site_value('listing_expiry_warn_days', settings.LOCAL_LISTING_EXPIRY_WARN_DAYS)))


def remind_on_expiry_day() -> bool:
    return bool(_site_value('listing_expiry_remind_on_day', settings.LISTING_EXPIRY_REMIND_ON_DAY))


def sold_noindex_days() -> int:
    """How many days after sold_at the «Продано» page gets noindex (F6)."""
    return max(0, int(_site_value('listing_sold_noindex_days', settings.LOCAL_LISTING_SOLD_NOINDEX_DAYS)))


def is_sold_noindex(listing: LocalListing, now=None, days: int | None = None) -> bool:
    if listing.status != LocalListing.Status.SOLD or listing.sold_at is None:
        return False
    days = sold_noindex_days() if days is None else days
    return listing.sold_at + timedelta(days=days) <= (now or timezone.now())


# ─── Renewal, deletion, return from hidden, re-moderation (4.3a) ─────────────

BLOCKED_BY_MODERATOR_TEXT = 'Оголошення заблоковано модератором'
RENEWALS_EXHAUSTED_TEXT = 'Безкоштовні продовження вичерпано'
RENEW_NOT_AVAILABLE_TEXT = 'Продовження поки недоступне: до кінця строку ще залишається багато часу.'
RENEW_WRONG_STATUS_TEXT = 'Продовжити можна лише активне оголошення, що скоро закінчується, або завершене.'
EXPIRED_TEXT = 'Термін дії закінчився, продовжте оголошення'

# Editing these statuses returns the listing to moderation (B1): hidden too, otherwise «hidden → active»
# bypasses it.
REMODERATED_STATUSES = sources(Trigger.CONTENT_CHANGE)


# Ads in these statuses take a place in the limit of the seller.
PLACE_STATUSES = (LocalListing.Status.ACTIVE, LocalListing.Status.PENDING)


def active_listings_count(owner) -> int:
    return LocalListing.objects.filter(owner=owner, status__in=PLACE_STATUSES).count()


def active_limit_error(owner) -> str:
    """Why the owner may not have one more active or pending ad ('' - they may). 0 = no limit.

    Staff are exempt (the owner's decision: they enter the first ads); a broker is a market participant and is not.
    """
    if is_staff_or_admin(owner) and not owner.is_broker:
        return ''
    max_active = active_listing_limit(owner)
    if max_active <= 0:
        return ''
    if active_listings_count(owner) < max_active:
        return ''
    return (f'Досягнуто ліміт активних оголошень ({max_active}). '
            f'Закрийте або видаліть існуючі перед подачею нового.')


def no_place_error(listing: LocalListing, actor) -> str:
    """Why the owner's own action may not bring this ad into the limit ('' - it may, or it is in already).

    Moderators, complaints and unblocking are not the owner's action. Call under ``lock_users(owner)``, taken before
    the lock of the ad: two actions at once must not both take the last free place.
    """
    if listing.status in PLACE_STATUSES or getattr(actor, 'pk', None) != listing.owner_id:
        return ''
    return active_limit_error(listing.owner)


def _expires_soon(listing: LocalListing, now, warn_days: int | None = None) -> bool:
    if listing.expires_at is None:
        return False
    return listing.expires_at - now <= timedelta(days=expiry_warn_days() if warn_days is None else warn_days)


def can_renew(listing: LocalListing, warn_days: int | None = None) -> bool:
    """
    Whether to offer «Продовжити»/«Відновити» (Continue/Restore): the status, term and limit rules of
    ``renew_listing_free``.
"""
    if listing.status in (LocalListing.Status.ACTIVE, LocalListing.Status.HIDDEN):
        if not _expires_soon(listing, timezone.now(), warn_days):
            return False
    elif listing.status != LocalListing.Status.EXPIRED:
        return False
    limit = free_renewals_limit()
    return not (limit and listing.free_renewals_used >= limit)


def renew_listing_free(listing: LocalListing, actor=None) -> LocalListing:
    """Free renewal by the owner (Q9, 05-Q6).

    Allowed for expired (archive, «Відновити») and for active/hidden ones whose term has no more than
    ``expiry_warn_days`` left. blocked — 403, other statuses — 400. The limit ``LISTING_FREE_RENEWALS`` (0
    = no limit).
    expired -> active: a listing does not reach this status after a substantive edit (it moves to pending),
    and pending/rejected cannot be renewed at all, so renewal does not bypass moderation.
    An expired ad takes a place in the limit of active ads again. If its VIN is on another active ad by
    now, it goes
    to pending: the moderator decides which one is public (4.11, the same as for hidden -> active).
    """
    with transaction.atomic():
        lock_users(listing.owner_id)  # before the ad, see no_place_error
        fresh = LocalListing.objects.select_for_update().get(pk=listing.pk)
        if fresh.status == LocalListing.Status.BLOCKED:
            raise ListingActionError(BLOCKED_BY_MODERATOR_TEXT, 403)
        now = timezone.now()
        was_expired = fresh.status == LocalListing.Status.EXPIRED
        if was_expired:
            limit_error = active_limit_error(fresh.owner)
            if limit_error:
                raise ListingActionError(limit_error)
        elif fresh.status in (LocalListing.Status.ACTIVE, LocalListing.Status.HIDDEN):
            if not _expires_soon(fresh, now):
                raise ListingActionError(RENEW_NOT_AVAILABLE_TEXT)
        else:
            raise ListingActionError(RENEW_WRONG_STATUS_TEXT)
        limit = free_renewals_limit()
        if limit and fresh.free_renewals_used >= limit:
            raise ListingActionError(RENEWALS_EXHAUSTED_TEXT)
        fresh.expires_at = max(fresh.expires_at or now, now) + timedelta(days=expiry_days())
        fresh.expiry_warned = False
        fresh.expiry_final_warned = False
        fresh.free_renewals_used += 1
        update = ['expires_at', 'expiry_warned', 'expiry_final_warned', 'free_renewals_used']
        if was_expired:
            lock_vin(fresh.vin)
            taken = fresh.vin and active_ad_with_vin(fresh.vin, fresh.pk)
            target = LocalListing.Status.PENDING if taken else LocalListing.Status.ACTIVE
            change_status(fresh, target, Trigger.OWNER_RENEW, actor=actor, update_fields=update)
            update.append('status')
        else:
            fresh.save(update_fields=update)
        if fresh.status == LocalListing.Status.PENDING:
            notify_pending(fresh)
    listing.__dict__.update({f: getattr(fresh, f) for f in (*update, 'updated_at')})
    return listing


def soft_delete_listing(listing: LocalListing, actor=None) -> LocalListing:
    """Soft deletion by the owner (05-S5): deals, reviews, complaints, dialogs and payments remain."""
    with transaction.atomic():
        fresh = LocalListing.objects.select_for_update().get(pk=listing.pk)
        if fresh.status != LocalListing.Status.DELETED:
            change_status(fresh, LocalListing.Status.DELETED, Trigger.OWNER_DELETE, actor=actor)
    listing.status = fresh.status
    return listing


def send_back_to_moderation(
    listing: LocalListing, *, trigger: str = Trigger.CONTENT_CHANGE, actor=None, reason: str = '',
) -> bool:
    """Substantive edit of the content of a non-final listing: the status becomes pending, the moderation mark
is removed.

    ``moderated_at`` is empty ⇔ the current content is not approved; the return hidden -> active depends
    on it (05-Q7, B11).
    Returns True if the status changed. Photos in rejected are not touched: the edit sends them to
    moderation anyway.
    When the owner has no free place, a hidden ad stays hidden without the approval mark (it is moderated
    when it is
    shown again); any other one is refused with ``ListingActionError``.
    """
    if listing.status not in REMODERATED_STATUSES:
        return False
    limit_error = no_place_error(listing, actor)
    if limit_error and listing.status != LocalListing.Status.HIDDEN:
        raise ListingActionError(limit_error)
    listing.moderated_at = None
    listing.rejection_reason = ''
    if limit_error:
        listing.save(update_fields=['moderated_at', 'rejection_reason', 'updated_at'])
        return False
    change_status(
        listing, LocalListing.Status.PENDING, trigger, actor=actor, reason=reason,
        update_fields=['moderated_at', 'rejection_reason', 'updated_at'],
    )
    notify_pending(listing)
    return True


def notify_pending(listing: LocalListing) -> None:
    from .moderation_notify import PENDING, notify_moderators
    notify_moderators(PENDING, listing)


def mark_sold(
    listing: LocalListing, channel: str = '', where: SoldWhereOption | None = None, *, actor=None,
) -> LocalListing:
    """
    A confirmed deal: sold + sold_at (F6); the channel and the answer to the «Де продали?» poll (G4.3).
    Saves the ad.
"""
    if listing.sold_at is None:
        listing.sold_at = timezone.now()
    if channel:
        listing.sold_channel = channel
    update = ['sold_at', 'sold_channel']
    if where is not None:
        listing.sold_where = where
        update.append('sold_where')
    change_status(listing, LocalListing.Status.SOLD, Trigger.DEAL, actor=actor, update_fields=update)
    return listing


# ─── Blocking (G1.3) ─────────────────────────────────────────────────────────

BLOCKABLE_STATUSES = sources(Trigger.BLOCK)
MODERATE_PERM = 'local_listings.moderate_locallisting'


def _can_moderate(user) -> bool:
    return bool(user is not None and user.is_active and (user.is_superuser or user.has_perm(MODERATE_PERM)))


def block_listing(listing: LocalListing, by, reason: str, source: str, request=None) -> LocalListing:
    """Block the listing (separately from the owner's hidden), with an audit log entry in the same transaction.

    The right is checked here (``moderate_locallisting`` or superuser), so that the admin, a complaint
    (4.5b) and
    a user ban go the same way. The exception is ``source='user_ban'``: only ``users.services.block_user``
    calls it,
    where the actor's rights are already checked. The reason is mandatory (up to 500 characters).

    A block by a moderator or a complaint is a decision about the ad and closes its open complaints; a ban of
    the owner is not. On an ad blocked by a ban such a decision takes the block over, so an unban keeps it.
    """
    from audit.models import AuditAction
    from audit.services import log_action
    from reports.services import close_listing_reports

    if source not in BlockedSource.values:
        raise ValidationError('Невідоме джерело блокування.')
    if source != BlockedSource.USER_BAN and not _can_moderate(by):
        raise PermissionDenied('Немає права блокувати оголошення.')
    reason = (reason or '').strip()
    if not reason:
        raise ValidationError('Причину блокування вказати обов\'язково.')
    reason = reason[:500]
    with transaction.atomic():
        fresh = LocalListing.objects.select_for_update().get(pk=listing.pk)
        decision = source != BlockedSource.USER_BAN
        before = {'status': fresh.status}
        if fresh.status == LocalListing.Status.BLOCKED:
            changes = decision and fresh.blocked_source == BlockedSource.USER_BAN
            before['source'] = fresh.blocked_source
        elif fresh.status in BLOCKABLE_STATUSES:
            changes = True
            fresh.status_before_block = fresh.status
        else:
            raise ValidationError('Оголошення в цьому статусі не можна заблокувати.')
        if changes:
            fresh.blocked_reason = reason
            fresh.blocked_at = timezone.now()
            fresh.blocked_source = source
            change_status(
                fresh, LocalListing.Status.BLOCKED, Trigger.BLOCK, actor=by, reason=reason,
                update_fields=['status_before_block', 'blocked_reason', 'blocked_at', 'blocked_source'],
            )
            log_action(
                by, AuditAction.LISTING_BLOCK, fresh, request=request, reason=reason,
                before=before, after={'status': fresh.status, 'source': source},
            )
        if decision:
            close_listing_reports(listing, by, request, action_taken=True)
    listing.__dict__.update({
        f: getattr(fresh, f)
        for f in ('status', 'status_before_block', 'blocked_reason', 'blocked_at', 'blocked_source', 'updated_at')
    })
    return listing


def _unblock(listing: LocalListing, by, request=None, *, ban_ended: bool = False) -> LocalListing:
    from audit.models import AuditAction
    from audit.services import log_action

    with transaction.atomic():
        lock_users(listing.owner_id)  # before the ad, as a ban does: a ban being saved right now must be seen
        fresh = LocalListing.objects.select_for_update().get(pk=listing.pk)
        if fresh.status != LocalListing.Status.BLOCKED:
            return listing
        restored = fresh.status_before_block or LocalListing.Status.HIDDEN
        if restored == LocalListing.Status.ACTIVE and fresh.moderated_at is None:
            restored = LocalListing.Status.PENDING  # defense in depth: unapproved content never returns to the catalog
        if restored == LocalListing.Status.ACTIVE and fresh.expires_at is not None and fresh.expires_at <= timezone.now():
            restored = LocalListing.Status.EXPIRED  # the term ran out while it was blocked: to the archive, not to the catalog
        if restored == LocalListing.Status.ACTIVE and fresh.vin:
            lock_vin(fresh.vin)
            if active_ad_with_vin(fresh.vin, fresh.pk):
                restored = LocalListing.Status.PENDING  # another ad of this car was published meanwhile
        if restored == LocalListing.Status.ACTIVE and fresh.owner.is_banned:
            restored = LocalListing.Status.HIDDEN  # a moderator may lift the ad block, not the ban of its owner
        shown = (LocalListing.Status.ACTIVE, LocalListing.Status.PENDING)
        if ban_ended and restored in shown and (fresh.owner.deletion_scheduled_at or fresh.owner.deleted_at):
            restored = LocalListing.Status.HIDDEN  # the request to delete the account keeps the ads down
        before = {'status': fresh.status, 'source': fresh.blocked_source}
        fresh.status_before_block = ''
        fresh.blocked_reason = ''
        fresh.blocked_at = None
        fresh.blocked_source = ''
        change_status(
            fresh, restored, Trigger.UNBLOCK, actor=by,
            update_fields=['status_before_block', 'blocked_reason', 'blocked_at', 'blocked_source'],
        )
        log_action(
            by, AuditAction.LISTING_UNBLOCK, fresh, request=request,
            before=before, after={'status': fresh.status},
        )
    listing.__dict__.update({
        f: getattr(fresh, f)
        for f in ('status', 'status_before_block', 'blocked_reason', 'blocked_at', 'blocked_source', 'updated_at')
    })
    return listing


def unblock_listing(listing: LocalListing, by, request=None) -> LocalListing:
    """
    Lift the block: only a moderator/superuser (checked in the service); the status is restored from
    ``status_before_block``.
"""
    from reports.services import close_listing_reports

    if not _can_moderate(by):
        raise PermissionDenied('Немає права розблоковувати оголошення.')
    was_blocked = listing.status == LocalListing.Status.BLOCKED
    with transaction.atomic():
        _unblock(listing, by, request=request)
        if was_blocked:
            close_listing_reports(listing, by, request)  # after the ad row is locked, as everywhere
    return listing


def _lock_listings_for_ban(user_id: int, own: list[int]) -> list[int]:
    """Lock every ad a ban is going to touch, the ``own`` ones and those of open deals, in ascending pk order.

    Two people with offers to each other may be banned at once: each ban locking its own ads first would deadlock.
    """
    from deals.models import Deal

    deal_listings = Deal.objects.filter(
        Q(seller_id=user_id) | Q(buyer_id=user_id), status=Deal.Status.PROPOSED,
    ).values('listing_id')
    return list(LocalListing.objects.select_for_update().filter(
        Q(pk__in=own) | Q(pk__in=deal_listings),
    ).order_by('pk').values_list('pk', flat=True))


@transaction.atomic
def block_listings_of_user(user, by, reason: str, request=None) -> int:
    """User ban: his active and pending listings -> blocked (source=user_ban). Returns the number.

    His open deal proposals, as a seller or a buyer, are cancelled too.
    """
    from deals.services import cancel_deals_of

    # Chosen before the wait for the locks: an ad its owner hides meanwhile is blocked too, a sold one is not.
    own = list(LocalListing.objects.filter(
        owner=user, status__in=[LocalListing.Status.ACTIVE, LocalListing.Status.PENDING],
    ).values_list('pk', flat=True))
    _lock_listings_for_ban(user.pk, own)
    count = 0
    for listing in LocalListing.objects.filter(pk__in=own, status__in=BLOCKABLE_STATUSES):
        block_listing(listing, by, reason, BlockedSource.USER_BAN, request=request)
        count += 1
    cancel_deals_of(user.pk)
    return count


def unblock_listings_of_user(user, by, request=None) -> int:
    """Unban: only ``user_ban`` blocks are restored (moderator and complaint blocks stay)."""
    count = 0
    # by VIN: each ad takes its VIN lock until the unban commits, and one order for everybody avoids a deadlock
    for listing in LocalListing.objects.filter(
        owner=user, status=LocalListing.Status.BLOCKED, blocked_source=BlockedSource.USER_BAN,
    ).order_by('vin', 'pk'):
        _unblock(listing, by, request=request, ban_ended=True)
        count += 1
    return count


def _notify_owner(listing: LocalListing, *, approved: bool, reason: str = '') -> None:
    """Email + Telegram notification to the owner (the Telegram mechanism from prompt 11)."""
    user = listing.owner
    title = f'{listing.make} {listing.model} {listing.year}'

    if approved:
        subject = f'AUTOforYOU: оголошення «{title}» опубліковано'
        body = (
            f'Ваше оголошення «{title}» пройшло модерацію і опубліковано в розділі «Авто в Україні».\n'
            f'Переглянути: {_listing_url(listing)}'
        )
        tg_text = f'✅ Оголошення «{title}» опубліковано в розділі «Авто в Україні»!'
        # On the site the notice opens the ad itself: no address in the text and no name of the site in the title.
        site_title = f'Оголошення «{title}» опубліковано'
        site_text = 'Ваше оголошення пройшло модерацію і опубліковано в розділі «Авто в Україні».'
    else:
        subject = f'AUTOforYOU: оголошення «{title}» відхилено'
        body = (
            f'Ваше оголошення «{title}» відхилено.\n'
            f'Причина: {reason}\n\n'
            f'Ви можете відредагувати та надіслати повторно: {site_url("/me/local-listings")}'
        )
        tg_text = f'❌ Оголошення «{title}» відхилено.\nПричина: {reason}'
        site_title = f'Оголошення «{title}» відхилено'
        site_text = f'Причина: {reason}\nВідредагуйте оголошення й надішліть його знову.'

    # Neither raises: moderation does not depend on mail. A refusal is a legal notice, an approval can wait.
    if approved:
        deliver_or_defer_email(user, subject, body, kind='moderation_decision', listing_id=listing.pk)
    else:
        send_email(user.email, subject, body)

    # In-app notification
    try:
        from notifications.models import Notification as NotifModel
        from notifications.services import create_notification
        ntype = NotifModel.Type.LISTING_APPROVED if approved else NotifModel.Type.LISTING_REJECTED
        create_notification(user.pk, ntype, site_title, site_text[:500], f'/local/{listing.pk}')
    except Exception:
        logger.exception('in-app owner notification failed: listing=%s', listing.pk)

    # Telegram notification (the real token may be absent — send_notification is a no-op)
    try:
        from integrations.tasks import send_notification
        send_notification.delay(user.pk, tg_text, **({'group': MY_ADS, 'listing_id': listing.pk} if approved else {}))
    except Exception:
        logger.exception('telegram owner notification failed: listing=%s', listing.pk)


def _listing_url(listing: LocalListing) -> str:
    return site_url(f'/local/{listing.pk}')


# ─── Phone view log (4.5a, 05-S6) ────────────────────────────────────────────

def _mask_email(email: str) -> str:
    """
    ivan.petrenko@gmail.com -> iv…@gmail.com: enough for a moderator to recognize; the full address is in
    the admin.
"""
    local, _, domain = (email or '').partition('@')
    if not domain:
        return '…'
    return f'{local[:2]}…@{domain}'


def moderator_ids() -> list[int]:
    """
    Recipients of the moderation signals: active users with the moderate_locallisting right (by group or
    personally) and superusers.
"""
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Permission

    perm = Permission.objects.filter(codename='moderate_locallisting', content_type__app_label='local_listings').first()
    q = Q(is_superuser=True)
    if perm is not None:
        q |= Q(groups__permissions=perm) | Q(user_permissions=perm)
    return list(
        get_user_model().objects.filter(q, is_active=True, deleted_at__isnull=True)
        .values_list('pk', flat=True).distinct()
    )


def record_contact_view(listing: LocalListing, *, user=None, ip_hash: str = '') -> None:
    """Record a view and check the anomaly threshold. User: a repeat of the same listing within an hour — not
recorded.

    Guest: recorded for each view (is_guest=True, only the IP hash). The number, user agent and IP are not
    written.
    """
    from datetime import timedelta

    from django.conf import settings

    from .models import ContactView

    now = timezone.now()
    if user is not None:
        if ContactView.objects.filter(user=user, listing=listing, created_at__gte=now - timedelta(hours=1)).exists():
            return
        ContactView.objects.create(user=user, listing=listing, created_at=now)
        if user.pk != listing.owner_id:  # the owner's own looks do not count, as with views
            record_listing_event(listing.pk, 'phone_reveal')
        scope = {'user': user}
    else:
        ContactView.objects.create(is_guest=True, ip_hash=ip_hash, listing=listing, created_at=now)
        record_listing_event(listing.pk, 'phone_reveal')
        scope = {'ip_hash': ip_hash, 'is_guest': True}

    threshold = settings.CONTACT_VIEW_ALERT_THRESHOLD
    distinct = (
        ContactView.objects.filter(created_at__gte=now - timedelta(days=1), **scope)
        .values('listing_id').distinct().count()
    )
    if threshold > 0 and distinct >= threshold:
        alert_contact_anomaly(user=user, ip_hash=ip_hash, count=distinct)


def alert_contact_anomaly(*, user, ip_hash: str, count: int, link: str = '') -> None:
    """One in-app notification to moderators per day per user/hash (cache.add — an atomic mark)."""
    from django.core.cache import cache

    from notifications.services import notify

    if user is not None:
        mark = f'contact_anomaly:user:{user.pk}'
        who = f'Користувач #{user.pk} ({_mask_email(user.email)})'
        link = link or f'/admin/local_listings/contactview/?user__id__exact={user.pk}'
    else:
        mark = f'contact_anomaly:ip:{ip_hash}'
        who = f'Гість (хеш {ip_hash[:8]}…)'
        link = f'/admin/local_listings/contactview/?q={ip_hash[:8]}'
    if not cache.add(mark, 1, timeout=86400):
        return
    for moderator_id in moderator_ids():
        notify(moderator_id, 'contact_anomaly', {'who': who, 'count': count}, link, telegram=False)


# ─── Price history (8.6, D5.1) ───────────────────────────────────────────────

def record_price_change(listing: LocalListing) -> bool:
    """Record the price if it differs from the last record (comparison of Decimal and currency). True — recorded.

    On an active ad (a moderator's edit in the admin) the price is visible at once, so it is published here.
    """
    last = ListingPriceHistory.objects.filter(listing=listing).order_by('-changed_at', '-pk').first()
    price = Decimal(str(listing.price))
    changed = last is None or (last.price, last.currency) != (price, listing.currency)
    if changed:
        ListingPriceHistory.objects.create(listing=listing, price=price, currency=listing.currency)
    if listing.status == LocalListing.Status.ACTIVE:
        publish_price(listing)
    return changed


def published_ads(queryset=None):
    """The ads anybody sees: active and not past the term. Narrows `queryset` when one is given."""
    ads = LocalListing.objects if queryset is None else queryset
    # 05-Q13: the term may end before the nightly expire_listings; no term (a staff insert) stays in the catalogue
    return ads.filter(status=LocalListing.Status.ACTIVE).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()),
    )


def is_published(listing: LocalListing) -> bool:
    """The rule of `published_ads` for an ad already loaded."""
    return listing.status == LocalListing.Status.ACTIVE and (
        listing.expires_at is None or listing.expires_at > timezone.now())


def public_prices():
    """9.7: price rows visitors have seen, newest first."""
    return ListingPriceHistory.objects.filter(published_at__isnull=False).order_by('-published_at', '-pk')


def public_price_rows(listing: LocalListing) -> list:
    """public_prices() of one ad; querysets of the views prefetch them into `public_prices`."""
    rows = getattr(listing, 'public_prices', None)
    return list(public_prices().filter(listing=listing)) if rows is None else rows


def publish_price(listing: LocalListing, at=None) -> None:
    """Mark the current price of the ad as public. The same price as the last public one changes nothing."""
    price, at = Decimal(str(listing.price)), at or timezone.now()
    last = public_prices().filter(listing=listing).first()
    if last is not None and (last.price, last.currency) == (price, listing.currency):
        return
    row = ListingPriceHistory.objects.filter(listing=listing).order_by('-changed_at', '-pk').first()
    if row is None or row.published_at or (row.price, row.currency) != (price, listing.currency):
        row = ListingPriceHistory(listing=listing, price=price, currency=listing.currency)
    row.published_at = at
    row.save()
    if last is not None:
        transaction.on_commit(lambda: _queue_price_drop(listing.pk), robust=True)


def _queue_price_drop(listing_id: int) -> None:
    from favorites.tasks import notify_price_drop

    notify_price_drop.delay(listing_id)


def is_price_reduced(listing: LocalListing, history: list, now=None) -> bool:
    """9.7: may the ad be shown as "price reduced"; `history` is public_price_rows() of the ad.

    Only a recent cut below every price the ad has been published with counts, so raising a price and taking it back
    is not a discount. LOCAL_LISTING_PRICE_DROP_MIN_PERCENT is measured from the lowest of those prices.
    Prices in different currencies are not compared: the exchange rate is not the seller's cut.
    """
    days = int(settings.LOCAL_LISTING_PRICE_DROP_DAYS)
    if listing.status != LocalListing.Status.ACTIVE or len(history) < 2:
        return False
    last, earlier = history[0], history[1:]
    if (last.price, last.currency) != (listing.price, listing.currency):
        return False  # the price was written around record_price_change: the history cannot vouch for it
    if (now or timezone.now()) - last.published_at > timedelta(days=days):
        return False
    if any(row.currency != last.currency or row.price <= last.price for row in earlier):
        return False
    lowest = min(row.price for row in earlier)
    return (lowest - last.price) * 100 >= lowest * int(settings.LOCAL_LISTING_PRICE_DROP_MIN_PERCENT)


# 10.30: photos of closed listings. The /media/local_listings/... link works by UUID without authorization,
# so the files of rejected and sold listings must not stay forever. We do not touch hidden/expired: the
# owner can bring them back.
PURGE_PHOTO_STATUSES = (LocalListing.Status.REJECTED, LocalListing.Status.SOLD)


def photo_purge_days() -> int:
    from django.conf import settings
    return max(1, int(settings.LOCAL_LISTING_PHOTO_PURGE_DAYS))


def _closed_long_enough(now=None):
    from datetime import timedelta
    border = (now or timezone.now()) - timedelta(days=photo_purge_days())
    return LocalListing.objects.filter(status__in=PURGE_PHOTO_STATUSES, updated_at__lte=border)


def listings_due_for_photo_purge(now=None):
    """Rejected/sold listings closed (updated_at) no later than N days ago that still have photos."""
    return _closed_long_enough(now).filter(images__isnull=False).distinct()


def purge_listing_photos(listing: LocalListing) -> int:
    """Delete the listing's photos (records; the files and thumbnails go by the post_delete signal after the
commit).

    Only for listings that are still due at the moment of deletion: otherwise 0. Idempotent. Returns the number
    of deleted photos.
    """
    count = 0
    with transaction.atomic():
        # The selection may be stale by now: the owner may have resubmitted the ad or added a photo. The row lock
        # is the one photo uploads queue on.
        due = _closed_long_enough().select_for_update().filter(pk=listing.pk).first()
        if due is None:
            return 0
        for image in due.images.all():
            image.delete()
            count += 1
    return count
