"""
Интерфейсы и стабы внешних интеграций.

Реальные провайдеры подключаются через переменные окружения (API-ключи).
До получения ключей все провайдеры возвращают демо-данные с флагом demo=True.

NHTSAVinDecodeProvider — реальный бесплатный декодер NHTSA vPIC (без ключа).
AuctionHistoryProvider — заглушка BidFax/Carfax (платный, ключ не подключён).
ManualLotProvider — проверка вручную введённого лота; сетевых источников аукционов нет (11.1).
"""
import logging
from abc import ABC, abstractmethod
from datetime import date, datetime
from urllib.parse import quote

from .base import BaseProvider, http_timeout, mask_secrets, record_error, record_success
from .models import RegistryOutcome

logger = logging.getLogger(__name__)

# Общий текст ошибки для пользователя: ни ключей, ни URL, ни текста исключения.
PROVIDER_ERROR_CODE = 'service_unavailable'
PROVIDER_ERROR_MESSAGE = 'Сервіс тимчасово недоступний. Спробуйте пізніше.'
REGISTRY_ERROR_MESSAGE = 'Сервіс реєстрів тимчасово недоступний. Спробуйте пізніше.'


# ─── VIN-провайдер ───────────────────────────────────────────────────────────

class VinProvider(ABC):
    @abstractmethod
    def get_report(self, vin: str) -> dict:
        """Возвращает dict с полем demo: bool и данными отчёта."""


class StubVinProvider(VinProvider):
    """
    Демо-провайдер VIN-отчётов.
    Возвращает фиктивные данные. demo=True обязателен — UI покажет метку «Демо-данные».
    """

    def get_report(self, vin: str) -> dict:
        return {
            'demo': True,
            'provider': 'stub',
            'vin': vin,
            'make': 'Toyota',
            'model': 'Camry',
            'year': 2019,
            'title_status': 'salvage',
            'odometer_km': 65000,
            'accidents': [
                {
                    'date': '2023-03-15',
                    'severity': 'major',
                    'description': 'Frontal collision — airbags deployed (ДЕМО)',
                }
            ],
            'owners_count': 2,
            'last_auction': 'Copart Dallas',
            'auction_date': str(date.today()),
            'note': '⚠ Демо-данные. Підключіть реального провайдера (CarVertical / VinCheck).',
        }



# ─── NHTSA vPIC — реальный VIN-декодер (бесплатно, без ключа) ───────────────

_NHTSA_URL = 'https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValuesExtended/{vin}?format=json'

_FUEL_MAP = {
    'gasoline': 'petrol',
    'petrol': 'petrol',
    'diesel': 'diesel',
    'flex fuel (ffv)': 'petrol',
    'electric': 'electric',
    'plug-in hybrid electric': 'phev',
    'hybrid (hev)': 'hybrid',
    'natural gas': 'petrol',
}


def _int(val):
    try:
        return int(float(val)) if val else None
    except (ValueError, TypeError):
        return None


def nhtsa_error_ok(error_code) -> bool:
    """ErrorCode NHTSA: '0' - без ошибок; '1,8' и т.п. - есть проблемы (03-Q9)."""
    codes = [c.strip() for c in str(error_code or '').split(',') if c.strip()]
    return bool(codes) and all(c == '0' for c in codes)


class NHTSAVinDecodeProvider(BaseProvider):
    """Декодер VIN через NHTSA vPIC (бесплатно, без ключа). Режим - `VIN_DECODE_MODE`.

    `decode()` сам ничего не глотает: сетевые и HTTP-сбои обрабатывает вызывающий
    (`integrations.services.decode_vin`), который отдаёт пользователю общий текст.
    """
    key = 'vin_decode'
    title = 'VIN-декодер (NHTSA)'
    needs_credentials = False
    checklist_anchor = '2.5'

    def demo_data(self, vin: str) -> dict:
        return {
            'provider': 'demo', 'vin': vin, 'make': 'ДЕМО', 'model': 'ДЕМО', 'year': None,
            'engine_cc': None, 'fuel_type': None, 'valid': True,
        }

    def decode(self, vin: str) -> dict:
        import httpx

        # vin уже прошёл валидатор; quote - второй рубеж: сегмент пути не выходит за свои границы.
        url = _NHTSA_URL.format(vin=quote(vin.upper(), safe=''))
        resp = httpx.get(url, timeout=http_timeout())
        resp.raise_for_status()
        body = resp.json()
        results = body.get('Results') if isinstance(body, dict) else None
        if not isinstance(results, list) or not results or not isinstance(results[0], dict):
            raise ValueError('Unexpected NHTSA response shape')
        r = results[0]

        raw_fuel = (r.get('FuelTypePrimary') or '').lower()
        fuel_type = _FUEL_MAP.get(raw_fuel, 'petrol') if raw_fuel else None
        engine_cc = _int(r.get('DisplacementCC'))
        ok = nhtsa_error_ok(r.get('ErrorCode'))

        data = {
            'provider': 'nhtsa_vpic',
            'vin': vin.upper(),
            'valid': ok,
            'make': r.get('Make') or None,
            'model': r.get('Model') or None,
            'year': _int(r.get('ModelYear')),
            'engine_cc': engine_cc,
            'fuel_type': fuel_type,
            'body_class': r.get('BodyClass') or None,
            'engine_cylinders': _int(r.get('EngineCylinders')),
            'displacement_cc': engine_cc,
            'fuel_type_primary_raw': r.get('FuelTypePrimary') or None,
        }
        if not ok:
            data['error_code'] = r.get('ErrorCode')
            data['error_text'] = r.get('AdditionalErrorText') or r.get('ErrorText') or None
        return data


# ─── NHTSA recalls (free, no key, 9.61) ──────────────────────────────────────

_NHTSA_RECALLS_URL = 'https://api.nhtsa.gov/recalls/recallsByVehicle'
NHTSA_RECALLS_PAGE = 'https://www.nhtsa.gov/recalls'
RECALLS_MAX_ITEMS = 50
RECALL_SUMMARY_MAX = 300


def _recall_date(raw) -> str | None:
    """NHTSA dates come as dd/mm/yyyy; return ISO yyyy-mm-dd or None."""
    try:
        return datetime.strptime(str(raw).strip(), '%d/%m/%Y').date().isoformat()
    except ValueError:
        return None


def _short(text, limit: int) -> str:
    text = ' '.join(str(text or '').split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '\u2026'


RECALLS_TIMEOUT = 4  # seconds: every ad page asks, a visitor must not hold a server thread for longer


class NHTSARecallsProvider(BaseProvider):
    """Recall campaigns by make/model/year (`NHTSA_RECALLS_MODE`). The answer is about the model, not a VIN."""
    key = 'nhtsa_recalls'
    title = 'Відкликання NHTSA'
    needs_credentials = False
    checklist_anchor = '2.5'

    def demo_data(self) -> dict:
        # Demo never invents campaigns: the block is shown to real visitors.
        return {'count': 0, 'results': []}

    def fetch(self, make: str, model: str, year: int) -> dict:
        """Calls NHTSA; network and HTTP failures propagate to the caller (`services.get_recalls`)."""
        import httpx

        resp = httpx.get(
            _NHTSA_RECALLS_URL,
            params={'make': make, 'model': model, 'modelYear': year},
            timeout=min(http_timeout(), RECALLS_TIMEOUT),
        )
        resp.raise_for_status()
        body = resp.json()
        rows = body.get('results') if isinstance(body, dict) else None
        if not isinstance(rows, list):
            raise ValueError('Unexpected NHTSA recalls response shape')
        results = []
        for row in rows:
            if not isinstance(row, dict) or not row.get('NHTSACampaignNumber'):
                continue
            campaign = str(row['NHTSACampaignNumber']).strip()
            results.append({
                'campaign': campaign,
                'component': _short(row.get('Component'), 120),
                'summary': _short(row.get('Summary'), RECALL_SUMMARY_MAX),
                'report_date': _recall_date(row.get('ReportReceivedDate')),
                'url': f'{NHTSA_RECALLS_PAGE}?nhtsaId={quote(campaign, safe="")}',
            })
        return {'count': len(results), 'results': results[:RECALLS_MAX_ITEMS]}


# ─── NHTSA crash-test ratings (free, no key, 9.86) ───────────────────────────

_NHTSA_SAFETY_URL = 'https://api.nhtsa.gov/SafetyRatings'
NHTSA_VEHICLE_PAGE = 'https://www.nhtsa.gov/vehicle'
SAFETY_TIMEOUT = 20  # seconds: only a Celery worker asks, and NHTSA often needs ten
SAFETY_MAX_VARIANTS = 2  # a model is rated per drive or body; the first rated one is enough
SAFETY_FIELDS = {
    'overall': 'OverallRating', 'front': 'OverallFrontCrashRating', 'side': 'OverallSideCrashRating',
    'rollover': 'RolloverRating',
}


def _stars(value) -> int | None:
    """NHTSA sends '1'..'5' or 'Not Rated'."""
    return int(value) if str(value) in {'1', '2', '3', '4', '5'} else None


class NHTSASafetyProvider(BaseProvider):
    """Stars of the US crash tests by make/model/year (`NHTSA_SAFETY_MODE`)."""
    key = 'nhtsa_safety'
    title = 'Краш-тести NHTSA'
    needs_credentials = False
    checklist_anchor = '2.5'

    def demo_data(self) -> dict:
        return {}  # nothing invented: real visitors see the block

    @staticmethod
    def _rows(url: str) -> list[dict]:
        import httpx

        resp = httpx.get(url, timeout=SAFETY_TIMEOUT)
        resp.raise_for_status()
        body = resp.json()
        rows = body.get('Results') if isinstance(body, dict) else None
        if not isinstance(rows, list):
            raise ValueError('Unexpected NHTSA safety response shape')
        return [row for row in rows if isinstance(row, dict)]

    def fetch(self, make: str, model: str, year: int) -> dict:
        """`{}` for a model without a rating."""
        path = f'modelyear/{year}/make/{quote(make, safe="")}/model/{quote(model, safe="")}'
        variants = [row['VehicleId'] for row in self._rows(f'{_NHTSA_SAFETY_URL}/{path}')
                    if isinstance(row.get('VehicleId'), int)]
        for variant in variants[:SAFETY_MAX_VARIANTS]:
            for row in self._rows(f'{_NHTSA_SAFETY_URL}/VehicleId/{variant}'):
                stars = {name: _stars(row.get(field)) for name, field in SAFETY_FIELDS.items()}
                if stars['overall']:
                    page = f'{quote(make.upper(), safe="")}/{quote(model.upper(), safe="")}'
                    return {**stars, 'tested': _short(row.get('VehicleDescription'), 120),
                            'url': f'{NHTSA_VEHICLE_PAGE}/{year}/{page}'}
        return {}


# ─── История торгов (BidFax) ─────────────────────────────────────────────────

class AuctionHistoryProvider(ABC):
    @abstractmethod
    def get_history(self, vin: str) -> dict:
        """История лотов на аукционах."""


class StubAuctionHistoryProvider(AuctionHistoryProvider):
    def get_history(self, vin: str) -> dict:
        return {
            'demo': True,
            'provider': 'stub_bidfax',
            'vin': vin,
            'lots': [
                {
                    'auction': 'Copart',
                    'location': 'Dallas, TX',
                    'date': '2023-04-01',
                    'sale_price_usd': 8500,
                    'damage': 'Front End',
                    'note': '⚠ Демо-дані (BIDFAX stub)',
                }
            ],
        }


# ─── Opendatabot (UA реестры) ─────────────────────────────────────────────────

# ВАЖНО: сверить эндпоинты с актуальной документацией Opendatabot (opendatabot.ua/doc)
# до активации в продакшене. URL-шаблоны установлены на основе публичной документации v1.
_ODB_VIN_URL = 'https://api.opendatabot.ua/v1/vehicle/vin/{vin}'
_ODB_NUMBER_URL = 'https://api.opendatabot.ua/v1/vehicle/number/{number}'

# API v3 as published at https://docs.opendatabot.com (checked 2026-12-25): search is by plate only.
_ODB_V3_URL = 'https://opendatabot.com/api/v3/{method}'
# Plates are stored with Latin letters (local_listings.validators); the register spells them in Cyrillic.
_PLATE_TO_CYRILLIC = str.maketrans('ABEIKMHOPCTX', 'АВЕІКМНОРСТХ')


class RegistryRequestFailed(Exception):
    """Carries only the kind of failure: the text of an httpx error holds the URL with the key and the plate."""


class OpendatabotProvider(ABC):
    @abstractmethod
    def get_vehicle_info(self, vin: str = None, plate: str = None) -> dict:
        """Данные из реестров Украины (угон, ограничения, история регистраций)."""


class StubOpendatabotProvider(OpendatabotProvider):
    def get_vehicle_info(self, vin: str = None, plate: str = None) -> dict:
        return {
            'demo': True,
            'provider': 'stub_opendatabot',
            'vin': vin,
            'plate': plate,
            'stolen': False,
            'restrictions': [],
            'ua_registrations': [],
            'note': '⚠ Демо-дані. Підключіть Opendatabot API-ключ.',
        }


class RealOpendatabotProvider(OpendatabotProvider):
    """
    Реальный клиент Opendatabot API (httpx).

    Если OPENDATABOT_API_KEY не задан — возвращает демо-ответ (demo=True),
    не бросает исключение и не кидает 500.

    Документация: https://opendatabot.ua/doc
    Сверить _ODB_VIN_URL / _ODB_NUMBER_URL с актуальными эндпоинтами.
    """

    def __init__(self, api_key: str = ''):
        self._api_key = api_key

    def get_vehicle_info(self, vin: str = None, plate: str = None) -> dict:
        if not self._api_key:
            return {
                'demo': True,
                'provider': 'opendatabot',
                'vin': vin,
                'plate': plate,
                'note': '⚠ OPENDATABOT_API_KEY не задан — демо-режим.',
            }

        import httpx

        try:
            if vin:
                url = _ODB_VIN_URL.format(vin=vin.upper())
            elif plate:
                url = _ODB_NUMBER_URL.format(number=plate.upper())
            else:
                return {'demo': True, 'provider': 'opendatabot', 'error': 'Не передано ні VIN, ні номер.'}

            # Ключ в query: передача заголовком в документации
            # https://opendatabot.ua/doc не подтверждена. URL с ключом наружу не отдаём (см. mask_secrets).
            resp = httpx.get(url, params={'apikey': self._api_key}, timeout=10.0)
            resp.raise_for_status()
            body = resp.json()
        except Exception as exc:
            logger.warning('Opendatabot request failed: %s', mask_secrets(str(exc)))
            return {
                'demo': False,
                'provider': 'opendatabot',
                'error': PROVIDER_ERROR_CODE,
                'message': REGISTRY_ERROR_MESSAGE,
                'vin': vin,
                'plate': plate,
            }

        data = body.get('data', body)

        return {
            'demo': False,
            'provider': 'opendatabot',
            'vin': data.get('vin') or vin,
            'plate': data.get('number') or plate,
            'brand': data.get('brand'),
            'model': data.get('model'),
            'year': data.get('year'),
            'color': data.get('color'),
            'fuel': data.get('fuelName'),
            'engine_volume': data.get('engineVolume'),
            'stolen': data.get('stolen', False),
            'restrictions': data.get('restrictions', []),
            'owners': data.get('owners', []),
            'odometer': data.get('odometer'),
            'raw': data,
        }

    def wanted_by_plate(self, plate: str, vin: str = '') -> RegistryOutcome:
        """GET /tech-passport: the `Wanted` flag. Nothing else of the answer leaves this method."""
        items = self._register_items('tech-passport', plate, missing_status=(404,))
        if items is None:
            return RegistryOutcome.UNAVAILABLE
        if not items:
            return RegistryOutcome.NOT_FOUND
        vin_known = bool(vin) and all(item.get('Vin') for item in items)
        if vin_known:  # the number may belong to another car
            items = [item for item in items if str(item['Vin']).upper() == vin]
            if not items:
                return RegistryOutcome.OTHER_VIN
        flags = [item.get('Wanted') for item in items]
        if 1 in flags:
            return RegistryOutcome.FOUND
        # An unexpected value must not read as «not wanted».
        if any(flag != 0 for flag in flags):
            return RegistryOutcome.UNAVAILABLE
        return RegistryOutcome.CLEAR if vin_known else RegistryOutcome.CLEAR_VIN_UNKNOWN

    def encumbrance_by_plate(self, plate: str) -> RegistryOutcome:
        """GET /drorm (register of encumbrances): only whether there are records, they name people."""
        items = self._register_items('drorm', plate)
        if items is None:
            return RegistryOutcome.UNAVAILABLE
        return RegistryOutcome.FOUND if items else RegistryOutcome.NOT_FOUND

    def _register_items(self, method: str, plate: str, missing_status=()) -> list | None:
        """Items of a v3 answer; None - the service gave no usable answer."""
        import httpx

        try:
            resp = httpx.get(
                _ODB_V3_URL.format(method=method),
                params={'apiKey': self._api_key, 'number': plate.translate(_PLATE_TO_CYRILLIC)},
                timeout=http_timeout(),
            )
            if resp.status_code in missing_status:
                items = []
            else:
                resp.raise_for_status()
                items = resp.json()['data']['items']
            if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
                raise ValueError
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            status = getattr(getattr(exc, 'response', None), 'status_code', '')
            record_error('opendatabot', RegistryRequestFailed(f'{method} {type(exc).__name__} {status}'))
            return None
        record_success('opendatabot')
        return items


# ─── Фабрика — выбирает реального или stub-провайдера ────────────────────────

VIN_REPORT_NOT_CONFIGURED_MESSAGE = 'Звіт за VIN не налаштовано'


class UnconfiguredVinProvider(VinProvider):
    """Боевой ответ без провайдера отчётов: никаких фейковых полей (make, model, accidents)."""

    def get_report(self, vin: str) -> dict:
        return {'configured': False, 'demo': False, 'message': VIN_REPORT_NOT_CONFIGURED_MESSAGE}


def demo_vin_report_allowed() -> bool:
    """Фейковый StubVinProvider допустим только в dev (DEBUG) или при явном VIN_REPORT_MODE=demo."""
    from django.conf import settings

    from .base import MODE_DEMO, configured_mode
    return bool(settings.DEBUG) or configured_mode('vin_report') == MODE_DEMO


def get_vin_provider() -> VinProvider:
    if demo_vin_report_allowed():
        return StubVinProvider()
    return UnconfiguredVinProvider()


def get_auction_history_provider() -> AuctionHistoryProvider:
    return StubAuctionHistoryProvider()


class UnconfiguredOpendatabotProvider(OpendatabotProvider):
    """OPENDATABOT_MODE=off: платный вызов не делается, ответ без данных."""

    def get_vehicle_info(self, vin: str = None, plate: str = None) -> dict:
        return {'configured': False, 'demo': False, 'provider': 'opendatabot',
                'message': 'Перевірка за реєстрами не налаштована'}


def get_opendatabot_provider() -> OpendatabotProvider:
    from django.conf import settings

    from .base import MODE_OFF, configured_mode
    if configured_mode('opendatabot') == MODE_OFF:
        return UnconfiguredOpendatabotProvider()
    api_key = getattr(settings, 'OPENDATABOT_API_KEY', '')
    if api_key:
        return RealOpendatabotProvider(api_key=api_key)
    return RealOpendatabotProvider(api_key='')  # demo mode, safe without key


# ─── Лоты аукционов ──────────────────────────────────────────────────────────

# URL import stays off until the owner picks a licensed source (11.1); no scraper lives here.
LOT_URL_IMPORT_UNAVAILABLE = 'Імпорт за посиланням не налаштовано: джерело аукціонів ще не обрано.'


def normalize_lot(raw: dict) -> dict:
    """Validated lot, or {'error', 'field_errors'}. Never raises on bad input."""
    from .serializers import LotDataSerializer

    serializer = LotDataSerializer(data=raw)
    if serializer.is_valid():
        return dict(serializer.validated_data)
    field_errors = {
        field: ' '.join(str(m) for m in (msgs if isinstance(msgs, list) else [msgs]))
        for field, msgs in serializer.errors.items()
    }
    return {
        'error': '; '.join(f'{field}: {text}' for field, text in field_errors.items()),
        'field_errors': field_errors,
    }


class ManualLotProvider:
    """Нормализует вручную переданные данные лота (dict). Нет внешних зависимостей."""

    def fetch_lot(self, lot_data) -> dict:
        if not isinstance(lot_data, dict):
            return {'error': 'Очікуються дані лота у вигляді обʼєкта.', 'field_errors': {}}
        return normalize_lot(lot_data)
