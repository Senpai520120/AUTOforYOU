"""
Кэш тарифных справочников.

Редко меняющиеся таблицы (AuctionFeeTier, ExchangeRate, …) кэшируются
целиком. Расчёт делает in-memory фильтрацию — 0 запросов к БД на cache hit.

Инвалидация — через post_save/post_delete сигналы (pricing/signals.py).
Изменил ставку в админке → следующий расчёт сразу использует новую.
"""
import logging
import uuid

from django.conf import settings
from django.core.cache import cache
from django.db import transaction

logger = logging.getLogger(__name__)


def _ttl() -> int:
    """
    LocMemCache живёт в памяти одного процесса, и сигналы инвалидации из
    соседнего воркера туда не долетают. При GUNICORN_WORKERS=3 правка ставки
    в админке обновляла кэш только того воркера, который обработал запрос, —
    два остальных сутки отдавали старые тарифы, ничем себя не выдавая.

    Короткий TTL — единственная страховка, пока кэш не общий.
    """
    backend = settings.CACHES.get('default', {}).get('BACKEND', '')
    if 'locmem' in backend.lower():
        return 30
    return 60 * 60 * 24  # 24 ч — тарифы меняются редко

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
    # Версия кэша расчётов страниц моделей (landings): любая правка тарифов сбрасывает её вместе с тарифами.
    'landings_version': 'landings:version',
    # The same for the import estimates of private ads (listing_estimate).
    'estimate_version': 'pricing:listing_estimate_version',
}


def _load(key, loader):
    try:
        result = cache.get(key)
    except Exception:
        # Redis недоступен — считаем из БД. Расчёт не должен падать из-за кэша.
        logger.warning('pricing.cache: чтение %s не удалось, читаем из БД', key, exc_info=True)
        return loader()

    if result is None:
        result = loader()
        try:
            cache.set(key, result, _ttl())
        except Exception:
            logger.warning('pricing.cache: запись %s не удалась', key, exc_info=True)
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
    """Тексты калькулятора (2.6); запись pk=1 создаёт data-миграция, load() - страховка."""
    from .models import CalculatorSettings
    return _load(KEYS['settings'], CalculatorSettings.load)


def get_catalog():
    """Все справочники для чистого select_rates (pricing/calculator.py)."""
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
    """Удаление ключей после коммита: иначе параллельный запрос между delete и commit
    перечитает старые тарифы и закэширует их на сутки. Вне транзакции on_commit срабатывает сразу."""
    def _delete():
        try:
            cache.delete_many(keys)
        except Exception:
            logger.warning('pricing.cache: инвалидация %s не удалась', label, exc_info=True)

    transaction.on_commit(_delete)


def invalidate(key_name: str):
    """
    Инвалидация не должна ронять вызывающий код.

    seed_rates падал с ConnectionError, если .env указывал на redis:6379, а
    команду запускали вне Docker: сигнал post_save дергал cache.delete(),
    и django-redis пробрасывал исключение наружу. В docker/entrypoint.sh это
    было замаскировано `|| true` — то есть при недоступном Redis сиды тихо
    не применялись, и никто об этом не узнавал.
    """
    _delete_on_commit([KEYS[key_name], KEYS['landings_version'], KEYS['estimate_version']], key_name)


def invalidate_all():
    _delete_on_commit(list(KEYS.values()), 'all')
