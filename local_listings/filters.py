"""Catalog filtering for local listings (task 4.4).

One filter function, `apply_local_listing_filters`, is used by the DRF backend (public catalog) and by the
saved-search task, so the same parameter set always gives the same result.

Parameters (validated by `LocalListingQuerySerializer`) and what covers them in the database:

| Parameter / sorting          | Column                  | Index                                              |
|------------------------------|-------------------------|----------------------------------------------------|
| (base) status + expiry       | status, expires_at      | ll_status_created_idx (status, -created_at); expires_at db_index |
| make                         | make (icontains)        | none usable: LIKE '%x%' (needs reference data 8.1 / FTS 9.11) |
| model, search                | model, description      | none (icontains)                                   |
| year_min / year_max          | year                    | ll_year_idx                                        |
| fuel_type                    | fuel_type               | ll_fuel_idx                                        |
| transmission, body_type      | transmission, body_type | none (low cardinality)                             |
| region                       | region_id               | ll_region_idx (+ automatic FK index)               |
| city                         | city_id                 | automatic FK index                                 |
| mileage_max                  | mileage_km              | ll_mileage_idx                                     |
| price_min / price_max        | price_uah (annotation)  | NOT index-covered: computed per row from price/currency |
| ordering created_at          | created_at              | ll_status_created_idx                              |
| ordering price / -price      | price_uah (annotation)  | NOT index-covered; fix (stored column) is task 9.11 |
| TOP / bump (fixed priority)  | promoted_until, bumped_at | promoted_until db_index; bumped_at none          |

Money is Decimal only. Rates come from `pricing.cache.get_exchange_rates()` (latest not later than today).
"""

import logging
from decimal import Decimal

from django.db.models import Case, DecimalField, F, IntegerField, Q, Value, When
from django.utils import timezone
from rest_framework.filters import BaseFilterBackend

from .serializers import validate_catalog_params

logger = logging.getLogger(__name__)

_UAH = "UAH"
_PRICE_OUTPUT = DecimalField(max_digits=28, decimal_places=6)


def _pair_rate(rates, from_cur, to_cur, on_date):
    """(rate, date) for from_cur -> to_cur: direct row, else the inverse row; None when neither exists."""
    from pricing.calculator import pick_exchange_rate

    direct = pick_exchange_rate(rates, from_cur, to_cur, on_date)
    if direct is not None and direct.rate:
        return Decimal(direct.rate), direct.date
    inverse = pick_exchange_rate(rates, to_cur, from_cur, on_date)
    if inverse is not None and inverse.rate:
        return Decimal(1) / Decimal(inverse.rate), inverse.date
    return None


def _rate_to_uah(rates, currency, on_date):
    """(rate, date) of 1 unit of `currency` in UAH; via USD when there is no direct pair; None without a rate."""
    if currency == _UAH:
        return Decimal(1), None
    pair = _pair_rate(rates, currency, _UAH, on_date)
    if pair is not None:
        return pair
    to_usd = _pair_rate(rates, currency, "USD", on_date)
    usd_to_uah = _pair_rate(rates, "USD", _UAH, on_date)
    if to_usd is not None and usd_to_uah is not None:
        return to_usd[0] * usd_to_uah[0], min(to_usd[1], usd_to_uah[1])
    return None


def catalog_rates():
    """({currency: rate to UAH}, oldest rate date or None) for the catalog currencies."""
    from pricing.cache import get_exchange_rates

    rates = get_exchange_rates()
    today = timezone.localdate()
    result, dates = {}, []
    for currency in ("UAH", "USD", "EUR"):
        found = _rate_to_uah(rates, currency, today)
        if found is None:
            continue
        result[currency] = found[0]
        if found[1] is not None:
            dates.append(found[1])
    return result, (min(dates) if dates else None)


def price_rates_date():
    """Date of the (oldest) rate the catalog price conversion uses; None when no foreign rate is available."""
    return catalog_rates()[1]


def annotate_price_uah(queryset, rates=None):
    """Annotate `price_uah` (price converted by the latest rate); NULL for a currency without a rate."""
    if rates is None:
        rates = catalog_rates()[0]
    whens = [
        When(currency=currency, then=F("price") * Value(rate, output_field=_PRICE_OUTPUT))
        for currency, rate in rates.items()
    ]
    expression = Case(*whens, default=Value(None, output_field=_PRICE_OUTPUT), output_field=_PRICE_OUTPUT)
    return queryset.annotate(price_uah=expression)


def apply_local_listing_filters(queryset, params):
    """Filter a LocalListing queryset by catalog parameters (dict, QueryDict or a saved search's filters).

    Raises rest_framework ValidationError for an invalid value ({"field": [...]}). Ordering is not applied here
    (the saved-search task orders by publication date); when ordering is a price one, `price_uah` is annotated.
    """
    p = validate_catalog_params(params)

    if p.get("make"):
        queryset = queryset.filter(make__icontains=p["make"])
    if p.get("model"):
        queryset = queryset.filter(model__icontains=p["model"])
    if "year_min" in p:
        queryset = queryset.filter(year__gte=p["year_min"])
    if "year_max" in p:
        queryset = queryset.filter(year__lte=p["year_max"])
    for name in ("fuel_type", "transmission", "body_type"):
        if p.get(name):
            queryset = queryset.filter(**{name: p[name]})
    if "region" in p:
        queryset = queryset.filter(region_id=p["region"])
    if "city" in p:
        queryset = queryset.filter(city_id=p["city"])
    if "mileage_max" in p:
        queryset = queryset.filter(mileage_km__lte=p["mileage_max"])
    if p.get("search"):
        queryset = queryset.filter(
            Q(make__icontains=p["search"]) | Q(model__icontains=p["search"]) | Q(description__icontains=p["search"])
        )

    has_price_bound = "price_min" in p or "price_max" in p
    if has_price_bound or p.get("ordering") in ("price", "-price"):
        rates, _ = catalog_rates()
        missing = [c for c in ("USD", "EUR") if c not in rates]
        if missing:
            logger.warning(
                "local_listings.filters: no exchange rate to UAH for %s; such listings are excluded from the "
                "price filter and sorted last by price",
                ", ".join(missing),
            )
        queryset = annotate_price_uah(queryset, rates)
        if has_price_bound:
            bound_rate = rates.get(p.get("price_currency", _UAH))
            if bound_rate is None:
                return queryset.none()  # the filter currency itself has no rate: nothing is comparable
            if "price_min" in p:
                queryset = queryset.filter(price_uah__gte=p["price_min"] * bound_rate)
            if "price_max" in p:
                queryset = queryset.filter(price_uah__lte=p["price_max"] * bound_rate)
    return queryset


class LocalListingFilter(BaseFilterBackend):
    """Catalog filters (hand-written, django-filter is not needed): validation + filtering + fixed ordering."""

    def filter_queryset(self, request, queryset, view):
        params = validate_catalog_params(request.query_params)
        queryset = apply_local_listing_filters(queryset, params)

        # Annotate is_top: 1 if promoted_until is in the future, else 0
        now = timezone.now()
        queryset = queryset.annotate(
            _is_top=Case(
                When(promoted_until__gt=now, then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            )
        )

        # Priority: TOP -> recently bumped -> user-requested ordering
        ordering = params.get("ordering", "-created_at")
        if ordering == "price":
            base_order = F("price_uah").asc(nulls_last=True)  # no rate for the currency -> last
        elif ordering == "-price":
            base_order = F("price_uah").desc(nulls_last=True)
        else:
            base_order = ordering
        return queryset.order_by("-_is_top", F("bumped_at").desc(nulls_last=True), base_order)
