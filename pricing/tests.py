"""
Unit tests for pricing/calculator.py.

We test the pure functions calculate_landed_cost and calc_auction_fees without the DB.
The customs rates are valid for Jan–June 2026.
Source: Ukrainian customs rates; the customs broker confirms the final figure.
Auction fee grids are a baseline (check against the broker's tariff).
"""
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace

from django.core.management import call_command
from django.test import SimpleTestCase

from pricing.tests_helpers import cache_invalidation_immediate
from tests.base import CleanCacheTestCase

from .calculator import (
    AuctionFeeBreakdown,
    LandedCostInputs,
    RateSnapshot,
    calc_age_coeff,
    calc_auction_fees,
    calculate_landed_cost,
)

D = Decimal


def _make_fee_breakdown(
    buyer_fee=D('0'),
    gate_fee=D('0'),
    environmental_fee=D('0'),
    virtual_bid_fee=D('0'),
) -> AuctionFeeBreakdown:
    total = (buyer_fee + gate_fee + environmental_fee + virtual_bid_fee).quantize(D('0.01'))
    return AuctionFeeBreakdown(
        buyer_fee=buyer_fee,
        gate_fee=gate_fee,
        environmental_fee=environmental_fee,
        virtual_bid_fee=virtual_bid_fee,
        total=total,
    )


def _make_rates(
    fuel_type='petrol',
    excise_eur_per_100cc=D('5.00'),
    ev_excise_eur_per_kwh=D('1.00'),
    age_coefficient=D('1.00'),
    duty_rate=D('0.10'),
    vat_rate=D('0.20'),
    pension_fund_rate=D('0.03'),
    auction_fee_breakdown=None,
) -> RateSnapshot:
    """Test rates snapshot. By default - the real petrol ≤3000 cc rates."""
    if auction_fee_breakdown is None:
        auction_fee_breakdown = _make_fee_breakdown(buyer_fee=D('0'))
    return RateSnapshot(
        auction_fee=auction_fee_breakdown,
        us_land_cost_usd=D('600.00'),
        ocean_freight_usd=D('1300.00'),
        eu_to_ua_cost_usd=D('300.00'),
        usd_to_uah=D('41.00'),
        usd_to_eur=D('0.92'),
        excise_eur_per_100cc=excise_eur_per_100cc,
        ev_excise_eur_per_kwh=ev_excise_eur_per_kwh,
        age_coefficient=age_coefficient,
        duty_rate=duty_rate,
        vat_rate=vat_rate,
        pension_fund_rate=pension_fund_rate,
    )


# Helper objects for the calc_auction_fees tests (no DB)
def _tier(fee_flat=None, fee_percent=None):
    t = SimpleNamespace()
    t.fee_flat = Decimal(str(fee_flat)) if fee_flat is not None else None
    t.fee_percent = Decimal(str(fee_percent)) if fee_percent is not None else None
    return t


def _fixed(fee_type, amount):
    f = SimpleNamespace()
    f.fee_type = fee_type
    f.amount = Decimal(str(amount))
    return f


# ---------------------------------------------------------------------------
# age_coeff formula
# ---------------------------------------------------------------------------

class TestCalcAgeCoeff(SimpleTestCase):
    def test_age_8(self):
        self.assertEqual(calc_age_coeff(2018, 2026), D('8'))

    def test_age_1_minimum(self):
        self.assertEqual(calc_age_coeff(2026, 2026), D('1'))

    def test_age_negative_clamped_to_1(self):
        self.assertEqual(calc_age_coeff(2027, 2026), D('1'))

    def test_age_20_capped_to_15(self):
        # A 2006 car in 2026 = 20 years → the cap of 15
        self.assertEqual(calc_age_coeff(2006, 2026), D('15'))

    def test_age_exactly_15(self):
        self.assertEqual(calc_age_coeff(2011, 2026), D('15'))

    def test_age_14_not_capped(self):
        self.assertEqual(calc_age_coeff(2012, 2026), D('14'))


# ---------------------------------------------------------------------------
# Excise - key test cases from the specification
# ---------------------------------------------------------------------------

class TestExcisePetrol2000cc8years(SimpleTestCase):
    """Petrol 2000 cm³, age 8 years: excise = 50 × 2.0 × 8 = 800 EUR."""

    def test_excise_eur(self):
        inputs = LandedCostInputs(
            auction_price_usd=D('10000.00'),
            engine_cc=2000,
            fuel_type='petrol',
            vehicle_year=2018,
            calculation_year=2026,
        )
        rates = _make_rates(
            excise_eur_per_100cc=D('5.00'),   # 50 EUR/1000cc = 5 EUR/100cc
            age_coefficient=D('8'),            # max(1, 2026-2018)=8
        )
        result = calculate_landed_cost(inputs, rates)
        # 5.00 × (2000/100) × 8 = 5 × 20 × 8 = 800 EUR
        self.assertEqual(result.excise_eur, D('800.00'))


class TestExciseDiesel2000cc7years(SimpleTestCase):
    """Diesel 2000 cm³, age 7 years: excise = 75 × 2.0 × 7 = 1050 EUR."""

    def test_excise_eur(self):
        inputs = LandedCostInputs(
            auction_price_usd=D('10000.00'),
            engine_cc=2000,
            fuel_type='diesel',
            vehicle_year=2019,
            calculation_year=2026,
        )
        rates = _make_rates(
            fuel_type='diesel',
            excise_eur_per_100cc=D('7.50'),   # 75 EUR/1000cc = 7.5 EUR/100cc
            age_coefficient=D('7'),            # max(1, 2026-2019)=7
        )
        result = calculate_landed_cost(inputs, rates)
        # 7.50 × (2000/100) × 7 = 7.5 × 20 × 7 = 1050 EUR
        self.assertEqual(result.excise_eur, D('1050.00'))


class TestExciseEV60kwh(SimpleTestCase):
    """
    EV, customs value 30 000 EUR (USD≈EUR at usd_to_eur=1.0),
    battery 60 kWh:
      excise = 60 EUR, duty = 0, VAT = (30000+0+60)×0.20 = 6012,
      customs total = 6072 EUR.
    """

    def setUp(self):
        # usd_to_eur=1 and us_land=ocean=0 → customs_value_usd = auction_price = 30000
        self.inputs = LandedCostInputs(
            auction_price_usd=D('30000.00'),
            engine_cc=0,
            fuel_type='electric',
            vehicle_year=2023,
            calculation_year=2026,
            battery_capacity_kwh=60,
        )
        self.rates = RateSnapshot(
            auction_fee=_make_fee_breakdown(),  # fee=0 for a clean excise check
            us_land_cost_usd=D('0'),
            ocean_freight_usd=D('0'),
            eu_to_ua_cost_usd=D('0'),
            usd_to_uah=D('1.00'),   # 1:1 to check the EUR values directly
            usd_to_eur=D('1.00'),
            excise_eur_per_100cc=D('0'),
            ev_excise_eur_per_kwh=D('1.00'),
            age_coefficient=D('3'),
            duty_rate=D('0'),       # EV: duty 0%
            vat_rate=D('0.20'),     # from 01.01.2026 EV pays VAT 20%
            pension_fund_rate=D('0'),
        )

    def test_excise_eur(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        self.assertEqual(result.excise_eur, D('60.00'))   # 1 EUR/kWh × 60

    def test_duty_is_zero(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        self.assertEqual(result.duty_usd, D('0.00'))

    def test_vat(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        # vat_base = customs_value_uah + duty_uah + excise_uah = 30000+0+60 = 30060
        # vat = 30060 × 0.20 = 6012
        self.assertEqual(result.vat_uah, D('6012.00'))

    def test_customs_total_without_pension(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        # excise+duty+vat = 60+0+6012 = 6072 (pension levy 0 in the test snapshot)
        self.assertEqual(result.excise_uah + result.duty_uah + result.vat_uah, D('6072.00'))


class TestUSOriginDuty10Percent(SimpleTestCase):
    """US-origin petrol: the EUR.1 preference does not apply, duty 10%."""

    def test_duty_10_percent(self):
        inputs = LandedCostInputs(
            auction_price_usd=D('10000.00'),
            engine_cc=2000,
            fuel_type='petrol',
            vehicle_year=2020,
            calculation_year=2026,
        )
        rates = _make_rates(duty_rate=D('0.10'))
        result = calculate_landed_cost(inputs, rates)
        # customs_value = 10000+600+1300 = 11900; duty = 11900*0.10 = 1190
        self.assertEqual(result.duty_usd, D('1190.00'))


# ---------------------------------------------------------------------------
# Old tests - Toyota Camry 2019, updated for the real rates
# ---------------------------------------------------------------------------

class TestCalculateLandedCostPetrol(SimpleTestCase):
    """Toyota Camry 2019, petrol 2500 cc, $10 000, calc_year=2026 → age=7."""

    def setUp(self):
        self.inputs = LandedCostInputs(
            auction_price_usd=D('10000.00'),
            engine_cc=2500,
            fuel_type='petrol',
            vehicle_year=2019,
            calculation_year=2026,
        )
        # age=7; excise = 5.00 × 25 × 7 = 875 EUR
        # buyer_fee = 10% of 10000 = 1000
        self.rates = _make_rates(
            excise_eur_per_100cc=D('5.00'),
            age_coefficient=D('7'),
            auction_fee_breakdown=_make_fee_breakdown(buyer_fee=D('1000.00')),
        )

    def test_auction_fee_is_10_percent(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        self.assertEqual(result.auction_fee_usd, D('1000.00'))

    def test_customs_value(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        self.assertEqual(result.customs_value_usd, D('10000') + D('600') + D('1300'))

    def test_duty_is_10_percent_of_customs_value(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        self.assertEqual(result.duty_usd, D('1190.00'))  # 11900 * 0.10

    def test_excise_calculation(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        # 5.00 × (2500/100) × 7 = 5 × 25 × 7 = 875 EUR
        self.assertEqual(result.excise_eur, D('875.00'))

    def test_vat_is_20_percent(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        eur_to_uah = D('41') / D('0.92')
        excise_uah = (D('875') * eur_to_uah).quantize(D('0.01'))
        customs_uah = D('11900') * D('41')
        duty_uah = D('1190') * D('41')
        vat_expected = ((customs_uah + duty_uah + excise_uah) * D('0.20')).quantize(D('0.01'))
        self.assertEqual(result.vat_uah, vat_expected)

    def test_is_estimate_always_true(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        self.assertTrue(result.is_estimate)

    def test_total_usd_components(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        expected = D('10000') + D('1000') + D('600') + D('1300') + D('300') + D('1190')
        self.assertEqual(result.total_usd, expected)

    def test_total_uah_greater_than_total_usd_times_rate(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        self.assertGreater(result.total_uah, result.total_usd * D('41'))

    def test_total_usd_full_is_total_uah_over_rate_snapshot(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        self.assertLessEqual(abs(result.total_usd_full * D('41') - result.total_uah), D('0.01') * D('41'))
        self.assertEqual(result.total_usd_full, (result.total_uah / D('41')).quantize(D('0.01'), ROUND_HALF_UP))

    def test_total_usd_full_adds_excise_vat_pension_once(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        taxes_uah = result.excise_uah + result.vat_uah + result.pension_fund_uah
        self.assertGreater(taxes_uah, D('0'))
        self.assertLessEqual(abs((result.total_usd_full - result.total_usd) - taxes_uah / D('41')), D('0.02'))
        self.assertEqual(result.total_usd, D('10000') + D('1000') + D('600') + D('1300') + D('300') + D('1190'))

    def test_total_usd_full_is_string_decimal_in_dict(self):
        d = calculate_landed_cost(self.inputs, self.rates).to_dict()
        self.assertIsInstance(d['total_usd_full'], str)
        Decimal(d['total_usd_full'])
        self.assertIsInstance(d['total_usd'], str)

    def test_to_dict_serializable(self):
        result = calculate_landed_cost(self.inputs, self.rates)
        d = result.to_dict()
        self.assertIsInstance(d['total_usd'], str)
        self.assertIsInstance(d['is_estimate'], bool)
        self.assertTrue(d['is_estimate'])


class TestCalculateLandedCostElectric(SimpleTestCase):
    """Tesla Model 3, electric, 75 kWh, $25 000."""

    def test_electric_excise_per_kwh(self):
        inputs = LandedCostInputs(
            auction_price_usd=D('25000.00'),
            engine_cc=0,
            fuel_type='electric',
            vehicle_year=2022,
            calculation_year=2026,
            battery_capacity_kwh=75,
        )
        rates = _make_rates(
            fuel_type='electric',
            excise_eur_per_100cc=D('0'),
            ev_excise_eur_per_kwh=D('1.00'),
            duty_rate=D('0'),
        )
        result = calculate_landed_cost(inputs, rates)
        self.assertEqual(result.excise_eur, D('75.00'))   # 1 EUR × 75 kWh

    def test_electric_duty_is_zero(self):
        inputs = LandedCostInputs(
            auction_price_usd=D('25000.00'),
            engine_cc=0,
            fuel_type='electric',
            vehicle_year=2022,
            calculation_year=2026,
            battery_capacity_kwh=75,
        )
        rates = _make_rates(
            fuel_type='electric',
            excise_eur_per_100cc=D('0'),
            ev_excise_eur_per_kwh=D('1.00'),
            duty_rate=D('0'),
        )
        result = calculate_landed_cost(inputs, rates)
        self.assertEqual(result.duty_usd, D('0.00'))

    def test_electric_vat_20_percent(self):
        """From 01.01.2026 the VAT preference for EV is cancelled - EV pays 20%."""
        inputs = LandedCostInputs(
            auction_price_usd=D('25000.00'),
            engine_cc=0,
            fuel_type='electric',
            vehicle_year=2022,
            calculation_year=2026,
            battery_capacity_kwh=75,
        )
        rates = _make_rates(
            fuel_type='electric',
            excise_eur_per_100cc=D('0'),
            ev_excise_eur_per_kwh=D('1.00'),
            duty_rate=D('0'),
            vat_rate=D('0.20'),
        )
        result = calculate_landed_cost(inputs, rates)
        self.assertGreater(result.vat_uah, D('0'))


class TestPHEV(SimpleTestCase):
    """PHEV: the excise follows the engine, the battery plays no part."""

    def test_phev_excise_by_engine_volume(self):
        inputs = LandedCostInputs(
            auction_price_usd=D('20000.00'),
            engine_cc=1500,
            fuel_type='phev',
            vehicle_year=2021,
            calculation_year=2026,
            battery_capacity_kwh=20,
        )
        rates = _make_rates(fuel_type='phev', excise_eur_per_100cc=D('5.00'), age_coefficient=D('4'))
        result = calculate_landed_cost(inputs, rates)
        self.assertEqual(result.excise_eur, D('300.00'))  # 5 × 15 × 4
        self.assertEqual(result.duty_usd, D('2190.00'))  # (20000 + 600 + 1300) × 10 %


class TestCalculateLandedCostDecimalPrecision(SimpleTestCase):
    """We check that there is no float - only Decimal."""

    def test_all_monetary_fields_are_decimal(self):
        inputs = LandedCostInputs(
            auction_price_usd=D('7500.00'),
            engine_cc=1600,
            fuel_type='diesel',
            vehicle_year=2018,
            calculation_year=2026,
        )
        rates = _make_rates(
            fuel_type='diesel',
            excise_eur_per_100cc=D('7.50'),
            age_coefficient=D('8'),
        )
        result = calculate_landed_cost(inputs, rates)

        for field_name in [
            'auction_price_usd', 'auction_fee_usd',
            'auction_fee_buyer_usd', 'auction_fee_gate_usd',
            'auction_fee_environmental_usd', 'auction_fee_virtual_bid_usd',
            'us_land_usd', 'ocean_freight_usd', 'eu_to_ua_usd', 'customs_value_usd',
            'excise_eur', 'excise_uah', 'duty_usd', 'duty_uah',
            'vat_base_uah', 'vat_uah', 'pension_fund_uah',
            'customs_total_uah', 'total_usd', 'total_uah',
        ]:
            val = getattr(result, field_name)
            self.assertIsInstance(val, Decimal, f'Поле {field_name} должно быть Decimal, а не {type(val)}')


class TestZeroPriceEdgeCase(SimpleTestCase):
    def test_zero_price(self):
        inputs = LandedCostInputs(
            auction_price_usd=D('0'),
            engine_cc=1000,
            fuel_type='petrol',
            vehicle_year=2020,
            calculation_year=2026,
        )
        rates = _make_rates(age_coefficient=D('6'))
        result = calculate_landed_cost(inputs, rates)
        self.assertGreaterEqual(result.total_usd, D('0'))
        self.assertGreaterEqual(result.total_uah, D('0'))


# ---------------------------------------------------------------------------
# Tests of calc_auction_fees — Copart / IAAI auction grids
# baseline — check against the official grid and the broker's tariff
# ---------------------------------------------------------------------------

class TestCopartPublicSalvageFlat(SimpleTestCase):
    """
    Copart, public, salvage, secured, bid $3200.
    By the baseline grid the tier $3000–3499 → fee_flat=$385.
    + gate salvage $95 + environmental $10 + virtual_bid $99 → total $589.
    """

    def setUp(self):
        self.tier = _tier(fee_flat='385.00')
        self.fixed = [
            _fixed('gate', '95.00'),
            _fixed('environmental', '10.00'),
            _fixed('virtual_bid', '99.00'),
        ]

    def test_buyer_fee(self):
        result = calc_auction_fees(D('3200'), self.tier, self.fixed)
        self.assertEqual(result.buyer_fee, D('385.00'))

    def test_gate_fee(self):
        result = calc_auction_fees(D('3200'), self.tier, self.fixed)
        self.assertEqual(result.gate_fee, D('95.00'))

    def test_environmental_fee(self):
        result = calc_auction_fees(D('3200'), self.tier, self.fixed)
        self.assertEqual(result.environmental_fee, D('10.00'))

    def test_virtual_bid_fee(self):
        result = calc_auction_fees(D('3200'), self.tier, self.fixed)
        self.assertEqual(result.virtual_bid_fee, D('99.00'))

    def test_total(self):
        result = calc_auction_fees(D('3200'), self.tier, self.fixed)
        self.assertEqual(result.total, D('589.00'))  # 385+95+10+99


class TestCopartLicensedPercent(SimpleTestCase):
    """
    Copart licensed/broker, bid $8000 → 6% = $480.
    """

    def test_buyer_fee_6pct(self):
        tier = _tier(fee_percent='0.0600')
        result = calc_auction_fees(D('8000'), tier, [])
        self.assertEqual(result.buyer_fee, D('480.00'))

    def test_total_no_fixed(self):
        tier = _tier(fee_percent='0.0600')
        result = calc_auction_fees(D('8000'), tier, [])
        self.assertEqual(result.total, D('480.00'))


class TestCopartPublicUpperTier(SimpleTestCase):
    """
    Copart public $5000+ → fee_percent=10%.
    $7500: buyer_fee = 7500 * 0.10 = 750.
    """

    def test_buyer_fee_10pct(self):
        tier = _tier(fee_percent='0.1000')
        result = calc_auction_fees(D('7500'), tier, [])
        self.assertEqual(result.buyer_fee, D('750.00'))


class TestIAAIPercentTier(SimpleTestCase):
    """
    IAAI licensed tiers by bid:
    $5000-$7499 → 8%;  $7500+ → 10%.
    """

    def _fixed_fees(self):
        return [
            _fixed('gate', '95.00'),
            _fixed('environmental', '15.00'),
            _fixed('virtual_bid', '75.00'),
        ]

    def test_iaai_8pct_tier_bid_6000(self):
        """$6000 falls in the 8% tier → buyer_fee = 480."""
        tier = _tier(fee_percent='0.0800')
        result = calc_auction_fees(D('6000'), tier, self._fixed_fees())
        self.assertEqual(result.buyer_fee, D('480.00'))
        self.assertEqual(result.total, D('480.00') + D('95.00') + D('15.00') + D('75.00'))

    def test_iaai_10pct_tier_bid_12000(self):
        """$12000 falls in the $7500+ tier → 10% → buyer_fee = 1200."""
        tier = _tier(fee_percent='0.1000')
        result = calc_auction_fees(D('12000'), tier, self._fixed_fees())
        self.assertEqual(result.buyer_fee, D('1200.00'))
        self.assertEqual(result.total, D('1200.00') + D('95.00') + D('15.00') + D('75.00'))


class TestAuctionFeeBoundary(CleanCacheTestCase):
    """
    Choice of the tier at the range boundaries via pricing.calculator.lookup_tier.
    The tiers are created in setUpTestData (not seed). If lookup_tier compares
    the boundary wrongly (>= instead of >), the corresponding test turns red.
    """

    @classmethod
    def setUpTestData(cls):
        from datetime import date

        from pricing.models import AuctionFeeTier
        AuctionFeeTier.objects.all().delete()  # isolation from possible seed rows
        common = dict(
            auction='copart', member_type='broker', payment_type='secured',
            title_type='any', valid_from=date(2000, 1, 1),
        )
        cls.tier_low = AuctionFeeTier.objects.create(
            bid_min=D('1000.00'), bid_max=D('1999.99'), fee_flat=D('100.00'), **common)
        cls.tier_high = AuctionFeeTier.objects.create(
            bid_min=D('2000.00'), bid_max=D('2999.99'), fee_flat=D('200.00'), **common)

    def _lookup(self, bid):
        from datetime import date

        from pricing import cache as pricing_cache
        from pricing.calculator import lookup_tier
        return lookup_tier(pricing_cache.get_auction_fee_tiers(), 'copart', D(str(bid)), 'broker', 'secured', 'any',
                           date.today())

    def test_bid_equal_min_selects_tier(self):
        """bid == bid_min -> falls in this tier (bid_min inclusive)."""
        self.assertEqual(self._lookup('2000.00'), self.tier_high)
        self.assertEqual(self._lookup('1000.00'), self.tier_low)

    def test_bid_equal_max_selects_tier(self):
        """bid == bid_max -> still this tier (bid_max inclusive)."""
        self.assertEqual(self._lookup('1999.99'), self.tier_low)
        self.assertEqual(self._lookup('2999.99'), self.tier_high)

    def test_bid_above_max_selects_next_tier(self):
        """bid_max + 0.01 -> the next tier; above the last tier there is no tier."""
        self.assertEqual(self._lookup('2000.00'), self.tier_high)
        self.assertIsNone(self._lookup('3000.00'))

    def test_bid_below_min_selects_previous_tier(self):
        """bid_min - 0.01 -> the previous tier; below the first tier there is no tier."""
        self.assertEqual(self._lookup('1999.99'), self.tier_low)
        self.assertIsNone(self._lookup('999.99'))

    def test_selected_tier_fee_applied(self):
        """The tier chosen at the boundary really determines the fee."""
        tier = self._lookup('1999.99')
        self.assertEqual(calc_auction_fees(D('1999.99'), tier, []).buyer_fee, D('100.00'))
        tier = self._lookup('2000.00')
        self.assertEqual(calc_auction_fees(D('2000.00'), tier, []).buyer_fee, D('200.00'))

    def test_percent_fee_round_half_up(self):
        """1000.50 * 0.0100 = 10.005 -> 10.01 (HALF_EVEN would give 10.00)."""
        tier = _tier(fee_percent='0.0100')
        result = calc_auction_fees(D('1000.50'), tier, [])
        self.assertEqual(result.buyer_fee, D('10.01'))


class TestAuctionFeeBreakdownAllDecimal(SimpleTestCase):
    """All AuctionFeeBreakdown fields are Decimal."""

    def test_all_decimal(self):
        tier = _tier(fee_flat='385.00')
        fixed = [_fixed('gate', '95.00'), _fixed('environmental', '10.00')]
        result = calc_auction_fees(D('3200'), tier, fixed)
        for attr in ('buyer_fee', 'gate_fee', 'environmental_fee', 'virtual_bid_fee', 'total'):
            val = getattr(result, attr)
            self.assertIsInstance(val, D, f'{attr} должен быть Decimal')


class TestAuctionFeeNoFixedFees(SimpleTestCase):
    """No fixed fees → gate/env/vb = 0."""

    def test_no_fixed(self):
        tier = _tier(fee_flat='235.00')
        result = calc_auction_fees(D('1800'), tier, [])
        self.assertEqual(result.gate_fee, D('0'))
        self.assertEqual(result.environmental_fee, D('0'))
        self.assertEqual(result.virtual_bid_fee, D('0'))
        self.assertEqual(result.total, D('235.00'))


class TestIAAITierBoundaryDB(CleanCacheTestCase):
    """
    IAAI tier boundaries from the real seed data.
    $5000-$7499 → 8%;  $7500+ → 10%.
    """

    @classmethod
    def setUpTestData(cls):
        call_command('seed_auction_fees', '--clear', verbosity=0)

    def _tier(self, bid):
        from datetime import date

        from pricing import cache as pricing_cache
        from pricing.calculator import lookup_tier
        return lookup_tier(pricing_cache.get_auction_fee_tiers(), 'iaai', D(str(bid)), 'broker', 'secured', 'any',
                           date.today())

    def test_bid_7499_is_8pct(self):
        tier = self._tier(7499)
        self.assertIsNotNone(tier)
        self.assertIsNone(tier.fee_flat)
        self.assertEqual(tier.fee_percent, D('0.0800'))

    def test_bid_7500_is_10pct(self):
        tier = self._tier(7500)
        self.assertIsNotNone(tier)
        self.assertIsNone(tier.fee_flat)
        self.assertEqual(tier.fee_percent, D('0.1000'))

    def test_bid_12000_calc_buyer_fee(self):
        from datetime import date

        from pricing import cache as pricing_cache
        from pricing.calculator import lookup_fixed_fees
        today = date.today()
        tier = self._tier(12000)
        fixed = lookup_fixed_fees(pricing_cache.get_auction_fixed_fees(), 'iaai', 'any', today)
        result = calc_auction_fees(D('12000'), tier, fixed)
        self.assertEqual(result.buyer_fee, D('1200.00'))


class TestCalculateInputSerializerDefaults(SimpleTestCase):
    """The serializer must use broker+secured by default."""

    def _valid_data(self):
        return {
            'auction': 'copart',
            'auction_price_usd': '5000',
            'auction_location': 'general',
            'us_port': 'houston',
            'eu_port': 'klaipeda',
            'fuel_type': 'petrol',
            'engine_cc': 2000,
            'vehicle_year': 2018,
        }

    def test_default_member_type_is_broker(self):
        from pricing.serializers import CalculateInputSerializer
        s = CalculateInputSerializer(data=self._valid_data())
        self.assertTrue(s.is_valid(), s.errors)
        self.assertNotIn('member_type', s.validated_data)  # 02-C11: default - FORM_DEFAULTS in the view
        from pricing.inputs import FORM_DEFAULTS
        self.assertEqual(FORM_DEFAULTS['member_type'], 'broker')

    def test_default_payment_type_is_secured(self):
        from pricing.serializers import CalculateInputSerializer
        s = CalculateInputSerializer(data=self._valid_data())
        self.assertTrue(s.is_valid(), s.errors)
        self.assertNotIn('payment_type', s.validated_data)
        from pricing.inputs import FORM_DEFAULTS
        self.assertEqual(FORM_DEFAULTS['payment_type'], 'secured')


class TestLandedCostE2ECopartBroker(CleanCacheTestCase):
    """
    Integration test of the full turnkey formula.
    Scenario: Copart broker salvage secured $5000 petrol 2.0L 2018.
    All data from seed_rates + seed_auction_fees.
    """

    @classmethod
    def setUpTestData(cls):
        call_command('seed_rates', verbosity=0)
        call_command('seed_auction_fees', '--clear', verbosity=0)

    def _build(self):
        from datetime import date

        from django.db.models import Q

        from pricing import cache as pricing_cache
        from pricing.calculator import (
            LandedCostInputs,
            build_rate_snapshot_from_db,
            calculate_landed_cost,
            lookup_fixed_fees,
            lookup_tier,
        )
        from pricing.models import (
            CustomsExciseRate,
            EuToUaDeliveryRate,
            ExchangeRate,
            OceanFreightRate,
            PensionFundBracket,
            UsLandRoute,
        )
        from pricing.views import _active_on

        today = date.today()
        bid = D('5000')

        tier = lookup_tier(pricing_cache.get_auction_fee_tiers(), 'copart', bid, 'broker', 'secured', 'salvage', today)
        fixed = lookup_fixed_fees(pricing_cache.get_auction_fixed_fees(), 'copart', 'salvage', today, bid)
        auction_fee = calc_auction_fees(bid, tier, fixed)

        us_land = _active_on(UsLandRoute.objects.filter(auction_location='general', us_port='houston'), today).first()
        ocean = _active_on(OceanFreightRate.objects.filter(us_port='houston', eu_port='klaipeda'), today).first()
        eu_to_ua = _active_on(EuToUaDeliveryRate.objects.filter(eu_port='klaipeda'), today).first()
        usd_to_uah = ExchangeRate.objects.filter(from_currency='USD', to_currency='UAH').order_by('-date').first()
        usd_to_eur = ExchangeRate.objects.filter(from_currency='USD', to_currency='EUR').order_by('-date').first()
        excise_rate = _active_on(
            CustomsExciseRate.objects.filter(fuel_type='petrol', engine_cc_min__lte=2000).filter(
                Q(engine_cc_max__isnull=True) | Q(engine_cc_max__gte=2000)
            ),
            today,
        ).order_by('-engine_cc_min').first()
        pension_bracket = _active_on(
            PensionFundBracket.objects.filter(min_value_uah__lte=D('207500')).filter(
                Q(max_value_uah__isnull=True) | Q(max_value_uah__gte=D('207500'))
            ),
            today,
        ).order_by('-min_value_uah').first()

        rates = build_rate_snapshot_from_db(
            auction_fee, us_land, ocean, eu_to_ua,
            usd_to_uah, usd_to_eur, excise_rate,
            vehicle_year=2018, calculation_year=2026,
            rates_date=str(today),
        )
        rates.pension_fund_rate = pension_bracket.rate
        inputs = LandedCostInputs(
            auction_price_usd=bid,
            engine_cc=2000,
            fuel_type='petrol',
            vehicle_year=2018,
            calculation_year=2026,
        )
        return calculate_landed_cost(inputs, rates), rates

    def test_auction_fee_buyer_copart_broker_5000(self):
        breakdown, _ = self._build()
        # copart broker secured: $5000 → 6% → $300
        self.assertEqual(breakdown.auction_fee_buyer_usd, D('300.00'))

    def test_auction_fee_total_includes_fixed(self):
        breakdown, _ = self._build()
        # buyer $300 + gate non-clean $95 + env $15 + virtual bid (live, $4000-5999.99) $125 = $535
        self.assertEqual(breakdown.auction_fee_usd, D('535.00'))

    def test_customs_value_usd(self):
        breakdown, _ = self._build()
        # auction $5000 + us_land $500 + ocean $1300 = $6800
        self.assertEqual(breakdown.customs_value_usd, D('6800.00'))

    def test_duty_usd(self):
        breakdown, _ = self._build()
        # customs_value $6800 × 10% = $680
        self.assertEqual(breakdown.duty_usd, D('680.00'))

    def test_excise_eur_petrol_2l_2018(self):
        breakdown, _ = self._build()
        # 5.0 EUR/100cc × 20 (2000/100) × 7 (age_coeff 2026-2018-1) = 700 EUR
        self.assertEqual(breakdown.excise_eur, D('700.00'))

    def test_total_usd_includes_all_components(self):
        breakdown, _ = self._build()
        # $5000 + $535 + $500 + $1300 + $350 + $680 = $8365
        self.assertEqual(breakdown.total_usd, D('8365.00'))

    def test_total_usd_full_matches_uah_and_keeps_old_total(self):
        breakdown, rates = self._build()
        self.assertEqual(breakdown.total_usd, D('8365.00'))
        self.assertLessEqual(abs(breakdown.total_usd_full * rates.usd_to_uah - breakdown.total_uah),
                             D('0.01') * rates.usd_to_uah)
        self.assertGreater(breakdown.total_usd_full, breakdown.total_usd)

    def test_total_uah_positive_and_above_usd_equivalent(self):
        breakdown, rates = self._build()
        usd_equiv = (breakdown.total_usd * rates.usd_to_uah).quantize(D('0.01'))
        self.assertGreater(breakdown.total_uah, usd_equiv)

    def test_is_estimate_flag(self):
        breakdown, _ = self._build()
        self.assertTrue(breakdown.is_estimate)

    def test_rates_date_present(self):
        _, rates = self._build()
        self.assertTrue(rates.rates_date)

    def test_all_uah_fields_positive(self):
        breakdown, _ = self._build()
        for field_name in ('excise_uah', 'duty_uah', 'vat_uah', 'pension_fund_uah', 'total_uah'):
            val = getattr(breakdown, field_name)
            self.assertGreater(val, D('0'), f'{field_name} must be > 0')


# ── Reference cache + invalidation ───────────────────────────────────────────

class TestPricingCacheInvalidation(CleanCacheTestCase):
    """A rate change in the DB → the cache is reset → the next request takes the new value."""

    @cache_invalidation_immediate
    def test_save_exchange_rate_invalidates_cache(self):
        from django.core.cache import cache

        from .cache import KEYS, get_exchange_rates
        from .models import ExchangeRate

        rate = ExchangeRate.objects.create(
            from_currency='USD', to_currency='UAH',
            rate=D('40.00'), date='2026-01-01',
        )
        get_exchange_rates()  # fill the cache
        self.assertIsNotNone(cache.get(KEYS['exchange']))

        # We change a rate — the signal must reset the cache
        rate.rate = D('41.50')
        rate.save()

        self.assertIsNone(cache.get(KEYS['exchange']), 'Cache was not reset after save()')

    @cache_invalidation_immediate
    def test_delete_exchange_rate_invalidates_cache(self):
        from django.core.cache import cache

        from .cache import KEYS, get_exchange_rates
        from .models import ExchangeRate

        rate = ExchangeRate.objects.create(
            from_currency='USD', to_currency='EUR',
            rate=D('0.92'), date='2026-01-01',
        )
        get_exchange_rates()
        self.assertIsNotNone(cache.get(KEYS['exchange']))

        rate.delete()
        self.assertIsNone(cache.get(KEYS['exchange']), 'Cache was not reset after delete()')

    @cache_invalidation_immediate
    def test_cache_repopulates_after_invalidation(self):
        from .cache import get_exchange_rates
        from .models import ExchangeRate

        rate = ExchangeRate.objects.create(
            from_currency='USD', to_currency='UAH',
            rate=D('40.00'), date='2026-02-01',
        )
        get_exchange_rates()  # cache miss → populate
        rate.rate = D('42.00')
        rate.save()  # invalidate

        # The next get_exchange_rates() must re-read from the DB
        rates = get_exchange_rates()
        match = next(
            (r for r in rates if r.from_currency == 'USD' and r.to_currency == 'UAH' and str(r.date) == '2026-02-01'),
            None,
        )
        self.assertIsNotNone(match)
        self.assertEqual(match.rate, D('42.00'))

    @cache_invalidation_immediate
    def test_auction_fee_tier_save_invalidates_cache(self):
        from django.core.cache import cache

        from .cache import KEYS, get_auction_fee_tiers
        from .models import AuctionFeeTier

        tier = AuctionFeeTier.objects.create(
            auction='copart', member_type='broker', payment_type='secured',
            title_type='any', bid_min=D('0'), bid_max=D('999'),
            fee_flat=D('75.00'), valid_from='2026-01-01',
        )
        get_auction_fee_tiers()
        self.assertIsNotNone(cache.get(KEYS['tiers']))

        tier.fee_flat = D('80.00')
        tier.save()
        self.assertIsNone(cache.get(KEYS['tiers']))


# ── Celery task: fetch_nbu_rates_task ───────────────────────────────────────

class TestFetchNbuRatesTask(CleanCacheTestCase):
    """
    fetch_nbu_rates_task must:
    1) Save the rates to ExchangeRate (USD/UAH, EUR/UAH, USD/EUR).
    2) Reset the pricing:exchange_rates cache after the write.
    """

    def _nbu_side_effect(self, url, *args, **kwargs):
        """Returns a fake NBU answer depending on the valcode in the URL."""
        from unittest.mock import MagicMock
        if 'valcode=USD' in url:
            body = b'[{"r030":840,"txt":"Dollar USA","rate":41.5,"cc":"USD","exchangedate":"23.06.2026"}]'
        else:
            body = b'[{"r030":978,"txt":"Euro","rate":45.0,"cc":"EUR","exchangedate":"23.06.2026"}]'

        mock_resp = MagicMock()
        mock_resp.read.return_value = body
        mock_resp.__enter__ = lambda s: s
        mock_resp.__exit__ = MagicMock(return_value=False)
        return mock_resp

    @cache_invalidation_immediate
    def test_task_saves_rates_and_invalidates_cache(self):
        from unittest.mock import patch

        from django.core.cache import cache

        from pricing.cache import KEYS, get_exchange_rates
        from pricing.models import ExchangeRate
        from pricing.tasks import fetch_nbu_rates_task

        # Warm up the cache
        get_exchange_rates()
        self.assertIsNotNone(cache.get(KEYS['exchange']))

        with patch('pricing.rates_provider.urlopen', side_effect=self._nbu_side_effect):
            result = fetch_nbu_rates_task()

        # Rates saved
        usd = ExchangeRate.objects.filter(from_currency='USD', to_currency='UAH').first()
        eur = ExchangeRate.objects.filter(from_currency='EUR', to_currency='UAH').first()
        self.assertIsNotNone(usd)
        self.assertIsNotNone(eur)
        self.assertEqual(usd.rate, D('41.5'))
        self.assertEqual(eur.rate, D('45.0'))

        # Cross rate saved
        cross = ExchangeRate.objects.filter(from_currency='USD', to_currency='EUR').first()
        self.assertIsNotNone(cross)

        # Cache reset
        self.assertIsNone(cache.get(KEYS['exchange']))

        # The task returned a list
        self.assertIsInstance(result, list)
        self.assertTrue(any('USD/UAH' in r for r in result))

    def test_ads_are_recounted_at_the_new_rate_after_the_fetch(self):
        from unittest.mock import patch

        from pricing.models import ExchangeRate
        from pricing.tasks import fetch_nbu_rates_task

        seen = []

        def recount():
            seen.append(ExchangeRate.objects.get(from_currency='USD', to_currency='UAH', source='nbu').rate)

        with patch('pricing.rates_provider.urlopen', side_effect=self._nbu_side_effect), \
                patch('local_listings.tasks.recount_price_usd.delay', side_effect=recount):
            fetch_nbu_rates_task()
        self.assertEqual(seen, [D('41.5')])

    def test_task_retries_on_url_error(self):
        from unittest.mock import patch
        from urllib.error import URLError

        from celery.exceptions import Retry

        from pricing.tasks import fetch_nbu_rates_task

        with patch('pricing.rates_provider.urlopen', side_effect=URLError('timeout')):
            with self.assertRaises((URLError, Retry)):
                fetch_nbu_rates_task()


# ── 23-D3: the tariff cache does not survive a class with seed ────────────────

class TestNoStaleTiersAfterSeededClass(CleanCacheTestCase):
    """
    There are no tariffs in the DB → lookup_tier returns None, and the calculation API answers
    «нет тарифов» (422), even if the cache was "poisoned" with objects of deleted
    seed rows (this is how the state looks after a class with seed in setUpClass).
    """

    @classmethod
    def setUpClass(cls):
        from datetime import date

        from django.core.cache import cache

        from pricing.cache import KEYS
        # We simulate the tail of the previous class: a tier that looks alive lies in the cache.
        cache.set(KEYS['tiers'], [SimpleNamespace(
            auction='iaai', member_type='broker', payment_type='secured',
            title_type='any', bid_min=D('0'), bid_max=None,
            valid_from=date(2000, 1, 1), valid_to=None,
        )])
        super().setUpClass()  # the base class must reset the cache

    def test_no_stale_tiers_after_seeded_class(self):
        from datetime import date

        from rest_framework.test import APIClient

        from pricing import cache as pricing_cache
        from pricing.calculator import lookup_tier
        from pricing.models import AuctionFeeTier

        self.assertFalse(AuctionFeeTier.objects.exists())
        self.assertIsNone(
            lookup_tier(pricing_cache.get_auction_fee_tiers(), 'iaai', D('7500'), 'broker', 'secured', 'any',
                        date.today())
        )
        resp = APIClient().post('/api/v1/pricing/calculate/', {
            'auction': 'iaai',
            'auction_price_usd': '7500',
            'engine_cc': 2000,
            'fuel_type': 'petrol',
            'vehicle_year': 2018,
            'member_type': 'broker',
            'payment_type': 'secured',
            'title_type': 'salvage',
            'us_port': 'houston',
            'eu_port': 'klaipeda',
        }, format='json')
        self.assertEqual(resp.status_code, 422, getattr(resp, 'data', None))


class TestSeedStartupSafety(CleanCacheTestCase):
    """1.18 (E1, E2): the seed at container start does not overwrite or revive real data."""

    TABLES = None

    @staticmethod
    def _models():
        from .models import (
            AuctionFeeTier,
            AuctionFixedFee,
            CustomsCalcRule,
            CustomsExciseRate,
            EuToUaDeliveryRate,
            ExchangeRate,
            OceanFreightRate,
            PensionFundBracket,
            UsLandRoute,
        )
        return (UsLandRoute, OceanFreightRate, EuToUaDeliveryRate, ExchangeRate, CustomsExciseRate,
                PensionFundBracket, CustomsCalcRule, AuctionFeeTier, AuctionFixedFee)

    def _counts(self):
        return {m.__name__: m.objects.count() for m in self._models()}

    def _seed(self, *args, command='seed_rates'):
        from io import StringIO
        out = StringIO()
        call_command(command, *args, stdout=out)
        return out.getvalue()

    # --- E1 ---
    def test_e1_real_rate_yesterday_no_demo_today(self):
        from datetime import date, timedelta

        from .models import ExchangeRate
        yesterday = date.today() - timedelta(days=1)
        ExchangeRate.objects.create(from_currency='USD', to_currency='UAH', rate=D('44'), date=yesterday, source='nbu')
        self._seed()
        self.assertEqual(ExchangeRate.objects.count(), 1)
        self.assertFalse(ExchangeRate.objects.filter(date=date.today()).exists())

    def test_e1_empty_db_creates_demo(self):
        from .models import ExchangeRate
        self._seed()
        self.assertEqual(set(ExchangeRate.objects.values_list('source', flat=True)), {'demo'})
        self.assertEqual(ExchangeRate.objects.count(), 2)

    def test_e1_demo_mode_adds_demo_despite_real_rate(self):
        from datetime import date, timedelta

        from django.test import override_settings

        from .models import ExchangeRate
        ExchangeRate.objects.create(from_currency='USD', to_currency='UAH', rate=D('44'),
                                    date=date.today() - timedelta(days=1), source='nbu')
        with override_settings(NBU_MODE='demo'):
            self._seed()
        self.assertTrue(ExchangeRate.objects.filter(date=date.today(), source='demo').exists())

    # --- E2 ---
    def test_e2_closed_and_new_rate_no_error_no_additions(self):
        from datetime import date, timedelta

        from .models import UsLandRoute
        self._seed()
        before = self._counts()
        old = UsLandRoute.objects.get(auction_location='general', us_port='houston')
        old.valid_from = date.today() - timedelta(days=30)
        old.valid_to = date.today() - timedelta(days=1)
        old.save()
        UsLandRoute.objects.create(auction_location='general', us_port='houston', cost_usd=D('555'),
                                   valid_from=date.today())
        before['UsLandRoute'] += 1
        self._seed()  # before: MultipleObjectsReturned
        self.assertEqual(self._counts(), before)

    def test_e2_deleted_placeholder_not_resurrected(self):
        from .models import CustomsExciseRate, PensionFundBracket, UsLandRoute
        self._seed()
        UsLandRoute.objects.filter(auction_location='general', us_port='houston').delete()
        CustomsExciseRate.objects.filter(fuel_type='hybrid').delete()
        PensionFundBracket.objects.filter(rate=D('0.05')).delete()
        self._seed()
        self.assertFalse(UsLandRoute.objects.filter(auction_location='general', us_port='houston').exists())
        self.assertFalse(CustomsExciseRate.objects.filter(fuel_type='hybrid').exists())
        self.assertFalse(PensionFundBracket.objects.filter(rate=D('0.05')).exists())

    def test_e2_auction_fees_deleted_not_resurrected_and_closed_ok(self):
        from datetime import date, timedelta

        from .models import AuctionFeeTier, AuctionFixedFee
        self._seed(command='seed_auction_fees')
        before = self._counts()
        AuctionFixedFee.objects.filter(auction='copart', fee_type='gate', title_type='clean').delete()
        tier = AuctionFeeTier.objects.filter(auction='copart').first()
        tier.valid_from = date.today() - timedelta(days=30)
        tier.valid_to = date.today() - timedelta(days=1)
        tier.save()
        AuctionFeeTier.objects.create(
            auction=tier.auction, member_type=tier.member_type, payment_type=tier.payment_type,
            title_type=tier.title_type, bid_min=tier.bid_min, bid_max=tier.bid_max, fee_flat=D('1'),
            valid_from=date.today())
        out = self._seed(command='seed_auction_fees')
        after = self._counts()
        self.assertEqual(after['AuctionFixedFee'], before['AuctionFixedFee'] - 1)
        self.assertEqual(after['AuctionFeeTier'], before['AuctionFeeTier'] + 1)
        self.assertIn('skipped', out)

    def test_e2_empty_fills_all_tables(self):
        self._seed()
        self._seed(command='seed_auction_fees')
        for name, n in self._counts().items():
            self.assertGreater(n, 0, name)

    def test_e2_idempotent_double_call(self):
        self._seed()
        self._seed(command='seed_auction_fees')
        first = self._counts()
        self._seed()
        self._seed(command='seed_auction_fees')
        self.assertEqual(self._counts(), first)

    def test_e2_force_restores_missing_and_reports(self):
        from .models import UsLandRoute
        self._seed()
        UsLandRoute.objects.filter(auction_location='general', us_port='houston').delete()
        before = self._counts()
        out = self._seed('--force')
        self.assertTrue(UsLandRoute.objects.filter(auction_location='general', us_port='houston').exists())
        self.assertEqual(self._counts()['UsLandRoute'], before['UsLandRoute'] + 1)
        self.assertIn('created', out)

    def test_e2_force_with_closed_and_new_rate_no_error(self):
        from datetime import date, timedelta

        from .models import UsLandRoute
        self._seed()
        old = UsLandRoute.objects.get(auction_location='general', us_port='houston')
        old.valid_from = date.today() - timedelta(days=30)
        old.valid_to = date.today() - timedelta(days=1)
        old.save()
        UsLandRoute.objects.create(auction_location='general', us_port='houston', cost_usd=D('555'),
                                   valid_from=date.today())
        n = UsLandRoute.objects.count()
        self._seed('--force')
        self.assertEqual(UsLandRoute.objects.count(), n)

    def test_e2_partial_table_not_topped_up(self):
        """The table is not empty (the admin left one record) - no seeding."""
        from .models import UsLandRoute
        self._seed()
        UsLandRoute.objects.exclude(auction_location='general', us_port='houston').delete()
        self._seed()
        self.assertEqual(UsLandRoute.objects.count(), 1)

    def test_e2_regions_seed_only_when_empty(self):
        from local_listings.models import City, Region
        self._seed(command='seed_regions')
        self.assertGreater(Region.objects.count(), 20)
        Region.objects.filter(name='Львівська область').delete()
        regions, cities = Region.objects.count(), City.objects.count()
        self._seed(command='seed_regions')
        self.assertEqual((Region.objects.count(), City.objects.count()), (regions, cities))
        self._seed('--force', command='seed_regions')
        self.assertTrue(Region.objects.filter(name='Львівська область').exists())


class TestAuctionFeeTierOverlap(CleanCacheTestCase):
    """2.17 (E9): clean() rejects an overlap of the bid_min..bid_max ranges (inclusive boundaries)."""

    MSG = 'Діапазон перетинається з існуючим тиром'

    @classmethod
    def setUpTestData(cls):
        from datetime import date

        from pricing.models import AuctionFeeTier
        AuctionFeeTier.objects.all().delete()
        cls.key = dict(auction='copart', member_type='public', payment_type='secured', title_type='any')
        cls.low = AuctionFeeTier.objects.create(
            bid_min=D('0'), bid_max=D('999.99'), fee_flat=D('50'), valid_from=date(2025, 1, 1), **cls.key)

    def _tier(self, bid_min, bid_max, valid_from='2025-01-01', valid_to=None, **over):
        from datetime import date

        from pricing.models import AuctionFeeTier
        return AuctionFeeTier(
            bid_min=D(bid_min), bid_max=D(bid_max) if bid_max is not None else None, fee_flat=D('10'),
            valid_from=date.fromisoformat(valid_from), valid_to=date.fromisoformat(valid_to) if valid_to else None,
            **{**self.key, **over})

    def test_overlapping_range_rejected(self):
        from django.core.exceptions import ValidationError
        with self.assertRaisesMessage(ValidationError, self.MSG):
            self._tier('500', '1500').full_clean()

    def test_open_ended_overlap_rejected(self):
        from django.core.exceptions import ValidationError
        with self.assertRaisesMessage(ValidationError, self.MSG):
            self._tier('900', None).full_clean()

    def test_shared_boundary_value_rejected(self):
        # boundaries inclusive: 0-999.99 and 999.99-... share the rate 999.99
        from django.core.exceptions import ValidationError
        with self.assertRaisesMessage(ValidationError, self.MSG):
            self._tier('999.99', None).full_clean()

    def test_new_max_equal_existing_min_rejected(self):
        from datetime import date

        from django.core.exceptions import ValidationError

        from pricing.models import AuctionFeeTier
        AuctionFeeTier.objects.create(**{**self.key, 'member_type': 'broker'}, bid_min=D('1000'), bid_max=None,
                                      fee_flat=D('90'), valid_from=date(2025, 1, 1))
        with self.assertRaisesMessage(ValidationError, self.MSG):
            self._tier('500', '1000', member_type='broker').full_clean()

    def test_adjacent_range_allowed(self):
        self._tier('1000', None).full_clean()

    def test_other_key_period_not_conflicting(self):
        self._tier('500', '1500', auction='iaai').full_clean()
        self._tier('500', '1500', member_type='broker').full_clean()
        self._tier('500', '1500', valid_from='2024-01-01', valid_to='2024-12-31').full_clean()

    def test_editing_existing_tier_does_not_clash_with_itself(self):
        self.low.fee_flat = D('55')
        self.low.full_clean()

    def test_edit_into_overlap_rejected(self):
        from datetime import date

        from django.core.exceptions import ValidationError

        from pricing.models import AuctionFeeTier
        high = AuctionFeeTier.objects.create(
            bid_min=D('1000'), bid_max=None, fee_flat=D('90'), valid_from=date(2025, 1, 1), **self.key)
        high.bid_min = D('800')
        with self.assertRaisesMessage(ValidationError, self.MSG):
            high.full_clean()

    def test_system_check_lists_existing_overlaps_without_changing_data(self):
        from datetime import date

        from pricing.apps import check_auction_fee_tier_overlaps
        from pricing.models import AuctionFeeTier
        self.assertEqual(check_auction_fee_tier_overlaps(databases=['default']), [])
        bad = AuctionFeeTier.objects.create(  # bypassing clean()
            bid_min=D('500'), bid_max=D('800'), fee_flat=D('1'), valid_from=date(2025, 1, 1), **self.key)
        self.assertEqual(check_auction_fee_tier_overlaps(), [])  # a plain `check` (without --database) does not touch the DB
        found = check_auction_fee_tier_overlaps(databases=['default'])
        self.assertEqual([w.id for w in found], ['pricing.W001'])
        self.assertIn(f'id={bad.pk}', found[0].msg)
        self.assertEqual(AuctionFeeTier.objects.count(), 2)


class TestCalculationDateNotInFuture(CleanCacheTestCase):
    """2.17 (E10): a future calculation_date - 400, there are no rates in the answer."""

    URL = '/api/v1/pricing/calculate/'

    def _payload(self, calc_date):
        return {'auction_price_usd': '5000', 'engine_cc': 2000, 'fuel_type': 'petrol',
                'vehicle_year': 2018, 'calculation_date': calc_date.isoformat()}

    def test_tomorrow_rejected_for_anonymous(self):
        from datetime import timedelta

        from django.utils import timezone
        from rest_framework.test import APIClient
        resp = APIClient().post(self.URL, self._payload(timezone.localdate() + timedelta(days=1)), format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json(), {'calculation_date': ['Дата не може бути в майбутньому']})

    def test_today_and_yesterday_pass_validation(self):
        from datetime import timedelta

        from django.utils import timezone

        from pricing.serializers import CalculateInputSerializer
        today = timezone.localdate()
        for d in (today, today - timedelta(days=1)):
            with self.subTest(date=d):
                ser = CalculateInputSerializer(data=self._payload(d))
                self.assertTrue(ser.is_valid(), ser.errors)
