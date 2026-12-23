"""Landed cost of a car similar to a private ad (4.12): inputs from the ad, the formula from the calculator.

The auction price of the analog comes only from the admin (AnalogPriceEstimate). Without it, or without any other
input the calculator needs, there is no figure: the reason is returned instead and nothing is guessed.
"""
import hashlib
import json
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q
from django.utils import timezone

from . import cache as pricing_cache
from .calculator import MissingRate, exchange_rate_info, select_rates
from .models import AnalogPriceEstimate, Calculation
from .serializers import CalculateInputSerializer
from .services import calculation_token, run_calculation
from .views import FORM_DEFAULTS, _inputs_snapshot

CACHE_TTL = 600
NO_ANALOG, INSUFFICIENT_DATA, NO_RATES = 'no_analog', 'insufficient_data', 'no_rates'
CENTS = Decimal('0.01')


def find_analog(make: str, model: str, year: int, on_date) -> AnalogPriceEstimate | None:
    return AnalogPriceEstimate.objects.filter(
        Q(valid_to__isnull=True) | Q(valid_to__gte=on_date), valid_from__lte=on_date,
        make__iexact=make.strip(), model__iexact=model.strip(), year_from__lte=year, year_to__gte=year,
    ).order_by('-valid_from', '-pk').first()


def listing_import_estimate(listing) -> dict:
    """{'estimate': {...} | None, 'reason': str | None}; contains nothing about the seller."""
    today = timezone.localdate()
    analog = find_analog(listing.make, listing.model, listing.year, today)
    if analog is None:
        return _no_figure(NO_ANALOG)
    # A car of the next model year is on sale already; a later one is a typo.
    if listing.year > today.year + 1:
        return _no_figure(INSUFFICIENT_DATA)
    # The auction, its yard and the ports are the defaults of the calculator form.
    serializer = CalculateInputSerializer(data={
        'auction_price_usd': analog.price_usd,
        'fuel_type': listing.fuel_type,
        'vehicle_year': listing.year,
        'engine_cc': listing.engine_cc or analog.engine_cc,
        'battery_capacity_kwh': analog.battery_capacity_kwh,
    })
    if not serializer.is_valid():
        return _no_figure(INSUFFICIENT_DATA)
    car = {'make': listing.make, 'model': listing.model, 'year': listing.year}
    estimate = _cached_calculation(serializer.validated_data, car, analog, today)
    if estimate is None:
        return _no_figure(NO_RATES)
    return {'estimate': {**estimate, **_difference(listing, estimate)}, 'reason': None}


def _no_figure(reason: str) -> dict:
    return {'estimate': None, 'reason': reason}


def _cached_calculation(data: dict, car: dict, analog, today) -> dict | None:
    inputs = _inputs_snapshot({**data, **FORM_DEFAULTS, **car, 'calculation_date': today})
    digest = hashlib.sha256(json.dumps([inputs, analog.is_verified], sort_keys=True).encode()).hexdigest()
    key = f'pricing:listing_estimate:{pricing_cache.estimate_version()}:{digest}'
    try:
        hit, cache_works = cache.get(key), True
    except Exception:
        hit, cache_works = None, False
    if hit is not None:
        return hit
    calculated = _calculate({**data, **FORM_DEFAULTS}, inputs, analog, today)
    if calculated is None:
        return None
    estimate, calculation = calculated
    # Without the cache neither the throttle nor this key limits an anonymous visitor: a row per request would be
    # written. The figure is still shown, only a lead cannot refer to it.
    if not cache_works or not _remember(key, estimate):
        return estimate
    calculation.save()
    estimate = {**estimate, 'calculation_id': calculation.pk, 'calculation_token': calculation_token(calculation)}
    _remember(key, estimate)
    return estimate


def _remember(key: str, estimate: dict) -> bool:
    try:
        cache.set(key, estimate, CACHE_TTL)
    except Exception:
        return False
    return True


def _calculate(params: dict, inputs: dict, analog, today) -> tuple[dict, Calculation] | None:
    """The figure and its calculation, not saved yet."""
    selected = select_rates(pricing_cache.get_catalog(), params, today)
    if selected.missing:
        return None
    try:
        result = run_calculation(selected, params, today)
    except MissingRate:
        return None
    breakdown = result.breakdown
    # Always a guest's calculation: the cached answer is shared, and the token is what lets a lead refer to it.
    # Not counted as a use of the calculator (hooks.on_calculation_saved): nobody asked for it.
    calculation = Calculation(
        user=None, inputs_snapshot=inputs, rates_snapshot=result.rates_snapshot, breakdown=breakdown.to_dict(),
        total_usd=breakdown.total_usd, total_uah=breakdown.total_uah, is_estimate=True,
        is_shareable=False,  # every visitor gets the same calculation_token, so none of them owns it
    )
    estimate = {
        'is_estimate': True,
        'is_demo': result.is_demo or not analog.is_verified,
        'rules_confirmed': bool(selected.rule.confirmed_by_broker),
        'currency': 'USD',
        'local_currency': 'UAH',
        'total_usd_full': str(breakdown.total_usd_full),
        'total_uah': str(breakdown.total_uah),
        'auction_price_usd': str(analog.price_usd),
        'rates_date': today.isoformat(),
        'rates_updated_on': result.rates_updated_on,
        'usd_to_uah': str(result.rates.usd_to_uah),
        'usd_to_eur': str(result.rates.usd_to_eur),
        'exchange_rate_date': selected.usd_to_uah.date.isoformat(),
        **exchange_rate_info(selected.usd_to_uah, selected.usd_to_eur, today, settings.EXCHANGE_RATE_MAX_AGE_DAYS),
    }
    return estimate, calculation


def _difference(listing, estimate: dict) -> dict:
    """Ad price minus the import total, in USD at the rates of the snapshot.

    None for a car that is not customs cleared: its price does not include what the import total does.
    """
    if listing.customs_cleared is False:
        return {'listing_price_usd': None, 'difference_usd': None}
    price = listing.price
    if listing.currency == 'UAH':
        price = price / Decimal(estimate['usd_to_uah'])
    elif listing.currency == 'EUR':
        price = price / Decimal(estimate['usd_to_eur'])
    price = price.quantize(CENTS)
    return {'listing_price_usd': str(price), 'difference_usd': str(price - Decimal(estimate['total_usd_full']))}
