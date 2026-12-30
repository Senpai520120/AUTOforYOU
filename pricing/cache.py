"""
Cache of the tariff reference tables.

Rarely changing tables (AuctionFeeTier, ExchangeRate, …) are cached
as a whole. The calculation does in-memory filtering - 0 DB queries on a cache hit.

Invalidation - via post_save/post_delete signals (pricing/signals.py).
A rate changed in the admin → the next calculation uses the new one right away.
"""
import logging
import uuid

from asgiref.local import Local
from django.conf import settings
from django.core.cache import cache
from django.core.signals import request_finished, request_started
from django.db import transaction
from django.dispatch import receiver

logger = logging.getLogger(__name__)


def _ttl() -> int:
    """
    LocMemCache lives in the memory of one process, and invalidation signals from
    a neighbouring worker do not reach it. With GUNICORN_WORKERS=3 a rate edit
    in the admin refreshed the cache only of the worker that handled the request -
    the other two served old tariffs for a day, without showing it.

    A short TTL is the only safeguard while the cache is not shared.
    """
    backend = settings.CACHES.get('default', {}).get('BACKEND', '')
    if 'locmem' in backend.lower():
        return 30
    return 60 * 60 * 24  # 24 h - tariffs change rarely

KEYS = {
    'tiers':    'pricing:auction_fee_tiers',
    'fixed':    'pricing:auction_fixed_fees',
    'us_land':  'pricing:us_land_routes',
    'ocean':    'pricing:ocean_freight',
    'eu_to_ua': 'pricing:eu_to_ua',
    'exchange': 'pricing:exchange_rates',
    'excise':   'pricing:customs_excise',
    'pension':  'pricing:pension_brackets',
    'rules':    'pricing:customs_calc_rules',
    'settings': 'pricing:calculator_settings',
    'ua_delivery': 'pricing:ua_delivery_rates',
    'broker_fees': 'pricing:broker_service_fees',
    'us_states': 'pricing:us_state_regions',
    'repair': 'pricing:repair_cost_ranges',
    # Version of the cache of model page calculations (landings): any tariff edit resets it together with the
    # tariffs.
    'landings_version': 'landings:version',
    # The same for the import estimates of private ads (listing_estimate).
    'estimate_version': 'pricing:listing_estimate_version',
}


# Set only while a request is served: `cache_down` is True once the cache has failed in it, so that a hanging
# Redis costs that request one timeout, not one per table. Commands and tasks always try the cache.
_request = Local()


@receiver(request_started)
def _forget_cache_failure(**kwargs):
    _request.cache_down = False


@receiver(request_finished)
def _end_request(**kwargs):
    if hasattr(_request, 'cache_down'):
        del _request.cache_down


def _remember_cache_failure() -> None:
    if hasattr(_request, 'cache_down'):
        _request.cache_down = True


def _load(key, loader):
    if getattr(_request, 'cache_down', False):
        return loader()
    try:
        result = cache.get(key)
    except Exception:
        # Redis is unavailable - we calculate from the DB. A calculation must not fail because of the cache.
        logger.warning('pricing.cache: reading %s failed, reading from the DB', key, exc_info=True)
        _remember_cache_failure()
        return loader()

    if result is None:
        result = loader()
        try:
            cache.set(key, result, _ttl())
        except Exception:
            logger.warning('pricing.cache: writing %s failed', key, exc_info=True)
            _remember_cache_failure()
    return result


def get_auction_fee_tiers():
    from .models import AuctionFeeTier
    return _load(KEYS['tiers'], lambda: list(AuctionFeeTier.objects.all()))


def get_auction_fixed_fees():
    from .models import AuctionFixedFee
    return _load(KEYS['fixed'], lambda: list(AuctionFixedFee.objects.all()))


def get_us_land_routes():
    from .models import UsLandRoute
    return _load(KEYS['us_land'], lambda: list(UsLandRoute.objects.all()))


def get_ocean_freight():
    from .models import OceanFreightRate
    return _load(KEYS['ocean'], lambda: list(OceanFreightRate.objects.all()))


def get_eu_to_ua():
    from .models import EuToUaDeliveryRate
    return _load(KEYS['eu_to_ua'], lambda: list(EuToUaDeliveryRate.objects.all()))


def get_exchange_rates():
    from .models import ExchangeRate
    return _load(KEYS['exchange'], lambda: list(ExchangeRate.objects.all()))


def get_customs_excise():
    from .models import CustomsExciseRate
    return _load(KEYS['excise'], lambda: list(CustomsExciseRate.objects.all()))


def get_pension_brackets():
    from .models import PensionFundBracket
    return _load(KEYS['pension'], lambda: list(PensionFundBracket.objects.all()))


def get_customs_rules():
    from .models import CustomsCalcRule
    return _load(KEYS['rules'], lambda: list(CustomsCalcRule.objects.all()))


def get_ua_delivery_rates():
    from .models import UaDeliveryRate
    return _load(KEYS['ua_delivery'], lambda: list(UaDeliveryRate.objects.all()))


def get_broker_service_fees():
    from .models import BrokerServiceFee
    return _load(KEYS['broker_fees'], lambda: list(BrokerServiceFee.objects.all()))


def get_us_state_regions():
    from .models import UsStateRegion
    return _load(KEYS['us_states'], lambda: list(UsStateRegion.objects.all()))


def get_repair_cost_ranges():
    from .models import RepairCostRange
    return _load(KEYS['repair'], lambda: list(RepairCostRange.objects.all()))


def get_calculator_settings():
    """Calculator texts (2.6); the record pk=1 is created by a data migration, load() is a safeguard."""
    from .models import CalculatorSettings
    return _load(KEYS['settings'], CalculatorSettings.load)


def get_catalog():
    """All reference tables for the pure select_rates (pricing/calculator.py)."""
    from .calculator import RateCatalog
    return RateCatalog(
        auction_fee_tiers=get_auction_fee_tiers(), auction_fixed_fees=get_auction_fixed_fees(),
        us_land_routes=get_us_land_routes(), ocean_freight=get_ocean_freight(), eu_to_ua=get_eu_to_ua(),
        exchange_rates=get_exchange_rates(), excise_rates=get_customs_excise(),
        pension_brackets=get_pension_brackets(), customs_rules=get_customs_rules(),
        ua_delivery_rates=get_ua_delivery_rates(), broker_service_fees=get_broker_service_fees(),
        us_state_regions=get_us_state_regions(),
        repair_cost_ranges=get_repair_cost_ranges(),
    )


def estimate_version() -> str:
    """Part of the keys of cached import estimates; any change of a tariff replaces it."""
    return _load(KEYS['estimate_version'], lambda: uuid.uuid4().hex)


def cached_price_table(today, build) -> dict | None:
    """The public «engine x year» table of /calculator: up to 32 calculations, so built once per tariff version."""
    key = f'pricing:price_table:{estimate_version()}:{today.isoformat()}'
    return _load(key, lambda: {'table': build()})['table']  # wrapped: «no table» is cached too


def _delete_on_commit(keys: list, label: str) -> None:
    """Keys are deleted after the commit: otherwise a parallel request between delete and commit
    would re-read the old tariffs and cache them for a day. Outside a transaction on_commit fires at once."""
    def _delete():
        try:
            cache.delete_many(keys)
        except Exception:
            logger.warning('pricing.cache: invalidating %s failed', label, exc_info=True)

    transaction.on_commit(_delete)


def invalidate(key_name: str):
    """
    Invalidation must not break the calling code.

    seed_rates failed with ConnectionError when .env pointed to redis:6379 and the command ran
    outside Docker: the post_save signal called cache.delete(), and django-redis propagated the
    exception. In docker/entrypoint.sh this was masked by `|| true` - so with Redis unavailable
    the seeds were silently not applied, and nobody found out.
    """
    _delete_on_commit([KEYS[key_name], KEYS['landings_version'], KEYS['estimate_version']], key_name)


def invalidate_all():
    _delete_on_commit(list(KEYS.values()), 'all')
