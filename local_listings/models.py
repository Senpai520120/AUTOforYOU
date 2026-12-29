from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from core.uploads import SanitizedImageField, UuidUploadTo
from integrations.models import RegistryOutcome

from .geo import forget_city_points
from .photo_hash import photo_hash
from .search import build_search_key
from .validators import normalize_plate, validate_auction_url, validate_plate, validate_vin


def price_to_usd(price, currency, rates=None, on_date=None):
    """Sum in USD at the latest rate not later than on_date (direct X->USD or reverse USD->X); no rate — None."""
    from decimal import ROUND_HALF_UP, Decimal

    from pricing.cache import get_exchange_rates
    from pricing.calculator import pick_exchange_rate

    if price is None:
        return None
    price = Decimal(str(price))
    if currency == 'USD':
        return price.quantize(Decimal('0.01'))
    rates = get_exchange_rates() if rates is None else rates
    on_date = on_date or timezone.localdate()
    direct = pick_exchange_rate(rates, currency, 'USD', on_date)
    if direct is not None and direct.rate:
        return (price * direct.rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    inverse = pick_exchange_rate(rates, 'USD', currency, on_date)
    if inverse is not None and inverse.rate:
        return (price / inverse.rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return None


class Region(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name='Область')
    slug = models.SlugField(max_length=100, unique=True)
    # 8.2: KATOTTG code (null — a record from seed_regions before the registry import).
    katottg = models.CharField(max_length=32, unique=True, null=True, blank=True, verbose_name='Код КАТОТТГ')
    is_active = models.BooleanField(default=True, verbose_name='Доступна для вибору')

    class Meta:
        verbose_name = 'Область'
        verbose_name_plural = 'Області'
        ordering = ['name']

    def __str__(self):
        return self.name


class City(models.Model):
    """Locality (8.2): city, township, village from the KATOTTG registry or from seed_regions (before the import).

    ``id`` does not change on import: listings reference the locality with PROTECT.
    """
    region = models.ForeignKey(Region, on_delete=models.CASCADE, related_name='cities', verbose_name='Область')
    name = models.CharField(max_length=100, verbose_name='Місто')
    slug = models.SlugField(max_length=100)
    katottg = models.CharField(max_length=32, unique=True, null=True, blank=True, verbose_name='Код КАТОТТГ')
    # Kind code of the locality from the source file (city, township, village...) — values are not hard-coded.
    category = models.CharField(max_length=16, blank=True, verbose_name='Вид пункту')
    district_name = models.CharField(max_length=100, blank=True, verbose_name='Район')
    hromada_name = models.CharField(max_length=150, blank=True, verbose_name='Громада')
    search_name = models.CharField(max_length=100, blank=True, verbose_name="Ім'я для пошуку")
    is_major = models.BooleanField(default=False, verbose_name='Велике місто (швидкий список)')
    is_active = models.BooleanField(default=True, verbose_name='Доступний для вибору')
    # 9.8: the radius search; a place without them is only near itself
    latitude = models.DecimalField(max_digits=8, decimal_places=5, null=True, blank=True, verbose_name='Широта')
    longitude = models.DecimalField(max_digits=8, decimal_places=5, null=True, blank=True, verbose_name='Довгота')

    class Meta:
        verbose_name = 'Місто'
        verbose_name_plural = 'Міста'
        ordering = ['name']
        unique_together = [('region', 'slug')]
        indexes = [
            models.Index(fields=['search_name'], name='city_search_name_idx'),
            models.Index(fields=['region', 'is_major'], name='city_region_major_idx'),
        ]

    def save(self, *args, **kwargs):
        from .places import normalize_place_name
        self.search_name = normalize_place_name(self.name)
        update_fields = kwargs.get('update_fields')
        if update_fields is not None and 'name' in update_fields and 'search_name' not in update_fields:
            kwargs['update_fields'] = [*update_fields, 'search_name']
        super().save(*args, **kwargs)
        forget_city_points()

    def delete(self, *args, **kwargs):
        result = super().delete(*args, **kwargs)
        forget_city_points()
        return result

    @property
    def label(self) -> str:
        parts = [self.name, self.district_name, self.region.name if self.region_id else '']
        return ' · '.join(p for p in parts if p)

    def __str__(self):
        return f'{self.name} ({self.region.name})'


# ─── Promotion tariffs ───────────────────────────────────────────────────────

class TariffPeriodClash(ValidationError):
    """Another admin saved an overlapping period after this one was validated."""


class PromotionTariffQuerySet(models.QuerySet):
    def on_sale(self, day=None):
        """Tariffs that can be bought on `day` (today by default): the only place that picks a price by date."""
        day = day or timezone.localdate()
        return self.filter(active=True, valid_from__lte=day).filter(
            models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=day))


class PromotionTariff(models.Model):
    class TariffType(models.TextChoices):
        RENEW = 'renew', 'Продовження'
        BUMP = 'bump', 'Підняти'
        TOP = 'top', 'ТОП'

    code = models.CharField(max_length=50, unique=True, verbose_name='Код')
    name = models.CharField(max_length=100, verbose_name='Назва')
    type = models.CharField(max_length=20, choices=TariffType.choices, verbose_name='Тип')
    price = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))],
        verbose_name='Ціна')  # adjust to the real prices
    currency = models.CharField(
        max_length=3, choices=[('UAH', 'UAH'), ('USD', 'USD'), ('EUR', 'EUR')], default='UAH', verbose_name='Валюта')
    duration_days = models.PositiveIntegerField(default=30, verbose_name='Днів дії')
    description = models.TextField(blank=True, verbose_name='Опис')
    active = models.BooleanField(default=True, verbose_name='Активний')
    is_confirmed = models.BooleanField(
        default=False, verbose_name='Ціну підтверджено власником',
        help_text='Без підтвердження бойова оплата (LIQPAY_SANDBOX=false) неможлива; ціна вважається демо.')
    valid_from = models.DateField(default=timezone.localdate, verbose_name='Діє з')
    valid_to = models.DateField(
        null=True, blank=True, verbose_name='Діє по',
        help_text='Включно. Порожньо - без кінцевої дати. Після цієї дати тариф купити не можна.')

    objects = PromotionTariffQuerySet.as_manager()

    class Meta:
        verbose_name = 'Тариф просування'
        verbose_name_plural = 'Тарифи просування'
        ordering = ['type', 'price']
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gt=0), name='promotiontariff_price_gt_0'),
            models.CheckConstraint(
                condition=models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=models.F('valid_from')),
                name='promotiontariff_valid_range'),
        ]

    def __str__(self):
        return f'{self.name} ({self.price} {self.currency})'

    def clean(self):
        # Plain messages, not a dict by field: the admin list form has no duration_days and would crash on it.
        errors = []
        if self.type == self.TariffType.TOP and not self.duration_days:
            errors.append('Для ТОП потрібен хоча б один день: інакше оплата нічого не дасть.')
        if self.type == self.TariffType.RENEW and self.active:
            errors.append('Продовження безкоштовне: платний тариф увімкнути не можна.')
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            errors.append('Дата «по» не може бути раніше дати «з».')
        elif clash := self._period_clash():
            errors.append(clash)
        if errors:
            raise ValidationError(errors)

    def overlapping(self):
        """Other active tariffs of the same service whose periods overlap the period of this one."""
        if not self.active or self.valid_from is None:
            return PromotionTariff.objects.none()
        same = PromotionTariff.objects.filter(active=True, type=self.type).exclude(pk=self.pk)
        if self.type == self.TariffType.TOP:  # TOP for 7 and for 30 days are different services
            same = same.filter(duration_days=self.duration_days)
        same = same.filter(models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=self.valid_from))
        if self.valid_to is not None:
            same = same.filter(valid_from__lte=self.valid_to)
        return same

    def _period_clash(self) -> str:
        """Message about the first overlapping tariff, or ''."""
        other = self.overlapping().order_by('valid_from').first()
        if other is None:
            return ''
        until = f' по {other.valid_to:%d.%m.%Y}' if other.valid_to else ''
        return (f'Період перетинається з тарифом «{other.code}» (з {other.valid_from:%d.%m.%Y}{until}). '
                'Закрийте його датою «по» або вимкніть.')

    def lock_and_check_period(self) -> None:
        """Repeat the overlap check under a row lock, inside the saving transaction.

        `clean()` alone lets two admins who save at the same moment both pass. All rows are locked because a new
        period has no row of its own to lock; the second transaction waits and then sees what the first one saved.
        """
        list(PromotionTariff.objects.select_for_update().order_by('pk').values_list('pk', flat=True))
        if clash := self._period_clash():
            raise TariffPeriodClash(clash)


# ─── Dealer packages (9.19) ──────────────────────────────────────────────────

class DealerPlanQuerySet(models.QuerySet):
    def on_sale(self, day=None):
        day = day or timezone.localdate()
        return self.filter(active=True, valid_from__lte=day).filter(
            models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=day))


class DealerPlan(models.Model):
    """A paid limit of active ads for a verified dealer. Granted by an admin; there is no online payment yet."""
    name = models.CharField('Назва', max_length=100)
    price_uah = models.DecimalField(
        'Ціна, грн', max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    duration_days = models.PositiveIntegerField('Днів дії', default=30, validators=[MinValueValidator(1)])
    max_active_listings = models.PositiveIntegerField(
        'Ліміт активних оголошень', validators=[MinValueValidator(1)])
    active = models.BooleanField('Активний', default=True)
    valid_from = models.DateField('Діє з', default=timezone.localdate)
    valid_to = models.DateField('Діє по', null=True, blank=True, help_text='Включно. Порожньо - без кінцевої дати.')

    objects = DealerPlanQuerySet.as_manager()

    class Meta:
        verbose_name = 'Тариф пакета дилера'
        verbose_name_plural = 'Тарифи пакетів дилера'
        ordering = ['max_active_listings', 'valid_from', 'pk']
        constraints = [
            models.CheckConstraint(condition=models.Q(price_uah__gt=0), name='dealerplan_price_gt_0'),
            models.CheckConstraint(
                condition=models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=models.F('valid_from')),
                name='dealerplan_valid_range'),
        ]

    def __str__(self):
        return f'{self.name} ({self.price_uah} UAH, {self.max_active_listings} авто)'

    def clean(self):
        if not self.valid_from:
            return
        if self.valid_to and self.valid_to < self.valid_from:
            raise ValidationError('Дата «по» не може бути раніше дати «з».')
        if not self.active:
            return
        # Two prices of one package on one day would show the dealer two cards.
        same = DealerPlan.objects.filter(
            active=True, max_active_listings=self.max_active_listings, duration_days=self.duration_days,
        ).exclude(pk=self.pk).filter(models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=self.valid_from))
        if self.valid_to:
            same = same.filter(valid_from__lte=self.valid_to)
        if same.exists():
            raise ValidationError('Період перетинається з таким самим пакетом: закрийте його датою «по».')


class DealerSubscription(models.Model):
    """One granted period of a package. The terms are frozen: editing the plan does not change them."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='dealer_subscriptions',
        verbose_name='Дилер')
    plan = models.ForeignKey(DealerPlan, on_delete=models.PROTECT, related_name='+', verbose_name='Тариф')
    plan_name = models.CharField('Назва пакета', max_length=100)
    price_uah = models.DecimalField('Ціна, грн', max_digits=10, decimal_places=2)
    duration_days = models.PositiveIntegerField('Днів дії')
    max_active_listings = models.PositiveIntegerField('Ліміт активних оголошень')
    starts_at = models.DateTimeField('Початок')
    ends_at = models.DateTimeField('Кінець', db_index=True)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        verbose_name='Видав')
    created_at = models.DateTimeField('Коли видано', auto_now_add=True)
    ending_notified = models.BooleanField('Попереджено про кінець', default=False)
    ended_notified = models.BooleanField('Повідомлено про кінець', default=False)

    class Meta:
        verbose_name = 'Пакет дилера'
        verbose_name_plural = 'Пакети дилерів'
        ordering = ['-ends_at', '-pk']

    def __str__(self):
        return f'{self.plan_name} - #{self.user_id}'


# ─── Listings ────────────────────────────────────────────────────────────────

# Telegram channel name without @ (9.57): Latin letters, digits, _; 5-32 characters, the first a letter. The
# t.me link is built from it.
TELEGRAM_CHANNEL_RE = r'^[A-Za-z][A-Za-z0-9_]{4,31}\Z'
validate_telegram_channel = RegexValidator(
    TELEGRAM_CHANNEL_RE,
    "Лише ім'я каналу Telegram: латиниця, цифри та _, 5-32 символи, перша літера - буква (без @ і посилань).",
)


class BlockedSource(models.TextChoices):
    """4.3a (G1.3): who blocked the listing; the source determines who can lift the block and when."""
    MODERATOR = 'moderator', 'Модератор'
    REPORT = 'report', 'Скарга'
    USER_BAN = 'user_ban', 'Блокування користувача'


class SoldChannel(models.TextChoices):
    ON_SITE = 'on_site', 'На сайті'
    OFF_SITE = 'off_site', 'Поза сайтом'


class SoldWhereOption(models.Model):
    """
    4.3a (G4.3): an option of the «Де продали?» poll; edited in the admin, deleting a used one is
    forbidden (PROTECT).
"""
    code = models.SlugField(max_length=50, unique=True, verbose_name='Код')
    title = models.CharField(max_length=100, verbose_name='Підпис')
    sort_order = models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')
    is_active = models.BooleanField(default=True, verbose_name='Активний')

    class Meta:
        verbose_name = 'Варіант опитування "Де продали?"'
        verbose_name_plural = 'Варіанти опитування "Де продали?"'
        ordering = ['sort_order', 'pk']

    def __str__(self):
        return self.title


VIN_NEEDED = 'Для позначки «Пригнано зі США» вкажіть VIN'


class ImportOrigin(models.TextChoices):
    """Where the car was brought from; blank - not stated."""
    USA = 'usa', 'США'
    EUROPE = 'europe', 'Європа'
    KOREA = 'korea', 'Корея'


DOOR_COUNTS = (2, 3, 4, 5)


class AuctionHost(models.Model):
    """4.11: domains accepted in the auction history link. Empty table - any public https site."""
    domain = models.CharField(max_length=253, unique=True, verbose_name='Домен', help_text='Напр. example.com')

    class Meta:
        verbose_name = 'Дозволений сайт аукціону'
        verbose_name_plural = 'Дозволені сайти аукціонів'
        ordering = ['domain']

    def save(self, *args, **kwargs):
        self.domain = self.domain.strip().lower().rstrip('.')
        super().save(*args, **kwargs)

    def __str__(self):
        return self.domain


class LocalListing(models.Model):
    class FuelType(models.TextChoices):
        PETROL = 'petrol', 'Бензин'
        DIESEL = 'diesel', 'Дизель'
        ELECTRIC = 'electric', 'Електро'
        HYBRID = 'hybrid', 'Гібрид'
        GAS = 'gas', 'Газ'

    class Transmission(models.TextChoices):
        AUTO = 'auto', 'Автомат'
        MANUAL = 'manual', 'Механіка'
        CVT = 'cvt', 'Варіатор'
        ROBOT = 'robot', 'Робот'

    class BodyType(models.TextChoices):
        SEDAN = 'sedan', 'Седан'
        SUV = 'suv', 'Позашляховик'
        HATCHBACK = 'hatchback', 'Хетчбек'
        WAGON = 'wagon', 'Універсал'
        COUPE = 'coupe', 'Купе'
        MINIVAN = 'minivan', 'Мінівен'
        PICKUP = 'pickup', 'Пікап'
        CONVERTIBLE = 'convertible', 'Кабріолет'
        OTHER = 'other', 'Інше'

    class Condition(models.TextChoices):
        NEW = 'new', 'Новий'
        USED = 'used', 'Вживаний'
        DAMAGED = 'damaged', 'Пошкоджений'

    class Currency(models.TextChoices):
        UAH = 'UAH', 'UAH'
        USD = 'USD', 'USD'
        EUR = 'EUR', 'EUR'

    class PriceType(models.TextChoices):
        FIXED = 'fixed', 'Фіксована'
        NEGOTIABLE = 'negotiable', 'Торг'

    class DriveType(models.TextChoices):
        FRONT = 'front', 'Передній'
        REAR = 'rear', 'Задній'
        AWD = 'awd', 'Повний'

    class Color(models.TextChoices):
        BLACK = 'black', 'Чорний'
        WHITE = 'white', 'Білий'
        GRAY = 'gray', 'Сірий'
        SILVER = 'silver', 'Сріблястий'
        BLUE = 'blue', 'Синій'
        RED = 'red', 'Червоний'
        GREEN = 'green', 'Зелений'
        BROWN = 'brown', 'Коричневий'
        BEIGE = 'beige', 'Бежевий'
        YELLOW = 'yellow', 'Жовтий'
        ORANGE = 'orange', 'Помаранчевий'
        OTHER = 'other', 'Інший'

    class Status(models.TextChoices):
        DRAFT = 'draft', 'Чернетка'
        ACTIVE = 'active', 'Активне'
        PENDING = 'pending', 'На модерації'
        REJECTED = 'rejected', 'Відхилено'
        EXPIRED = 'expired', 'Закінчилося'
        SOLD = 'sold', 'Продано'
        HIDDEN = 'hidden', 'Приховане'
        # 4.3a: blocked — blocked by a moderator/ban (only a moderator lifts it); deleted — soft deletion by the
        # owner.
        BLOCKED = 'blocked', 'Заблоковано'
        DELETED = 'deleted', 'Видалено'

    class SellerType(models.TextChoices):
        PRIVATE = 'private', 'Приватна особа'
        DEALER = 'dealer', 'Дилер'

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='local_listings',
        verbose_name='Власник',
    )
    make = models.CharField(max_length=100, verbose_name='Марка')
    model = models.CharField(max_length=100, verbose_name='Модель')
    # 9.11: make, model and city as spelling keys for the text search (search.py); filled by save().
    # db_default: the previous release still inserts rows while a deploy migrates the database
    search_key = models.TextField(blank=True, editable=False, default='', db_default='')
    # 8.1: catalogue record; make/model above stay as its display copy. Empty only for unrecognised old listings.
    make_ref = models.ForeignKey(
        'vehicles.VehicleMake', on_delete=models.PROTECT, null=True, blank=True, related_name='local_listings',
        verbose_name='Марка (довідник)',
    )
    model_ref = models.ForeignKey(
        'vehicles.VehicleModel', on_delete=models.PROTECT, null=True, blank=True, related_name='local_listings',
        verbose_name='Модель (довідник)',
    )
    year = models.PositiveSmallIntegerField(verbose_name='Рік')
    mileage_km = models.PositiveIntegerField(verbose_name='Пробіг, км')
    engine_cc = models.PositiveIntegerField(null=True, blank=True, verbose_name="Об'єм двигуна, куб.см")
    fuel_type = models.CharField(max_length=20, choices=FuelType.choices, verbose_name='Тип палива')
    transmission = models.CharField(max_length=20, choices=Transmission.choices, verbose_name='КПП')
    body_type = models.CharField(max_length=20, choices=BodyType.choices, verbose_name='Тип кузова')
    condition = models.CharField(
        max_length=20, choices=Condition.choices, default=Condition.USED, verbose_name='Стан'
    )
    doors = models.PositiveSmallIntegerField(
        null=True, blank=True, choices=[(count, str(count)) for count in DOOR_COUNTS], verbose_name='Кількість дверей',
    )
    # 8.3: required in the submission form; empty / null only in listings created before it.
    drive_type = models.CharField(max_length=10, choices=DriveType.choices, blank=True, verbose_name='Привід')
    color = models.CharField(max_length=10, choices=Color.choices, blank=True, verbose_name='Колір')
    customs_cleared = models.BooleanField(null=True, blank=True, verbose_name='Розмитнений')
    accident = models.BooleanField(null=True, blank=True, verbose_name='Після ДТП')
    # 4.11 / 9.65: the seller's own statement, not verified; only the USA needs a VIN.
    import_origin = models.CharField(
        max_length=10, choices=ImportOrigin.choices, blank=True, default='', db_default='',
        verbose_name='Звідки пригнано (зі слів продавця)',
    )
    # Replaced by import_origin. Kept for one release as its mirror, for the previous release running during
    # a deploy; then drop it together with from_db()/save() syncing (re-run the 0043 backfill first).
    imported_from_usa = models.BooleanField(default=False, db_default=False, editable=False)
    vin = models.CharField(max_length=17, blank=True, db_index=True, validators=[validate_vin], verbose_name='VIN')
    auction_history_url = models.URLField(
        max_length=500, blank=True, validators=[validate_auction_url], verbose_name='Історія торгів на аукціоні',
    )
    # 9.1: all optional. VIN and plate leave the server only when the seller asked to show them.
    show_vin = models.BooleanField(default=False, db_default=False, verbose_name='Показувати VIN на сайті')
    plate_number = models.CharField(max_length=10, blank=True, default='', db_default='', validators=[validate_plate], verbose_name='Держномер')
    show_plate = models.BooleanField(default=False, db_default=False, verbose_name='Показувати держномер на сайті')
    engine_power_hp = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(2000)],
        verbose_name='Потужність, к.с.',
    )
    was_taxi = models.BooleanField(null=True, blank=True, verbose_name='Був у таксі')
    owners_count = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(99)],
        verbose_name='Кількість власників',
    )
    exchange = models.BooleanField(null=True, blank=True, verbose_name='Можливий обмін')
    exchange_note = models.CharField(max_length=200, blank=True, default='', db_default='', verbose_name='Побажання щодо обміну')
    price = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Ціна')
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.UAH, verbose_name='Валюта'
    )
    # 6.7 (05-Q3): the price in USD at the rate at the time of saving — one scale for the filter and sorting.
    # Empty if there is no rate (such a listing is not in the price filter). The rate is not applied on the fly.
    price_usd = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True, editable=False, db_index=True,
        verbose_name='Ціна, USD (за курсом на момент збереження)',
    )
    price_type = models.CharField(
        max_length=20, choices=PriceType.choices, default=PriceType.FIXED, verbose_name='Тип ціни'
    )
    region = models.ForeignKey(Region, on_delete=models.PROTECT, verbose_name='Область')
    city = models.ForeignKey(City, on_delete=models.PROTECT, verbose_name='Місто')
    description = models.TextField(blank=True, verbose_name='Опис')
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT, verbose_name='Статус'
    )
    seller_type = models.CharField(
        max_length=20, choices=SellerType.choices, default=SellerType.PRIVATE, verbose_name='Тип продавця'
    )
    # 9.22: the seller's own stock number from a CSV file, so that the same row is not imported twice.
    external_id = models.CharField(
        max_length=64, blank=True, default='', db_default='', editable=False, verbose_name='Номер у файлі продавця')
    # The phone is not returned in the public list (contact protection — C2C prompt 6)
    contact_phone = models.CharField(max_length=20, blank=True, verbose_name='Телефон')
    # ── Moderation ──
    rejection_reason = models.TextField(blank=True, verbose_name='Причина відхилення')
    moderated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='moderated_local_listings',
        verbose_name='Перевірив',
    )
    moderated_at = models.DateTimeField(null=True, blank=True, verbose_name='Дата модерації')
    # 9.4: when the ad entered the moderation queue the last time; created_at is older for an edited ad.
    pending_since = models.DateTimeField(null=True, blank=True, editable=False, verbose_name='У черзі з')
    # 9.4: the last price a moderator accepted; small owner changes are measured from it, so they cannot add up.
    approved_price = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, editable=False, verbose_name='Перевірена ціна')
    approved_currency = models.CharField(max_length=3, blank=True, editable=False, verbose_name='Валюта перевіреної ціни')
    # 9.4: many complaints arrived, but the ad was not hidden (paid for, or too few of them count): a person decides.
    autohide_deferred_at = models.DateTimeField(
        null=True, blank=True, editable=False, verbose_name='Поріг скарг досягнуто без приховування')
    # ── Consent to the posting rules ──
    agreed_to_rules = models.BooleanField(default=False, verbose_name='Погодився з правилами')
    # 8.5 (N6.1): the seller confirmed «the car is not wanted, not pledged, documents are present» — the time
    # for a dispute.
    legal_confirmed = models.BooleanField(default=False, verbose_name='Підтверджено: не в розшуку/заставі')
    legal_confirmed_at = models.DateTimeField(null=True, blank=True, verbose_name='Коли підтверджено')
    agreed_to_rules_at = models.DateTimeField(null=True, blank=True, verbose_name='Дата згоди')
    # ── Validity period ──
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True, verbose_name='Дійсне до')
    expiry_warned = models.BooleanField(default=False, verbose_name='Попередження надіслано')
    # 4.3a (G2.4): a separate reminder flag «ends today».
    expiry_final_warned = models.BooleanField(default=False, verbose_name='Нагадування в день завершення надіслано')
    # 4.3a (Q9): how many times the owner renewed for free (statistics; the limit is LISTING_FREE_RENEWALS).
    free_renewals_used = models.PositiveIntegerField(default=0, verbose_name='Безкоштовних продовжень')
    # ── Blocking (4.3a, G1.3) ──
    blocked_reason = models.CharField(max_length=500, blank=True, verbose_name='Причина блокування')
    blocked_at = models.DateTimeField(null=True, blank=True, verbose_name='Заблоковано')
    blocked_source = models.CharField(
        max_length=20, choices=BlockedSource.choices, blank=True, verbose_name='Джерело блокування')
    status_before_block = models.CharField(max_length=20, blank=True, verbose_name='Статус до блокування')
    # ── Sold (4.3a, F6/G4.3) ──
    sold_at = models.DateTimeField(null=True, blank=True, verbose_name='Продано')
    sold_channel = models.CharField(max_length=20, choices=SoldChannel.choices, blank=True, verbose_name='Де продано')
    sold_where = models.ForeignKey(
        SoldWhereOption, on_delete=models.PROTECT, null=True, blank=True, related_name='listings',
        verbose_name='Опитування "Де продали?"',
    )
    # ── Paid promotion ──
    promoted_until = models.DateTimeField(null=True, blank=True, db_index=True, verbose_name='ТОП до')
    bumped_at = models.DateTimeField(null=True, blank=True, verbose_name='Піднято')
    # ── Anti-spam ──
    has_contact_in_text = models.BooleanField(default=False, db_index=True, verbose_name='Контакт у тексті (антиспам)')

    # 9.57: the Telegram channel from which staff entered the listing (channel pilot). A «від @канал» badge is
    # shown publicly.
    source_channel = models.CharField(
        max_length=32, blank=True, validators=[validate_telegram_channel], verbose_name='Канал-джерело (@username)',
        help_text='Без @ і посилань. Лише для оголошень, внесених вручну за письмовою згодою каналу; '
                  "це ім'я каналу, а не особистий акаунт людини.",
    )

    # Visit source at the time of submission (2.14): not changed on editing, not returned by the API.
    utm = models.JSONField('UTM', default=dict, blank=True, editable=False)
    referrer = models.CharField('Реферер', max_length=500, blank=True, editable=False)
    entry_page_url = models.CharField('Сторінка входу', max_length=500, blank=True, editable=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Місцеве оголошення'
        verbose_name_plural = 'Місцеві оголошення'
        ordering = ['-created_at']
        permissions = [
            ('moderate_locallisting', 'Може модерувати оголошення'),
        ]
        indexes = [
            models.Index(fields=['status'], name='ll_status_idx'),
            models.Index(fields=['make'], name='ll_make_idx'),
            models.Index(fields=['year'], name='ll_year_idx'),
            models.Index(fields=['price'], name='ll_price_idx'),
            models.Index(fields=['region'], name='ll_region_idx'),
            models.Index(fields=['fuel_type'], name='ll_fuel_idx'),
            # 4.4 (Н-14a): default catalog (status = active ORDER BY created_at DESC) and the expiry cut-off
            models.Index(fields=['status', '-created_at'], name='ll_status_created_idx'),
            models.Index(fields=['mileage_km'], name='ll_mileage_idx'),
            models.Index(fields=['make_ref', 'model_ref'], name='ll_make_model_ref_idx'),
            # 8.3: mileage sorting and the «customs cleared» filter of the public catalog
            models.Index(fields=['status', 'mileage_km'], name='ll_status_mileage_idx'),
            models.Index(fields=['status', 'customs_cleared'], name='ll_status_customs_idx'),
            models.Index(fields=['status', 'imported_from_usa'], name='ll_status_usa_idx'),
            models.Index(fields=['status', 'import_origin'], name='ll_status_origin_idx'),
        ]

    @classmethod
    def from_db(cls, *args, **kwargs):
        instance = super().from_db(*args, **kwargs)
        instance._loaded_status = instance.__dict__.get('status')
        instance._loaded_vin = instance.__dict__.get('vin')
        instance._read_previous_release_origin()
        return instance

    def _read_previous_release_origin(self):
        """The two columns differ only after a write of the previous release, which knows the old one alone."""
        loaded = self.__dict__
        if 'import_origin' not in loaded or 'imported_from_usa' not in loaded:
            return
        if self.imported_from_usa != (self.import_origin == ImportOrigin.USA):
            self.import_origin = ImportOrigin.USA if self.imported_from_usa else ''

    def _enters_queue(self) -> bool:
        return self.status == self.Status.PENDING and getattr(self, '_loaded_status', None) != self.Status.PENDING

    def clean_fields(self, exclude=None):
        # The admin enters «@name»: we normalize it before checking the format.
        self.source_channel = (self.source_channel or '').strip().removeprefix('@')
        self._copy_catalog_names()
        self.vin = (self.vin or '').strip().upper()
        self.plate_number = normalize_plate(self.plate_number)
        super().clean_fields(exclude=exclude)

    def clean(self):
        super().clean()
        if self.import_origin == ImportOrigin.USA and not self.vin:
            raise ValidationError({'vin': VIN_NEEDED})
        self._check_vin_free()
        if self.model_ref_id and self.model_ref.make_id != self.make_ref_id:
            raise ValidationError({'model_ref': 'Модель не належить обраній марці.'})

    def _check_vin_free(self):
        """The admin forms: one active ad per VIN. An ad that already had both is left editable."""
        from .services import VIN_TAKEN, active_ad_with_vin, lock_vin

        if self.status != self.Status.ACTIVE or not self.vin:
            return
        changed = self.vin != getattr(self, '_loaded_vin', None) or self.status != getattr(self, '_loaded_status', None)
        if not changed:
            return
        lock_vin(self.vin)  # the admin view saves in one transaction: held until the ad is written
        other = active_ad_with_vin(self.vin, self.pk)
        if other:
            raise ValidationError({'vin': f'{VIN_TAKEN}: №{other}.'})

    def _copy_catalog_names(self):
        if self.make_ref_id:
            self.make = self.make_ref.name
        if self.model_ref_id:
            self.model = self.model_ref.name

    def save(self, *args, **kwargs):
        # 4.3a (20-G2): the term runs from approval (approve_listing); it is set at once only for a listing entered
        # as active (staff/seed) — otherwise it would have no term at all.
        if not self.pk and self.expires_at is None and self.status == self.Status.ACTIVE:
            days = getattr(settings, 'LOCAL_LISTING_EXPIRY_DAYS', 60)
            self.expires_at = timezone.now() + timedelta(days=days)
        update_fields = kwargs.get('update_fields')
        if update_fields is None or {'make_ref', 'model_ref'} & set(update_fields):
            self._copy_catalog_names()
            if update_fields is not None:
                update_fields = kwargs['update_fields'] = [*update_fields, 'make', 'model']
        if update_fields is None or {'price', 'currency'} & set(update_fields):
            self.price_usd = price_to_usd(self.price, self.currency)
            if update_fields is not None:
                update_fields = kwargs['update_fields'] = [*update_fields, 'price_usd']
        if update_fields is None or {'make', 'model', 'city'} & set(update_fields):
            self.search_key = build_search_key(self.make, self.model, self.city.name if self.city_id else '')
            if update_fields is not None:
                update_fields = kwargs['update_fields'] = [*update_fields, 'search_key']
        if update_fields is None or 'import_origin' in update_fields:
            self.imported_from_usa = self.import_origin == ImportOrigin.USA
            if update_fields is not None:
                update_fields = kwargs['update_fields'] = [*update_fields, 'imported_from_usa']
        if (update_fields is None or 'status' in update_fields) and self._enters_queue():
            self.pending_since = timezone.now()
            if update_fields is not None:
                kwargs['update_fields'] = [*update_fields, 'pending_since']
        super().save(*args, **kwargs)
        self._loaded_status = self.status

    def __str__(self):
        return f'{self.make} {self.model} {self.year} — {self.price} {self.currency} [{self.status}]'


class StatusTrigger(models.TextChoices):
    """Who or what moves an ad to another status; the allowed moves are in ``status.TRANSITIONS``."""
    SUBMIT = 'submit', 'Подано продавцем'
    STAFF_CREATE = 'staff_create', 'Внесено співробітником'
    OWNER_HIDE = 'owner_hide', 'Приховано власником або модератором'
    OWNER_SOLD = 'owner_sold', 'Позначено проданим'
    OWNER_SHOW = 'owner_show', 'Повернуто в каталог'
    OWNER_EDIT = 'owner_edit', 'Змінено: повторна перевірка'
    OWNER_RENEW = 'owner_renew', 'Продовжено'
    OWNER_DELETE = 'owner_delete', 'Видалено'
    APPROVE = 'approve', 'Схвалено модератором'
    REJECT = 'reject', 'Відхилено модератором'
    BLOCK = 'block', 'Заблоковано'
    UNBLOCK = 'unblock', 'Розблоковано'
    CONTENT_CHANGE = 'content_change', 'Змінено фото'
    COMPLAINTS = 'complaints', 'Скарги'
    DEAL = 'deal', 'Угоду підтверджено'
    EXPIRE = 'expire', 'Строк закінчився'
    PAYMENT_RENEW = 'payment_renew', 'Оплачене продовження'
    PAYMENT_REVERT = 'payment_revert', 'Оплату скасовано'
    ACCOUNT_DELETION = 'account_deletion', 'Запит на видалення акаунта'
    ANONYMIZE = 'anonymize', 'Акаунт знеособлено'
    DEMO_SEED = 'demo_seed', 'Демо-дані'


class ListingStatusChange(models.Model):
    """Journal of status changes (9.5), written by ``local_listings.status`` only."""
    listing = models.ForeignKey(
        LocalListing, on_delete=models.CASCADE, related_name='status_changes', verbose_name='Оголошення',
    )
    from_status = models.CharField(max_length=20, blank=True, choices=LocalListing.Status.choices, verbose_name='Було')
    to_status = models.CharField(max_length=20, choices=LocalListing.Status.choices, verbose_name='Стало')
    trigger = models.CharField(max_length=20, choices=StatusTrigger.choices, verbose_name='Подія')
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Хто',
    )
    reason = models.TextField(blank=True, verbose_name='Причина')
    created_at = models.DateTimeField(default=timezone.now, verbose_name='Коли')

    class Meta:
        verbose_name = 'Зміна статусу'
        verbose_name_plural = 'Журнал статусів'
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return f'#{self.listing_id}: {self.from_status or "—"} → {self.to_status}'


class ListingPriceHistory(models.Model):
    """8.6 (D5.1): price history from the first day (it cannot be restored later). Write only; the showcase is
9.7.

    Every price the owner types is kept; only rows with `published_at` were ever shown to visitors.
    """
    listing = models.ForeignKey(
        LocalListing, on_delete=models.CASCADE, related_name='price_history', verbose_name='Оголошення',
    )
    price = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Ціна')
    currency = models.CharField(max_length=3, verbose_name='Валюта')
    changed_at = models.DateTimeField(default=timezone.now, verbose_name='Коли')
    published_at = models.DateTimeField(null=True, blank=True, verbose_name='Опубліковано')

    class Meta:
        verbose_name = 'Ціна (історія)'
        verbose_name_plural = 'Історія цін'
        ordering = ['-changed_at', '-pk']

    def __str__(self):
        return f'#{self.listing_id}: {self.price} {self.currency}'


class ListingDailyStat(models.Model):
    """8.8: events of a listing per day. No personal data; collected from the start, reports come later."""
    listing = models.ForeignKey(
        LocalListing, on_delete=models.CASCADE, related_name='daily_stats', verbose_name='Оголошення')
    date = models.DateField(db_index=True, verbose_name='Дата')
    views = models.PositiveIntegerField(default=0, verbose_name='Перегляди')
    phone_reveals = models.PositiveIntegerField(default=0, verbose_name='Покази телефону')
    favorites_added = models.PositiveIntegerField(default=0, verbose_name='Додано в обране')
    dialogs = models.PositiveIntegerField(default=0, verbose_name='Нові діалоги')

    class Meta:
        verbose_name = 'Статистика оголошення за день'
        verbose_name_plural = 'Статистика оголошень по днях'
        ordering = ['-date', '-pk']
        constraints = [models.UniqueConstraint(fields=['listing', 'date'], name='listingdailystat_uniq')]

    def __str__(self):
        return f'#{self.listing_id} {self.date}'


class ContactView(models.Model):
    """A phone view (4.5a, 05-S6). Neither the number, nor the user agent, nor the IP in plain form.

    Guest: user=None, is_guest=True, ip_hash - HMAC-SHA256(PHONE_LOG_IP_SALT, ip). Kept for
    CONTACT_VIEW_RETENTION_DAYS days (cleanup_contact_views).
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
        related_name='contact_views', verbose_name='Користувач',
    )
    is_guest = models.BooleanField(default=False, verbose_name='Гість')
    ip_hash = models.CharField(max_length=64, blank=True, db_index=True, verbose_name='Хеш IP')
    listing = models.ForeignKey(
        LocalListing, on_delete=models.CASCADE, related_name='contact_views', verbose_name='Оголошення',
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True, verbose_name='Коли')

    class Meta:
        verbose_name = 'Перегляд телефону'
        verbose_name_plural = 'Перегляди телефонів'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'created_at'], name='cv_user_created_idx'),
            models.Index(fields=['listing', 'created_at'], name='cv_listing_created_idx'),
        ]

    def __str__(self):
        who = f'гість {self.ip_hash[:8]}' if self.is_guest else f'#{self.user_id}'
        return f'{who} → оголошення #{self.listing_id}'


class LocalListingImage(models.Model):
    listing = models.ForeignKey(
        LocalListing, on_delete=models.CASCADE, related_name='images', verbose_name='Оголошення'
    )
    # Type by content, no EXIF, uuid name (task 1.10, core/uploads.py).
    image = SanitizedImageField(
        upload_to=UuidUploadTo('local_listings'), max_size_setting='LOCAL_LISTING_PHOTO_MAX_SIZE_MB',
        null=True, blank=True, verbose_name='Фото',
    )
    # 8.4: thumbnail for lists (null — photos before 8.4, see regenerate_listing_photos).
    thumbnail = SanitizedImageField(
        upload_to=UuidUploadTo('local_listings/thumbs'), max_size_setting='LOCAL_LISTING_PHOTO_MAX_SIZE_MB',
        null=True, blank=True, verbose_name='Мініатюра',
    )
    source_url = models.CharField(max_length=500, blank=True, verbose_name='URL фото')
    # 9.3: see photo_hash.py; empty for photos uploaded before it (regenerate_listing_photos --hashes).
    image_hash = models.CharField(max_length=16, blank=True, db_index=True, editable=False, verbose_name='Хеш фото')
    is_primary = models.BooleanField(default=False, verbose_name='Головне фото')
    # The seller's order; the main photo is shown first whatever its number.
    position = models.PositiveSmallIntegerField(default=0, editable=False, verbose_name='Порядок')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Фото оголошення'
        verbose_name_plural = 'Фото оголошень'
        ordering = ['-is_primary', 'position', 'created_at', 'pk']

    def __str__(self):
        return f'Фото #{self.pk} для {self.listing}'

    def save(self, *args, **kwargs):
        # A new file only: it is still in memory, so nothing is read back from the storage.
        if not self.image or not self.image._committed:
            self.image_hash = photo_hash(self.image.file) if self.image else ''
            if kwargs.get('update_fields') is not None and 'image' in kwargs['update_fields']:
                kwargs['update_fields'] = [*kwargs['update_fields'], 'image_hash']
        if self._state.adding and not self.position:  # a new photo goes to the end
            last = LocalListingImage.objects.filter(listing_id=self.listing_id).aggregate(
                last=models.Max('position'))['last']
            self.position = 0 if last is None else last + 1
        super().save(*args, **kwargs)


class ListingRegistryCheck(models.Model):
    """9.28: the last answer of an outside register about the car of an ad, a hint for the moderator.

    Only the kind of answer, the date and the source: the answer itself names people and is never stored.
    """
    listing = models.OneToOneField(LocalListing, on_delete=models.CASCADE, related_name='registry_check')
    wanted = models.CharField('Розшук', max_length=20, choices=RegistryOutcome.choices)
    encumbrance = models.CharField('Обтяження', max_length=20, choices=RegistryOutcome.choices)
    source = models.CharField('Джерело', max_length=20)
    # Keyed hash of the plate and VIN asked about: a result does not survive their change.
    car_key = models.CharField(max_length=64)
    checked_at = models.DateTimeField('Перевірено')

    class Meta:
        verbose_name = 'Перевірка за реєстром'
        verbose_name_plural = 'Перевірки за реєстрами'

    def __str__(self):
        return f'{self.listing_id} {self.source} {self.checked_at:%Y-%m-%d %H:%M}'


class PendingLocalListingProxy(LocalListing):
    """Proxy for the «Черга модерації» admin section; it has its own content type and permissions (1.11, 4.5b)."""
    class Meta:
        proxy = True
        verbose_name = 'Оголошення на модерації'
        verbose_name_plural = 'Черга модерації'


class RejectionTemplate(models.Model):
    """9.4: a ready rejection reason. The moderator gets a copy of the text, the ad never refers to the template."""
    title = models.CharField('Назва', max_length=100, help_text='Бачить лише модератор у списку вибору.')
    text = models.TextField('Текст причини', max_length=500, help_text='Отримує власник оголошення.')
    is_active = models.BooleanField('Активний', default=True)
    sort_order = models.PositiveSmallIntegerField('Порядок', default=0)

    class Meta:
        verbose_name = 'Шаблон причини відхилення'
        verbose_name_plural = 'Шаблони причин відхилення'
        ordering = ['sort_order', 'pk']

    def __str__(self):
        return self.title


class ModerationHintSettings(models.Model):
    """9.3: thresholds of the hints shown to a moderator (one row, pk=1). Empty or 0 switches a check off.

    The hints only advise: nothing is rejected or hidden because of them.
    """
    stop_words = models.TextField(
        'Стоп-слова', blank=True,
        help_text='Кожне слово або фраза з нового рядка; шукаються в марці, моделі та описі. '
                  'Зірочка в кінці - будь-яке закінчення (передоплат*). Порожньо - перевірку вимкнено.',
    )
    check_vin_duplicates = models.BooleanField('Той самий VIN в іншому активному оголошенні', default=True)
    check_photo_duplicates = models.BooleanField('Те саме фото в оголошенні іншого користувача', default=True)
    price_below_percent = models.PositiveSmallIntegerField(
        'Ціна нижча за ринок на, %', default=0, validators=[MaxValueValidator(99)],
        help_text='Порівнюється з медіаною цін активних схожих оголошень інших продавців '
                  '(марка, модель, стан, рік). 0 - перевірку вимкнено.',
    )
    price_min_sample = models.PositiveSmallIntegerField(
        'Мінімум схожих оголошень для порівняння ціни', default=0, help_text='0 - перевірку ціни вимкнено.',
    )
    price_year_range = models.PositiveSmallIntegerField(
        'Схожий рік випуску: ± років', default=0, help_text='0 - лише той самий рік.',
    )
    new_account_days = models.PositiveSmallIntegerField(
        'Новий акаунт: молодший за, днів', default=0, help_text='0 - перевірку вимкнено.',
    )

    class Meta:
        verbose_name = 'Підказки модератору'
        verbose_name_plural = 'Підказки модератору'

    def __str__(self):
        return 'Підказки модератору'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]


def validate_autohide_threshold(value):
    if value == 1:
        raise ValidationError('Одна скарга не може ховати оголошення: вкажіть 0 (вимкнено) або від 2.')


class ModerationThresholds(models.Model):
    """9.4: when the site acts on its own (one row, pk=1). The defaults keep every such action off."""
    autohide_reports = models.PositiveSmallIntegerField(
        'Приховати після скарг від, осіб', default=0, validators=[validate_autohide_threshold],
        help_text='Оголошення повертається на модерацію, коли поскаржилося стільки різних користувачів. '
                  '0 - вимкнено, інакше не менше 2.',
    )
    autohide_account_days = models.PositiveSmallIntegerField(
        'Враховувати скарги акаунтів, старших за, днів', default=7,
        help_text='Лише акаунти з підтвердженими email і телефоном. Захист від скарг зі щойно створених акаунтів.',
    )
    price_free_change_percent = models.PositiveSmallIntegerField(
        'Зміна ціни без модерації, до %', default=0, validators=[MaxValueValidator(99)],
        help_text='Відхилення від останньої перевіреної ціни в опублікованому оголошенні. '
                  'Зміна валюти завжди йде на модерацію. 0 - будь-яка зміна ціни йде на модерацію.',
    )

    class Meta:
        verbose_name = 'Пороги модерації'
        verbose_name_plural = 'Пороги модерації'

    def __str__(self):
        return 'Пороги модерації'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]


class DealerPageStatus(models.TextChoices):
    DRAFT = 'draft', 'Чернетка'
    MODERATION = 'moderation', 'На модерації'
    PUBLISHED = 'published', 'Опубліковано'
    REJECTED = 'rejected', 'Відхилено'
    BLOCKED = 'blocked', 'Заблоковано'


class DealerPageQuerySet(models.QuerySet):
    def public(self):
        """Published pages of verified dealers with a live account: the only ones a visitor may see.

        Keep in step with ``dealer_pages.public_slug``, the same rule for a user already loaded.
        """
        return self.filter(
            status=DealerPageStatus.PUBLISHED, slug__isnull=False, user__is_verified_dealer=True,
            user__is_active=True, user__is_banned=False, user__deleted_at__isnull=True,
            user__deletion_scheduled_at__isnull=True,
        )


class DealerPage(models.Model):
    """The public page of a verified car dealer (9.21), moderated like a master profile."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='dealer_page', verbose_name='Користувач',
    )
    # Made once, at the first publication, from the name the moderator approved; renaming keeps it.
    slug = models.SlugField('Адреса сторінки', max_length=100, unique=True, null=True, blank=True, editable=False)
    # Every field may stay empty in a draft.
    name = models.CharField('Назва салону', max_length=100, blank=True)
    description = models.TextField('Опис', max_length=3000, blank=True)
    city = models.ForeignKey(
        City, null=True, blank=True, on_delete=models.PROTECT, related_name='+', verbose_name='Місто',
    )
    address = models.CharField('Адреса', max_length=200, blank=True)
    working_hours = models.CharField('Графік роботи', max_length=200, blank=True)
    logo = SanitizedImageField('Логотип', upload_to=UuidUploadTo('dealers'), blank=True)

    status = models.CharField(
        'Статус', max_length=12, choices=DealerPageStatus.choices, default=DealerPageStatus.DRAFT,
    )
    moderation_comment = models.CharField('Причина відмови', max_length=500, blank=True)
    submitted_at = models.DateTimeField('Подано на модерацію', null=True, blank=True)
    # Grows with every edit by the dealer, so a moderator cannot approve a text he has not seen.
    content_revision = models.PositiveIntegerField('Версія вмісту', default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = DealerPageQuerySet.as_manager()

    class Meta:
        verbose_name = 'Сторінка автосалону'
        verbose_name_plural = 'Сторінки автосалонів'
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return self.name or f'Автосалон #{self.pk}'


class DealerContactView(models.Model):
    """One reveal of a salon's phone. The number itself is not stored; rows live CONTACT_VIEW_RETENTION_DAYS."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='dealer_contact_views',
        verbose_name='Користувач',
    )
    page = models.ForeignKey(
        DealerPage, on_delete=models.CASCADE, related_name='contact_views', verbose_name='Автосалон',
    )
    created_at = models.DateTimeField('Коли', default=timezone.now, db_index=True)

    class Meta:
        verbose_name = 'Перегляд телефону автосалону'
        verbose_name_plural = 'Перегляди телефонів автосалонів'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', 'created_at'], name='dcv_user_created_idx')]

    def __str__(self):
        return f'#{self.user_id} → автосалон #{self.page_id}'


# ─── Dealer's file for an address (9.22) ─────────────────────────────────────

class DealerFeed(models.Model):
    """The dealer's own CSV file the ads are kept in step with (local_listings/dealer_feed.py).

    ``url`` may hold a key: it is shown to the owner and in the admin, everywhere else use ``masked_url``.
    """
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='dealer_feed', verbose_name='Дилер')
    url = models.CharField('Адреса файлу', max_length=1000)
    submit_new = models.BooleanField(
        'Надсилати нові на модерацію', default=False, help_text='Інакше нові авто лишаються чернетками.')
    confirmed_at = models.DateTimeField('Право на публікацію підтверджено')
    paused = models.BooleanField('Призупинено після помилок', default=False)
    switched_off = models.BooleanField('Вимкнено адміністратором', default=False)
    failures = models.PositiveSmallIntegerField('Помилок поспіль', default=0)
    # What the server said about the file applied last; empty - the next run reads the file again.
    etag = models.CharField(max_length=200, blank=True, default='', editable=False)
    content_hash = models.CharField(max_length=64, blank=True, default='', editable=False)
    next_run_at = models.DateTimeField('Наступне оновлення', db_index=True)
    running_since = models.DateTimeField('Виконується з', null=True, blank=True, editable=False)
    created_at = models.DateTimeField('Додано', auto_now_add=True)

    class Meta:
        verbose_name = 'Файл дилера'
        verbose_name_plural = 'Файли дилерів'
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return f'Файл дилера #{self.pk}'

    @property
    def masked_url(self) -> str:
        return f'https://{urlsplit(self.url).hostname or "?"}/…'


class DealerFeedItem(models.Model):
    """An ad made by the feed. ``values`` are those of the file applied last: only their changes are written."""
    feed = models.ForeignKey(DealerFeed, on_delete=models.CASCADE, related_name='items')
    listing = models.OneToOneField(LocalListing, on_delete=models.CASCADE, related_name='feed_item')
    external_id = models.CharField(max_length=64)
    values = models.JSONField(default=dict)
    missing = models.BooleanField(default=False)  # the row was not in the file last time
    hidden_by_feed = models.BooleanField(default=False)  # so the feed may show the ad again when the row is back

    class Meta:
        constraints = [models.UniqueConstraint(fields=['feed', 'external_id'], name='dealerfeeditem_row_uniq')]

    def __str__(self):
        return f'feed #{self.feed_id}: listing #{self.listing_id}'


class DealerFeedRunStatus(models.TextChoices):
    RUNNING = 'running', 'Триває'
    DONE = 'done', 'Оновлено'
    UNCHANGED = 'unchanged', 'Файл не змінився'
    FAILED = 'failed', 'Не вдалося'
    REFUSED = 'refused', 'Файл не застосовано'


class DealerFeedTrigger(models.TextChoices):
    DAILY = 'daily', 'Щоденне'
    MANUAL = 'manual', 'Вручну'


class DealerFeedRun(models.Model):
    feed = models.ForeignKey(DealerFeed, on_delete=models.CASCADE, related_name='runs')
    trigger = models.CharField('Запуск', max_length=10, choices=DealerFeedTrigger.choices)
    status = models.CharField(
        'Результат', max_length=10, choices=DealerFeedRunStatus.choices, default=DealerFeedRunStatus.RUNNING)
    started_at = models.DateTimeField('Початок')
    finished_at = models.DateTimeField('Кінець', null=True, blank=True)
    error = models.CharField('Причина', max_length=500, blank=True, default='')
    total = models.PositiveIntegerField('Рядків', default=0)
    created = models.PositiveIntegerField('Створено', default=0)
    updated = models.PositiveIntegerField('Змінено', default=0)
    hidden = models.PositiveIntegerField('Приховано', default=0)
    submitted = models.PositiveIntegerField('Надіслано на модерацію', default=0)
    waiting_photos = models.PositiveIntegerField('Чекають на фото', default=0)
    problems = models.PositiveIntegerField('Рядків із зауваженнями', default=0)
    row_errors = models.JSONField('Зауваження', default=list, blank=True)

    class Meta:
        verbose_name = 'Оновлення з файлу дилера'
        verbose_name_plural = 'Оновлення з файлів дилерів'
        ordering = ['-started_at', '-pk']

    def __str__(self):
        return f'{self.get_status_display()} {self.started_at:%d.%m.%Y %H:%M}'
