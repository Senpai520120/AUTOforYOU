"""The one «landed cost» pipeline over the selected tariffs: used by the calculator API and by the landing pages.

Formulas live in `pricing.calculator` (pure). Here: snapshot -> calculation -> frozen JSON snapshot of the applied
rates. Nothing is written to the database.
"""
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.signing import Signer
from django.utils.crypto import constant_time_compare

from .calculator import (
    LandedCostBreakdown,
    LandedCostInputs,
    MissingRate,
    RateCatalog,
    RateSnapshot,
    SelectedRates,
    broker_services_for,
    build_rate_snapshot_from_db,
    calc_auction_fees,
    calculate_landed_cost,
    fees_freshness,
    rate_snapshot_to_dict,
    repair_estimate,
    select_rates,
    selection_is_demo,
    ua_delivery_cost,
)


@dataclass(frozen=True)
class CalculationResult:
    breakdown: LandedCostBreakdown
    rates: RateSnapshot  # with the pension rate that was actually applied
    rates_snapshot: dict  # JSON for `Calculation` and for the lead snapshot
    freshness: dict
    is_demo: bool
    rates_updated_on: str | None


def run_calculation(selected: SelectedRates, params: dict, calc_date: date) -> CalculationResult:
    """`selected` must be complete (`not selected.missing`). Raises `MissingRate` if no pension bracket fits."""
    price = params['auction_price_usd']
    rates = build_rate_snapshot_from_db(
        auction_fee_breakdown=calc_auction_fees(bid=price, tier=selected.tier, fixed_fees=selected.fixed_fees),
        us_land_route=selected.us_land,
        ocean_freight=selected.ocean,
        eu_to_ua=selected.eu_to_ua,
        usd_to_uah_rate=selected.usd_to_uah,
        usd_to_eur_rate=selected.usd_to_eur,
        eur_to_uah_rate=selected.eur_to_uah,
        excise_rate=selected.excise,
        vehicle_year=params['vehicle_year'],
        calculation_year=calc_date.year,
        rates_date=calc_date.isoformat(),
        rule=selected.rule,
        on_date=calc_date,
        meta=_applied_ids(selected),
    )
    rates.ua_delivery_cost_usd = ua_delivery_cost(selected.ua_delivery)
    rates.broker_services = broker_services_for(selected.broker_fees, price)
    rates.repair = repair_estimate(selected.repair, params.get('repair_min_usd'), params.get('repair_max_usd'))
    inputs = LandedCostInputs(
        auction_price_usd=price,
        engine_cc=params['engine_cc'],
        fuel_type=params['fuel_type'],
        vehicle_year=params['vehicle_year'],
        calculation_year=calc_date.year,
        battery_capacity_kwh=params.get('battery_capacity_kwh') or Decimal('0'),
    )
    breakdown = calculate_landed_cost(inputs, rates, selected.pension_brackets, selected.rule)
    if breakdown.pension_bracket_id is not None:
        rates = replace(rates, pension_fund_rate=breakdown.pension_fund_rate,
                        meta={**rates.meta, 'pension_bracket_id': breakdown.pension_bracket_id})

    updated_on = selected.rates_updated_on.isoformat() if selected.rates_updated_on else None
    freshness = fees_freshness(selected.fees_checked_on, calc_date)
    is_demo = selection_is_demo(selected)
    return CalculationResult(
        breakdown=breakdown,
        rates=rates,
        rates_snapshot={**rate_snapshot_to_dict(rates), 'rates_updated_on': updated_on, **freshness, 'is_demo': is_demo},
        freshness=freshness,
        is_demo=is_demo,
        rates_updated_on=updated_on,
    )


def build_price_table(catalog: RateCatalog, inputs: dict, engines: list[int], years: list[int],
                      calc_date: date) -> dict | None:
    """Totals and customs «engine x model year», each cell through the same pipeline as a calculation.

    A cell without rates is None; a table without a single figure is None.
    """
    rows, rates_dates, is_demo, exchange = [], set(), False, None
    for engine_cc in engines:
        totals, customs = [], []
        for year in years:
            result = _calculate_or_none(catalog, {**inputs, 'engine_cc': engine_cc, 'vehicle_year': year}, calc_date)
            totals.append(str(result.breakdown.total_usd_full) if result else None)
            customs.append(str(result.breakdown.customs_total_uah) if result else None)
            if result:
                exchange = result.rates
                is_demo = is_demo or result.is_demo
                rates_dates.add(result.rates_updated_on)
        rows.append({'engine_cc': engine_cc, 'totals_usd': totals, 'customs_uah': customs})
    if not rates_dates:
        return None
    return {
        'is_estimate': True,
        'is_demo': is_demo,
        'currency': 'USD',
        'customs_currency': 'UAH',
        'fuel_type': inputs['fuel_type'],
        'usd_to_uah': str(exchange.usd_to_uah),
        'exchange_rate_date': exchange.usd_to_uah_date,
        'rates_date': calc_date.isoformat(),
        'rates_valid_from': max(filter(None, rates_dates), default=None),
        'auction_price_usd': str(inputs['auction_price_usd']),
        'years': years,
        'rows': rows,
    }


def _calculate_or_none(catalog: RateCatalog, params: dict, calc_date: date) -> CalculationResult | None:
    selected = select_rates(catalog, params, calc_date)
    if selected.missing:
        return None
    try:
        return run_calculation(selected, params, calc_date)
    except MissingRate:
        return None


_calculation_signer = Signer(salt='pricing.calculation')


def calculation_token(calculation) -> str:
    """Proof that the client itself received this calculation. Ids are sequential and anyone can guess them."""
    return _calculation_signer.signature(calculation.pk)


def may_use_calculation(calculation, user, token: str) -> bool:
    """A user's calculation is only for that user, a guest's one is for whoever has its token."""
    if calculation.user_id is not None:
        return bool(user and user.is_authenticated and calculation.user_id == user.pk)
    return constant_time_compare(calculation_token(calculation), token)


def guest_link_expires_at(calculation) -> datetime | None:
    """A link to a guest's calculation lives as long as the calculation itself would (None for a user's one).

    Purge alone is not enough: it keeps a calculation that a lead refers to.
    """
    if calculation.user_id is not None:
        return None
    return calculation.created_at + timedelta(days=settings.ANON_CALCULATION_TTL_DAYS)


def _applied_ids(selected: SelectedRates) -> dict:
    return {
        'auction_fee_tier_id': selected.tier.pk,
        'fixed_fee_ids': [f.pk for f in selected.fixed_fees],
        'us_land_route_id': selected.us_land.pk,
        'ocean_freight_id': selected.ocean.pk,
        'eu_to_ua_id': selected.eu_to_ua.pk,
        'usd_to_uah_rate_id': selected.usd_to_uah.pk,
        'usd_to_eur_rate_id': selected.usd_to_eur.pk,
        'eur_to_uah_rate_id': selected.eur_to_uah.pk if selected.eur_to_uah else None,
        'excise_rate_id': selected.excise.pk,
        'customs_calc_rule_id': selected.rule.pk,
        'ua_delivery_rate_id': selected.ua_delivery.pk if selected.ua_delivery else None,
        'broker_service_fee_ids': [f.pk for f in selected.broker_fees],
        'repair_cost_range_id': selected.repair.pk if selected.repair else None,
    }
