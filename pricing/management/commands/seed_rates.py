"""
Command for the initial filling of the tariff reference tables.

Customs rates (excise, duty, VAT, pension levy):
  Checked against the customs calculator and the Interior Ministry service centre on 2026-12-24.
  The final calculation is confirmed by the customs broker.

Logistics rates (Copart/IAAI, freight) — PLACEHOLDERS, they remain blockers.
Run: python manage.py seed_rates [--force]

Container start safety (1.18, E1/E2): each reference table is seeded only if its table is
empty. Records deleted or closed by the admin are not revived, no duplicates. The demo rate is
only with an empty ExchangeRate or NBU_MODE=demo. `--force` creates the missing records by key
(without valid_from) and prints what was created.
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

# 10.17: Ukrainian names that are unambiguous and common. The rest (e.g. 'general') stays untranslated:
# the form shows the name from the code, and the owner adds the translation in the admin.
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
    """Fills ONLY the empty *_uk fields in existing tariffs (manual edits are not touched). Idempotent."""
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
        pricing_cache.invalidate_all()  # update() does not send post_save
    return changed


class Command(BaseCommand):
    help = ('Создаёт начальные тарифы (плейсхолдеры) в пустых справочниках. '
            '--force: досоздать недостающие записи. Проверьте ставки растаможки!')

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true',
                            help='Create missing records also in non-empty reference tables')

    def _should_seed(self, model, force):
        """An empty table (or --force) - seed; otherwise skip with a message."""
        if force or not model.objects.exists():
            return True
        self.stdout.write(f'  {model.__name__}: skipped, the table is not empty.')
        return False

    def _ensure(self, model, key, defaults):
        """Create a record if there is none for the key (any period). Not get_or_create: no
MultipleObjectsReturned."""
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

        # --- Auction fees ---
        # Use the separate command: python manage.py seed_auction_fees
        # (detailed Copart/IAAI grids with member_type/payment_type/title_type)

        # --- US land logistics ---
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

        # --- Ocean freight ---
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

        # --- EU → Ukraine delivery ---
        if self._should_seed(EuToUaDeliveryRate, force):
            for eu_port, cost in [('klaipeda', Decimal('350')), ('gdansk', Decimal('300'))]:
                self._ensure(EuToUaDeliveryRate, dict(eu_port=eu_port),
                             dict(cost_usd=cost, valid_from=today))

        fill_uk_names()  # 10.17: Ukrainian names of ports/locations, empty fields only

        # --- Exchange rates: demo rates from DemoRateProvider with source='demo' (02-C8) ---
        # E1: a demo rate does not replace a real one on container restart. Only with an empty table,
        # NBU_MODE=demo or --force; (from, to, date) is unique - an existing rate of the day is not touched.
        demo_mode = getattr(settings, 'NBU_MODE', 'auto') == 'demo'
        if force or demo_mode or not ExchangeRate.objects.exists():
            for quote in DemoRateProvider().fetch(today):
                self._ensure(
                    ExchangeRate,
                    dict(from_currency=quote.from_currency, to_currency=quote.to_currency, date=today),
                    dict(rate=quote.rate, source=quote.source),
                )
        else:
            self.stdout.write('  ExchangeRate: demo rate skipped, the rates are already there.')

        # --- Excise rates ---
        # Sources: https://cabinet.customs.gov.ua/autocalc, https://customs.gov.ua/mitne-oformlennia-avtomobilia
        # (checked 2026-12-24); a broker still confirms the final figure.
        # ICE formula: excise = eur_per_100cc × (engine_cc/100) × age_coeff (calculator.calc_age_coeff)
        # Electric formula: excise = ev_excise_eur_per_kwh × battery_kwh, duty 0%
        #
        # Petrol ≤3000 cm³ → base 50 EUR/l = 5.0 EUR/100cc
        # Petrol >3000 cm³ → base 100 EUR/l = 10.0 EUR/100cc
        # Diesel ≤3500 cm³ → base 75 EUR/l = 7.5 EUR/100cc
        # Diesel >3500 cm³ → base 150 EUR/l = 15.0 EUR/100cc
        # Hybrids, including plug-in (8703 40-70): by the ICE formula and type, duty 10%.
        # The hybrid/phev rows - petrol base; a diesel hybrid is calculated by the calculator from the diesel rows.
        excise_rates = [
            # (fuel_type, engine_cc_min, engine_cc_max, eur_per_100cc, ev_kwh, duty, vat)
            ('petrol',   0,    3000, '5.0000',  None,     '0.1000', '0.2000'),
            ('petrol',   3001, None, '10.0000', None,     '0.1000', '0.2000'),
            ('diesel',   0,    3500, '7.5000',  None,     '0.1000', '0.2000'),
            ('diesel',   3501, None, '15.0000', None,     '0.1000', '0.2000'),
            ('electric', 0,    None, '0.0000',  '1.0000', '0.0000', '0.2000'),
            ('phev',     0,    3000, '5.0000',  None,     '0.1000', '0.2000'),
            ('phev',     3001, None, '10.0000', None,     '0.1000', '0.2000'),
            ('hybrid',   0,    3000, '5.0000',  None,     '0.1000', '0.2000'),  # subpara. 215.3.5-1 of the Tax Code (PKU)
            ('hybrid',   3001, None, '10.0000', None,     '0.1000', '0.2000'),  # subpara. 215.3.5-1 of the Tax Code (PKU)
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

        # --- Pension levy ---
        # ≤165 subsistence minimums → 3%, up to 290 → 4%, above → 5% (electric cars are exempt in the calculator)
        if self._should_seed(PensionFundBracket, force):
            for year, start, end in pension_periods(today):
                for min_v, max_v, rate in pension_brackets_for(LIVING_WAGES_UAH[year]):
                    self._ensure_bracket(min_v, max_v, rate, start, end)

        # --- Customs rule (2.5, Q5): the default values are confirmed by the broker ---
        if not CustomsCalcRule.objects.exists():
            CustomsCalcRule.objects.create(valid_from=date(2000, 1, 1))
            self.created['CustomsCalcRule'] = 1

        summary = ', '.join(f'{k}: {v}' for k, v in self.created.items()) or 'ничего'
        self.stdout.write(f'Tariffs: created - {summary}.')
        self.stdout.write(self.style.SUCCESS(
            'Tariffs processed. Customs rates checked against the official sources on 2026-12-24. '
            'Logistics (Copart/IAAI, freight) — placeholders, the owner has to confirm them.'
        ))
