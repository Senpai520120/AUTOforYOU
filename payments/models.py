from django.conf import settings
from django.db import models

# `afy_note` of an order LiqPay reported as paid with another amount, currency or action.
PAID_OTHERWISE = 'paid_otherwise'
# LiqPay has taken or blocked the money and has not finished: the shop is not activated yet, a daily posting, a check
# (statuses of https://www.liqpay.ua/doc/api/callback). The order stays pending, a second one must not be paid.
HELD_STATUSES = frozenset({
    'wait_accept', 'wait_compensation', 'wait_lc', 'wait_reserve', 'wait_card', 'wait_secure', 'hold_wait'})


class PaymentQuerySet(models.QuerySet):
    def not_applied(self):
        """The money came, the service was not switched on: the ad is gone or closed, the price is not confirmed,
        or LiqPay took another sum than the order has."""
        return self.filter(models.Q(status=Payment.Status.COMPLETED, applied_at__isnull=True)
                           | models.Q(status=Payment.Status.FAILED, liqpay_raw__afy_note=PAID_OTHERWISE))

    def held(self):
        return self.filter(status=Payment.Status.PENDING, liqpay_status__in=HELD_STATUSES)


class Payment(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Очікує'
        COMPLETED = 'completed', 'Виконано'
        FAILED = 'failed', 'Відхилено'
        REVERSED = 'reversed', 'Повернення'

    class Purpose(models.TextChoices):
        LISTING_VIP = 'listing_vip', 'VIP-оголошення'
        LISTING_UNLOCK = 'listing_unlock', 'Розблокування оголошення'
        LOCAL_LISTING_PROMOTE = 'local_listing_promote', 'Просування оголошення'
        OTHER = 'other', 'Інше'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='payments',
        verbose_name='Користувач',
    )
    listing = models.ForeignKey(
        'listings.Listing',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='payments',
        verbose_name='Лістинг',
    )
    local_listing = models.ForeignKey(
        'local_listings.LocalListing',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='payments',
        verbose_name='Місцеве оголошення',
    )
    tariff = models.ForeignKey(
        'local_listings.PromotionTariff',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='payments',
        verbose_name='Тариф',
    )
    # Terms bought together with the price: the tariff can be edited between checkout and callback.
    # An empty value (older payments) follows the live tariff.
    tariff_type = models.CharField(max_length=20, blank=True, editable=False, verbose_name='Тип тарифу при замовленні')
    tariff_duration_days = models.PositiveIntegerField(
        null=True, blank=True, editable=False, verbose_name='Днів дії при замовленні')
    tariff_confirmed = models.BooleanField(
        null=True, blank=True, editable=False, verbose_name='Ціну підтверджено при замовленні')
    order_id = models.CharField(max_length=100, unique=True, verbose_name='Номер замовлення')
    amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Сума')
    currency = models.CharField(max_length=3, default='USD', verbose_name='Валюта')
    description = models.CharField(max_length=255, blank=True, verbose_name='Опис')
    purpose = models.CharField(
        max_length=30,
        choices=Purpose.choices,
        default=Purpose.OTHER,
        verbose_name='Призначення платежу',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name='Статус',
    )
    liqpay_payment_id = models.CharField(max_length=100, blank=True, verbose_name='ID платежу LiqPay')
    liqpay_status = models.CharField(max_length=50, blank=True, verbose_name='Статус LiqPay')
    liqpay_raw = models.JSONField(null=True, blank=True, verbose_name='Сира відповідь LiqPay')
    applied_at = models.DateTimeField(
        null=True, blank=True, editable=False,
        verbose_name='Ефект застосовано',
        help_text='Коли після оплати застосовано ефект (тариф, розблокування). Порожньо = ще не застосовано; ефект один раз.',
    )
    reverted_at = models.DateTimeField(
        null=True, blank=True, editable=False,
        verbose_name='Ефект скасовано',
        help_text='Коли після повернення платежу (reversed) відкочено ефект. Відкіт виконується один раз.',
    )
    effect_snapshot = models.JSONField(
        null=True, blank=True, editable=False,
        verbose_name='Знімок до застосування ефекту',
        help_text='Значення полів оголошення до застосування ефекту; потрібні для відкоту при поверненні.',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = PaymentQuerySet.as_manager()

    class Meta:
        verbose_name = 'Платіж'
        verbose_name_plural = 'Платежі'
        ordering = ['-created_at']
        permissions = [('export_payment', 'Може вивантажувати платежі в CSV')]
        # "My payments" list (task 4.9): one user's rows, newest first.
        indexes = [models.Index(fields=['user', '-created_at'], name='payment_user_created_idx')]

    def __str__(self):
        return f'Платіж #{self.order_id} — {self.amount} {self.currency} [{self.status}]'

    @property
    def is_not_applied(self) -> bool:
        if self.status == self.Status.FAILED:
            return isinstance(self.liqpay_raw, dict) and self.liqpay_raw.get('afy_note') == PAID_OTHERWISE
        return self.status == self.Status.COMPLETED and self.applied_at is None

    @property
    def is_held(self) -> bool:
        return self.status == self.Status.PENDING and self.liqpay_status in HELD_STATUSES

    def bought_terms(self) -> tuple[str, int]:
        """(tariff type, days) of a promotion order. Needs `tariff`."""
        days = self.tariff_duration_days
        return self.tariff_type or self.tariff.type, self.tariff.duration_days if days is None else days

    def unlock_listing(self):
        """Thin wrapper kept for imports; the logic lives in payments.services (06-Q14)."""
        from .services import unlock_listing_for_payment
        return unlock_listing_for_payment(self)
