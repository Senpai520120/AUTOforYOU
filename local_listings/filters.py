"""Catalog filtering for local listings (task 4.4).

One filter function, `apply_local_listing_filters`, is used by the DRF backend (public catalog) and by the
saved-search task, so the same parameter set always gives the same result.

Parameters (validated by `LocalListingQuerySerializer`) and what covers them in the database:

| Parameter / sorting          | Column                  | Index                                              |
|------------------------------|-------------------------|----------------------------------------------------|
| (base) status + expiry       | status, expires_at      | ll_status_created_idx (status, -created_at); expires_at db_index |
| make_id (list), model_id     | make_ref, model_ref     | ll_make_model_ref_idx                              |
| make, model (old links)      | catalogue, else text    | ll_make_model_ref_idx; text fallback not indexed   |
| search (search.py)           | search_key, description,| PostgreSQL: ll_search_key_trgm, ll_description_fts;|
|                              | aliases, choice fields  | SQLite: none (icontains)                           |
| year_min / year_max          | year                    | ll_year_idx                                        |
| fuel_type                    | fuel_type               | ll_fuel_idx                                        |
| transmission, body_type      | transmission, body_type | none (low cardinality)                             |
| region                       | region_id               | ll_region_idx (+ automatic FK index)               |
| city                         | city_id                 | automatic FK index                                 |
| radius_km (with city)        | city_id IN (geo.py)     | automatic FK index; `region` is not applied then   |
| mileage_max, mileage sorting | mileage_km              | ll_mileage_idx, ll_status_mileage_idx              |
| customs_cleared              | customs_cleared         | ll_status_customs_idx                              |
| drive_type, color, accident  | same names              | none (low cardinality)                             |
| import_origin                | import_origin           | ll_status_origin_idx                               |
| imported_from_usa (old links)| import_origin = usa     | ll_status_origin_idx                               |
| doors                        | doors                   | none; ads without the answer drop out              |
| engine_cc_min / engine_cc_max| engine_cc               | none; ads without a volume drop out                |
| engine_power_min / _max      | engine_power_hp         | none; ads without the power drop out               |
| was_taxi, exchange           | same names              | none (low cardinality)                             |
| with_photos                  | images (EXISTS)         | automatic FK index                                 |
| seller_type                  | seller_type, owner      | none; same rule as the public «dealer» badge       |
| price_min / price_max        | price_uah (annotation)  | NOT index-covered: computed per row from price/currency |
| ordering created_at          | created_at              | ll_status_created_idx                              |
| ordering price / -price      | price_uah (annotation)  | NOT index-covered; fix (stored column) is task 9.11 |
| TOP / bump (fixed priority)  | promoted_until, bumped_at | promoted_until db_index; bumped_at none          |

A text query without a chosen ordering sorts by relevance, between TOP and bump.

Money is Decimal only. Rates come from `pricing.cache.get_exchange_rates()` (latest not later than today).
"""

import logging
import re
from decimal import Decimal

from django.db.models import Case, DecimalField, Exists, F, IntegerField, OuterRef, Q, Value, When
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.filters import BaseFilterBackend

from vehicles.catalog import resolve_make, resolve_model

from .geo import city_points, nearby_cities
from .models import ImportOrigin, LocalListing, LocalListingImage
from .search import apply_search
from .serializers import validate_catalog_params

logger = logging.getLogger(__name__)

_UAH = "UAH"
_PRICE_OUTPUT = DecimalField(max_digits=28, decimal_places=6)
# 9.10: as many ads as the browser remembers («recently viewed»)
MAX_IDS = 12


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


def _filter_make_model(queryset, p):
    """By id; a text value goes through the catalogue first («vw» finds Volkswagen), else substring search."""
    make_ids = p.get("make_id", [])
    if make_ids:
        queryset = queryset.filter(make_ref_id__in=make_ids)
    if "model_id" in p:
        queryset = queryset.filter(model_ref_id=p["model_id"])
    make_ref = make_ids[0] if len(make_ids) == 1 else None
    if p.get("make"):
        found = resolve_make(p["make"])
        if found:
            make_ref = found
            # listings without a catalogue link are still found by their text
            queryset = queryset.filter(Q(make_ref=found) | Q(make_ref__isnull=True, make__icontains=found.name))
        else:
            queryset = queryset.filter(make__icontains=p["make"])
    if p.get("model"):
        found = resolve_model(make_ref, p["model"])
        if found:
            queryset = queryset.filter(Q(model_ref=found) | Q(model_ref__isnull=True, model__icontains=found.name))
        else:
            queryset = queryset.filter(model__icontains=p["model"])
    return queryset


def _filter_photos_and_seller(queryset, p):
    if p.get("with_photos"):
        # EXISTS, not a join: several photos must not repeat the ad
        shown = LocalListingImage.objects.filter(listing=OuterRef("pk")).exclude(
            Q(image__isnull=True) | Q(image=""), source_url="",
        )
        queryset = queryset.filter(Exists(shown))
    if p.get("seller_type"):
        # as in `public_seller_type`: a dealer who lost the verification is shown, and found, as a private seller
        dealer = Q(seller_type=LocalListing.SellerType.DEALER, owner__is_verified_dealer=True)
        is_dealer = p["seller_type"] == LocalListing.SellerType.DEALER
        queryset = queryset.filter(dealer if is_dealer else ~dealer)
    return queryset


def _filter_place(queryset, p):
    radius = p.get("radius_km")
    # the circle crosses the borders of regions, and the form keeps the region of the chosen city
    if "region" in p and not radius:
        queryset = queryset.filter(region_id=p["region"])
    if radius:
        queryset = queryset.filter(city_id__in=list(nearby_cities(p["city"], radius)))
    elif "city" in p:
        queryset = queryset.filter(city_id=p["city"])
    return queryset


def apply_local_listing_filters(queryset, params, *, similar=False):
    """Filter a LocalListing queryset by catalog parameters (dict, QueryDict or a saved search's filters).

    Raises rest_framework ValidationError for an invalid value ({"field": [...]}). Ordering is not applied here
    (the saved-search task orders by publication date); when ordering is a price one, `price_uah` is annotated.
    `similar` lets the text query match typos (the catalog only, never notifications).
    """
    p = validate_catalog_params(params)

    queryset = _filter_make_model(queryset, p)
    queryset = _filter_photos_and_seller(queryset, p)
    if "engine_cc_min" in p:
        queryset = queryset.filter(engine_cc__gte=p["engine_cc_min"])
    if "engine_cc_max" in p:
        queryset = queryset.filter(engine_cc__lte=p["engine_cc_max"])
    if "engine_power_min" in p:
        queryset = queryset.filter(engine_power_hp__gte=p["engine_power_min"])
    if "engine_power_max" in p:
        queryset = queryset.filter(engine_power_hp__lte=p["engine_power_max"])
    if "year_min" in p:
        queryset = queryset.filter(year__gte=p["year_min"])
    if "year_max" in p:
        queryset = queryset.filter(year__lte=p["year_max"])
    if p.get("imported_from_usa"):
        from_usa = Q(import_origin=ImportOrigin.USA)
        queryset = queryset.filter(from_usa if p["imported_from_usa"] == "true" else ~from_usa)
    for name in ("fuel_type", "transmission", "body_type", "doors", "drive_type", "color", "import_origin"):
        if p.get(name):
            queryset = queryset.filter(**{name: p[name]})
    for name in ("customs_cleared", "accident", "was_taxi", "exchange"):
        if p.get(name):
            # «not stated» (NULL) matches neither answer
            queryset = queryset.filter(**{name: p[name] == "true"})
    queryset = _filter_place(queryset, p)
    if "mileage_max" in p:
        queryset = queryset.filter(mileage_km__lte=p["mileage_max"])
    if p.get("search"):
        queryset = apply_search(queryset, p["search"], similar=similar)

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


def parse_ids(value):
    """«3,1,2» -> the first MAX_IDS ids. A blank value means no ads, never all of them."""
    if not value:
        return []
    ids = []
    for part in value.split(",")[:MAX_IDS]:
        # [0-9] and a length limit: int() fails on «²» and on a huge number
        if not re.fullmatch(r"[0-9]{1,10}", part) or not 0 < int(part) < 2**31:
            raise ValidationError({"ids": ["Очікуються номери оголошень через кому."]})
        ids.append(int(part))
    return ids


class LocalListingFilter(BaseFilterBackend):
    """Catalog filters (hand-written, django-filter is not needed): validation + filtering + fixed ordering."""

    def filter_queryset(self, request, queryset, view):
        params = validate_catalog_params(request.query_params)
        # here and not in the shared parameters: a saved search must not be able to hold ids
        if "ids" in request.query_params:
            queryset = queryset.filter(pk__in=parse_ids(request.query_params["ids"]))
        found = apply_local_listing_filters(queryset, params)
        # typos are tried only when nothing matches exactly, so exact ads are never mixed with look-alikes
        # count(), not exists(): for one row PostgreSQL leaves the indexes and parses every description (9.79)
        if "search" in params and not found.count():
            similar = apply_local_listing_filters(queryset, params, similar=True)
            if similar.exists():
                found = similar
                request.search_similar = True
        queryset = found
        origin = city_points().get(params["city"]) if "radius_km" in params else None
        if origin:
            # for the «≈ 40 км» of the cards: computed once for the whole page
            request.radius = {"city_id": params["city"], "city_name": origin[2],
                              "distances": nearby_cities(params["city"], params["radius_km"])}

        # Annotate is_top: 1 if promoted_until is in the future, else 0
        now = timezone.now()
        queryset = queryset.annotate(
            _is_top=Case(
                When(promoted_until__gt=now, then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            )
        )

        # Priority: TOP -> relevance of a text query -> recently bumped -> newest. A bump never expires, so it
        # (like relevance) gives way to an ordering the visitor chose.
        default_order = []
        if "ordering" not in params:
            default_order = [F("bumped_at").desc(nulls_last=True)]
            if "search_rank" in queryset.query.annotations:
                default_order.insert(0, "-search_rank")
        ordering = params.get("ordering", "-created_at")
        if ordering == "price":
            base_order = F("price_uah").asc(nulls_last=True)  # no rate for the currency -> last
        elif ordering == "-price":
            base_order = F("price_uah").desc(nulls_last=True)
        else:
            base_order = ordering
        # The id makes the order total: equal years or prices must not repeat or vanish between pages.
        return queryset.order_by("-_is_top", *default_order, base_order, "-pk")
