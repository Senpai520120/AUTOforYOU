"""Turnkey calculation for the SEO page of a model (task 2.16).

No formulas here: rate selection is pricing.calculator.select_rates, the calculation is
pricing.services.run_calculation.
The module writes nothing to the DB (neither Calculation nor the page).
"""
import logging
import uuid
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from content.models import has_draft_marker
from pricing import cache as pricing_cache
from pricing.calculator import (
    EV_FUEL_TYPES,
    HYBRID_FUEL_TYPES,
    MissingRate,
    applicable_exclusions,
    applied_rates,
    exchange_rate_info,
    select_rates,
)
from pricing.inputs import FORM_DEFAULTS
from pricing.models import parse_table_axis
from pricing.services import build_price_table, run_calculation

from .models import (
    THIN_TEXT_ERROR,
    TOO_FEW_MODELS_ERROR,
    AdLandingPage,
    LandingFuel,
    LandingSelection,
    LandingSettings,
    ModelLandingPage,
    SelectionKind,
)

logger = logging.getLogger(__name__)

CACHE_TTL = 600  # 10 minutes; editing tariffs or the page drops the cache at once (version + updated_at in the key)
CALC_SCHEMA = 'v2'  # 10.1: version of the calculation form in the cache; change it when fields are added
VERSION_KEY = 'landings:version'  # the same key as KEYS['landings_version'] in pricing.cache


def _cache_version() -> str:
    try:
        version = cache.get(VERSION_KEY)
        if version is None:
            version = uuid.uuid4().hex
            cache.set(VERSION_KEY, version, None)
        return version
    except Exception as exc:
        _warn_cache('version', exc)
        return 'nocache'


def bump_cache_version() -> None:
    try:
        cache.delete(VERSION_KEY)
    except Exception as exc:
        _warn_cache('reset', exc)


def _warn_cache(action: str, exc: Exception) -> None:
    # Only the class: the message of a cache error may carry the server address with its password.
    logger.warning('landings cache %s failed: %s', action, type(exc).__name__)


def _cache_get(key: str):
    """None on a miss and when the cache is down: the value is then built again."""
    try:
        return cache.get(key)
    except Exception as exc:
        _warn_cache('read', exc)
        return None


def _cache_set(key: str, value) -> None:
    try:
        cache.set(key, value, CACHE_TTL)
    except Exception as exc:
        _warn_cache('write', exc)


def cached_calculation(page: ModelLandingPage) -> dict | None:
    """build_landing_calculation with cache. Key: catalog version, page, updated_at, calculation date."""
    key = f'landings:calc:{CALC_SCHEMA}:{_cache_version()}:{page.pk}:{page.updated_at.timestamp()}:{timezone.localdate()}'
    hit = _cache_get(key)
    if hit is not None:
        return hit['calc']
    calc = build_landing_calculation(page)
    _cache_set(key, {'calc': calc})  # None (no calculation) is cached too
    return calc


def cached_price_table(page: ModelLandingPage) -> dict | None:
    """Table «engine x year» for the page's inputs; None for electric cars or without any figure."""
    today = timezone.localdate()
    key = f'landings:table:v2:{_cache_version()}:{page.pk}:{page.updated_at.timestamp()}:{today}'
    hit = _cache_get(key)
    if hit is not None:
        return hit['table']
    table = _build_price_table(page, today)
    _cache_set(key, {'table': table})
    return table


def _build_price_table(page: ModelLandingPage, today: date) -> dict | None:
    inputs = _inputs(page)
    if inputs is None or page.fuel_type in EV_FUEL_TYPES:
        return None
    texts = pricing_cache.get_calculator_settings()
    years = [today.year - age for age in parse_table_axis(texts.table_vehicle_ages)]
    # Only years the model was actually produced in.
    years = [y for y in years if (page.year_from or y) <= y <= (page.year_to or y)]
    if not years:
        return None
    return build_price_table(
        pricing_cache.get_catalog(), inputs, parse_table_axis(texts.table_engine_volumes), years, today)


def _inputs(page: ModelLandingPage) -> dict | None:
    """Calculation inputs from the page fields; None — a required one is missing."""
    is_ev = page.fuel_type in EV_FUEL_TYPES
    if (page.auction_price_usd is None or not page.fuel_type or page.calc_year is None
            or not (page.auction_location and page.us_port and page.eu_port)):
        return None
    if not is_ev and not page.engine_cc:
        return None
    if is_ev and not (page.battery_capacity_kwh and page.battery_capacity_kwh > 0):
        return None
    return {
        'auction_price_usd': page.auction_price_usd,
        'engine_cc': 0 if page.engine_cc is None else page.engine_cc,
        'fuel_type': page.fuel_type,
        'vehicle_year': page.calc_year,
        'battery_capacity_kwh': page.battery_capacity_kwh if is_ev else None,
        'auction': page.auction,
        'auction_location': page.auction_location,
        'us_port': page.us_port,
        'eu_port': page.eu_port,
        **({'hybrid_engine': page.hybrid_engine} if page.fuel_type in HYBRID_FUEL_TYPES else {}),
        **FORM_DEFAULTS,
    }


def _inputs_snapshot(page: ModelLandingPage, inputs: dict, calc_date: date) -> dict:
    snap = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in inputs.items()}
    snap.update({'make': page.make, 'model': page.model, 'year': page.calc_year,
                 'calculation_date': calc_date.isoformat()})
    return snap


def build_landing_calculation(page: ModelLandingPage, *, now=None) -> dict | None:
    """Full calculation from the page inputs, or None (inputs incomplete / no active rates).

    Money as Decimal strings. `rates_snapshot` is only for the lead snapshot, it is not returned by the
    public API.
    """
    inputs = _inputs(page)
    if inputs is None:
        return None
    calc_date = timezone.localdate(now) if now else timezone.localdate()
    selected = select_rates(pricing_cache.get_catalog(), inputs, calc_date)
    if selected.missing:
        return None

    # No Ukrainian delivery city is chosen on the page: ua_delivery stays «уточнюється менеджером».
    try:
        result = run_calculation(selected, inputs, calc_date)
    except MissingRate:
        return None

    return {
        'is_estimate': True,
        'is_demo': result.is_demo,
        'rules_confirmed': bool(selected.rule.confirmed_by_broker),
        'rates_valid_from': result.rates_updated_on,
        'rates_date': calc_date.isoformat(),
        **result.freshness,
        'exclusions': applicable_exclusions(pricing_cache.get_calculator_settings().exclusions,
                                            result.breakdown.to_dict()),
        'currency': 'USD',
        'local_currency': 'UAH',
        'usd_to_uah': str(result.rates.usd_to_uah),
        'exchange_rate_date': selected.usd_to_uah.date.isoformat(),
        **exchange_rate_info(selected.usd_to_uah, selected.usd_to_eur, calc_date, settings.EXCHANGE_RATE_MAX_AGE_DAYS),
        'total_usd': str(result.breakdown.total_usd),
        'total_usd_full': str(result.breakdown.total_usd_full),
        'total_uah': str(result.breakdown.total_uah),
        'breakdown': result.breakdown.to_dict(),
        'applied_rates': applied_rates(result.rates, inputs['fuel_type']),
        'inputs': _inputs_snapshot(page, inputs, calc_date),
        'rates_snapshot': result.rates_snapshot,
    }


def can_publish(page: ModelLandingPage) -> bool:
    return build_landing_calculation(page) is not None


def unique_text_length(page: ModelLandingPage) -> int:
    """
    Length of the unique text: intro + description + "what is included in the price" (after strip).
    Headings, meta and FAQ are not counted.
"""
    return sum(len((getattr(page, f) or '').strip()) for f in ('intro', 'description', 'included_text'))


def text_length_error(page: ModelLandingPage) -> str | None:
    length, minimum = unique_text_length(page), LandingSettings.get_solo().min_text_chars
    return THIN_TEXT_ERROR.format(length=length, minimum=minimum) if length < minimum else None


def thin_published_pages() -> list[ModelLandingPage]:
    """Published pages with text shorter than the threshold (for launch_check)."""
    minimum = LandingSettings.get_solo().min_text_chars
    return [p for p in published_pages() if unique_text_length(p) < minimum]


def published_pages():
    return ModelLandingPage.objects.filter(is_published=True)


def get_published_page(slug: str) -> tuple[ModelLandingPage, dict] | None:
    """Published page and its calculation. No page, a draft, or no calculation — None."""
    page = published_pages().filter(slug=slug).first()
    if page is None or page.has_draft_marker():
        return None
    calc = cached_calculation(page)
    return (page, calc) if calc is not None else None


def get_ad_page(slug: str) -> tuple[AdLandingPage, tuple[ModelLandingPage, dict] | None] | None:
    """Published ad page and the calculation of its model page, if that one is on the site right now."""
    page = AdLandingPage.objects.select_related('model_page').filter(slug=slug, is_published=True).first()
    if page is None or page.has_draft_marker():
        return None
    return page, get_published_page(page.model_page.slug) if page.model_page else None


def hub_intro() -> str:
    """Intro text of the /prigon hub; empty while unset or still a draft. Reads only, unlike get_solo()."""
    text = LandingSettings.objects.filter(pk=1).values_list('hub_intro', flat=True).first() or ''
    return '' if has_draft_marker(text) else text


def published_with_calculation() -> list[tuple[ModelLandingPage, dict]]:
    result = []
    for page in published_pages():
        if page.has_draft_marker():
            continue
        calc = cached_calculation(page)
        if calc is not None:
            result.append((page, calc))
    return result


def total_full_usd(calc: dict) -> Decimal:
    return Decimal(calc.get('total_usd_full') or calc['total_usd'])


def selection_models(selection: LandingSelection, published: list) -> list[tuple[ModelLandingPage, dict]]:
    """Pairs of published_with_calculation() that belong to the selection, cheapest first for a budget."""
    if selection.kind == SelectionKind.ELECTRIC:
        return [(page, calc) for page, calc in published if page.fuel_type == LandingFuel.ELECTRIC]
    if selection.max_total_usd is None:
        return []
    matching = [(page, calc) for page, calc in published if total_full_usd(calc) <= selection.max_total_usd]
    return sorted(matching, key=lambda pair: total_full_usd(pair[1]))


def _min_selection_models() -> int:
    # Reads only, unlike get_solo(): public requests must not write.
    value = LandingSettings.objects.filter(pk=1).values_list('min_selection_models', flat=True).first()
    return value or LandingSettings._meta.get_field('min_selection_models').default


def too_few_models_error(selection: LandingSelection) -> str | None:
    count, minimum = len(selection_models(selection, published_with_calculation())), _min_selection_models()
    return TOO_FEW_MODELS_ERROR.format(count=count, minimum=minimum) if count < minimum else None


def available_selections() -> list[tuple[LandingSelection, list]]:
    """Selections the site may show: published, without a draft marker and with enough models right now."""
    selections = [s for s in LandingSelection.objects.filter(is_published=True) if not s.has_draft_marker()]
    if not selections:
        return []
    published, minimum = published_with_calculation(), _min_selection_models()
    result = [(s, selection_models(s, published)) for s in selections]
    return [(s, models) for s, models in result if len(models) >= minimum]


def lead_calculation_snapshot(page: ModelLandingPage, calc: dict) -> dict:
    """Snapshot for Lead.calculation_snapshot: same shape as build_calculation_snapshot."""
    return {
        'landing_slug': page.slug,
        'created_at': timezone.now().isoformat(),
        'is_estimate': True,
        'rates_valid_from': calc['rates_valid_from'],
        'inputs_snapshot': calc['inputs'],
        'rates_snapshot': calc['rates_snapshot'],
        'breakdown': calc['breakdown'],
        'total_usd': calc['total_usd'],
        'total_usd_full': calc.get('total_usd_full') or calc['total_usd'],
        'total_uah': calc['total_uah'],
    }


def publication_warning() -> str | None:
    """Warning to the admin: more pages published than recommended. Does not block publication."""
    limit = LandingSettings.get_solo().max_published
    count = published_pages().count()
    if count > limit:
        return (f'Опубліковано {count} сторінок, рекомендована межа - {limit}. '
                'Змінити межу: «Налаштування сторінок моделей».')
    return None
