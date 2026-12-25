"""Сервисы интеграций (задача 3.2a): единая точка NHTSA-декодирования VIN для всех view."""
import logging

import httpx
from django.core.cache import cache

from .base import MODE_DEMO, MODE_OFF
from .models import VinReport
from .providers import (
    PROVIDER_ERROR_CODE,
    PROVIDER_ERROR_MESSAGE,
    NHTSARecallsProvider,
    NHTSAVinDecodeProvider,
)
from .validators import VIN_ERROR_MESSAGE, is_valid_vin

logger = logging.getLogger(__name__)

NHTSA_CACHE_PROVIDER = 'nhtsa_vpic'
HTTP_OK = 200
HTTP_BAD_REQUEST = 400
HTTP_UNAVAILABLE = 503


def decode_vin(vin: str) -> tuple[dict, int]:
    """Декодирует VIN через NHTSA: (тело ответа, HTTP-код). Вызывающий передаёт нормализованный VIN.

    - невалидный VIN -> 400, сеть не трогаем;
    - VIN_DECODE_MODE=off -> 503 `configured: false`;
    - кэш (VinReport) читается и пишется через get_or_create: два запроса одного VIN - одна запись;
    - сбой сети/HTTP -> 503 с общим текстом (текст исключения наружу не идёт), в кэш не пишем;
    - ErrorCode != 0 -> 200 `valid: false`, в кэш не пишем (03-Q9).
    """
    if not is_valid_vin(vin):
        return {'error': 'invalid_vin', 'message': VIN_ERROR_MESSAGE}, HTTP_BAD_REQUEST

    provider = NHTSAVinDecodeProvider()
    mode = provider.resolution().mode
    if mode == MODE_OFF:
        return provider.wrap_response(), HTTP_UNAVAILABLE
    if mode == MODE_DEMO:  # без сети и без кэша: фейковые данные в БД не попадают
        return {**provider.wrap_response(provider.demo_data(vin)), 'cached': False}, HTTP_OK

    cached = VinReport.objects.filter(
        vin=vin, provider=NHTSA_CACHE_PROVIDER, report_data__valid=True,
    ).first()
    if cached:
        return {**cached.report_data, 'cached': True, 'cache_id': cached.pk}, HTTP_OK

    try:
        data = provider.call(provider.decode, vin)
    except (httpx.HTTPError, ValueError):
        # HTTP 4xx/5xx и битый JSON: сбой провайдера, но не TransportError. provider.call уже записал
        # ошибку в IntegrationHealth и перебросил исключение - здесь только общий ответ.
        data = {'error': PROVIDER_ERROR_CODE}
    if data.get('error'):
        return {
            'error': PROVIDER_ERROR_CODE, 'message': PROVIDER_ERROR_MESSAGE,
            'demo': False, 'provider': NHTSA_CACHE_PROVIDER, 'cached': False,
        }, HTTP_UNAVAILABLE

    payload = provider.wrap_response(data)
    if data.get('valid'):
        VinReport.objects.get_or_create(
            vin=vin, provider=NHTSA_CACHE_PROVIDER, defaults={'report_data': payload, 'demo': False},
        )
    return {**payload, 'cached': False}, HTTP_OK


RECALLS_CACHE_TTL = 24 * 60 * 60  # recalls change rarely: one NHTSA call per model/year per day
RECALLS_EMPTY = {'count': 0, 'results': []}
# After a failure nobody asks NHTSA for a while: page views must not queue up behind a service that is down.
RECALLS_DOWN_KEY = 'nhtsa_recalls_down'
RECALLS_DOWN_TTL = 60


def _recalls_cache_key(make: str, model: str, year: int) -> str:
    import hashlib

    raw = '|'.join((make.casefold(), model.casefold(), str(year)))
    return 'nhtsa_recalls:' + hashlib.sha1(raw.encode('utf-8')).hexdigest()


def get_recalls(make: str, model: str, year: int) -> dict:
    """NHTSA recalls for make/model/year: `{'count', 'results'}`. Never raises on provider failure.

    - mode off -> empty, no network; mode demo -> empty, no network, nothing cached;
    - success is cached for 24h (key is normalized: case and extra spaces do not matter);
    - network/HTTP/shape failure -> empty; NHTSA is asked again only after RECALLS_DOWN_TTL.
    """
    make, model = ' '.join(make.split()), ' '.join(model.split())
    provider = NHTSARecallsProvider()
    mode = provider.resolution().mode
    if mode == MODE_OFF:
        return dict(RECALLS_EMPTY)
    if mode == MODE_DEMO:
        return provider.demo_data()

    key = _recalls_cache_key(make, model, year)
    cached = cache.get(key)
    if cached is not None:
        return cached
    if cache.get(RECALLS_DOWN_KEY):
        return dict(RECALLS_EMPTY)
    try:
        data = provider.call(provider.fetch, make, model, year)
    except (httpx.HTTPError, ValueError):
        data = {'error': 'service_unavailable'}
    if data.get('error'):
        cache.set(RECALLS_DOWN_KEY, True, RECALLS_DOWN_TTL)
        return dict(RECALLS_EMPTY)
    cache.set(key, data, RECALLS_CACHE_TTL)
    return data
