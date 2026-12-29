from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from pricing.models import Calculation
from vehicles.models import Vehicle


# Moved to module level so that Meta's body can see them: nested
# classes are not reachable from there — the Meta body does not see the outer class namespace.
# Aliases are kept inside Listing, so Listing.Channel.RETAIL and
# other references across the code keep working.
class ListingCurrency(models.TextChoices):
    USD = 'USD', 'USD'
    UAH = 'UAH', 'UAH'
    EUR = 'EUR', 'EUR'


class ListingChannel(models.TextChoices):
    RETAIL = 'retail', 'Розница'
    WHOLESALE = 'wholesale', 'Опт'


class ListingStatus(models.TextChoices):
    IN_TRANSIT = 'in_transit', 'В дорозі'
    IN_STOCK = 'in_stock', 'В наявності'
    SOLD = 'sold', 'Продано'


class ListingAvailability(models.TextChoices):
    """What the source says about a lot (11.3); `status` is about our own sale."""

    ACTIVE = 'active', 'Актуальне'
    REMOVED = 'removed', 'Вже не актуально'
    SOLD = 'sold', 'Авто продано'


class ListingQuerySet(models.QuerySet):
    def offered(self):
        """Lots that can still be asked for: shown, real, confirmed by the source and not sold by us."""
        return self.filter(
            is_hidden=False, is_demo=False, availability=ListingAvailability.ACTIVE,
        ).exclude(status=ListingStatus.SOLD)

    def update(self, **kwargs):
        """update() sends no signals, so the channel posts of the changed lots are synced here (11.9)."""
        from telegram_bot.channel import LOT_POST_FIELDS, lots_with_posts, sync_lot_post

        if not set(kwargs).intersection(LOT_POST_FIELDS):
            return super().update(**kwargs)
        ids = lots_with_posts(self)  # before the update: the filter may not match afterwards
        count = super().update(**kwargs)
        if count:
            for lot in self.model.objects.filter(pk__in=ids):
                sync_lot_post(lot)
        return count


class Listing(models.Model):
    Currency = ListingCurrency
    Channel = ListingChannel
    ListingStatus = ListingStatus
    Availability = ListingAvailability

    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='listings', verbose_name='Автомобиль')
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='listings',
        verbose_name='Продавец',
    )
    calculation = models.ForeignKey(
        Calculation,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='listings',
        verbose_name='Розрахунок вартості',
    )
    price = models.DecimalField(
        max_digits=12, decimal_places=2, verbose_name='Ціна', validators=[MinValueValidator(0)])
    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.USD, verbose_name='Валюта')
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.RETAIL, verbose_name='Канал')
    status = models.CharField(max_length=15, choices=ListingStatus.choices, default=ListingStatus.IN_TRANSIT, verbose_name='Статус')
    repair_description = models.TextField(blank=True, verbose_name='Опис ремонту')
    # B2B fields
    is_express_buyout = models.BooleanField(default=False, verbose_name='Терміновий викуп')
    express_buyout_until = models.DateTimeField(null=True, blank=True, verbose_name='Терміновий викуп до')
    # Lifecycle of an imported lot (11.3). Empty source fields: the listing was entered by hand.
    availability = models.CharField(
        max_length=10, choices=Availability.choices, default=Availability.ACTIVE, verbose_name='Актуальність',
    )
    lot_source = models.ForeignKey(
        'integrations.LotSource', on_delete=models.PROTECT, null=True, blank=True, related_name='listings',
        verbose_name='Джерело лота',
    )
    external_id = models.CharField(max_length=64, blank=True, verbose_name='Id у джерелі')
    source_url = models.URLField(max_length=500, blank=True, verbose_name='Посилання у джерелі')
    last_seen_at = models.DateTimeField(null=True, blank=True, verbose_name='Перевірено у джерелі')
    unavailable_since = models.DateTimeField(null=True, blank=True, verbose_name='Неактуальне з')
    is_demo = models.BooleanField(default=False, verbose_name='Демо-лот')
    # The source that collected the lot also created its vehicle, so a takedown may remove it.
    owns_vehicle = models.BooleanField(default=False, editable=False)
    # Takedown: unlike an unavailable lot, a hidden one has no public page at all.
    is_hidden = models.BooleanField(default=False, verbose_name='Прихований')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ListingQuerySet.as_manager()

    class Meta:
        verbose_name = 'Лот під пригон'
        verbose_name_plural = 'Лоти під пригон'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status'], name='listing_status_idx'),
            models.Index(fields=['availability'], name='listing_availability_idx'),
            models.Index(fields=['channel'], name='listing_channel_idx'),
            models.Index(fields=['channel', 'status'], name='listing_channel_status_idx'),
            models.Index(fields=['price'], name='listing_price_idx'),
            # 04-Q7: default catalog query is `channel = retail ORDER BY created_at DESC`
            models.Index(fields=['channel', '-created_at'], name='listing_channel_created_idx'),
        ]
        # Django checks choices only in full_clean(), while .save() and
        # .update() write anything. The DB already held status='active', which
        # is not among the choices: the catalog card showed the raw value
        # instead of the translation. A DB-level constraint closes every write path.
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=[c[0] for c in ListingStatus.choices]),
                name='listing_status_valid',
            ),
            models.CheckConstraint(
                condition=models.Q(channel__in=[c[0] for c in ListingChannel.choices]),
                name='listing_channel_valid',
            ),
            models.CheckConstraint(
                condition=models.Q(currency__in=[c[0] for c in ListingCurrency.choices]),
                name='listing_currency_valid',
            ),
            models.CheckConstraint(
                condition=models.Q(availability__in=[c[0] for c in ListingAvailability.choices]),
                name='listing_availability_valid',
            ),
            models.UniqueConstraint(
                fields=['lot_source', 'external_id'], condition=~models.Q(external_id=''),
                name='uniq_listing_source_external_id',
            ),
        ]

    def __str__(self):
        return f'{self.vehicle} — {self.price} {self.currency} [{self.status}]'

    @property
    def is_wholesale(self):
        return self.channel == self.Channel.WHOLESALE
