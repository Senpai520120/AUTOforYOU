from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models

from .us_states import US_STATES


class DateRangeModel(models.Model):
    """Tariff with a validity period (02-Q4).

    valid_to >= valid_from is checked both by clean() and by the CheckConstraint in the DB. The periods of
    records with the same key (overlap_key_fields) must not overlap - checked in clean() (admin). If an
    overlap
    still exists (data bypassing clean), the calculator takes the record with the latest valid_from.
    """
    valid_from = models.DateField(verbose_name='Діє з')
    valid_to = models.DateField(null=True, blank=True, verbose_name='Діє до')
    # 2.6 (02-C2): while there are unchecked rates among the applied ones, the site shows a demo banner.
    is_verified = models.BooleanField(default=False, verbose_name='Перевірено власником')

    overlap_key_fields: tuple = ()

    class Meta:
        abstract = True
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=models.F('valid_from')),
                name='%(app_label)s_%(class)s_valid_range',
            ),
        ]

    def clean(self):
        super().clean()
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValidationError({'valid_to': 'Дата «по» не може бути раніше дати «з».'})
        if self.valid_from is None or self.overlap_key_fields is None:
            return
        same_key = type(self)._default_manager.filter(
            **{f: getattr(self, f) for f in self.overlap_key_fields}
        ).exclude(pk=self.pk)
        # Overlap of [from, to] and [other.from, other.to]; None = no end.
        same_key = same_key.filter(models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=self.valid_from))
        if self.valid_to is not None:
            same_key = same_key.filter(valid_from__lte=self.valid_to)
        clash = same_key.order_by('valid_from').first()
        if clash is not None:
            raise ValidationError(
                f'Період перетинається з іншим записом (id={clash.pk}, з {clash.valid_from}'
                f'{f" по {clash.valid_to}" if clash.valid_to else ""}). Закрийте старий запис датою «по».'
            )


def _periods_overlap(a, b) -> bool:
    """Periods [valid_from, valid_to] overlap (valid_to=None - no end)."""
    return ((b.valid_to is None or b.valid_to >= a.valid_from)
            and (a.valid_to is None or a.valid_to >= b.valid_from))


def tiers_overlap(a, b) -> bool:
    """Two tiers of the same key (auction/member/payment/title) overlap both by period and by rate.

    The bounds bid_min..bid_max are INCLUSIVE (as in calculator.lookup_tier: bid_min <= bid <= bid_max),
    so 0-999.99 and 1000-... are adjacent, while 0-1000 and 1000-... overlap. bid_max=None - no upper limit.
    """
    key = ('auction', 'member_type', 'payment_type', 'title_type')
    if any(getattr(a, f) != getattr(b, f) for f in key):
        return False
    if not _periods_overlap(a, b):
        return False
    return ((a.bid_max is None or b.bid_min <= a.bid_max)
            and (b.bid_max is None or a.bid_min <= b.bid_max))


class AuctionSourceModel(models.Model):
    """Origin of the auction rates (9.51, step d): the source page and the date of the last check against it."""
    source_url = models.URLField(
        'Джерело (сторінка тарифів)', max_length=300, blank=True,
        help_text='Публічна сторінка аукціону, з якої взято ставку. Порожньо - ставка не звірена із джерелом.',
    )
    checked_at = models.DateField(
        'Звірено з джерелом', null=True, blank=True,
        help_text='Коли ставку востаннє зіставляли з джерелом. Старше 90 днів - калькулятор це позначає.',
    )

    class Meta:
        abstract = True


class AuctionFeeTier(AuctionSourceModel, DateRangeModel):
    """
    Auction tier buyer fee.
    # baseline — check against the official grid and the broker's tariff
    """
    class Auction(models.TextChoices):
        COPART = 'copart', 'Copart'
        IAAI = 'iaai', 'IAAI'

    class MemberType(models.TextChoices):
        PUBLIC = 'public', 'Публічний'
        LICENSED = 'licensed', 'Ліцензований дилер'
        BROKER = 'broker', 'Брокер'

    class PaymentType(models.TextChoices):
        SECURED = 'secured', 'Гарантований (secured)'
        UNSECURED = 'unsecured', 'Негарантований (unsecured)'

    class TitleType(models.TextChoices):
        CLEAN = 'clean', 'Чистий (clean)'
        SALVAGE = 'salvage', 'Salvage / Rebuildable'
        ANY = 'any', 'Будь-який (не розрізняється)'

    auction = models.CharField(max_length=10, choices=Auction.choices, verbose_name='Аукцион')
    member_type = models.CharField(max_length=10, choices=MemberType.choices, default=MemberType.PUBLIC, verbose_name='Тип учасника')
    payment_type = models.CharField(max_length=10, choices=PaymentType.choices, default=PaymentType.SECURED, verbose_name='Тип оплати')
    title_type = models.CharField(max_length=10, choices=TitleType.choices, default=TitleType.ANY, verbose_name='Тип титулу')
    bid_min = models.DecimalField(max_digits=10, decimal_places=2, verbose_name='Ставка від ($)')
    bid_max = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, verbose_name='Ставка до ($, порожньо=без ліміту)')
    # Exactly one of the two:
    fee_flat = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True, verbose_name='Фикс. сбор ($)')
    fee_percent = models.DecimalField(max_digits=6, decimal_places=4, null=True, blank=True, verbose_name='% від ставки (напр. 0.0600 = 6%)')

    overlap_key_fields = ('auction', 'member_type', 'payment_type', 'title_type', 'bid_min')

    class Meta(DateRangeModel.Meta):
        verbose_name = 'Діапазон збору покупця'
        verbose_name_plural = 'Діапазони збору покупця'
        ordering = ['auction', 'member_type', 'bid_min']

    def clean(self):
        super().clean()
        flat_set = self.fee_flat is not None
        pct_set = self.fee_percent is not None
        if flat_set == pct_set:
            raise ValidationError('Вкажіть рівно одне з двох: fee_flat або fee_percent.')
        if self.bid_min is not None and self.valid_from is not None:
            candidates = type(self)._default_manager.filter(
                auction=self.auction, member_type=self.member_type,
                payment_type=self.payment_type, title_type=self.title_type,
            ).exclude(pk=self.pk)
            if any(tiers_overlap(self, other) for other in candidates):
                raise ValidationError({'bid_min': 'Діапазон перетинається з існуючим тиром'})

    def __str__(self):
        fee_str = f'${self.fee_flat}' if self.fee_flat is not None else f'{(self.fee_percent * 100).normalize()}%'
        return (
            f'{self.auction} [{self.member_type}/{self.payment_type}/{self.title_type}] '
            f'${self.bid_min}–{self.bid_max or "∞"} → {fee_str}'
        )


def fixed_fees_overlap(a, b) -> bool:
    """Two fees of the same key (auction/type/title) overlap both by period and by bid range.

    bid_min=None - the fee does not depend on the price (the whole range). Boundaries INCLUSIVE,
    bid_max=None - no limit.
    """
    if (a.auction, a.fee_type, a.title_type) != (b.auction, b.fee_type, b.title_type):
        return False
    if not _periods_overlap(a, b):
        return False
    if a.bid_min is None or b.bid_min is None:
        return True
    return ((a.bid_max is None or b.bid_min <= a.bid_max)
            and (b.bid_max is None or a.bid_min <= b.bid_max))


class AuctionFixedFee(AuctionSourceModel, DateRangeModel):
    """
    Auction fees that do not depend on the buyer fee tier: gate, environmental, virtual bid, title handling.
    The virtual bid of auctions depends on the price (9.51): then bid_min/bid_max are set, otherwise empty.
    # baseline — check against the official grid and the broker's tariff
    """
    class FeeType(models.TextChoices):
        GATE = 'gate', 'Gate / Service fee'
        ENVIRONMENTAL = 'environmental', 'Environmental fee'
        VIRTUAL_BID = 'virtual_bid', 'Virtual bid fee'
        TITLE_HANDLING = 'title_handling', 'Title handling fee'

    class TitleType(models.TextChoices):
        CLEAN = 'clean', 'Чистий (clean)'
        SALVAGE = 'salvage', 'Salvage / Rebuildable'
        ANY = 'any', 'Будь-який'

    auction = models.CharField(max_length=10, choices=AuctionFeeTier.Auction.choices, verbose_name='Аукцион')
    fee_type = models.CharField(max_length=20, choices=FeeType.choices, verbose_name='Тип сбора')
    title_type = models.CharField(
        max_length=10, choices=TitleType.choices, default=TitleType.ANY,
        verbose_name='Тип титулу (важливо для gate fee)',
    )
    amount = models.DecimalField(max_digits=8, decimal_places=2, verbose_name='Сумма ($)')
    # Price-based fee (virtual bid): the range of the final bid, boundaries inclusive, bid_max=None - no limit.
    # Both boundaries empty - the fee does not depend on the price. Boundaries with cents (49.99),
    # so that 399.50 does not fall through.
    bid_min = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, verbose_name='Ставка від ($)')
    bid_max = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                  verbose_name='Ставка до ($, порожньо=без ліміту)')

    overlap_key_fields = None  # clean() checks the overlap itself: key + period + bid range

    class Meta(DateRangeModel.Meta):
        verbose_name = 'Фіксований збір аукціону'
        verbose_name_plural = 'Фіксовані збори аукціонів'
        ordering = ['auction', 'fee_type', 'title_type', 'bid_min']

    def clean(self):
        super().clean()
        if self.bid_min is None and self.bid_max is not None:
            raise ValidationError({'bid_min': 'Задайте «Ставка від» або приберіть «Ставка до».'})
        if self.bid_min is not None and self.bid_max is not None and self.bid_max < self.bid_min:
            raise ValidationError({'bid_max': 'Верхня межа не може бути меншою за нижню.'})
        if self.valid_from is None:
            return
        same_key = type(self)._default_manager.filter(
            auction=self.auction, fee_type=self.fee_type, title_type=self.title_type,
        ).exclude(pk=self.pk)
        clash = next((o for o in same_key.order_by('valid_from') if fixed_fees_overlap(self, o)), None)
        if clash is not None:
            raise ValidationError(
                f'Збір перетинається з іншим записом (id={clash.pk}, з {clash.valid_from}'
                f'{f" по {clash.valid_to}" if clash.valid_to else ""}). Закрийте старий запис датою «по» '
                f'або розведіть діапазони ставки.'
            )

    def __str__(self):
        rng = f' ${self.bid_min}–{self.bid_max or "∞"}' if self.bid_min is not None else ''
        return f'{self.auction} {self.fee_type} [{self.title_type}]{rng}: ${self.amount} ({self.valid_from})'


class UsLandRoute(DateRangeModel):
    auction_location = models.CharField(max_length=100, verbose_name='Локація аукціону')
    us_port = models.CharField(max_length=50, verbose_name='Порт США')
    # 10.17: Ukrainian names for the calculator form; empty - the name from the code is shown.
    auction_location_uk = models.CharField('Локація аукціону (укр.)', max_length=100, blank=True, default='')
    us_port_uk = models.CharField('Порт США (укр.)', max_length=100, blank=True, default='')
    cost_usd = models.DecimalField(max_digits=8, decimal_places=2, verbose_name='Вартість ($)')

    overlap_key_fields = ('auction_location', 'us_port')

    class Meta(DateRangeModel.Meta):
        verbose_name = 'Доставка по США'
        verbose_name_plural = 'Доставка по США'

    def __str__(self):
        return f'{self.auction_location} → {self.us_port}: ${self.cost_usd}'


class UsStateRegion(models.Model):
    """Which tariff region (`UsLandRoute.auction_location`) a state of the auction yard belongs to.

    No rows - the calculator offers no state choice. A state without a row has no tariff: nothing is assumed.
    """
    state = models.CharField('Штат', max_length=2, unique=True, choices=US_STATES)
    region = models.CharField(
        'Регіон', max_length=100,
        help_text='Та сама «Локація аукціону», що в тарифах «Сухопутна логістика США» (USLandRoute). '
                  'Загальний тариф «решта США» - лише якщо вказати тут general.')
    is_active = models.BooleanField('Активно', default=True)

    class Meta:
        ordering = ['state']
        verbose_name = 'Штат і регіон доставки'
        verbose_name_plural = 'Штати та регіони доставки'

    def __str__(self):
        return f'{self.state} → {self.region}'


class OceanFreightRate(DateRangeModel):
    # EU port - data (02-C4): a new port is added as a route in the admin, without code changes.
    us_port = models.CharField(max_length=50, verbose_name='Порт США')
    eu_port = models.CharField(max_length=20, verbose_name='Порт ЕС', help_text='Наприклад: klaipeda, gdansk')
    # 10.17: Ukrainian names of ports for the calculator form; empty - the name from the code.
    us_port_uk = models.CharField('Порт США (укр.)', max_length=100, blank=True, default='')
    eu_port_uk = models.CharField('Порт ЄС (укр.)', max_length=100, blank=True, default='')
    cost_usd = models.DecimalField(max_digits=8, decimal_places=2, verbose_name='Вартість ($)')

    overlap_key_fields = ('us_port', 'eu_port')

    class Meta(DateRangeModel.Meta):
        verbose_name = 'Доставка морем'
        verbose_name_plural = 'Доставка морем'

    def __str__(self):
        return f'{self.us_port} → {self.eu_port}: ${self.cost_usd}'


class EuToUaDeliveryRate(DateRangeModel):
    eu_port = models.CharField(max_length=20, verbose_name='Порт ЕС', help_text='Наприклад: klaipeda, gdansk')
    cost_usd = models.DecimalField(max_digits=8, decimal_places=2, verbose_name='Вартість ($)')

    overlap_key_fields = ('eu_port',)

    class Meta(DateRangeModel.Meta):
        verbose_name = 'Доставка ЄС → Україна'
        verbose_name_plural = 'Доставка ЄС → Україна'

    def __str__(self):
        return f'{self.eu_port} → UA: ${self.cost_usd}'


class UaDeliveryRate(DateRangeModel):
    """Delivery in Ukraine to a city/zone (2.7, Q6): an amount or «уточнюйте» - then the calculation shows
«уточнюється менеджером»."""
    destination = models.CharField('Місто або зона', max_length=100)
    eu_port = models.CharField('Порт ЄС', max_length=20, blank=True,
                               help_text='Порожньо - з будь-якого порту ЄС.')
    cost_usd = models.DecimalField('Вартість ($)', max_digits=8, decimal_places=2, null=True, blank=True,
                                   validators=[MinValueValidator(0)])
    quote_on_request = models.BooleanField('Уточнюйте (ціна за запитом)', default=False)
    sort_order = models.PositiveSmallIntegerField('Порядок', default=0)

    overlap_key_fields = ('destination', 'eu_port')

    class Meta(DateRangeModel.Meta):
        verbose_name = 'Доставка по Україні'
        verbose_name_plural = 'Доставка по Україні'
        ordering = ['sort_order', 'destination']
        constraints = [
            *DateRangeModel.Meta.constraints,
            models.CheckConstraint(
                condition=(models.Q(quote_on_request=True) | models.Q(cost_usd__isnull=False))
                & (models.Q(cost_usd__isnull=True) | models.Q(cost_usd__gte=0)),
                name='pricing_uadeliveryrate_cost_or_quote',
            ),
        ]

    def clean(self):
        super().clean()
        if not self.quote_on_request and self.cost_usd is None:
            raise ValidationError({'cost_usd': 'Вкажіть вартість або позначте «Уточнюйте».'})

    def __str__(self):
        price = 'уточнюйте' if self.quote_on_request else f'${self.cost_usd}'
        return f'{self.destination}{f" (з {self.eu_port})" if self.eu_port else ""}: {price}'


class RepairCostRange(DateRangeModel):
    """Repair estimate by damage type (9.60): a range shown next to the «під ключ» total, never added to it."""
    damage_type = models.CharField('Тип пошкодження', max_length=100,
                                   help_text='Назва, яку бачить відвідувач у калькуляторі.')
    min_usd = models.DecimalField('Ремонт від ($)', max_digits=8, decimal_places=2,
                                  validators=[MinValueValidator(0)])
    max_usd = models.DecimalField('Ремонт до ($)', max_digits=8, decimal_places=2,
                                  validators=[MinValueValidator(0)])
    sort_order = models.PositiveSmallIntegerField('Порядок', default=0)

    overlap_key_fields = ('damage_type',)

    class Meta(DateRangeModel.Meta):
        verbose_name = 'Орієнтовна вартість ремонту'
        verbose_name_plural = 'Орієнтовна вартість ремонту'
        ordering = ['sort_order', 'damage_type']
        constraints = [
            *DateRangeModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(min_usd__gte=0) & models.Q(max_usd__gte=models.F('min_usd')),
                name='pricing_repaircostrange_min_max',
            ),
        ]

    def clean(self):
        super().clean()
        if self.min_usd is not None and self.max_usd is not None and self.max_usd < self.min_usd:
            raise ValidationError({'max_usd': 'Сума «до» не може бути меншою за суму «від».'})

    def __str__(self):
        return f'{self.damage_type}: ${self.min_usd} - ${self.max_usd}'


class FeeMode(models.TextChoices):
    """Broker service mode (2.7, Q6): a fixed amount or a % of the auction purchase price."""
    FIXED = 'fixed', 'Фіксована сума'
    PERCENT = 'percent', 'Відсоток від ціни на аукціоні'


class BrokerServiceFee(DateRangeModel):
    """Broker service item (2.7): «Послуги брокера», «Сертифікація», «Реєстрація»...

    The percentage base is always the same: the car's auction purchase price (step 14 decision),
    not the total and not the customs value.
    """
    title = models.CharField('Назва', max_length=100)
    fee_mode = models.CharField('Режим', max_length=10, choices=FeeMode.choices, default=FeeMode.FIXED)
    amount_usd = models.DecimalField('Сума ($)', max_digits=8, decimal_places=2, null=True, blank=True,
                                     validators=[MinValueValidator(0)])
    percent = models.DecimalField('Відсоток від ціни на аукціоні', max_digits=5, decimal_places=2,
                                  null=True, blank=True, help_text='Наприклад, 2 = 2%.',
                                  validators=[MinValueValidator(0), MaxValueValidator(100)])
    sort_order = models.PositiveSmallIntegerField('Порядок', default=0)

    overlap_key_fields = ('title',)

    class Meta(DateRangeModel.Meta):
        verbose_name = 'Послуга брокера'
        verbose_name_plural = 'Послуги брокера'
        ordering = ['sort_order', 'title']
        constraints = [
            *DateRangeModel.Meta.constraints,
            models.CheckConstraint(
                condition=(models.Q(fee_mode='fixed', amount_usd__isnull=False, amount_usd__gte=0, percent__isnull=True)
                           | models.Q(fee_mode='percent', percent__isnull=False, percent__gte=0, percent__lte=100,
                                    amount_usd__isnull=True)),
                name='pricing_brokerservicefee_mode_fields',
            ),
        ]

    def clean(self):
        super().clean()
        if self.fee_mode == FeeMode.FIXED and (self.amount_usd is None or self.percent is not None):
            raise ValidationError('Режим «Фіксована сума»: заповніть суму, відсоток залиште порожнім.')
        if self.fee_mode == FeeMode.PERCENT and (self.percent is None or self.amount_usd is not None):
            raise ValidationError('Режим «Відсоток»: заповніть відсоток, суму залиште порожньою.')

    def __str__(self):
        value = f'${self.amount_usd}' if self.fee_mode == FeeMode.FIXED else f'{self.percent}% від ціни аукціону'
        return f'{self.title}: {value}'


class RateSource(models.TextChoices):
    """Origin of the rate (2.6): a `demo` rate from the seed turns on the demo banner."""
    NBU = 'nbu', 'НБУ'
    MANUAL = 'manual', 'Вручну'
    DEMO = 'demo', 'Демо (сид)'


class ExchangeRate(models.Model):
    from_currency = models.CharField(max_length=3, verbose_name='З валюти')
    to_currency = models.CharField(max_length=3, verbose_name='У валюту')
    rate = models.DecimalField(max_digits=14, decimal_places=6, verbose_name='Курс',
                               validators=[MinValueValidator(Decimal('0.000001'))])
    date = models.DateField(verbose_name='Дата')
    source = models.CharField(max_length=10, choices=RateSource.choices, default=RateSource.MANUAL,
                              verbose_name='Джерело')

    class Meta:
        verbose_name = 'Курс валют'
        verbose_name_plural = 'Курси валют'
        ordering = ['-date']
        unique_together = [('from_currency', 'to_currency', 'date')]
        constraints = [models.CheckConstraint(condition=models.Q(rate__gt=0), name='exchangerate_rate_gt_0')]

    def __str__(self):
        return f'{self.from_currency}/{self.to_currency} = {self.rate} ({self.date})'


class CustomsExciseRate(DateRangeModel):
    class FuelType(models.TextChoices):
        PETROL = 'petrol', 'Бензин'
        DIESEL = 'diesel', 'Дизель'
        ELECTRIC = 'electric', 'Електро'
        HYBRID = 'hybrid', 'Гібрид (HEV)'
        PHEV = 'phev', 'Гібрид (PHEV, plug-in)'

    fuel_type = models.CharField(max_length=10, choices=FuelType.choices, verbose_name='Тип пального')
    # Engine volume range to separate rates (e.g. petrol ≤3000 vs >3000)
    engine_cc_min = models.IntegerField(default=0, verbose_name='Об’єм від (см³)')
    engine_cc_max = models.IntegerField(null=True, blank=True, verbose_name='Об’єм до (см³, порожньо=без ліміту)')
    # Excise rate for ICE: EUR per each 100 cm³ × (engine_cc/100) × age_coeff
    # Source: Ukrainian customs rates, valid for Jan–June 2026;
    # the customs broker confirms the final figure
    eur_per_100cc = models.DecimalField(max_digits=8, decimal_places=4, default=0, verbose_name='EUR за кожні 100 см³ (ДВЗ)')
    # Excise rate for an electric car: EUR per kWh of battery capacity
    # Source: Ukrainian customs rates, valid for Jan–June 2026;
    # the customs broker confirms the final figure
    ev_excise_eur_per_kwh = models.DecimalField(
        max_digits=8, decimal_places=4, default='1.0000', null=True, blank=True,
        verbose_name='EUR за кВт·год (електро, порожньо=не застосовується)',
    )
    duty_rate = models.DecimalField(max_digits=5, decimal_places=4, default='0.1000', verbose_name='Ставка мита (10%=0.1000)')
    vat_rate = models.DecimalField(max_digits=5, decimal_places=4, default='0.2000', verbose_name='НДС (20%=0.2000)')

    overlap_key_fields = ('fuel_type', 'engine_cc_min')

    class Meta(DateRangeModel.Meta):
        verbose_name = 'Ставка акцизу й мита'
        verbose_name_plural = 'Ставки акцизу й мита'

    def __str__(self):
        cc_range = f'{self.engine_cc_min}–{self.engine_cc_max or "∞"} cc'
        return f'Акциз {self.fuel_type} [{cc_range}]: {self.eur_per_100cc} EUR/100cc ({self.valid_from})'


class PensionFundBracket(DateRangeModel):
    min_value_uah = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='Вартість від (грн)')
    max_value_uah = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                        verbose_name='Вартість до (грн, порожньо=без ліміту)')
    # CHECK against the current Ukrainian legislation
    rate = models.DecimalField(max_digits=5, decimal_places=4, verbose_name='Ставка пенсійного збору')

    overlap_key_fields = ('min_value_uah',)

    class Meta(DateRangeModel.Meta):
        verbose_name = 'Ставка пенсійного збору'
        verbose_name_plural = 'Ставки пенсійного збору'
        ordering = ['min_value_uah']

    def __str__(self):
        return f'Пенсійний: {self.min_value_uah}–{self.max_value_uah or "∞"} грн @ {self.rate}'


class PensionBase(models.TextChoices):
    """Base for the pension levy (Q5). The broker decides in the admin which one is correct under the law."""
    AUCTION_PRICE = 'auction_price', 'Ціна аукціону × курс'
    CUSTOMS_VALUE = 'customs_value', 'Митна вартість, грн'
    CUSTOMS_VALUE_WITH_TAXES = 'customs_value_with_taxes', 'Митна вартість + мито + акциз + ПДВ'
    TOTAL_BEFORE_PENSION = 'total_before_pension', 'Повна вартість до збору (логістика + податки)'


class CustomsCalcRule(DateRangeModel):
    """Customs rule (2.5, Q5): formulas that depend on legislation are data, not code.

    # CHECK against the current legislation: the broker confirms the default values or changes them
    and sets «Звірено з брокером».
    """
    pension_bracket_base = models.CharField(
        'База вибору брекету пенсійного збору', max_length=32, choices=PensionBase.choices,
        default=PensionBase.CUSTOMS_VALUE,
        help_text='За якою сумою обирається ставка (3/4/5%). За замовчуванням - митна вартість '
                  '(п. 13 Порядку № 1740).',
    )
    pension_rate_base = models.CharField(
        'База нарахування пенсійного збору', max_length=32, choices=PensionBase.choices,
        default=PensionBase.CUSTOMS_VALUE,
        help_text='Від якої суми рахується збір. За замовчуванням - митна вартість, без ПДВ '
                  '(п. 13 Порядку № 1740).',
    )
    customs_value_includes_eu_to_ua = models.BooleanField(
        'Митна вартість включає доставку ЄС → Україна', default=False,
        help_text='Вимкнено: митна вартість = аукціон + США + фрахт до порту ЄС.',
    )
    customs_value_includes_auction_fees = models.BooleanField(
        'Митна вартість включає збори аукціону', default=False,
        help_text='Вимкнено: збори аукціону (buyer, gate, environmental тощо) не входять у митну вартість. '
                  'Вмикати лише за висновком брокера (задача 2.19).',
    )
    age_coeff_min = models.PositiveSmallIntegerField(
        'Віковий коефіцієнт: мінімум', default=1, help_text='Коефіцієнт не менше цього числа.')
    age_coeff_max = models.PositiveSmallIntegerField(
        'Віковий коефіцієнт: максимум', default=15, help_text='Коефіцієнт не більше цього числа.')
    age_offset_years = models.PositiveSmallIntegerField(
        'Віковий коефіцієнт: зсув, років', default=1,
        help_text='Вік = рік розрахунку − рік випуску − зсув. Калькулятор митниці рахує зі зсувом 1.',
    )
    confirmed_by_broker = models.BooleanField(
        'Звірено з брокером', default=False,
        help_text='Поки не відмічено, сайт показує «орієнтовний розрахунок». Відмітити після звірки цифр.',
    )
    confirmed_at = models.DateField('Дата звірки', null=True, blank=True)
    note = models.TextField(
        'Примітка', blank=True,
        default='Зсув віку - за калькулятором митниці, база пенсійного збору - за п. 13 Порядку № 1740. '
                'Решту значень підтверджує митний брокер.',
    )

    overlap_key_fields = ()  # one rule per date

    class Meta(DateRangeModel.Meta):
        verbose_name = 'Правило розмитнення'
        verbose_name_plural = 'Правила розмитнення'
        ordering = ['-valid_from']

    def clean(self):
        super().clean()
        if self.age_coeff_min is not None and self.age_coeff_max is not None and self.age_coeff_min > self.age_coeff_max:
            raise ValidationError({'age_coeff_max': 'Максимум не може бути меншим за мінімум.'})

    def __str__(self):
        mark = '✓ звірено' if self.confirmed_by_broker else 'не звірено'
        return f'Правило розмитнення з {self.valid_from} ({mark})'


DEFAULT_RESULT_WARNING = (
    'Розрахунок є орієнтовним. Ставки аукціонних зборів і доставки звіряються з тарифом брокера. '
    'Фінальний розрахунок підтверджує митний брокер.'
)
DEFAULT_DEMO_BANNER_TITLE = 'Тестові тарифи — розрахунок демонстраційний'
DEFAULT_DEMO_BANNER_TEXT = (
    'Частина ставок ще не перевірена власником сайту. Не використовуйте ці цифри для реальних угод.'
)
DEFAULT_ESTIMATE_NOTE = 'Орієнтовний розрахунок.'
# 9.51, step g: what is not included in the calculation. One item - one line.
# The owner confirms the legal wording.
DEFAULT_EXCLUSIONS_TEXT = (
    'Ремонт автомобіля\n'
    'Сертифікація та постановка на облік\n'
    'Доставка по Україні\n'
    'Комісія брокера\n'
    'Страхування'
)


table_axis_validator = RegexValidator(
    r'^\s*[1-9]\d{0,4}(\s*,\s*[1-9]\d{0,4}){0,7}\s*$', 'До восьми цілих чисел через кому.')


class AnalogPriceEstimate(DateRangeModel):
    """Auction price of a similar car in the USA (4.12), entered by the owner or the broker, never computed."""
    make = models.CharField('Марка', max_length=100)
    model = models.CharField('Модель', max_length=100)
    year_from = models.PositiveSmallIntegerField('Рік від')
    year_to = models.PositiveSmallIntegerField('Рік до')
    price_usd = models.DecimalField(
        'Ціна на аукціоні, USD', max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    engine_cc = models.PositiveIntegerField(
        'Об’єм двигуна, см³', null=True, blank=True, validators=[MaxValueValidator(10000)],
        help_text='Береться, якщо в оголошенні об’єм не вказано. Порожньо - тоді суми в блоці не буде.')
    battery_capacity_kwh = models.DecimalField(
        'Ємність батареї, кВт·год', max_digits=5, decimal_places=1, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0.1')), MaxValueValidator(Decimal('300'))],
        help_text='Для електромобілів: в оголошенні цього поля немає. Порожньо - суми в блоці не буде.')
    source_note = models.CharField('Звідки ціна', max_length=300, help_text='Напр. торги, дата, хто перевірив.')

    # Year ranges overlap rather than match, so clean() compares them itself.
    overlap_key_fields = None

    class Meta(DateRangeModel.Meta):
        abstract = False
        verbose_name = 'Оцінка ціни аналога'
        verbose_name_plural = 'Оцінки цін аналогів'
        ordering = ['make', 'model', 'year_from']
        constraints = [
            *DateRangeModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(year_to__gte=models.F('year_from')), name='analog_years_valid'),
            models.CheckConstraint(condition=models.Q(price_usd__gt=0), name='analog_price_gt_0'),
        ]

    def clean(self):
        super().clean()
        self.make, self.model = self.make.strip(), self.model.strip()
        if None in (self.year_from, self.year_to, self.valid_from):
            return
        if self.year_to < self.year_from:
            raise ValidationError({'year_to': 'Рік «до» не може бути меншим за рік «від».'})
        same_cars = AnalogPriceEstimate.objects.filter(
            make__iexact=self.make, model__iexact=self.model,
            year_from__lte=self.year_to, year_to__gte=self.year_from,
        ).exclude(pk=self.pk)
        clash = next((other for other in same_cars if _periods_overlap(self, other)), None)
        if clash is not None:
            raise ValidationError(f'Роки й період перетинаються з іншим записом (id={clash.pk}).')

    def __str__(self):
        return f'{self.make} {self.model} {self.year_from}-{self.year_to}: ${self.price_usd}'


def parse_table_axis(value: str) -> list[int]:
    return [int(part) for part in value.split(',')]


class CalculatorSettings(models.Model):
    """Calculator texts (2.6, 02-C1, 09-C6, Q5). One record pk=1, edited in the admin."""
    result_warning = models.TextField('Попередження під результатом', default=DEFAULT_RESULT_WARNING)
    demo_banner_title = models.CharField('Заголовок демо-банера', max_length=200, default=DEFAULT_DEMO_BANNER_TITLE)
    demo_banner_text = models.TextField('Текст демо-банера', default=DEFAULT_DEMO_BANNER_TEXT)
    estimate_note = models.CharField(
        'Позначка «орієнтовний розрахунок»', max_length=200, default=DEFAULT_ESTIMATE_NOTE,
        help_text='Показується під підсумком, поки є неперевірені ставки або правило не звірене з брокером.',
    )

    exclusions_text = models.TextField(
        'Що не входить у розрахунок', default=DEFAULT_EXCLUSIONS_TEXT,
        help_text='Один пункт - один рядок. Показується під результатом калькулятора і на сторінках «Пригон ... з США».',
    )

    # Price table «engine x year» on /calculator and the model pages: axes are presentation, figures are computed.
    table_auction_price_usd = models.DecimalField(
        'Таблиця цін: ціна на аукціоні, USD', max_digits=10, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(0)],
        help_text='Для таблиці на /calculator. Порожньо - таблиця там не показується.')
    table_engine_volumes = models.CharField(
        'Таблиця цін: об’єми двигуна, см³', max_length=60, default='1500,2000,2500,3000',
        validators=[table_axis_validator], help_text='Через кому.')
    table_vehicle_ages = models.CharField(
        'Таблиця цін: вік авто, років', max_length=40, default='3,5,7,10',
        validators=[table_axis_validator], help_text='Через кому.')

    @property
    def exclusions(self) -> list[str]:
        """The «що не входить» items are the non-empty lines of the setting's text."""
        return [line.strip() for line in self.exclusions_text.splitlines() if line.strip()]

    class Meta:
        verbose_name = 'Налаштування калькулятора'
        verbose_name_plural = 'Налаштування калькулятора'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return 'Налаштування калькулятора'


class Calculation(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='calculations',
        verbose_name='Користувач'
    )
    inputs_snapshot = models.JSONField(verbose_name='Знімок вхідних даних')
    rates_snapshot = models.JSONField(verbose_name='Знімок застосованих ставок')
    breakdown = models.JSONField(verbose_name='Деталізація розрахунку')
    total_usd = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Разом USD')
    total_uah = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='Разом UAH')
    is_estimate = models.BooleanField(default=True, verbose_name='Орієнтовний розрахунок')
    created_at = models.DateTimeField(auto_now_add=True)
    # Set only while the owner shares the calculation by link; random, so it cannot be guessed from the id.
    share_token = models.CharField(max_length=43, null=True, blank=True, unique=True, editable=False)
    # False where the calculation has no single owner: a cached ad estimate, or one left by a deleted account.
    is_shareable = models.BooleanField(default=True, editable=False)

    class Meta:
        verbose_name = 'Розрахунок вартості'
        verbose_name_plural = 'Розрахунки вартості'
        ordering = ['-created_at']

    def __str__(self):
        return f'Розрахунок #{self.pk} — ${self.total_usd} / {self.total_uah} грн'
