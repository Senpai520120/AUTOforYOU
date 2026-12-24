"""Сервисы платежей (задача 1.15): URL для LiqPay только из SITE_URL и однократное применение эффекта оплаты."""
import logging
import uuid
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .fiscal import get_fiscal_provider
from .models import Payment
from .providers import get_payment_provider

logger = logging.getLogger(__name__)

CALLBACK_PATH = '/api/v1/payments/liqpay/callback/'
RESULT_PATH = '/me/local-listings'


def build_liqpay_urls(order_id: str) -> dict:
    """`server_url` и `result_url` для checkout. Только из settings.SITE_URL, значения клиента не принимаются (F5).

    `result_url` leads to the cabinet with `?payment=<order_id>`, where the payment status notice is shown (4.1).
    """
    base = str(getattr(settings, 'SITE_URL', '') or '').rstrip('/')
    query = urlencode({'payment': order_id})
    return {'server_url': f'{base}{CALLBACK_PATH}', 'result_url': f'{base}{RESULT_PATH}?{query}'}


def legacy_price_for(purpose: str):
    """Серверна ціна (amount, currency) для purpose старого checkout, або None.

    Зараз цін немає (Q13/Q14: listing_unlock і listing_vip не потрібні), тому будь-який purpose відхиляється 400.
    Ціна, коли з'явиться, береться з БД (тарифи в адмінці), а не з константи.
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


# A repeated click within this time continues the same order, so LiqPay itself refuses to charge it twice.
PENDING_CHECKOUT_REUSE = timedelta(hours=1)


def start_promotion_checkout(user, listing, tariff) -> tuple[Payment, dict]:
    """Return the payment for promoting an ad and the LiqPay form. The caller has checked the rights and the tariff.

    A recent unpaid order for the same ad, tariff and price is continued instead of creating a second one. The ad row
    is locked, so that two parallel clicks do not create two orders. Raises PromotionNotAvailable.
    """
    from local_listings.models import LocalListing

    with transaction.atomic():
        locked = LocalListing.objects.select_for_update(of=('self',)).get(pk=listing.pk)
        if locked.status != LocalListing.Status.ACTIVE:
            raise PromotionNotAvailable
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
    from local_listings.models import PromotionTariff

    today = timezone.localdate()
    return list(PromotionTariff.objects.filter(active=True, is_confirmed=False)
                .exclude(valid_to__lt=today).order_by('code').values_list('code', flat=True))


def overlapping_tariffs() -> list[str]:
    """'code / code' of active, not yet expired tariffs of one service with overlapping periods (for launch_check).

    The admin refuses such a period, but rows saved before that check can still be in the database.
    """
    from local_listings.models import PromotionTariff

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


def _promote_targets_present(payment) -> bool:
    """Для оплаты просмотра есть и объявление, и тариф. Не promote - True. Проверка до любых изменений данных."""
    if payment.purpose != payment.Purpose.LOCAL_LISTING_PROMOTE:
        return True
    if not payment.local_listing or not payment.tariff:
        logger.error('Payment %s (%s): объявление или тариф удалены до применения эффекта, нужна ручная обработка',
                     payment.pk, payment.order_id)
        return False
    return True


def _apply_local_listing_promote(payment):
    """Застосувати ефект тарифу після успішної оплати просування. False - не застосовано (потрібна ручна обробка)."""
    if payment.purpose != payment.Purpose.LOCAL_LISTING_PROMOTE:
        return True
    if not _promote_targets_present(payment):
        return False

    from local_listings.models import LocalListing, PromotionTariff
    from local_listings.status import Trigger, change_status
    from users.new_account import lock_users

    # lock order: Payment (held by the caller), the owner (a ban being saved right now must be seen), LocalListing
    lock_users(payment.local_listing.owner_id)
    listing = LocalListing.objects.select_for_update(of=('self',)).get(pk=payment.local_listing_id)
    tariff_type, days = payment.bought_terms()
    now = timezone.now()

    # 05-Q5 / B1: статус проверяется на момент применения. Объявление могли скрыть, продать, заблокировать или удалить
    # после оплаты: эффект не применяется, платёж остаётся COMPLETED без applied_at для ручного разбора.
    renew = tariff_type == PromotionTariff.TariffType.RENEW
    applicable = (
        {LocalListing.Status.ACTIVE, LocalListing.Status.EXPIRED} if renew
        else {LocalListing.Status.ACTIVE}
    )
    if not renew and listing.expires_at is not None and listing.expires_at <= now:
        applicable = set()  # истёкшее не продвигается, даже пока cron не перевёл его в expired
    if listing.status not in applicable:
        logger.warning('Payment %s (%s): тариф %s не применён, объявление %s в статусе %s, нужна ручная обработка',
                       payment.pk, payment.order_id, payment.tariff.code, listing.pk, listing.status)
        return False
    if listing.status == LocalListing.Status.EXPIRED and listing.owner.is_banned:
        logger.warning('Payment %s (%s): renewal of ad %s is not applied, its owner is banned; manual handling needed',
                       payment.pk, payment.order_id, listing.pk)
        return False

    snapshot = dict(payment.effect_snapshot or {})
    if renew:
        snapshot['expires_at'] = listing.expires_at.isoformat() if listing.expires_at else None
        base = max(listing.expires_at or now, now)
        listing.expires_at = base + timedelta(days=days)
        listing.expiry_warned = False
        listing.expiry_final_warned = False
        update = ['expires_at', 'expiry_warned', 'expiry_final_warned']
        target = listing.status
        # B1: expired -> active только для одобренного и не правившегося после модерации (правка даёт pending
        # и moderated_at=None); остальным продлевается лишь срок
        if listing.status == LocalListing.Status.EXPIRED and listing.moderated_at is not None:
            target = LocalListing.Status.ACTIVE
        change_status(listing, target, Trigger.PAYMENT_RENEW, update_fields=update)

    elif tariff_type == PromotionTariff.TariffType.BUMP:
        snapshot['bumped_at'] = listing.bumped_at.isoformat() if listing.bumped_at else None
        listing.bumped_at = now
        listing.save(update_fields=['bumped_at'])
        snapshot['bumped_at_applied'] = now.isoformat()

    elif tariff_type == PromotionTariff.TariffType.TOP:
        snapshot['promoted_until'] = listing.promoted_until.isoformat() if listing.promoted_until else None
        base = max(listing.promoted_until or now, now)
        listing.promoted_until = base + timedelta(days=days)
        listing.save(update_fields=['promoted_until'])

    payment.effect_snapshot = snapshot
    logger.info('Tariff %s applied to listing %s', payment.tariff.code, listing.pk)
    return True


@transaction.atomic
def apply_payment_effect(payment) -> bool:
    """Применить эффект оплаченного платежа ровно один раз (F3).

    Строка платежа блокируется `select_for_update`, повторный вызов видит `applied_at` и ничего не делает.
    Возвращает True, если эффект применён сейчас.
    """
    # of=('self',): в PostgreSQL FOR UPDATE нельзя применить к nullable-стороне LEFT JOIN (listing/local_listing/tariff),
    # блокируем только строку платежа; связанные объекты подтягиваются тем же запросом без блокировки.
    locked = Payment.objects.select_for_update(of=('self',)).select_related(
        'listing', 'local_listing', 'tariff').get(pk=payment.pk)
    if locked.status != Payment.Status.COMPLETED or locked.applied_at is not None:
        return False
    # Проверка ДО unlock_listing: при False ничего не изменено.
    if not _promote_targets_present(locked):
        return False  # applied_at не ставим: платёж виден в админке как COMPLETED без applied_at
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
        return False  # applied_at не ставим: платёж виден в админке как COMPLETED без applied_at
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


def _parse_dt(value):
    from django.utils.dateparse import parse_datetime
    return parse_datetime(value) if value else None


@transaction.atomic
def revert_payment_effect(payment) -> bool:
    """Roll back the effect of a refunded (reversed) payment, once (`reverted_at`), only if it was applied.

    TOP: promoted_until -= bought days (not earlier than now); RENEW: expires_at -= bought days, an active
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
        from local_listings.models import LocalListing, PromotionTariff
        from local_listings.status import Trigger, change_status

        local = LocalListing.objects.select_for_update(of=('self',)).get(pk=locked.local_listing_id)
        tariff_type, days = locked.bought_terms()
        delta = timedelta(days=days)
        if tariff_type == PromotionTariff.TariffType.TOP and local.promoted_until is not None:
            local.promoted_until = max(local.promoted_until - delta, now)
            local.save(update_fields=['promoted_until'])
        elif tariff_type == PromotionTariff.TariffType.RENEW and local.expires_at is not None:
            local.expires_at = local.expires_at - delta
            target = local.status
            if local.expires_at <= now and local.status == LocalListing.Status.ACTIVE:
                target = LocalListing.Status.EXPIRED
            change_status(local, target, Trigger.PAYMENT_REVERT, update_fields=['expires_at'])
        elif tariff_type == PromotionTariff.TariffType.BUMP and 'bumped_at' in snapshot:
            # restore only if nobody has bumped the listing again since this payment
            if local.bumped_at == _parse_dt(snapshot.get('bumped_at_applied')):
                local.bumped_at = _parse_dt(snapshot['bumped_at'])
                local.save(update_fields=['bumped_at'])

    locked.reverted_at = now
    locked.save(update_fields=['reverted_at', 'updated_at'])
    payment.reverted_at = now
    logger.info('Payment %s effect reverted', locked.pk)
    return True
