"""Reference examples of the landed cost (9.52): every line of the breakdown against sums worked out by hand.

The examples and their test rates live in `pricing/data/reference_examples.json`; `frontend/e2e/calc-reference.spec.ts`
reads the same file. A failure names the example and the line, so a changed formula or order of charges is visible.
"""
import json
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

from django.test import SimpleTestCase

from pricing.calculator import RateCatalog, select_rates
from pricing.services import run_calculation

REFERENCE = json.loads((Path(__file__).parent / 'data' / 'reference_examples.json').read_text(encoding='utf-8'))
CALCULATION_DATE = date.fromisoformat(REFERENCE['calculation_date'])
PERIOD = {'valid_from': date(2026, 1, 1), 'valid_to': None}
ROUTE = {'auction_location': 'general', 'us_port': 'houston', 'eu_port': 'klaipeda'}


def _row(pk, **fields):
    return SimpleNamespace(pk=pk, **PERIOD, **fields)


def _rows(items, **common):
    return [_row(pk, **common, **item) for pk, item in enumerate(items, start=1)]


def _decimals(item, *names):
    return {**item, **{name: None if item[name] is None else D(item[name]) for name in names}}


def _catalog(options) -> RateCatalog:
    rates = REFERENCE['rates']
    tiers = [_decimals(t, 'bid_min', 'bid_max', 'fee_flat', 'fee_percent') for t in rates['auction_fee_tiers']]
    rule = {**rates['rule'], **{k: v for k, v in options.items() if k in rates['rule']}}
    broker_fees = rates['broker_services'] if options.get('broker_services') else []
    return RateCatalog(
        auction_fee_tiers=_rows(tiers, member_type='broker', payment_type='secured'),
        auction_fixed_fees=_rows([_decimals(f, 'amount') for f in rates['auction_fixed_fees']], title_type='any'),
        us_land_routes=[_row(1, auction_location='general', us_port='houston', cost_usd=D(rates['us_land_usd']))],
        ocean_freight=[_row(1, us_port='houston', eu_port='klaipeda', cost_usd=D(rates['ocean_freight_usd']))],
        eu_to_ua=[_row(1, eu_port='klaipeda', cost_usd=D(rates['eu_to_ua_usd']))],
        exchange_rates=[
            SimpleNamespace(pk=pk, from_currency='USD', to_currency=currency, rate=D(rates[key]), date=CALCULATION_DATE)
            for pk, (currency, key) in enumerate((('UAH', 'usd_to_uah'), ('EUR', 'usd_to_eur')), start=1)],
        excise_rates=_rows([_decimals(e, 'eur_per_100cc', 'ev_excise_eur_per_kwh', 'duty_rate', 'vat_rate')
                            for e in rates['excise']]),
        pension_brackets=_rows([_decimals(b, 'min_value_uah', 'max_value_uah', 'rate')
                                for b in rates['pension_brackets']]),
        customs_rules=[_row(1, confirmed_by_broker=False, **rule)],
        ua_delivery_rates=[_row(1, eu_port='', quote_on_request=False, cost_usd=D(rates['ua_delivery_usd']))],
        broker_service_fees=_rows([{**_decimals(f, 'amount_usd', 'percent'), 'sort_order': i}
                                   for i, f in enumerate(broker_fees)]),
    )


def _calculate(example):
    inputs = example['inputs']
    params = {'member_type': 'broker', 'payment_type': 'secured', **ROUTE, **inputs,
              **{name: D(inputs[name]) for name in
                 ('auction_price_usd', 'battery_capacity_kwh', 'repair_min_usd', 'repair_max_usd') if name in inputs}}
    selected = select_rates(_catalog(example['options']), params, CALCULATION_DATE)
    if selected.missing:
        raise AssertionError(f'{example["name"]}: missing test rates {selected.missing}')
    return run_calculation(selected, params, CALCULATION_DATE)


def _comparable(value):
    """Money compares as Decimal, so «500» and «500.00» are one sum; names and flags stay as they are."""
    if isinstance(value, dict):
        return {key: _comparable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_comparable(item) for item in value]
    if isinstance(value, str) and value.replace('.', '', 1).isdigit():
        return D(value)
    return value


class ReferenceExamplesTests(SimpleTestCase):
    def test_every_breakdown_line(self):
        for example in REFERENCE['examples']:
            result = _calculate(example)
            expected, actual = example['expected'], result.breakdown.to_dict()
            with self.subTest(example=example['name'], line='set of lines'):
                self.assertEqual(sorted(actual), sorted(expected))
            for line, value in expected.items():
                with self.subTest(example=example['name'], line=line):
                    self.assertEqual(_comparable(actual.get(line)), _comparable(value))
            applied = {'age_coefficient': result.rates.age_coefficient,
                       'pension_fund_rate': result.rates.pension_fund_rate}
            for line, value in example['applied'].items():
                with self.subTest(example=example['name'], line=line):
                    self.assertEqual(applied[line], D(value))
