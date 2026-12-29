"""Rules of the tariff tables that the mutation run found untested: what may overlap and what the admin may save."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from pricing.calculator import _fixed_fee_fits_bid, region_for_state, repair_estimate
from pricing.models import (
    AuctionFeeTier,
    AuctionFixedFee,
    BrokerServiceFee,
    CustomsCalcRule,
    RepairCostRange,
    UaDeliveryRate,
    fixed_fees_overlap,
    tiers_overlap,
)

DAY = date(2026, 5, 10)


def row(**kw):
    return SimpleNamespace(**{
        'auction': 'copart', 'member_type': 'public', 'payment_type': 'secured', 'title_type': 'any',
        'fee_type': 'gate', 'bid_min': Decimal(100), 'bid_max': Decimal(200), 'valid_from': DAY, 'valid_to': None, **kw})


class OverlapTests(SimpleTestCase):
    """Both ends of a range and of a period belong to it, for either order of the two rows."""

    def check(self, overlap, other, expected):
        for a, b in ((row(), other), (other, row())):
            with self.subTest(a=a, b=b):
                self.assertIs(overlap(a, b), expected)

    def test_prices(self):
        for low, high, expected in (
            (200, 300, True), (201, 300, False), (50, 100, True), (50, 99, False), (120, 130, True), (150, None, True),
            (201, None, False), (0, None, True),
        ):
            other = row(bid_min=Decimal(low), bid_max=None if high is None else Decimal(high))
            for overlap in (tiers_overlap, fixed_fees_overlap):
                self.check(overlap, other, expected)

    def test_periods(self):
        for start, end, expected in (
            (date(2026, 1, 1), DAY, True), (date(2026, 1, 1), date(2026, 5, 9), False), (date(2027, 1, 1), None, True),
        ):
            for overlap in (tiers_overlap, fixed_fees_overlap):
                self.check(overlap, row(valid_from=start, valid_to=end), expected)

    def test_other_key_never_overlaps(self):
        for field in ('auction', 'member_type', 'payment_type', 'title_type'):
            for value in ('a', 'zz'):  # on both sides of the usual one in the alphabet
                self.check(tiers_overlap, row(**{field: value}), False)
        for field in ('auction', 'fee_type', 'title_type'):
            for value in ('a', 'zz'):
                self.check(fixed_fees_overlap, row(**{field: value}), False)

    def test_fee_without_a_price_range_covers_every_price(self):
        self.check(fixed_fees_overlap, row(bid_min=None, bid_max=None), True)


class AdminFormRulesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        CustomsCalcRule.objects.all().delete()  # the seeded rule has no end and would overlap every other one

    def refused(self, obj, field=None):
        with self.assertRaises(ValidationError) as caught:
            obj.clean()
        if field:
            self.assertEqual(list(caught.exception.message_dict), [field])

    def test_tier_has_exactly_one_kind_of_fee(self):
        def tier(**kw):
            return AuctionFeeTier(auction='copart', bid_min=0, bid_max=10, valid_from=DAY, **kw)
        self.refused(tier())
        self.refused(tier(fee_flat=1, fee_percent=Decimal('0.1')))
        tier(fee_flat=1).clean()
        tier(fee_percent=Decimal('0.1')).clean()

    def test_fixed_fee_price_range(self):
        def fee(low, high):
            return AuctionFixedFee(auction='copart', fee_type='gate', amount=1, bid_min=low, bid_max=high, valid_from=DAY)
        self.refused(fee(None, 10), 'bid_min')
        self.refused(fee(10, 9), 'bid_max')
        fee(10, 10).clean()

    def test_delivery_price_or_on_request(self):
        self.refused(UaDeliveryRate(destination='Київ', valid_from=DAY), 'cost_usd')
        UaDeliveryRate(destination='Київ', valid_from=DAY, quote_on_request=True).clean()
        UaDeliveryRate(destination='Київ', valid_from=DAY, cost_usd=0).clean()

    def test_repair_range(self):
        self.refused(RepairCostRange(damage_type='x', min_usd=10, max_usd=9, valid_from=DAY), 'max_usd')
        RepairCostRange(damage_type='x', min_usd=10, max_usd=10, valid_from=DAY).clean()

    def test_broker_fee_fills_only_its_mode(self):
        for mode, amount, percent, good in (
            ('fixed', 5, None, True), ('fixed', None, None, False), ('fixed', 5, 1, False), ('fixed', None, 1, False),
            ('percent', None, 1, True), ('percent', None, None, False), ('percent', 5, 1, False), ('percent', 5, None, False),
        ):
            with self.subTest(mode=mode, amount=amount, percent=percent):
                fee = BrokerServiceFee(title='x', fee_mode=mode, amount_usd=amount, percent=percent, valid_from=DAY)
                fee.clean() if good else self.refused(fee)

    def test_age_coefficient_limits(self):
        self.refused(CustomsCalcRule(age_coeff_min=3, age_coeff_max=2, valid_from=DAY), 'age_coeff_max')
        CustomsCalcRule(age_coeff_min=3, age_coeff_max=3, valid_from=DAY).clean()

    def test_period_of_one_day_is_allowed(self):
        CustomsCalcRule(age_coeff_min=1, age_coeff_max=2, valid_from=DAY, valid_to=DAY).clean()
        self.refused(CustomsCalcRule(age_coeff_min=1, age_coeff_max=2, valid_from=DAY, valid_to=date(2026, 5, 9)), 'valid_to')


class CalculatorLookupTests(SimpleTestCase):
    def test_fee_with_one_open_end(self):
        cheap = SimpleNamespace(bid_min=None, bid_max=Decimal(100))
        dear = SimpleNamespace(bid_min=Decimal(100), bid_max=None)
        for fee, bid, expected in (
            (cheap, Decimal(100), True), (cheap, Decimal(101), False), (cheap, None, False),
            (dear, Decimal(100), True), (dear, Decimal(99), False), (dear, None, False),
        ):
            with self.subTest(fee=fee, bid=bid):
                self.assertIs(_fixed_fee_fits_bid(fee, bid), expected)

    def test_own_repair_sum_needs_both_ends(self):
        chosen = SimpleNamespace(damage_type='Front', min_usd=1, max_usd=2)
        self.assertIsNone(repair_estimate(None, own_min_usd=5))
        self.assertIsNone(repair_estimate(None, own_max_usd=5))
        self.assertEqual(repair_estimate(chosen, own_min_usd=5)['source'], 'admin')
        self.assertEqual(repair_estimate(chosen, own_min_usd=0, own_max_usd=5)['source'], 'user')

    def test_region_of_a_state_needs_its_own_route(self):
        def route(region, port):
            return SimpleNamespace(auction_location=region, us_port=port, valid_from=date(2020, 1, 1), valid_to=None)
        state = SimpleNamespace(state='TX', region='South', is_active=True)
        for routes, expected in (
            ([route('South', 'Houston')], 'south'), ([route('East', 'Houston')], None), ([route('West', 'Houston')], None),
            ([route('South', 'Newark')], None),
        ):
            catalog = SimpleNamespace(us_state_regions=[state], us_land_routes=routes)
            with self.subTest(routes=routes):
                self.assertEqual(region_for_state(catalog, 'TX', 'HOUSTON', DAY), expected)
