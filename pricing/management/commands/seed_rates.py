"""
Команда начального наполнения тарифных справочников.

Ставки растаможки (акциз, пошлина, НДС, пенсионный сбор):
  Сверены с калькулятором таможни и сервисным центром МВД 2026-12-24.
  Финальный расчёт подтверждает таможенный брокер.

Ставки логистики (Copart/IAAI, фрахт) — ПЛЕЙСХОЛДЕРЫ, остаются блокерами.
Запуск: python manage.py seed_rates [--force]

Безопасность старта контейнера (1.18, E1/E2): каждый справочник засевается только если его таблица
пуста. Удалённые и закрытые админом записи не воскрешаются, дублей нет. Демо-курс - только при пустой
ExchangeRate или NBU_MODE=demo. `--force` досоздаёт недостающие записи по ключу (без valid_from)
и печатает, что создано.
"""
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from pricing import cache as pricing_cache
from pricing.models import (
    CustomsCalcRule,
    CustomsExciseRate,
    EuToUaDeliveryRate,
    ExchangeRate,
    OceanFreightRate,
    PensionFundBracket,
    UsLandRoute,
)
from pricing.rates_provider import DemoRateProvider

# Living wage of an able-bodied person on 1 January, UAH: the pension fee thresholds are 165 and 290 of them.
# 2026: https://hsc.gov.ua/2026/01/01/pensijnij-zbir-pri-pershij-reyestratsiyi-legkovogo-avtomobilya-v-ukrayini-u-2026-rotsi/
# 2027: https://jurliga.ligazakon.net/news/247836_prezident-pdpisav-derzhavniy-byudzhet-na-2027-rk (checked 2026-12-24)
LIVING_WAGES_UAH = {2026: Decimal('3328'), 2027: Decimal('3691')}


def pension_periods(today):
    """[(year, valid_from, valid_to)] still ahead of `today`; the last known year stays open-ended."""
    last = max(LIVING_WAGES_UAH)
    return [(year, max(today, date(year, 1, 1)), None if year == last else date(year, 12, 31))
            for year in LIVING_WAGES_UAH if year == last or today <= date(year, 12, 31)]


def pension_brackets_for(living_wage):
    low, high = living_wage * 165, living_wage * 290
    return [(Decimal('0'), low, Decimal('0.0300')),
            (low, high, Decimal('0.0400')),
            (high, None, Decimal('0.0500'))]

# 10.17: українські назви, які однозначні й загальновживані. Решта (напр. 'general') лишається без перекладу:
# форма покаже назву з коду, переклад власник вносить в адмінці.
PORT_NAMES_UK = {
    'houston': "Х'юстон",
    'baltimore': 'Балтімор',
    'new_jersey': 'Нью-Джерсі',
    'savannah': 'Саванна',
    'klaipeda': 'Клайпеда',
    'gdansk': 'Гданськ',
    'odessa': 'Одеса',
}
LOCATION_NAMES_UK = {'california': 'Каліфорнія', 'texas': 'Техас', 'georgia': 'Джорджія', 'new_jersey': 'Нью-Джерсі'}


def fill_uk_names() -> int:
    """Заповнює ТІЛЬКИ порожні *_uk у наявних тарифах (ручні правки не чіпає). Ідемпотентна."""
    changed = 0
    for model, pairs in (
        (UsLandRoute, (('auction_location', 'auction_location_uk', LOCATION_NAMES_UK),
                       ('us_port', 'us_port_uk', PORT_NAMES_UK))),
        (OceanFreightRate, (('us_port', 'us_port_uk', PORT_NAMES_UK), ('eu_port', 'eu_port_uk', PORT_NAMES_UK))),
    ):
        for src, dst, names in pairs:
            for code, name in names.items():
                changed += model.objects.filter(**{f'{src}__iexact': code, dst: ''}).update(**{dst: name})
    if changed:
        pricing_cache.invalidate_all()  # update() не шле post_save
    return changed


class Command(BaseCommand):
    help = ('Создаёт начальные тарифы (плейсхолдеры) в пустых справочниках. '
            '--force: досоздать недостающие записи. Проверьте ставки растаможки!')

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true',
                            help='Досоздать недостающие записи и в непустых справочниках')

    def _should_seed(self, model, force):
        """Пустая таблица (или --force) - сеять; иначе пропуск с сообщением."""
        if force or not model.objects.exists():
            return True
        self.stdout.write(f'  {model.__name__}: пропущено, справочник не пуст.')
        return False

    def _ensure(self, model, key, defaults):
        """Создать запись, если для ключа нет ни одной (любой период). Не get_or_create: нет MultipleObjectsReturned."""
        if model.objects.filter(**key).exists():
            return
        model.objects.create(**key, **defaults)
        self.created[model.__name__] = self.created.get(model.__name__, 0) + 1

    def _ensure_bracket(self, min_v, max_v, rate, start, end):
        """Like `_ensure`, but per period: the same lower bound repeats every year."""
        rows = PensionFundBracket.objects.filter(Q(valid_to__isnull=True) | Q(valid_to__gte=start),
                                                 min_value_uah=min_v)
        if end is not None:
            rows = rows.filter(valid_from__lte=end)
        if rows.exists():
            return
        PensionFundBracket.objects.create(min_value_uah=min_v, max_value_uah=max_v, rate=rate,
                                          valid_from=start, valid_to=end)
        self.created['PensionFundBracket'] = self.created.get('PensionFundBracket', 0) + 1

    def handle(self, *args, **options):
        force = options['force']
        self.created = {}
        today = timezone.localdate()

        # --- Аукционные сборы ---
        # Используй отдельную команду: python manage.py seed_auction_fees
        # (детальные сетки Copart/IAAI с member_type/payment_type/title_type)

        # --- Сухопутная логистика США ---
        routes = [
            ('general', 'houston', Decimal('500')),
            ('general', 'baltimore', Decimal('700')),
            ('general', 'new_jersey', Decimal('800')),
            ('california', 'houston', Decimal('900')),
            ('california', 'baltimore', Decimal('1100')),
        ]
        if self._should_seed(UsLandRoute, force):
            for location, port, cost in routes:
                self._ensure(UsLandRoute, dict(auction_location=location, us_port=port),
                             dict(cost_usd=cost, valid_from=today))

        # --- Морской фрахт ---
        ocean_routes = [
            ('houston', 'klaipeda', Decimal('1300')),
            ('houston', 'gdansk', Decimal('1250')),
            ('baltimore', 'klaipeda', Decimal('1100')),
            ('baltimore', 'gdansk', Decimal('1050')),
            ('new_jersey', 'klaipeda', Decimal('1050')),
            ('new_jersey', 'gdansk', Decimal('1000')),
        ]
        if self._should_seed(OceanFreightRate, force):
            for us_port, eu_port, cost in ocean_routes:
                self._ensure(OceanFreightRate, dict(us_port=us_port, eu_port=eu_port),
                             dict(cost_usd=cost, valid_from=today))

        # --- Доставка ЕС → Украина ---
        if self._should_seed(EuToUaDeliveryRate, force):
            for eu_port, cost in [('klaipeda', Decimal('350')), ('gdansk', Decimal('300'))]:
                self._ensure(EuToUaDeliveryRate, dict(eu_port=eu_port),
                             dict(cost_usd=cost, valid_from=today))

        fill_uk_names()  # 10.17: українські назви портів/локацій, лише порожні поля

        # --- Курсы валют: демо-курсы из DemoRateProvider с source='demo' (02-C8) ---
        # E1: демо-курс не подменяет настоящий при рестарте контейнера. Только при пустой таблице,
        # NBU_MODE=demo или --force; (from, to, date) уникален - существующий курс дня не трогаем.
        demo_mode = getattr(settings, 'NBU_MODE', 'auto') == 'demo'
        if force or demo_mode or not ExchangeRate.objects.exists():
            for quote in DemoRateProvider().fetch(today):
                self._ensure(
                    ExchangeRate,
                    dict(from_currency=quote.from_currency, to_currency=quote.to_currency, date=today),
                    dict(rate=quote.rate, source=quote.source),
                )
        else:
            self.stdout.write('  ExchangeRate: демо-курс пропущено, курсы уже есть.')

        # --- Ставки акциза ---
        # Sources: https://cabinet.customs.gov.ua/autocalc, https://customs.gov.ua/mitne-oformlennia-avtomobilia
        # (checked 2026-12-24); a broker still confirms the final figure.
        # Формула ДВС: акциз = eur_per_100cc × (engine_cc/100) × age_coeff (calculator.calc_age_coeff)
        # Формула электро: акциз = ev_excise_eur_per_kwh × battery_kwh, пошлина 0%
        #
        # Бензин ≤3000 см³ → base 50 EUR/л = 5.0 EUR/100cc
        # Бензин >3000 см³ → base 100 EUR/л = 10.0 EUR/100cc
        # Дизель ≤3500 см³ → base 75 EUR/л = 7.5 EUR/100cc
        # Дизель >3500 см³ → base 150 EUR/л = 15.0 EUR/100cc
        # Гибриды, в том числе plug-in (8703 40-70): по формуле и типу ДВС, пошлина 10%. Строки hybrid/phev -
        # бензиновая база; дизельный гибрид калькулятор считает по строкам diesel.
        excise_rates = [
            # (fuel_type, engine_cc_min, engine_cc_max, eur_per_100cc, ev_kwh, duty, vat)
            ('petrol',   0,    3000, '5.0000',  None,     '0.1000', '0.2000'),
            ('petrol',   3001, None, '10.0000', None,     '0.1000', '0.2000'),
            ('diesel',   0,    3500, '7.5000',  None,     '0.1000', '0.2000'),
            ('diesel',   3501, None, '15.0000', None,     '0.1000', '0.2000'),
            ('electric', 0,    None, '0.0000',  '1.0000', '0.0000', '0.2000'),
            ('phev',     0,    3000, '5.0000',  None,     '0.1000', '0.2000'),
            ('phev',     3001, None, '10.0000', None,     '0.1000', '0.2000'),
            ('hybrid',   0,    3000, '5.0000',  None,     '0.1000', '0.2000'),  # пп. 215.3.5-1 ПКУ
            ('hybrid',   3001, None, '10.0000', None,     '0.1000', '0.2000'),  # пп. 215.3.5-1 ПКУ
        ]
        if self._should_seed(CustomsExciseRate, force):
            for fuel, cc_min, cc_max, eur_per_100cc, ev_kwh, duty, vat in excise_rates:
                self._ensure(
                    CustomsExciseRate,
                    dict(fuel_type=fuel, engine_cc_min=cc_min, engine_cc_max=cc_max),
                    dict(
                        eur_per_100cc=Decimal(eur_per_100cc),
                        ev_excise_eur_per_kwh=Decimal(ev_kwh) if ev_kwh else None,
                        duty_rate=Decimal(duty),
                        vat_rate=Decimal(vat),
                        valid_from=today,
                    ),
                )

        # --- Пенсионный сбор ---
        # ≤165 прожиточных минимумов → 3%, до 290 → 4%, выше → 5% (electric cars are exempt in the calculator)
        if self._should_seed(PensionFundBracket, force):
            for year, start, end in pension_periods(today):
                for min_v, max_v, rate in pension_brackets_for(LIVING_WAGES_UAH[year]):
                    self._ensure_bracket(min_v, max_v, rate, start, end)

        # --- Правило растаможки (2.5, Q5): значения по умолчанию подтверждает брокер ---
        if not CustomsCalcRule.objects.exists():
            CustomsCalcRule.objects.create(valid_from=date(2000, 1, 1))
            self.created['CustomsCalcRule'] = 1

        summary = ', '.join(f'{k}: {v}' for k, v in self.created.items()) or 'ничего'
        self.stdout.write(f'Тарифы: создано - {summary}.')
        self.stdout.write(self.style.SUCCESS(
            'Тарифы обработаны. Ставки растаможки сверены с официальными источниками 2026-12-24. '
            'Логистика (Copart/IAAI, фрахт) — плейсхолдеры, требуют уточнения у владельца.'
        ))
