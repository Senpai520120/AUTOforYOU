"""Сервисы платежей (задача 1.15): URL для LiqPay только из SITE_URL и однократное применение эффекта оплаты."""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Payment

logger = logging.getLogger(__name__)

CALLBACK_PATH = "/api/v1/payments/liqpay/callback/"
RESULT_PATH = "/me"


def build_liqpay_urls(order_id: str) -> dict:
    """`server_url` и `result_url` для checkout. Только из settings.SITE_URL, значения клиента не принимаются (F5).

    `order_id` пока не входит в URL (страницы статуса оплаты нет, она в 4.1); параметр оставлен для неё.
    """
    base = str(getattr(settings, "SITE_URL", "") or "").rstrip("/")
    return {"server_url": f"{base}{CALLBACK_PATH}", "result_url": f"{base}{RESULT_PATH}"}


def legacy_price_for(purpose: str):
    """Серверна ціна (amount, currency) для purpose старого checkout, або None.

    Зараз цін немає (Q13/Q14: listing_unlock і listing_vip не потрібні), тому будь-який purpose відхиляється 400.
    Ціна, коли з'явиться, береться з БД (тарифи в адмінці), а не з константи.
    """
    return None


def _promote_targets_present(payment) -> bool:
    """Для оплаты просмотра есть и объявление, и тариф. Не promote - True. Проверка до любых изменений данных."""
    if payment.purpose != payment.Purpose.LOCAL_LISTING_PROMOTE:
        return True
    if not payment.local_listing or not payment.tariff:
        logger.error(
            "Payment %s (%s): объявление или тариф удалены до применения эффекта, нужна ручная обработка",
            payment.pk,
            payment.order_id,
        )
        return False
    return True


def _skip_effect(payment, listing) -> bool:
    """05-Q5: статус объявления не подходит - эффект не применяется, платёж остаётся для ручного разбора."""
    logger.warning(
        "Payment %s: эффект тарифа не применён, объявление %s в статусе %s, нужна ручная обработка",
        payment.pk,
        listing.pk,
        listing.status,
    )
    return False


def _apply_local_listing_promote(payment):
    """Застосувати ефект тарифу після успішної оплати просування. False - не застосовано (потрібна ручна обробка)."""
    if payment.purpose != payment.Purpose.LOCAL_LISTING_PROMOTE:
        return True
    if not _promote_targets_present(payment):
        return False

    from local_listings.models import LocalListing, PromotionTariff

    # свіжий рядок під замком: блокування/видалення між оплатою й ефектом не перезаписуємо
    listing = LocalListing.objects.select_for_update().get(pk=payment.local_listing_id)
    tariff = payment.tariff
    now = timezone.now()

    Status = LocalListing.Status
    if tariff.type == PromotionTariff.TariffType.RENEW:
        # B1/Q9: платное продление не оживляет blocked/deleted/sold; pending - тоже пропуск (срок задаст одобрение)
        if listing.status not in (Status.ACTIVE, Status.EXPIRED):
            return _skip_effect(payment, listing)
        base = max(listing.expires_at or now, now)
        listing.expires_at = base + timedelta(days=tariff.duration_days)
        listing.expiry_warned = False
        listing.expiry_final_warned = False
        if listing.status == Status.EXPIRED:
            # без approved_at контент не прошёл модерацию (B11): срок продлён, но в очередь, а не в каталог
            listing.status = Status.ACTIVE if listing.approved_at is not None else Status.PENDING
        listing.save(update_fields=["expires_at", "expiry_warned", "expiry_final_warned", "status"])

    elif tariff.type == PromotionTariff.TariffType.BUMP:
        if listing.status != Status.ACTIVE:
            return _skip_effect(payment, listing)
        listing.bumped_at = now
        listing.save(update_fields=["bumped_at"])

    elif tariff.type == PromotionTariff.TariffType.TOP:
        if listing.status != Status.ACTIVE:
            return _skip_effect(payment, listing)
        base = max(listing.promoted_until or now, now)
        listing.promoted_until = base + timedelta(days=tariff.duration_days)
        listing.save(update_fields=["promoted_until"])

    logger.info("Tariff %s applied to listing %s", tariff.code, listing.pk)
    return True


@transaction.atomic
def apply_payment_effect(payment) -> bool:
    """Применить эффект оплаченного платежа ровно один раз (F3).

    Строка платежа блокируется `select_for_update`, повторный вызов видит `applied_at` и ничего не делает.
    Возвращает True, если эффект применён сейчас.
    """
    # of=('self',): в PostgreSQL FOR UPDATE нельзя применить к nullable-стороне LEFT JOIN (listing/local_listing/tariff),
    # блокируем только строку платежа; связанные объекты подтягиваются тем же запросом без блокировки.
    locked = (
        Payment.objects.select_for_update(of=("self",))
        .select_related("listing", "local_listing", "tariff")
        .get(pk=payment.pk)
    )
    if locked.status != Payment.Status.COMPLETED or locked.applied_at is not None:
        return False
    # Проверка ДО unlock_listing: при False ничего не изменено.
    if not _promote_targets_present(locked):
        return False  # applied_at не ставим: платёж виден в админке как COMPLETED без applied_at
    locked.unlock_listing()
    if not _apply_local_listing_promote(locked):
        return False  # applied_at не ставим: платёж виден в админке как COMPLETED без applied_at
    locked.applied_at = timezone.now()
    locked.save(update_fields=["applied_at", "updated_at"])
    payment.applied_at = locked.applied_at
    return True
