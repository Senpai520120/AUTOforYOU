"""Reference sums of the official customs calculator (cabinet.customs.gov.ua/autocalc, checked 2026-12-24).

The rates there: USD 44.9851 and EUR 48.0514 UAH. The auction fee and logistics are zero here, so that the customs
value is the price itself.
"""
import importlib
from datetime import date
from decimal import Decimal as D
from unittest import mock

from django.apps import apps
from django.core.management import call_command
from django.test import SimpleTestCase

from pricing.calculator import (
    AuctionFeeBreakdown,
    LandedCostInputs,
    RateSnapshot,
    calc_age_coeff,
    calculate_landed_cost,
)
from pricing.models import CustomsCalcRule, CustomsExciseRate, PensionFundBracket
from pricing.tests_config import SeededCase
from tests.base import CleanCacheTestCase

migration = importlib.import_module('pricing.migrations.0021_official_customs_rules')
pension_migration = importlib.import_module('pricing.migrations.0025_pension_base_customs_value')

USD_UAH = D('44.9851')
EUR_UAH = D('48.0514')
ZERO = D('0')


def _official(fuel_type, *, duty_rate=D('0.1'), excise_per_100cc=D('5'), battery=ZERO, engine_cc=2010):
    rates = RateSnapshot(
        auction_fee=AuctionFeeBreakdown(ZERO, ZERO, ZERO, ZERO, ZERO),
        us_land_cost_usd=ZERO, ocean_freight_usd=ZERO, eu_to_ua_cost_usd=ZERO,
        usd_to_uah=USD_UAH, usd_to_eur=USD_UAH / EUR_UAH,
        excise_eur_per_100cc=excise_per_100cc, ev_excise_eur_per_kwh=D('1'),
        age_coefficient=calc_age_coeff(2015, 2026, offset_years=1),
        duty_rate=duty_rate, vat_rate=D('0.2'), pension_fund_rate=D('0.03'),
    )
    inputs = LandedCostInputs(D('10000'), engine_cc, fuel_type, 2015, 2026, battery)
    return calculate_landed_cost(inputs, rates)


class OfficialReferenceTests(SimpleTestCase):
    def test_petrol_2015(self):
        result = _official('petrol')
        self.assertEqual((result.duty_uah, result.excise_uah, result.vat_uah),
                         (D('44985.10'), D('48291.66'), D('108625.55')))
        self.assertEqual(result.duty_uah + result.excise_uah + result.vat_uah, D('201902.31'))

    def test_plug_in_petrol_hybrid_pays_the_same(self):
        petrol, plug_in = _official('petrol'), _official('phev', battery=D('14'))
        self.assertEqual((plug_in.duty_uah, plug_in.excise_uah, plug_in.vat_uah),
                         (petrol.duty_uah, petrol.excise_uah, petrol.vat_uah))

    def test_electric_75_kwh(self):
        result = _official('electric', duty_rate=ZERO, excise_per_100cc=ZERO, battery=D('75'), engine_cc=0)
        self.assertEqual((result.excise_uah, result.duty_uah), (D('3603.86'), D('0.00')))

    def test_electric_car_pays_no_pension_fee(self):
        result = _official('electric', duty_rate=ZERO, battery=D('75'), engine_cc=0)
        self.assertEqual((result.pension_fund_uah, result.pension_fund_rate), (D('0.00'), ZERO))
        self.assertGreater(_official('phev').pension_fund_uah, ZERO)


class SeededRulesTests(SeededCase):
    def _excise(self, **params):
        response = self.calc(vehicle_year=2015, **params)
        self.assertEqual(response.status_code, 201, response.content)
        age = date.today().year - 2015 - 1
        return D(response.json()['breakdown']['excise_eur']) / age

    def test_hybrid_engine_sets_the_excise_base(self):
        for fuel in ('hybrid', 'phev'):
            with self.subTest(fuel=fuel):
                self.assertEqual(self._excise(fuel_type=fuel, engine_cc=2000), D('100'))  # petrol by default
                self.assertEqual(self._excise(fuel_type=fuel, engine_cc=2000, hybrid_engine='diesel'), D('150'))
                self.assertEqual(self._excise(fuel_type=fuel, engine_cc=3200), D('320'))
                self.assertEqual(self._excise(fuel_type=fuel, engine_cc=3200, hybrid_engine='diesel'), D('240'))

    def test_snapshot_keeps_the_engine_of_a_hybrid_only(self):
        hybrid = self.calc(fuel_type='hybrid').json()
        petrol = self.calc(hybrid_engine='diesel').json()
        from pricing.models import Calculation
        self.assertEqual(Calculation.objects.get(pk=hybrid['calculation_id']).inputs_snapshot['hybrid_engine'],
                         'petrol')
        self.assertNotIn('hybrid_engine', Calculation.objects.get(pk=petrol['calculation_id']).inputs_snapshot)

    def test_unknown_hybrid_engine_is_400(self):
        response = self.calc(fuel_type='hybrid', hybrid_engine='gas')
        self.assertEqual(response.status_code, 400)
        self.assertIn('hybrid_engine', response.json())

    def test_phev_row_for_the_battery_formula_gives_no_figure(self):
        CustomsExciseRate.objects.filter(fuel_type='phev').delete()
        CustomsExciseRate.objects.create(fuel_type='phev', eur_per_100cc=0, valid_from=date(2020, 1, 1))
        self.assertEqual(self.calc(fuel_type='phev').status_code, 422)


def _rows(queryset):
    return [(r.min_value_uah, r.max_value_uah, r.valid_from, r.valid_to) for r in
            queryset.order_by('valid_from', 'min_value_uah')]


class CorrectionMigrationTests(CleanCacheTestCase):
    """A database seeded with the old values: replaced rows are closed, edited ones stay."""
    SEEDED = date(2026, 10, 1)
    TODAY = date(2026, 12, 24)

    def setUp(self):
        super().setUp()
        CustomsCalcRule.objects.all().delete()
        CustomsCalcRule.objects.create(valid_from=date(2000, 1, 1), age_offset_years=0,
                                       note=migration.OLD_RULE['note'], **pension_migration.OLD_BASES)
        CustomsExciseRate.objects.create(fuel_type='phev', eur_per_100cc=0, ev_excise_eur_per_kwh=D('1'),
                                         duty_rate=0, valid_from=self.SEEDED)
        for low, high, rate in migration.OLD_BRACKETS:
            PensionFundBracket.objects.create(min_value_uah=D(low), max_value_uah=high and D(high), rate=D(rate),
                                              valid_from=self.SEEDED)

    def _migrate(self, today=None):
        with mock.patch.object(migration.timezone, 'localdate', return_value=today or self.TODAY):
            migration.correct_tariffs(apps, None)

    def test_old_rows_are_closed_and_new_ones_follow(self):
        self._migrate()
        self.assertEqual(
            list(CustomsCalcRule.objects.order_by('valid_from').values_list('age_offset_years', 'valid_from',
                                                                            'valid_to', 'confirmed_by_broker')),
            [(0, date(2000, 1, 1), date(2026, 12, 23), False), (1, self.TODAY, None, False)])
        self.assertEqual(
            list(CustomsExciseRate.objects.order_by('valid_from', 'engine_cc_min').values_list(
                'engine_cc_max', 'eur_per_100cc', 'duty_rate', 'valid_to')),
            [(None, D('0'), D('0'), date(2026, 12, 23)), (3000, D('5'), D('0.1'), None),
             (None, D('10'), D('0.1'), None)])
        current = PensionFundBracket.objects.filter(valid_from=self.TODAY)
        self.assertEqual([(r.max_value_uah, r.valid_to) for r in current.order_by('min_value_uah')],
                         [(D('549120'), date(2026, 12, 31)), (D('965120'), date(2026, 12, 31)),
                          (None, date(2026, 12, 31))])
        next_year = PensionFundBracket.objects.filter(valid_from=date(2027, 1, 1))
        self.assertEqual([r.max_value_uah for r in next_year.order_by('min_value_uah')],
                         [D('609015'), D('1070390'), None])
        for row in [*CustomsExciseRate.objects.all(), *PensionFundBracket.objects.all()]:
            row.full_clean()  # no overlapping periods

    def test_running_twice_changes_nothing(self):
        self._migrate()
        before = _rows(PensionFundBracket.objects.all())
        self._migrate()
        self.assertEqual(_rows(PensionFundBracket.objects.all()), before)
        self.assertEqual(CustomsCalcRule.objects.count(), 2)
        self.assertEqual(CustomsExciseRate.objects.count(), 3)

    def test_verified_or_edited_rows_stay(self):
        CustomsCalcRule.objects.update(confirmed_by_broker=True)
        CustomsExciseRate.objects.update(is_verified=True)
        PensionFundBracket.objects.filter(min_value_uah=0).update(rate=D('0.035'))
        before = _rows(PensionFundBracket.objects.all())
        self._migrate()
        self.assertEqual(CustomsCalcRule.objects.get().age_offset_years, 0)
        self.assertEqual(CustomsExciseRate.objects.get().duty_rate, 0)
        self.assertEqual(_rows(PensionFundBracket.objects.all()), before)

    def test_applied_in_2027_keeps_one_bracket_set_per_day(self):
        self._migrate(today=date(2027, 2, 10))
        self.assertEqual(PensionFundBracket.objects.filter(valid_to=date(2026, 12, 31)).count(), 3)
        current = PensionFundBracket.objects.filter(valid_to__isnull=True)
        self.assertEqual({r.valid_from for r in current}, {date(2027, 1, 1)})
        self.assertEqual(current.count(), 3)


class PensionBaseTests(SimpleTestCase):
    """Item 13 of the Order (Resolution No. 1740): the levy is taken from the customs value."""
    BRACKETS = [PensionFundBracket(pk=1, min_value_uah=D('0'), max_value_uah=D('549120'), rate=D('0.03')),
                PensionFundBracket(pk=2, min_value_uah=D('549120.01'), max_value_uah=None, rate=D('0.04'))]

    def _levy(self, price, us_land=ZERO):
        rates = RateSnapshot(
            auction_fee=AuctionFeeBreakdown(D('945'), ZERO, ZERO, ZERO, ZERO),
            us_land_cost_usd=us_land, ocean_freight_usd=ZERO, eu_to_ua_cost_usd=D('350'),
            usd_to_uah=D('45'), usd_to_eur=D('0.9'), excise_eur_per_100cc=D('5'), ev_excise_eur_per_kwh=D('1'),
            age_coefficient=1, duty_rate=D('0.1'), vat_rate=D('0.2'), pension_fund_rate=ZERO)
        result = calculate_landed_cost(LandedCostInputs(D(price), 2000, 'petrol', 2015, 2026, ZERO), rates,
                                       pension_brackets=self.BRACKETS)
        return result.pension_fund_rate, result.pension_fund_uah

    def test_taxes_and_later_costs_are_left_out(self):
        self.assertEqual(self._levy('10000'), (D('0.03'), D('13500.00')))  # 10 000 USD x 45 x 3%

    def test_delivery_to_the_border_can_raise_the_rate(self):
        # The price alone is 540 000 UAH, under the threshold; with delivery the customs value is 585 000 UAH.
        self.assertEqual(self._levy('12000', us_land=D('1000')), (D('0.04'), D('23400.00')))


class PensionBaseMigrationTests(CleanCacheTestCase):
    TODAY = date(2026, 12, 26)
    BASES = ('pension_bracket_base', 'pension_rate_base')

    def setUp(self):
        super().setUp()
        CustomsCalcRule.objects.all().delete()
        CustomsExciseRate.objects.create(fuel_type='petrol', eur_per_100cc=D('5'), valid_from=date(2026, 10, 1))

    def _rule(self, **fields):
        return CustomsCalcRule.objects.create(
            **{'valid_from': date(2026, 12, 24), **pension_migration.OLD_BASES, **fields})

    def _migrate(self):
        with mock.patch.object(pension_migration.timezone, 'localdate', return_value=self.TODAY):
            pension_migration.correct_pension_base(apps, None)

    def _rows(self):
        return list(CustomsCalcRule.objects.order_by('valid_from').values_list(*self.BASES, 'valid_from', 'valid_to'))

    def test_open_rule_is_closed_and_a_copy_follows(self):
        self._rule(customs_value_includes_auction_fees=True, age_coeff_max=12)
        self._migrate()
        self._migrate()  # the second run finds nothing to replace
        self.assertEqual(self._rows(), [
            ('auction_price', 'total_before_pension', date(2026, 12, 24), date(2026, 12, 25)),
            ('customs_value', 'customs_value', self.TODAY, None)])
        current = CustomsCalcRule.objects.get(valid_to=None)
        self.assertEqual((current.customs_value_includes_auction_fees, current.age_coeff_max,
                          current.confirmed_by_broker), (True, 12, False))
        current.full_clean()  # no overlapping periods

    def test_rule_that_starts_today_is_changed_in_place(self):
        self._rule(valid_from=self.TODAY)
        self._migrate()
        self.assertEqual(self._rows(), [('customs_value', 'customs_value', self.TODAY, None)])

    def test_fresh_database_keeps_the_first_date(self):
        CustomsExciseRate.objects.all().delete()
        self._rule(valid_from=date(2000, 1, 1))
        self._migrate()
        self.assertEqual(self._rows(), [('customs_value', 'customs_value', date(2000, 1, 1), None)])

    def test_confirmed_or_edited_rule_stays(self):
        for fields in ({'confirmed_by_broker': True}, {'is_verified': True},
                       {'pension_rate_base': 'customs_value_with_taxes'}):
            with self.subTest(fields=fields):
                CustomsCalcRule.objects.all().delete()
                self._rule(**fields)
                before = self._rows()
                self._migrate()
                self.assertEqual(self._rows(), before)


class SeedPensionYearsTests(CleanCacheTestCase):
    def _seed(self, today):
        with mock.patch('django.utils.timezone.localdate', return_value=today):
            call_command('seed_rates', verbosity=0)

    def test_both_known_years_are_seeded(self):
        self._seed(date(2026, 12, 24))
        self.assertEqual(
            [(r.max_value_uah, r.valid_from, r.valid_to) for r in
             PensionFundBracket.objects.filter(min_value_uah=0).order_by('valid_from')],
            [(D('549120'), date(2026, 12, 24), date(2026, 12, 31)), (D('609015'), date(2027, 1, 1), None)])

    def test_past_years_are_not_seeded(self):
        self._seed(date(2027, 3, 1))
        self.assertEqual(PensionFundBracket.objects.count(), 3)
        self.assertEqual(PensionFundBracket.objects.get(min_value_uah=0).max_value_uah, D('609015'))
