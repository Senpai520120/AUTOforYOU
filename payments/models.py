from django.conf import settings
from django.db import models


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

    class Meta:
        verbose_name = 'Платіж'
        verbose_name_plural = 'Платежі'
        ordering = ['-created_at']
        permissions = [('export_payment', 'Може вивантажувати платежі в CSV')]
        # "My payments" list (task 4.9): one user's rows, newest first.
        indexes = [models.Index(fields=['user', '-created_at'], name='payment_user_created_idx')]

    def __str__(self):
        return f'Платіж #{self.order_id} — {self.amount} {self.currency} [{self.status}]'

    def bought_terms(self) -> tuple[str, int]:
        """(tariff type, days) of a promotion order. Needs `tariff`."""
        days = self.tariff_duration_days
        return self.tariff_type or self.tariff.type, self.tariff.duration_days if days is None else days

    def unlock_listing(self):
        """Thin wrapper kept for imports; the logic lives in payments.services (06-Q14)."""
        from .services import unlock_listing_for_payment
        return unlock_listing_for_payment(self)
