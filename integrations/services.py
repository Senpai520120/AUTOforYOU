"""Services of integrations (task 3.2a): the single NHTSA VIN decoding point for all views."""
import hashlib
import logging
import time

import httpx
from django.core.cache import cache
from kombu.exceptions import OperationalError

from vehicles.catalog import resolve_make, resolve_model

from .base import MODE_DEMO, MODE_OFF
from .models import VinReport
from .providers import (
    PROVIDER_ERROR_CODE,
    PROVIDER_ERROR_MESSAGE,
    NHTSARecallsProvider,
    NHTSASafetyProvider,
    NHTSAVinDecodeProvider,
)
from .validators import VIN_ERROR_MESSAGE, is_valid_vin

logger = logging.getLogger(__name__)

NHTSA_CACHE_PROVIDER = 'nhtsa_vpic'
HTTP_OK = 200
HTTP_BAD_REQUEST = 400
HTTP_UNAVAILABLE = 503


def decode_vin(vin: str) -> tuple[dict, int]:
    """Decodes a VIN via NHTSA: (response body, HTTP code). The caller passes a normalised VIN.

    - invalid VIN -> 400, the network is not touched;
    - VIN_DECODE_MODE=off -> 503 `configured: false`;
    - the cache (VinReport) is read and written via get_or_create: two requests for one VIN - one record;
    - network/HTTP failure -> 503 with a general text (the exception text does not go out), not cached;
    - ErrorCode != 0 -> 200 `valid: false`, not cached (03-Q9).
    """
    if not is_valid_vin(vin):
        return {'error': 'invalid_vin', 'message': VIN_ERROR_MESSAGE}, HTTP_BAD_REQUEST

    provider = NHTSAVinDecodeProvider()
    mode = provider.resolution().mode
    if mode == MODE_OFF:
        return provider.wrap_response(), HTTP_UNAVAILABLE
    if mode == MODE_DEMO:  # without network and without cache: fake data does not get into the DB
        return {**provider.wrap_response(provider.demo_data(vin)), 'cached': False}, HTTP_OK

    cached = VinReport.objects.filter(
        vin=vin, provider=NHTSA_CACHE_PROVIDER, report_data__valid=True,
    ).first()
    if cached:
        return {**cached.report_data, 'cached': True, 'cache_id': cached.pk}, HTTP_OK

    try:
        data = provider.call(provider.decode, vin)
    except (httpx.HTTPError, ValueError):
        # HTTP 4xx/5xx and broken JSON: a provider failure, but not a TransportError. provider.call has already
        # written the error to IntegrationHealth and re-raised the exception - here only the general answer.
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


def _model_cache_key(prefix: str, make: str, model: str, year: int) -> str:
    raw = '|'.join((make.casefold(), model.casefold(), str(year)))
    return f'{prefix}:' + hashlib.sha1(raw.encode('utf-8'), usedforsecurity=False).hexdigest()


def get_recalls(make: str, model: str, year: int) -> dict:
    """NHTSA recalls for make/model/year: `{'count', 'results'}`. Never raises on provider failure.

    - mode off -> empty, no network; mode demo -> empty, no network, nothing cached;
    - success is cached for 24h (key is normalized: case and extra spaces do not matter);
    - network/5xx/429/shape failure -> empty; NHTSA is asked again only after RECALLS_DOWN_TTL;
    - another 4xx -> empty for this car only, for the same time.
    """
    make, model = ' '.join(make.split()), ' '.join(model.split())
    provider = NHTSARecallsProvider()
    mode = provider.resolution().mode
    if mode == MODE_OFF:
        return dict(RECALLS_EMPTY)
    if mode == MODE_DEMO:
        return provider.demo_data()

    key = _model_cache_key('nhtsa_recalls', make, model, year)
    cached = cache.get(key)
    if cached is not None:
        return cached
    if cache.get(RECALLS_DOWN_KEY):
        return dict(RECALLS_EMPTY)
    try:
        data = provider.call(provider.fetch, make, model, year)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if 400 <= status < 500 and status != 429:
            # NHTSA rejects this one car: the service is up, so other cars are still asked.
            cache.set(key, RECALLS_EMPTY, RECALLS_DOWN_TTL)
            return dict(RECALLS_EMPTY)
        data = {'error': 'service_unavailable'}
    except (httpx.HTTPError, ValueError):
        data = {'error': 'service_unavailable'}
    if data.get('error'):
        cache.set(RECALLS_DOWN_KEY, True, RECALLS_DOWN_TTL)
        return dict(RECALLS_EMPTY)
    cache.set(key, data, RECALLS_CACHE_TTL)
    return data


SAFETY_CACHE_TTL = 30 * 24 * 60 * 60  # a crash test does not change after it is published
SAFETY_LOOKUP_TTL = 5 * 60  # one lookup of a model at a time; after a failure the next one waits this long
# For the whole site. Models outside the catalogue have a small limit of their own: made-up ones must take neither
# the workers from other tasks nor the lookups from real cars.
SAFETY_LOOKUPS_PER_MINUTE = 3
SAFETY_UNKNOWN_LOOKUPS_PER_MINUTE = 1


def _safety_lookup_allowed(make: str, model: str) -> bool:
    known = resolve_model(resolve_make(make), model) is not None
    key = f'nhtsa_safety:minute:{known}:{int(time.time() // 60)}'
    limit = SAFETY_LOOKUPS_PER_MINUTE if known else SAFETY_UNKNOWN_LOOKUPS_PER_MINUTE
    return cache.add(key, 1, 120) or cache.incr(key) <= limit


def get_safety_rating(make: str, model: str, year: int) -> dict:
    """`{'rating': stars or None, 'pending': bool}`. NHTSA is slow, so a worker asks it and the page asks again."""
    make, model = ' '.join(make.split()), ' '.join(model.split())
    if NHTSASafetyProvider().resolution().mode in (MODE_OFF, MODE_DEMO):
        return {'rating': None, 'pending': False}
    key = _model_cache_key('nhtsa_safety', make, model, year)
    known = cache.get(key)
    if known is not None:
        return {'rating': known or None, 'pending': False}
    lookup = f'{key}:lookup'
    if cache.get(lookup) is None:
        if not _safety_lookup_allowed(make, model):
            return {'rating': None, 'pending': False}
        cache.set(lookup, True, SAFETY_LOOKUP_TTL)
        from .tasks import fetch_safety_rating  # tasks.py imports the services

        try:
            fetch_safety_rating.delay(make, model, year)
        except OperationalError:
            logger.warning('Safety rating lookup is not queued: the broker is down')
            return {'rating': None, 'pending': False}
    return {'rating': None, 'pending': True}


def load_safety_rating(make: str, model: str, year: int) -> None:
    """The worker's part of `get_safety_rating`: a failure is not cached, a model without a rating is."""
    provider = NHTSASafetyProvider()
    try:
        data = provider.call(provider.fetch, make, model, year)
    except (httpx.HTTPError, ValueError):
        return  # recorded by `call`
    if not data.get('error'):
        cache.set(_model_cache_key('nhtsa_safety', make, model, year), data, SAFETY_CACHE_TTL)
