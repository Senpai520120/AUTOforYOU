from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class CancelReason(models.TextChoices):
    # Empty string means a participant cancelled the deal by hand; the rest are automatic or administrative.
    SOLD_TO_OTHER = 'sold_to_other', 'Продано іншому покупцю'
    SOLD_ELSEWHERE = 'sold_elsewhere', 'Продано поза сайтом'
    BY_ADMIN = 'by_admin', 'Скасовано адміністратором'
    DUPLICATE_FIX = 'duplicate_fix', 'Виправлення дубля підтвердженої угоди'
    ACCOUNT_CLOSED = 'account_closed', 'Акаунт учасника заблоковано або видалено'


class Deal(models.Model):
    class Status(models.TextChoices):
        PROPOSED = 'proposed', 'Запропоновано'
        CONFIRMED = 'confirmed', 'Підтверджено'
        CANCELLED = 'cancelled', 'Скасовано'

    listing = models.ForeignKey(
        'local_listings.LocalListing',
        on_delete=models.PROTECT,  # 4.3a (05-S5): deal history is not erased by cascade
        related_name='deals',
        verbose_name='Оголошення',
    )
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='deals_as_seller',
        verbose_name='Продавець',
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='deals_as_buyer',
        verbose_name='Покупець',
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PROPOSED, verbose_name='Статус'
    )
    cancel_reason = models.CharField(
        max_length=20, choices=CancelReason.choices, blank=True, verbose_name='Причина скасування',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True, verbose_name='Підтверджено о')

    class Meta:
        verbose_name = 'Угода'
        verbose_name_plural = 'Угоди'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['seller', 'status'], name='deal_seller_status_idx')]
        constraints = [
            # One live (proposed or confirmed) deal per listing and buyer; a cancelled one may be re-proposed (06-Q4).
            models.UniqueConstraint(
                fields=['listing', 'buyer'],
                condition=~models.Q(status='cancelled'),
                name='unique_active_deal_listing_buyer',
            ),
            # Safety net under the service-level lock: a listing is sold to one buyer only (06-Q2, F7).
            models.UniqueConstraint(
                fields=['listing'],
                condition=models.Q(status='confirmed'),
                name='unique_confirmed_deal_per_listing',
            ),
        ]

    def __str__(self):
        return f'Угода #{self.pk}: {self.seller.email} → {self.buyer.email} [{self.status}]'

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.seller_id and self.buyer_id and self.seller_id == self.buyer_id:
            raise ValidationError('Продавець і покупець не можуть бути однією особою.')


class Review(models.Model):
    deal = models.OneToOneField(
        Deal,
        on_delete=models.CASCADE,
        related_name='review',
        verbose_name='Угода',
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='reviews_written',
        verbose_name='Автор',
    )
    target = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='reviews_received',
        verbose_name='Про кого',
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        verbose_name='Оцінка (1-5)',
    )
    text = models.TextField(blank=True, verbose_name='Відгук')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Відгук'
        verbose_name_plural = 'Відгуки'
        ordering = ['-created_at']

    def __str__(self):
        return f'Відгук #{self.pk}: {self.rating}★ від {self.author.email} про {self.target.email}'
