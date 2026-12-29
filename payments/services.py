"""Payment services (task 1.15): LiqPay URLs only from SITE_URL and a single application of the payment
effect."""
import logging
import time
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

import httpx
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from core.links import site_url
from local_listings.models import LocalListing, PromotionTariff
from local_listings.status import Trigger, change_status

from .fiscal import get_fiscal_provider
from .models import HELD_STATUSES, PAID_OTHERWISE, Payment
from .providers import get_payment_provider

logger = logging.getLogger(__name__)

CALLBACK_PATH = '/api/v1/payments/liqpay/callback/'
RESULT_PATH = '/me/local-listings'


def build_liqpay_urls(order_id: str) -> dict:
    """`server_url` and `result_url` for checkout. Only from settings.SITE_URL, client values are not accepted
(F5).

    `result_url` leads to the cabinet with `?payment=<order_id>`, where the payment status notice is shown
    (4.1).
    """
    base = site_url()
    query = urlencode({'payment': order_id})
    return {'server_url': f'{base}{CALLBACK_PATH}', 'result_url': f'{base}{RESULT_PATH}?{query}'}


def legacy_price_for(purpose: str):
    """Server price (amount, currency) for the purpose of the old checkout, or None.

    There are no prices now (Q13/Q14: listing_unlock and listing_vip are not needed),
    so any purpose is rejected with 400.
    A price, when it appears, is taken from the DB (tariffs in the admin), not from a constant.
    """
    return None


class PricesNotConfirmed(Exception):
    """Live payment (LIQPAY_SANDBOX=false) for a tariff whose price the owner has not confirmed (N-20a)."""


PRICES_NOT_CONFIRMED_DETAIL = 'Ціни ще не підтверджено'


def ensure_tariff_payable(tariff, confirmed: bool | None = None) -> None:
    """Raise PricesNotConfirmed when a live payment is attempted on a demo price. Sandbox accepts any tariff.

    `confirmed` is the value frozen in an order; without it the live flag of the tariff counts.
    """
    # The real provider mode decides, not the bare LIQPAY_SANDBOX flag (LIQPAY_MODE=real overrides it).
    if tariff is None or get_payment_provider().is_sandbox:
        return
    if not (tariff.is_confirmed if confirmed is None else confirmed):
        raise PricesNotConfirmed(tariff.code)


class PromotionNotAvailable(Exception):
    """The ad stopped being active between the check in the view and the lock (sold, hidden or blocked)."""


class PaymentHeld(Exception):
    """LiqPay already holds the money for the same service of this ad: a second order would charge the client twice."""


PAYMENT_HELD_DETAIL = 'Гроші за цю послугу вже отримано, LiqPay завершує перевірку. Повторно платити не потрібно.'


# A repeated click within this time continues the same order, so LiqPay itself refuses to charge it twice.
PENDING_CHECKOUT_REUSE = timedelta(hours=1)


def start_promotion_checkout(user, listing, tariff) -> tuple[Payment, dict]:
    """Return the payment for promoting an ad and the LiqPay form. The caller has checked the rights and the tariff.

    A recent unpaid order for the same ad, tariff and price is continued instead of creating a second one. The ad row
    is locked, so that two parallel clicks do not create two orders. Raises PromotionNotAvailable, PaymentHeld.
    """
    from local_listings.services import published_ads

    with transaction.atomic():
        LocalListing.objects.select_for_update(of=('self',)).get(pk=listing.pk)
        if not published_ads().filter(pk=listing.pk).exists():  # the service would not switch on after the payment
            raise PromotionNotAvailable
        if Payment.objects.held().filter(local_listing=listing, tariff_type=tariff.type).exists():
            raise PaymentHeld
        order = dict(
            user=user, local_listing=listing, tariff=tariff, amount=tariff.price, currency=tariff.currency,
            purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE, status=Payment.Status.PENDING,
            tariff_type=tariff.type, tariff_duration_days=tariff.duration_days, tariff_confirmed=tariff.is_confirmed,
        )
        payment = Payment.objects.filter(
            **order, created_at__gt=timezone.now() - PENDING_CHECKOUT_REUSE).order_by('-created_at').first()
        if payment is None:
            payment = Payment.objects.create(
                **order,
                order_id=f'promo-{listing.pk}-{tariff.code}-{uuid.uuid4().hex[:8]}',
                description=f'{tariff.name}: {listing.make} {listing.model} {listing.year}',
            )
    checkout = get_payment_provider().create_checkout(
        order_id=payment.order_id, amount=str(payment.amount), currency=payment.currency,
        description=payment.description, **build_liqpay_urls(payment.order_id),  # F5: URLs only from SITE_URL
    )
    return payment, checkout


def unconfirmed_tariffs() -> list[str]:
    """Codes of active, not yet expired tariffs whose price is not confirmed. Read-only (for launch_check)."""
    today = timezone.localdate()
    return list(PromotionTariff.objects.filter(active=True, is_confirmed=False)
                .exclude(valid_to__lt=today).order_by('code').values_list('code', flat=True))


def overlapping_tariffs() -> list[str]:
    """'code / code' of active, not yet expired tariffs of one service with overlapping periods (for launch_check).

    The admin refuses such a period, but rows saved before that check can still be in the database.
    """
    today = timezone.localdate()
    current = PromotionTariff.objects.filter(active=True).exclude(valid_to__lt=today)
    return [f'{tariff.code} / {other.code}'
            for tariff in current.order_by('code')
            for other in (tariff.overlapping() & current).filter(code__gt=tariff.code).order_by('code')]


def unlock_listing_for_payment(payment) -> bool:
    """Move the Listing to in_stock after payment. Owner-payer only and only from `in_transit` (F2).

    The previous status is stored in `payment.effect_snapshot` (the caller persists it).
    """
    if not payment.listing_id or payment.status != Payment.Status.COMPLETED:
        return False
    from listings.models import Listing

    # lock order: Payment (held by the caller), then the Listing
    listing = Listing.objects.select_for_update(of=('self',)).get(pk=payment.listing_id)
    if payment.user_id is None or listing.seller_id != payment.user_id:
        return False
    if listing.status != 'in_transit':
        return False
    snapshot = dict(payment.effect_snapshot or {})
    snapshot['listing_status'] = listing.status
    payment.effect_snapshot = snapshot
    listing.status = 'in_stock'
    listing.save(update_fields=['status'])
    return True


def _parse_dt(value):
    return parse_datetime(value) if value else None


def _taken_before(payment, tariff_type: str) -> timedelta:
    """Days that refunds have taken since this order from the orders before it: its own days began that much earlier."""
    refunded = Payment.objects.filter(
        local_listing_id=payment.local_listing_id, purpose=payment.purpose,
        applied_at__lte=payment.applied_at, reverted_at__gt=payment.applied_at,
    ).exclude(pk=payment.pk).select_related('tariff')
    return timedelta(seconds=sum(
        (order.effect_snapshot or {}).get('taken_seconds', 0)
        for order in refunded if order.tariff and order.bought_terms()[0] == tariff_type
    ))


def _unused(applied_at, previous_end, days: int, now) -> timedelta:
    """What is left of the days this order bought; they began when the days bought before had ended."""
    start = max(applied_at, previous_end or applied_at)
    return max(start + timedelta(days=days) - max(start, now), timedelta(0))


def _take_unused(payment, tariff_type: str, end_before, days: int, now) -> timedelta:
    """The unused days of this order, noted on the payment: later refunds count them (`_taken_before`)."""
    end = _parse_dt(end_before)
    left = _unused(payment.applied_at, end and end - _taken_before(payment, tariff_type), days, now)
    payment.effect_snapshot = {**(payment.effect_snapshot or {}), 'taken_seconds': left.total_seconds()}
    return left


# Effect of each tariff type on an ad. `apply` writes what was there into `snapshot`; `revert` reads it from the
# payment and takes back only what this order added. The caller holds the locks of the payment and of the ad.

def _apply_top(listing, snapshot: dict, days: int, now) -> None:
    snapshot['promoted_until'] = listing.promoted_until.isoformat() if listing.promoted_until else None
    base = max(listing.promoted_until or now, now)
    listing.promoted_until = base + timedelta(days=days)
    listing.save(update_fields=['promoted_until'])


def _revert_top(listing, payment, days: int, now) -> None:
    """promoted_until -= the unused days, not earlier than now."""
    if listing.promoted_until is None:
        return
    end_before = (payment.effect_snapshot or {}).get('promoted_until')
    left = _take_unused(payment, PromotionTariff.TariffType.TOP, end_before, days, now)
    if left:
        listing.promoted_until = max(listing.promoted_until - left, now)
    listing.save(update_fields=['promoted_until'])


def _apply_renew(listing, snapshot: dict, days: int, now) -> None:
    snapshot['expires_at'] = listing.expires_at.isoformat() if listing.expires_at else None
    base = max(listing.expires_at or now, now)
    listing.expires_at = base + timedelta(days=days)
    listing.expiry_warned = False
    listing.expiry_final_warned = False
    update = ['expires_at', 'expiry_warned', 'expiry_final_warned']
    target = listing.status
    # B1: expired -> active only for an approved ad that was not edited after moderation (an edit gives pending
    # and moderated_at=None); for the others only the term is extended
    if listing.status == LocalListing.Status.EXPIRED and listing.moderated_at is not None:
        target = LocalListing.Status.ACTIVE
    change_status(listing, target, Trigger.PAYMENT_RENEW, update_fields=update)


def _revert_renew(listing, payment, days: int, now) -> None:
    """expires_at -= the unused days; an active ad whose term is then over becomes expired."""
    if listing.expires_at is None:
        return
    end_before = (payment.effect_snapshot or {}).get('expires_at')
    listing.expires_at -= _take_unused(payment, PromotionTariff.TariffType.RENEW, end_before, days, now)
    target = listing.status
    if listing.expires_at <= now and listing.status == LocalListing.Status.ACTIVE:
        target = LocalListing.Status.EXPIRED
    change_status(listing, target, Trigger.PAYMENT_REVERT, update_fields=['expires_at'])


def _apply_bump(listing, snapshot: dict, days: int, now) -> None:
    snapshot['bumped_at'] = listing.bumped_at.isoformat() if listing.bumped_at else None
    listing.bumped_at = now
    listing.save(update_fields=['bumped_at'])
    snapshot['bumped_at_applied'] = now.isoformat()


def _revert_bump(listing, payment, days: int, now) -> None:
    """Restore bumped_at, only if nobody has bumped the ad again since this payment."""
    snapshot = payment.effect_snapshot or {}
    if 'bumped_at' in snapshot and listing.bumped_at == _parse_dt(snapshot.get('bumped_at_applied')):
        listing.bumped_at = _parse_dt(snapshot['bumped_at'])
        listing.save(update_fields=['bumped_at'])


TARIFF_EFFECTS = {
    PromotionTariff.TariffType.TOP: (_apply_top, _revert_top),
    PromotionTariff.TariffType.RENEW: (_apply_renew, _revert_renew),
    PromotionTariff.TariffType.BUMP: (_apply_bump, _revert_bump),
}


def _promote_targets_present(payment) -> bool:
    """For a view payment there is both an ad and a tariff. Not promote - True. Checked before any data
changes."""
    if payment.purpose != payment.Purpose.LOCAL_LISTING_PROMOTE:
        return True
    if not payment.local_listing or not payment.tariff:
        logger.error('Payment %s (%s): the ad or the tariff was deleted before the effect was applied, manual handling is needed',
                     payment.pk, payment.order_id)
        return False
    return True


def _apply_local_listing_promote(payment):
    """Apply the tariff effect after a successful promotion payment. False - not applied (manual handling is
needed)."""
    if payment.purpose != payment.Purpose.LOCAL_LISTING_PROMOTE:
        return True
    if not _promote_targets_present(payment):
        return False

    from users.new_account import lock_users

    # lock order: Payment (held by the caller), the owner (a ban being saved right now must be seen), LocalListing
    lock_users(payment.local_listing.owner_id)
    listing = LocalListing.objects.select_for_update(of=('self',)).get(pk=payment.local_listing_id)
    tariff_type, days = payment.bought_terms()
    now = timezone.now()

    # 05-Q5 / B1: the status is checked at the moment of application. The ad could have been hidden, sold,
    # blocked or deleted after the payment: the effect is not applied, the payment stays COMPLETED
    # without applied_at for manual review.
    renew = tariff_type == PromotionTariff.TariffType.RENEW
    applicable = (
        {LocalListing.Status.ACTIVE, LocalListing.Status.EXPIRED} if renew
        else {LocalListing.Status.ACTIVE}
    )
    if not renew and listing.expires_at is not None and listing.expires_at <= now:
        applicable = set()  # an expired ad is not promoted, even while cron has not yet moved it to expired
    if listing.status not in applicable:
        logger.warning('Payment %s (%s): tariff %s not applied, ad %s is in status %s, manual handling is needed',
                       payment.pk, payment.order_id, payment.tariff.code, listing.pk, listing.status)
        return False
    if listing.status == LocalListing.Status.EXPIRED and listing.owner.is_banned:
        logger.warning('Payment %s (%s): renewal of ad %s is not applied, its owner is banned; manual handling needed',
                       payment.pk, payment.order_id, listing.pk)
        return False

    snapshot = dict(payment.effect_snapshot or {})
    if effect := TARIFF_EFFECTS.get(tariff_type):
        apply, _ = effect
        apply(listing, snapshot, days, now)

    payment.effect_snapshot = snapshot
    logger.info('Tariff %s applied to listing %s', payment.tariff.code, listing.pk)
    return True


@transaction.atomic
def apply_payment_effect(payment) -> bool:
    """Apply the effect of a paid payment exactly once (F3).

    The payment row is locked with `select_for_update`; a repeated call sees `applied_at` and does nothing.
    Returns True if the effect was applied now.
    """
    # of=('self',): in PostgreSQL FOR UPDATE cannot be applied to the nullable side of a LEFT JOIN
    # (listing/local_listing/tariff), so only the payment row is locked; related objects are fetched
    # in the same query without a lock.
    locked = Payment.objects.select_for_update(of=('self',)).select_related(
        'listing', 'local_listing', 'tariff').get(pk=payment.pk)
    if locked.status != Payment.Status.COMPLETED or locked.applied_at is not None:
        return False
    # Check BEFORE unlock_listing: on False nothing is changed.
    if not _promote_targets_present(locked):
        return False  # applied_at is not set: the payment shows in the admin as COMPLETED without applied_at
    if locked.purpose == Payment.Purpose.LOCAL_LISTING_PROMOTE:
        try:
            ensure_tariff_payable(locked.tariff, locked.tariff_confirmed)
        except PricesNotConfirmed:
            # The order was made on an unconfirmed price: keep COMPLETED, no effect, note for manual review.
            logger.warning('Payment %s: tariff price not confirmed, effect not applied, manual review needed',
                           locked.pk)
            raw = dict(locked.liqpay_raw) if isinstance(locked.liqpay_raw, dict) else {}
            raw['afy_note'] = 'prices_not_confirmed'
            locked.liqpay_raw = raw
            locked.save(update_fields=['liqpay_raw', 'updated_at'])
            payment.liqpay_raw = raw
            return False
    locked.unlock_listing()
    if not _apply_local_listing_promote(locked):
        return False  # applied_at is not set: the payment shows in the admin as COMPLETED without applied_at
    locked.applied_at = timezone.now()
    locked.save(update_fields=['applied_at', 'effect_snapshot', 'updated_at'])
    payment.applied_at = locked.applied_at
    payment.effect_snapshot = locked.effect_snapshot
    _notify_fiscal(locked)
    return True


def _notify_fiscal(payment) -> None:
    """Fiscalization hook, called once after the effect is applied. A provider failure must not undo the effect."""
    def _call():
        try:
            get_fiscal_provider().on_payment_applied(payment)
        except Exception:
            logger.exception('Fiscalization provider failed for payment %s', payment.pk)

    transaction.on_commit(_call)


@transaction.atomic
def mark_refunded(payment) -> bool:
    """The owner gave the money back by hand: the order becomes REVERSED and its service, if it was on, is taken back.

    False when there is nothing to give back (not paid, or already refunded).
    """
    locked = Payment.objects.select_for_update(of=('self',)).get(pk=payment.pk)
    if locked.status != Payment.Status.COMPLETED and not locked.is_not_applied:
        return False
    locked.status = Payment.Status.REVERSED
    locked.save(update_fields=['status', 'updated_at'])
    revert_payment_effect(locked)
    return True


@transaction.atomic
def revert_payment_effect(payment) -> bool:
    """Roll back the effect of a refunded (reversed) payment, once (`reverted_at`), only if it was applied.

    Only the unused days of this order are taken: a newer order keeps its own.
    TOP: promoted_until -= unused days (not earlier than now); RENEW: expires_at -= unused days, an active
    listing in the past becomes expired; BUMP: bumped_at restored from the snapshot; legacy unlock: the Listing
    status restored from the snapshot (only if it is still in_stock).
    """
    locked = Payment.objects.select_for_update(of=('self',)).select_related(
        'listing', 'local_listing', 'tariff').get(pk=payment.pk)
    if locked.applied_at is None or locked.reverted_at is not None:
        return False
    snapshot = locked.effect_snapshot or {}
    now = timezone.now()

    if locked.listing_id and snapshot.get('listing_status'):
        from listings.models import Listing

        listing = Listing.objects.select_for_update(of=('self',)).get(pk=locked.listing_id)
        if listing.status == 'in_stock':
            listing.status = snapshot['listing_status']
            listing.save(update_fields=['status'])

    if locked.purpose == Payment.Purpose.LOCAL_LISTING_PROMOTE and locked.local_listing and locked.tariff:
        local = LocalListing.objects.select_for_update(of=('self',)).get(pk=locked.local_listing_id)
        tariff_type, days = locked.bought_terms()
        if effect := TARIFF_EFFECTS.get(tariff_type):
            _, revert = effect
            revert(local, locked, days, now)

    locked.reverted_at = now
    locked.save(update_fields=['reverted_at', 'effect_snapshot', 'updated_at'])
    payment.reverted_at = now
    logger.info('Payment %s effect reverted', locked.pk)
    return True


def _callback_matches(payment, decoded) -> bool:
    """F4: action, currency and amount from the signed callback match the Payment."""
    if decoded.get('action') != 'pay' or decoded.get('currency') != payment.currency:
        return False
    try:
        return Decimal(str(decoded.get('amount'))) == payment.amount
    except InvalidOperation:
        return False


def apply_provider_answer(provider, payment, decoded) -> str:
    """Move a payment by what LiqPay says about it (callback or a status request) and return the new status.

    The caller holds the row lock and has checked where the answer came from.
    """
    S = Payment.Status
    liqpay_status = str(decoded.get('status', ''))
    new_status = provider.map_status(liqpay_status)

    # F3: COMPLETED is a final status (only a refund is allowed), REVERSED is final.
    # Rolling back the effect on a refund - task 4.1.
    if payment.status == S.REVERSED or (payment.status == S.COMPLETED and new_status != S.REVERSED):
        logger.info('LiqPay callback: payment %s is already %s, status %s ignored',
                    payment.pk, payment.status, new_status)
        return payment.status

    if new_status == S.REVERSED:
        # Refund (including one that came before the payment itself: a late success will not unlock the
        # service). Per the LiqPay docs (callback): status=reversed ("Платіж повернений"), action stays
        # the type of the original operation (pay), amount may differ from the order sum on a partial
        # refund; the refund sum is in refund_amount. So action/amount are not checked here, and COMPLETED
        # is not moved to FAILED; only the currency is checked and the journal is kept.
        if decoded.get('currency') != payment.currency:
            logger.warning('LiqPay callback: refund of payment %s - currency does not match, ignored', payment.pk)
            return payment.status
        logger.error('LiqPay: refund of payment %s: amount=%s refund_amount=%s (paid %s %s), the effect is rolled back',
                       payment.pk, decoded.get('amount'), decoded.get('refund_amount'),
                       payment.amount, payment.currency)
        raw = dict(decoded)
        try:
            refund = Decimal(str(decoded.get('refund_amount')))
        except InvalidOperation:
            refund = None
        if refund is not None and refund < payment.amount:
            # the effect is still reverted in full (spec), but the partial refund needs a human look
            logger.warning('LiqPay callback: partial refund of payment %s (%s of %s), effect fully reverted',
                           payment.pk, refund, payment.amount)
            raw['afy_note'] = 'partial_refund'
        payment.liqpay_status = liqpay_status
        payment.liqpay_raw = raw
        payment.status = S.REVERSED
        payment.save(update_fields=['status', 'liqpay_status', 'liqpay_raw', 'updated_at'])
        revert_payment_effect(payment)  # once (reverted_at), only if the effect was applied
        return payment.status

    # Money taken for another sum is forgotten only when it is given back or the right sum comes.
    if payment.is_not_applied and new_status != S.COMPLETED:
        return payment.status
    # An unfinished attempt says nothing new about a closed order, unless LiqPay already holds the money of a new one.
    # Nor does a late one about an order whose money is held.
    unfinished = new_status == S.PENDING and liqpay_status not in HELD_STATUSES
    if unfinished and (payment.status == S.FAILED or payment.is_held):
        return payment.status

    if not _callback_matches(payment, decoded):
        logger.warning('LiqPay callback: payment %s - action/amount/currency do not match the order', payment.pk)
        reported = payment.is_not_applied
        money_taken = new_status == S.COMPLETED or liqpay_status in HELD_STATUSES
        payment.liqpay_raw = {**decoded, 'afy_note': PAID_OTHERWISE} if money_taken else decoded
        payment.liqpay_status = liqpay_status
        payment.status = S.FAILED
        payment.save(update_fields=['status', 'liqpay_status', 'liqpay_raw', 'updated_at'])
        if payment.is_not_applied and not reported:
            _alert_not_applied(payment.pk)
        return payment.status

    payment.liqpay_status = liqpay_status
    payment.liqpay_payment_id = str(decoded.get('payment_id', ''))
    payment.liqpay_raw = decoded
    payment.status = new_status
    payment.save(update_fields=['status', 'liqpay_status', 'liqpay_payment_id', 'liqpay_raw', 'updated_at'])

    if payment.status == S.COMPLETED:
        if apply_payment_effect(payment):
            logger.info('LiqPay: payment %s completed', payment.pk)
        else:
            _alert_not_applied(payment.pk)

    return payment.status


def _alert_not_applied(payment_id: int) -> None:
    from .tasks import alert_not_applied  # tasks.py imports this module

    transaction.on_commit(lambda: alert_not_applied.delay(payment_id), robust=True)


# A checkout page may still be open in the payer's tab, so a fresh order is not asked about.
STATUS_CHECK_AFTER = timedelta(minutes=15)
STATUS_CHECK_BATCH = 50
STATUS_CHECK_SECONDS = 60  # one run, well inside the time limit of a Celery task
# LiqPay does not know the order after this time: nobody has started paying it.
UNPAID_AFTER = timedelta(hours=24)
# An order LiqPay keeps unfinished for longer than that is asked about less often.
OLD_ORDER_RECHECK = timedelta(hours=6)
# The payer may try another card on the same page of LiqPay, so a declined order is asked about for some days more.
FAILED_RECHECK_FOR = timedelta(days=3)
NOT_PAID = 'not_paid'  # our own `liqpay_status`, not one of LiqPay
# LiqPay said the money was not taken. Any other failure (another amount or currency) needs a look by hand.
REPEATABLE_STATUSES = {'failure', 'error', NOT_PAID}


def check_pending_payments() -> dict:
    """Ask LiqPay about orders whose callback never came (9.17). A late callback still completes a closed order."""
    provider = get_payment_provider()
    if not provider.is_configured():
        return {'skipped': 'not_configured'}
    result = {'checked': 0, 'changed': 0}
    now = timezone.now()
    pending = Q(status=Payment.Status.PENDING, updated_at__lt=now - STATUS_CHECK_AFTER) & (
        Q(created_at__gt=now - UNPAID_AFTER) | Q(updated_at__lt=now - OLD_ORDER_RECHECK))
    declined = Q(status=Payment.Status.FAILED, liqpay_status__in=REPEATABLE_STATUSES,
                 created_at__gt=now - FAILED_RECHECK_FOR, updated_at__lt=now - OLD_ORDER_RECHECK)
    orders = Payment.objects.filter(pending | declined).order_by('updated_at')[:STATUS_CHECK_BATCH]
    stop_at = time.monotonic() + STATUS_CHECK_SECONDS
    for payment in orders:
        if time.monotonic() > stop_at:
            break
        # Moved to the end of the queue before anything can fail: one bad order must not block the others.
        Payment.objects.filter(pk=payment.pk, status=payment.status).update(updated_at=timezone.now())
        try:
            answer = provider.fetch_status(payment.order_id)
            result['checked'] += 1
            result['changed'] += _settle(provider, payment.pk, answer)
        except httpx.TransportError as exc:
            logger.warning('LiqPay is unreachable: %s', type(exc).__name__)
            break
        except StatusRequestRefused as exc:
            logger.error('LiqPay status request for payment %s refused: %s', payment.pk, exc)
            break
        except Exception:
            logger.exception('Status check of payment %s failed', payment.pk)
    return result


class StatusRequestRefused(Exception):
    """LiqPay did not answer about the order (keys, access): says nothing about the money, the same for every order."""


@transaction.atomic
def _settle(provider, payment_id: int, answer: dict) -> bool:
    """Apply one status answer. False when the order stays as it was or a callback has settled it meanwhile."""
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    before = payment.status
    if before not in (Payment.Status.PENDING, Payment.Status.FAILED):
        return False
    if answer.get('err_code') == 'payment_not_found':
        if before == Payment.Status.PENDING and payment.created_at < timezone.now() - UNPAID_AFTER:
            payment.status = Payment.Status.FAILED
            payment.liqpay_status = NOT_PAID
            payment.save(update_fields=['status', 'liqpay_status', 'updated_at'])
    elif answer.get('order_id') == payment.order_id:
        apply_provider_answer(provider, payment, answer)
    else:
        raise StatusRequestRefused(answer.get('err_code'))
    return payment.status != before
