import logging

from django.http import Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from core.modules import module_enabled
from users.permissions import IsAdminRole

from .base import MODE_OFF, record_success, resolve_mode
from .importer import import_lot
from .models import RegistryReport, VinReport
from .providers import (
    LOT_URL_IMPORT_UNAVAILABLE,
    REGISTRY_ERROR_MESSAGE,
    ManualLotProvider,
    UnconfiguredVinProvider,
    get_auction_history_provider,
    get_opendatabot_provider,
    get_vin_provider,
)
from .serializers import LotImportRequestSerializer
from .services import decode_vin, get_recalls, get_safety_rating
from .validators import VIN_ERROR_MESSAGE, is_valid_vin, normalize_vin

logger = logging.getLogger(__name__)


class VinReportsFlagMixin:
    """Paid VIN reports and registries are frozen (VIN_REPORTS_ENABLED=false): 404 for everyone, including staff.

    The check in initial() runs before authentication, so an anonymous user gets 404, not 401.
    """

    def initial(self, request, *args, **kwargs):
        if not module_enabled('vin_reports'):
            raise Http404
        super().initial(request, *args, **kwargs)


@extend_schema(
    tags=['vehicles'],
    summary='VIN-отчёт',
    description=(
        'Returns an aggregated report by VIN: accident history, auctions, UA registries.\n\n'
        '**Important**: data is cached in the DB. If provider keys are missing, '
        'demo data is returned with the field `demo: true` and the label «Демо-данные» in the UI.'
    ),
    responses={
        200: OpenApiResponse(description='Report (real or demo)'),
        400: OpenApiResponse(description='Invalid VIN'),
    },
)
class VinReportView(VinReportsFlagMixin, APIView):
    # Same protection level as RegistryReportView: Opendatabot, a paid external API, is called inside.
    # Previously the view had no permission_classes (i.e. AllowAny from settings) and no "expensive"
    # throttle: an anonymous user could burn the quota at the default limit and create rows in VinReport.
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'expensive'

    # noinspection PyMethodMayBeStatic
    def get(self, request, vin: str):
        vin = normalize_vin(vin)
        if not is_valid_vin(vin):
            return Response({'error': VIN_ERROR_MESSAGE}, status=status.HTTP_400_BAD_REQUEST)

        provider = get_vin_provider()
        if isinstance(provider, UnconfiguredVinProvider):
            # Production without a report provider: no fake fields and no calls to other providers.
            return Response({**provider.get_report(vin), 'cached': False})

        # Check the cache
        cached = VinReport.objects.filter(vin=vin, provider='stub').first()
        if cached:
            return Response({**cached.report_data, 'cached': True, 'cache_id': cached.pk})

        # Get from the providers
        vin_data = provider.get_report(vin)
        auction_data = get_auction_history_provider().get_history(vin)
        ua_data = get_opendatabot_provider().get_vehicle_info(vin)

        report = {
            **vin_data,
            'auction_history': auction_data.get('lots', []),
            'ua_registry': {
                'stolen': ua_data.get('stolen'),
                'restrictions': ua_data.get('restrictions', []),
                'ua_registrations': ua_data.get('ua_registrations', []),
            },
            'demo': True,
            'cached': False,
        }

        VinReport.objects.create(vin=vin, provider='stub', report_data=report, demo=True)

        return Response(report)


@extend_schema(
    tags=['vehicles'],
    summary='VIN decode via NHTSA vPIC',
    description=(
        'Decodes a VIN via the free NHTSA vPIC API (US federal database).\n\n'
        'Returns technical specs: make, model, year, engine volume, '
        'fuel type, body type. The result is cached — a repeat request does not call NHTSA.\n\n'
        'Accident history and auctions — a separate endpoint `/report/` (stub, requires Carfax/BidFax).\n\n'
        '`demo: false` — the data is real, from NHTSA.'
    ),
    responses={
        200: OpenApiResponse(description='Technical data from NHTSA vPIC'),
        400: OpenApiResponse(description='Некорректный VIN'),
        503: OpenApiResponse(description='NHTSA unavailable or VIN_DECODE_MODE=off'),
    },
)
class VinDecodeView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'expensive'

    def get(self, request, vin: str):
        payload, http_status = decode_vin(normalize_vin(vin))
        return Response(payload, status=http_status)


RECALLS_MAKE_MODEL_MAX = 64
RECALLS_YEAR_MIN, RECALLS_YEAR_MAX = 1950, 2100


def _car_of(request) -> tuple[str, str, int] | None:
    """make, model and year of the query; None when any of them makes no sense."""
    make = ' '.join(request.query_params.get('make', '').split())
    model = ' '.join(request.query_params.get('model', '').split())
    try:
        year = int(request.query_params.get('year', ''))
    except ValueError:
        return None
    if (not make or not model or len(make) > RECALLS_MAKE_MODEL_MAX or len(model) > RECALLS_MAKE_MODEL_MAX
            or not RECALLS_YEAR_MIN <= year <= RECALLS_YEAR_MAX):
        return None
    return make, model, year


@extend_schema(
    tags=['vehicles'],
    summary='Відкликання моделі у США (NHTSA)',
    description=(
        'Кампанії відкликання NHTSA за маркою, моделлю та роком (без VIN і без персональних даних).\n\n'
        'Відповідь стосується моделі, а не конкретного авто. Якщо NHTSA недоступний або режим '
        '`NHTSA_RECALLS_MODE=off` - `200` з порожнім списком (блок на сайті ховається). '
        'Успішна відповідь кешується на добу.'
    ),
    parameters=[
        OpenApiParameter('make', OpenApiTypes.STR, location=OpenApiParameter.QUERY, required=True),
        OpenApiParameter('model', OpenApiTypes.STR, location=OpenApiParameter.QUERY, required=True),
        OpenApiParameter('year', OpenApiTypes.INT, location=OpenApiParameter.QUERY, required=True),
    ],
    responses={
        200: OpenApiResponse(description='`count` і `results`: campaign, component, summary, report_date, url'),
        400: OpenApiResponse(description='Не вказано або некоректно вказано make/model/year'),
    },
)
class RecallsView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'recalls'

    def get(self, request):
        car = _car_of(request)
        if car is None:
            return Response({'error': 'invalid_params'}, status=status.HTTP_400_BAD_REQUEST)
        return Response(get_recalls(*car))


@extend_schema(
    tags=['vehicles'],
    summary='Оцінка краш-тестів моделі у США (NHTSA)',
    description=(
        'Зірки NHTSA (1-5) за маркою, моделлю та роком: `rating` з полями overall, front, side, rollover, tested, url '
        'або `null`, якщо модель не оцінювали. `pending: true` - відповідь ще завантажується, запитайте за кілька секунд.'
    ),
    parameters=[
        OpenApiParameter('make', OpenApiTypes.STR, location=OpenApiParameter.QUERY, required=True),
        OpenApiParameter('model', OpenApiTypes.STR, location=OpenApiParameter.QUERY, required=True),
        OpenApiParameter('year', OpenApiTypes.INT, location=OpenApiParameter.QUERY, required=True),
    ],
    responses={
        200: OpenApiResponse(description='`rating` і `pending`'),
        400: OpenApiResponse(description='Не вказано або некоректно вказано make/model/year'),
    },
)
class SafetyRatingView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'safety_rating'

    def get(self, request):
        car = _car_of(request)
        if car is None:
            return Response({'error': 'invalid_params'}, status=status.HTTP_400_BAD_REQUEST)
        return Response(get_safety_rating(*car))


@extend_schema(
    tags=['vehicles'],
    summary='Перевірка по реєстрах України (Opendatabot)',
    description=(
        'Повертає дані з українських реєстрів: власники, пробіг, обтяження (арешти/застави).\n\n'
        'Результат кешується — повторний запрос по тому ж VIN/номеру не звертається до API.\n\n'
        '**Без ключа** (`OPENDATABOT_API_KEY` не задано): `demo: true`, безпечний fallback.\n\n'
        '**З ключем**: реальні дані з Opendatabot.'
    ),
    parameters=[
        OpenApiParameter('vin', OpenApiTypes.STR, location=OpenApiParameter.PATH,
                         description='VIN (17 символів) або `_` при пошуку за номером'),
        OpenApiParameter('plate', OpenApiTypes.STR, location=OpenApiParameter.QUERY,
                         description='Plate number (for example AA1234BB). If given, the search is by plate number.'),
    ],
    responses={
        200: OpenApiResponse(description='Звіт реєстру (реальний або демо)'),
        400: OpenApiResponse(description='Некоректний VIN або не вказано ані VIN, ані номер'),
    },
)
class RegistryReportView(VinReportsFlagMixin, APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'expensive'

    def get(self, request, vin: str):
        plate = request.query_params.get('plate', '').strip().upper() or None
        vin_clean = vin.upper().strip() if vin != '_' else None

        if vin_clean and len(vin_clean) != 17:
            return Response(
                {'error': 'VIN повинен містити рівно 17 символів.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not vin_clean and not plate:
            return Response(
                {'error': 'Вкажіть VIN у шляху або ?plate= у параметрах.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        provider_name = 'opendatabot'

        # Cache lookup
        cached = None
        if vin_clean:
            cached = RegistryReport.objects.filter(vin=vin_clean, provider=provider_name).exclude(payload__has_key='error').first()
        elif plate:
            cached = RegistryReport.objects.filter(plate=plate, provider=provider_name).exclude(payload__has_key='error').first()

        if cached:
            return Response({**cached.payload, 'cached': True, 'cache_id': cached.pk})

        # Fetch from provider
        data = get_opendatabot_provider().get_vehicle_info(vin=vin_clean, plate=plate)

        if data.get('configured') is False:
            return Response(
                {'configured': False, 'message': data.get('message', REGISTRY_ERROR_MESSAGE)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if data.get('error'):
            # Errors are not cached and not served from the cache.
            return Response(
                {'error': data['error'], 'message': data.get('message', REGISTRY_ERROR_MESSAGE)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        RegistryReport.objects.create(
            vin=vin_clean,
            plate=plate,
            provider=provider_name,
            payload=data,
            demo=data.get('demo', True),
        )

        return Response({**data, 'cached': False})


@extend_schema(
    tags=['lots'],
    summary='Імпорт лоту аукціону',
    description=(
        'Тільки для адміністраторів.\n\n'
        '**source=manual** (за замовчуванням): `lot_data` з полями лоту. '
        'Помилки повертаються по полях у `field_errors`.\n\n'
        '**source=apify**: імпорт за посиланням не налаштовано (503), джерело аукціонів не обрано.\n\n'
        'Повторний імпорт того ж VIN не створює друге оголошення. Фото аукціонів не зберігаються.'
    ),
    request=LotImportRequestSerializer,
    responses={
        201: OpenApiResponse(description='Лот створено'),
        200: OpenApiResponse(description='Оголошення з таким VIN вже існувало'),
        400: OpenApiResponse(description='Помилка валідації'),
        403: OpenApiResponse(description='Тільки адміністратори'),
        503: OpenApiResponse(description='Джерело не налаштоване або вимкнене'),
    },
)
class LotImportView(APIView):
    permission_classes = [IsAdminRole]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'lot_import'

    def post(self, request):
        ser = LotImportRequestSerializer(data=request.data)
        if not ser.is_valid():
            return Response(ser.errors, status=status.HTTP_400_BAD_REQUEST)

        if resolve_mode('lots', False, needs_credentials=False).mode == MODE_OFF:
            return _lots_unavailable('Імпорт лотів вимкнено (LOTS_MODE).')
        if ser.validated_data['source'] != 'manual':
            return _lots_unavailable(LOT_URL_IMPORT_UNAVAILABLE)

        lot_data = ManualLotProvider().fetch_lot(ser.validated_data['lot_data'])
        if lot_data.get('error'):
            return Response(
                {'error': lot_data['error'], 'field_errors': lot_data['field_errors']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            vehicle, listing, created = import_lot(lot_data, seller=request.user)
        except ValueError as exc:
            logger.warning('Імпорт лоту відхилено: %s', type(exc).__name__)
            return Response({'error': 'Не вдалося імпортувати лот. Перевірте дані.'}, status=status.HTTP_400_BAD_REQUEST)
        record_success('lots')

        return Response(
            {
                'vehicle_id': vehicle.id,
                'vin': vehicle.vin,
                'listing_id': listing.id,
                'listing_status': listing.status,
                'created': created,
                'photos_ignored': len(lot_data['photos']),
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


def _lots_unavailable(message):
    return Response({'configured': False, 'error': message}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
