from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from core.uploads import SanitizedImageField, UuidUploadTo


def price_to_usd(price, currency, rates=None, on_date=None):
    """Сумма в USD по последнему курсу не позже on_date (прямой X->USD или обратный USD->X); нет курса - None."""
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
    # 8.2: код КАТОТТГ (null - запись из seed_regions до импорта реестра).
    katottg = models.CharField(max_length=32, unique=True, null=True, blank=True, verbose_name='Код КАТОТТГ')
    is_active = models.BooleanField(default=True, verbose_name='Доступна для вибору')

    class Meta:
        verbose_name = 'Область'
        verbose_name_plural = 'Області'
        ordering = ['name']

    def __str__(self):
        return self.name


class City(models.Model):
    """Населений пункт (8.2): місто, селище, село з реєстру КАТОТТГ або з seed_regions (до імпорту).

    ``id`` не змінюється при імпорті: оголошення посилаються на пункт з PROTECT.
    """
    region = models.ForeignKey(Region, on_delete=models.CASCADE, related_name='cities', verbose_name='Область')
    name = models.CharField(max_length=100, verbose_name='Місто')
    slug = models.SlugField(max_length=100)
    katottg = models.CharField(max_length=32, unique=True, null=True, blank=True, verbose_name='Код КАТОТТГ')
    # Код виду пункту з файлу джерела (місто, селище, село...) - значення не хардкодяться.
    category = models.CharField(max_length=16, blank=True, verbose_name='Вид пункту')
    district_name = models.CharField(max_length=100, blank=True, verbose_name='Район')
    hromada_name = models.CharField(max_length=150, blank=True, verbose_name='Громада')
    search_name = models.CharField(max_length=100, blank=True, verbose_name="Ім'я для пошуку")
    is_major = models.BooleanField(default=False, verbose_name='Велике місто (швидкий список)')
    is_active = models.BooleanField(default=True, verbose_name='Доступний для вибору')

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

    @property
    def label(self) -> str:
        parts = [self.name, self.district_name, self.region.name if self.region_id else '']
        return ' · '.join(p for p in parts if p)

    def __str__(self):
        return f'{self.name} ({self.region.name})'


# ─── Тарифи просування ────────────────────────────────────────────────────────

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
        verbose_name='Ціна')  # підігнати під реальні ціни
    currency = models.CharField(
        max_length=3, choices=[('UAH', 'UAH'), ('USD', 'USD'), ('EUR', 'EUR')], default='UAH', verbose_name='Валюта')
    duration_days = models.PositiveIntegerField(default=30, verbose_name='Днів дії')
    description = models.TextField(blank=True, verbose_name='Опис')
    active = models.BooleanField(default=True, verbose_name='Активний')
    is_confirmed = models.BooleanField(
        default=False, verbose_name='Ціну підтверджено власником',
        help_text='Без підтвердження бойова оплата (LIQPAY_SANDBOX=false) неможлива; ціна вважається демо.')

    class Meta:
        verbose_name = 'Тариф просування'
        verbose_name_plural = 'Тарифи просування'
        ordering = ['type', 'price']
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gt=0), name='promotiontariff_price_gt_0'),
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
        if errors:
            raise ValidationError(errors)


# ─── Оголошення ───────────────────────────────────────────────────────────────

# Имя канала Telegram без @ (9.57): латиница, цифры, _; 5-32 символа, первая - буква. Из него строится ссылка t.me.
TELEGRAM_CHANNEL_RE = r'^[A-Za-z][A-Za-z0-9_]{4,31}\Z'
validate_telegram_channel = RegexValidator(
    TELEGRAM_CHANNEL_RE,
    "Лише ім'я каналу Telegram: латиниця, цифри та _, 5-32 символи, перша літера - буква (без @ і посилань).",
)


class BlockedSource(models.TextChoices):
    """4.3a (G1.3): кто заблокировал объявление; от источника зависит, кто и когда может снять блокировку."""
    MODERATOR = 'moderator', 'Модератор'
    REPORT = 'report', 'Скарга'
    USER_BAN = 'user_ban', 'Блокування користувача'


class SoldChannel(models.TextChoices):
    ON_SITE = 'on_site', 'На сайті'
    OFF_SITE = 'off_site', 'Поза сайтом'


class SoldWhereOption(models.Model):
    """4.3a (G4.3): вариант опроса «Де продали?»; правится в админке, удаление использованного запрещено (PROTECT)."""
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

    class Status(models.TextChoices):
        DRAFT = 'draft', 'Чернетка'
        ACTIVE = 'active', 'Активне'
        PENDING = 'pending', 'На модерації'
        REJECTED = 'rejected', 'Відхилено'
        EXPIRED = 'expired', 'Закінчилося'
        SOLD = 'sold', 'Продано'
        HIDDEN = 'hidden', 'Приховане'
        # 4.3a: blocked - блокировка модератором/баном (снимает только модератор), deleted - мягкое удаление владельцем.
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
    year = models.PositiveSmallIntegerField(verbose_name='Рік')
    mileage_km = models.PositiveIntegerField(verbose_name='Пробіг, км')
    engine_cc = models.PositiveIntegerField(null=True, blank=True, verbose_name="Об'єм двигуна, куб.см")
    fuel_type = models.CharField(max_length=20, choices=FuelType.choices, verbose_name='Тип палива')
    transmission = models.CharField(max_length=20, choices=Transmission.choices, verbose_name='КПП')
    body_type = models.CharField(max_length=20, choices=BodyType.choices, verbose_name='Тип кузова')
    condition = models.CharField(
        max_length=20, choices=Condition.choices, default=Condition.USED, verbose_name='Стан'
    )
    price = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Ціна')
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.UAH, verbose_name='Валюта'
    )
    # 6.7 (05-Q3): цена в USD по курсу на момент сохранения - единая шкала для фильтра и сортировки.
    # Пусто, если курса нет (такое объявление не попадает в фильтр по цене). На лету курс не применяется.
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
    # Телефон — не повертається в публічному списку (захист контактів — C2C-промт 6)
    contact_phone = models.CharField(max_length=20, blank=True, verbose_name='Телефон')
    # ── Модерація ──
    rejection_reason = models.TextField(blank=True, verbose_name='Причина відхилення')
    moderated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='moderated_local_listings',
        verbose_name='Перевірив',
    )
    moderated_at = models.DateTimeField(null=True, blank=True, verbose_name='Дата модерації')
    # ── Згода з правилами розміщення ──
    agreed_to_rules = models.BooleanField(default=False, verbose_name='Погодився з правилами')
    # 8.5 (N6.1): продавец подтвердил «авто не в розыске, не в залоге, документы есть» - время для спора.
    legal_confirmed = models.BooleanField(default=False, verbose_name='Підтверджено: не в розшуку/заставі')
    legal_confirmed_at = models.DateTimeField(null=True, blank=True, verbose_name='Коли підтверджено')
    agreed_to_rules_at = models.DateTimeField(null=True, blank=True, verbose_name='Дата згоди')
    # ── Термін дії ──
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True, verbose_name='Дійсне до')
    expiry_warned = models.BooleanField(default=False, verbose_name='Попередження надіслано')
    # 4.3a (G2.4): отдельный флаг напоминания «сегодня заканчивается».
    expiry_final_warned = models.BooleanField(default=False, verbose_name='Нагадування в день завершення надіслано')
    # 4.3a (Q9): сколько раз владелец продлил бесплатно (статистика; лимит - LISTING_FREE_RENEWALS).
    free_renewals_used = models.PositiveIntegerField(default=0, verbose_name='Безкоштовних продовжень')
    # ── Блокування (4.3a, G1.3) ──
    blocked_reason = models.CharField(max_length=500, blank=True, verbose_name='Причина блокування')
    blocked_at = models.DateTimeField(null=True, blank=True, verbose_name='Заблоковано')
    blocked_source = models.CharField(
        max_length=20, choices=BlockedSource.choices, blank=True, verbose_name='Джерело блокування')
    status_before_block = models.CharField(max_length=20, blank=True, verbose_name='Статус до блокування')
    # ── Продано (4.3a, F6/G4.3) ──
    sold_at = models.DateTimeField(null=True, blank=True, verbose_name='Продано')
    sold_channel = models.CharField(max_length=20, choices=SoldChannel.choices, blank=True, verbose_name='Де продано')
    sold_where = models.ForeignKey(
        SoldWhereOption, on_delete=models.PROTECT, null=True, blank=True, related_name='listings',
        verbose_name='Опитування "Де продали?"',
    )
    # ── Платне просування ──
    promoted_until = models.DateTimeField(null=True, blank=True, db_index=True, verbose_name='ТОП до')
    bumped_at = models.DateTimeField(null=True, blank=True, verbose_name='Піднято')
    # ── Антиспам ──
    has_contact_in_text = models.BooleanField(default=False, db_index=True, verbose_name='Контакт у тексті (антиспам)')

    # 9.57: канал Telegram, откуда staff внёс объявление (пилот каналов). Публично показывается бейдж «від @канал».
    source_channel = models.CharField(
        max_length=32, blank=True, validators=[validate_telegram_channel], verbose_name='Канал-джерело (@username)',
        help_text='Без @ і посилань. Лише для оголошень, внесених вручну за письмовою згодою каналу; '
                  "це ім'я каналу, а не особистий акаунт людини.",
    )

    # Источник визита на момент подачи (2.14): не меняется при редактировании, в API не отдаётся.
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
        ]

    def clean_fields(self, exclude=None):
        # Админ вводит «@name»: нормализуем до проверки формата.
        self.source_channel = (self.source_channel or '').strip().removeprefix('@')
        super().clean_fields(exclude=exclude)

    def save(self, *args, **kwargs):
        # 4.3a (20-G2): срок идёт от одобрения (approve_listing); сразу ставится только объявлению, внесённому
        # как active (staff/seed), - иначе оно не имело бы срока вовсе.
        if not self.pk and self.expires_at is None and self.status == self.Status.ACTIVE:
            days = getattr(settings, 'LOCAL_LISTING_EXPIRY_DAYS', 60)
            self.expires_at = timezone.now() + timedelta(days=days)
        update_fields = kwargs.get('update_fields')
        if update_fields is None or {'price', 'currency'} & set(update_fields):
            self.price_usd = price_to_usd(self.price, self.currency)
            if update_fields is not None:
                kwargs['update_fields'] = [*update_fields, 'price_usd']
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.make} {self.model} {self.year} — {self.price} {self.currency} [{self.status}]'


class ListingPriceHistory(models.Model):
    """8.6 (D5.1): история цены с первого дня (потом не восстановить). Только запись; витрина - 9.7."""
    listing = models.ForeignKey(
        LocalListing, on_delete=models.CASCADE, related_name='price_history', verbose_name='Оголошення',
    )
    price = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Ціна')
    currency = models.CharField(max_length=3, verbose_name='Валюта')
    changed_at = models.DateTimeField(default=timezone.now, verbose_name='Коли')

    class Meta:
        verbose_name = 'Ціна (історія)'
        verbose_name_plural = 'Історія цін'
        ordering = ['-changed_at', '-pk']

    def __str__(self):
        return f'#{self.listing_id}: {self.price} {self.currency}'


class ContactView(models.Model):
    """Факт показа телефона (4.5a, 05-S6). Ни номера, ни user-agent, ни IP в открытом виде.

    Гость: user=None, is_guest=True, ip_hash - HMAC-SHA256(PHONE_LOG_IP_SALT, ip). Хранится
    CONTACT_VIEW_RETENTION_DAYS дней (cleanup_contact_views).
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
    # Тип по содержимому, без EXIF, uuid-имя (задача 1.10, core/uploads.py).
    image = SanitizedImageField(
        upload_to=UuidUploadTo('local_listings'), max_size_setting='LOCAL_LISTING_PHOTO_MAX_SIZE_MB',
        null=True, blank=True, verbose_name='Фото',
    )
    # 8.4: миниатюра для списков (null - фото до 8.4, см. regenerate_listing_photos).
    thumbnail = SanitizedImageField(
        upload_to=UuidUploadTo('local_listings/thumbs'), max_size_setting='LOCAL_LISTING_PHOTO_MAX_SIZE_MB',
        null=True, blank=True, verbose_name='Мініатюра',
    )
    source_url = models.CharField(max_length=500, blank=True, verbose_name='URL фото')
    is_primary = models.BooleanField(default=False, verbose_name='Головне фото')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Фото оголошення'
        verbose_name_plural = 'Фото оголошень'
        ordering = ['-is_primary', 'created_at']

    def __str__(self):
        return f'Фото #{self.pk} для {self.listing}'


class PendingLocalListingProxy(LocalListing):
    """Proxy for the «Черга модерації» admin section; it has its own content type and permissions (1.11, 4.5b)."""
    class Meta:
        proxy = True
        verbose_name = 'Оголошення на модерації'
        verbose_name_plural = 'Черга модерації'
