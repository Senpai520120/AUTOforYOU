import logging
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers as drf_serializers
from rest_framework import status
from rest_framework.exceptions import NotAuthenticated, NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from core.throttles import FailOpenScopedRateThrottle, PageDataMixin

from . import cache as pricing_cache
from .calculator import (
    MissingRate,
    applicable_exclusions,
    applied_rates,
    build_form_options,
    catalog_is_demo,
    exchange_rate_info,
    public_extra_options,
    region_for_state,
    select_rates,
)
from .hooks import on_calculation_saved
from .inputs import FORM_DEFAULTS, ROUTE_DEFAULTS, inputs_snapshot
from .models import (
    AuctionFeeTier,
    AuctionFixedFee,
    BrokerServiceFee,
    Calculation,
    CustomsExciseRate,
    EuToUaDeliveryRate,
    ExchangeRate,
    OceanFreightRate,
    PensionFundBracket,
    RepairCostRange,
    UaDeliveryRate,
    UsLandRoute,
    parse_table_axis,
)
from .serializers import (
    CalculateInputSerializer,
    ShareAccessSerializer,
    SharedLookupSerializer,
    shared_calculation,
)
from .services import (
    build_price_table,
    calculation_token,
    guest_link_expires_at,
    may_use_calculation,
    run_calculation,
)

logger = logging.getLogger(__name__)

# Labels of values that are in the model choices; ports and locations are data, the label comes from the
# value.
FORM_LABELS = {
    'auction': dict(AuctionFeeTier.Auction.choices),
    'member_type': {'public': 'Приватна особа', 'licensed': 'Ліцензований дилер', 'broker': 'Брокер'},
    'payment_type': {'secured': 'Забезпечена', 'unsecured': 'Незабезпечена'},
    'auction_location': {'general': 'Загальний тариф (решта США)'},  # until the owner names it in the admin
    'title_type': {'clean': 'Чистий (clean)', 'salvage': 'Salvage / Rebuildable', 'any': 'Будь-який'},
    'fuel_type': {'petrol': 'Бензин', 'diesel': 'Дизель', 'electric': 'Електро', 'hybrid': 'Гібрид',
                  'phev': 'Гібрид (PHEV)'},
}
INTERNAL_ERROR = {'error': 'internal_error'}
NO_STATE_TARIFF = ('Для цього штату ще немає тарифу доставки до обраного порту. '
                   'Оберіть інший порт або залиште заявку менеджеру.')


def _sees_full_grid(user) -> bool:
    """Q11: the full tariff grid and the technical tariff names - only admin (staff role) and broker.

    A bare is_staff is not enough: a moderator gets it too, and the moderator boundary is no pricing.* at all.
    """
    return bool(user and user.is_authenticated and (user.is_superuser or user.is_broker or user.is_admin_role))


@extend_schema(
    tags=['pricing'],
    summary='Calculator of the «под ключ» cost',
    description=(
        'Calculates the full cost of a car in Ukraine: '
        'auction fee (buyer fee + gate + environmental + virtual bid), '
        'US logistics, ocean freight, EU→UA delivery, customs clearance.\n\n'
        '**Important**: the result is always `is_estimate: true`. '
        'Auction fee rates are a baseline (check against the broker tariff). '
        'Excise and pension levy rates need to be checked against the legislation.'
    ),
    request=CalculateInputSerializer,
    responses={
        201: OpenApiResponse(description='Calculation done, snapshot saved'),
        400: OpenApiResponse(description='Input validation error'),
        422: OpenApiResponse(description='No active tariffs: `not_configured` (+ `missing` for staff/broker)'),
        429: OpenApiResponse(description='Calculation limit exceeded (scope `calculator`)'),
        500: OpenApiResponse(description='`{"error": "internal_error"}` without details'),
    },
    examples=[
        OpenApiExample(
            'Toyota Camry 2019 petrol 2500cc $10 000 (broker/secured/salvage)',
            value={
                'auction_price_usd': '10000.00',
                'engine_cc': 2500,
                'fuel_type': 'petrol',
                'vehicle_year': 2019,
                'auction': 'copart',
                'member_type': 'broker',
                'payment_type': 'secured',
                'title_type': 'salvage',
                'auction_location': 'general',
                'us_port': 'houston',
                'eu_port': 'klaipeda',
            },
            request_only=True,
        ),
        OpenApiExample(
            'Tesla Model 3 2022 electric $25 000',
            value={
                'auction_price_usd': '25000.00',
                'engine_cc': 1,
                'fuel_type': 'electric',
                'vehicle_year': 2022,
                'auction': 'copart',
                'member_type': 'broker',
                'payment_type': 'secured',
                'title_type': 'salvage',
                'auction_location': 'california',
                'us_port': 'houston',
                'eu_port': 'gdansk',
            },
            request_only=True,
        ),
    ],
)
class CalculateView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [FailOpenScopedRateThrottle]
    throttle_scope = 'calculator'

    def post(self, request):
        return self._respond(request, request.data, save=True)

    @extend_schema(
        summary='Calculation by link (without saving)',
        description='The same calculation chain and the same `calculator` limit as for POST; parameters are in the query string. '
                    'Saves nothing, there is no `calculation_id`. The answer is `is_estimate: true`,'
                    ' `X-Robots-Tag: noindex`.',
        parameters=[CalculateInputSerializer],
        request=None,
        examples=[],
        responses={
            200: OpenApiResponse(description='Calculation done, nothing saved'),
            400: OpenApiResponse(description='Input validation error'),
            422: OpenApiResponse(description='No active tariffs'),
            429: OpenApiResponse(description='Calculation limit exceeded (scope `calculator`)'),
        },
    )
    def get(self, request):
        response = self._respond(request, request.query_params, save=False)
        response['X-Robots-Tag'] = 'noindex'  # a parameter grid must not end up in search results
        return response

    def _respond(self, request, raw, *, save):
        serializer = CalculateInputSerializer(data=raw)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        try:
            return self._calculate(request, serializer.validated_data, save=save)
        except Exception:
            # 02-S1: the exception text and the request body go only to the log (no personal data);
            # the client gets an error code.
            logger.exception('calculate failed')
            return Response(INTERNAL_ERROR, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def _calculate(self, request, data, *, save):
        calc_date = data.get('calculation_date') or timezone.localdate()
        if data.get('us_state'):
            region = region_for_state(pricing_cache.get_catalog(), data['us_state'], data['us_port'], calc_date)
            if region is None:
                return Response({'us_state': [NO_STATE_TARIFF]}, status=status.HTTP_400_BAD_REQUEST)
            data = {**data, 'auction_location': region}  # the snapshot keeps both the state and its region
        params = {**data}
        for key, value in FORM_DEFAULTS.items():
            params[key] = data.get(key) or value

        # Tariff selection is a pure calculator function (02-Q6); the view only loads the catalogue.
        selected = select_rates(pricing_cache.get_catalog(), params, calc_date)
        if data.get('ua_delivery_rate') is not None and selected.ua_delivery is None:
            # 2.7: a rate that does not exist, is not valid or is not from this EU port - a field error, not a silent
            # pending.
            return Response({'ua_delivery_rate': ['Доставка до цього міста зараз недоступна. Оберіть інше.']},
                            status=status.HTTP_400_BAD_REQUEST)
        if data.get('repair_rate') is not None and selected.repair is None:
            return Response({'repair_rate': ['Оцінка ремонту для цього типу пошкодження зараз недоступна.']},
                            status=status.HTTP_400_BAD_REQUEST)
        if selected.missing:
            return _missing_response(request, selected.missing)

        try:
            result = run_calculation(selected, params, calc_date)
        except MissingRate as exc:
            return _missing_response(request, [*map(str, exc.args)] or ['MissingRate'])
        breakdown = result.breakdown.to_dict()
        texts = pricing_cache.get_calculator_settings()

        body = {
            'is_estimate': True,
            # 2.6: demo - there is an unchecked applied rate or a rate from the seed; the banner shows only by it.
            'is_demo': result.is_demo,
            # Q5: until the broker confirms the rule the interface shows «орієнтовний розрахунок».
            'rules_confirmed': bool(selected.rule.confirmed_by_broker),
            'rates_validity_date': calc_date.isoformat(),
            'rates_updated_on': result.rates_updated_on,
            # 9.51: «ставки аукціону станом на <дата>»; fees_stale - the check is older than 90 days
            **result.freshness,
            'exclusions': applicable_exclusions(texts.exclusions, breakdown),
            'exchange_rate_date': selected.usd_to_uah.date.isoformat(),
            'usd_to_uah': str(selected.usd_to_uah.rate),
            **exchange_rate_info(
                selected.usd_to_uah, selected.usd_to_eur, calc_date, settings.EXCHANGE_RATE_MAX_AGE_DAYS,
            ),
            'applied_rates': applied_rates(result.rates, data['fuel_type']),
            'warning': texts.result_warning,
            'estimate_note': texts.estimate_note,
            'demo_banner': {'title': texts.demo_banner_title, 'text': texts.demo_banner_text},
            'breakdown': breakdown,
        }
        if not save:
            return Response(body)

        calc = Calculation.objects.create(
            user=request.user if request.user.is_authenticated else None,
            inputs_snapshot=inputs_snapshot(data),
            rates_snapshot=result.rates_snapshot,
            breakdown=breakdown,
            total_usd=result.breakdown.total_usd,
            total_uah=result.breakdown.total_uah,
            is_estimate=True,
        )
        # Calculation counter (step 13): only after the transaction is committed and only on 201.
        transaction.on_commit(lambda: on_calculation_saved(calc))
        return Response(
            {'calculation_id': calc.pk, 'calculation_token': calculation_token(calc), **body},  # a guest sends the token back with the lead
            status=status.HTTP_201_CREATED,
        )


def _refusal(user):
    """One answer per kind of caller, whatever the reason.

    An anonymous one gets 401, so that a client whose access cookie has expired refreshes the session and repeats.
    """
    return NotFound('Розрахунок не знайдено') if user.is_authenticated else NotAuthenticated()


def _locked_calculation(request, pk) -> Calculation:
    """The caller's calculation, locked until the end of the transaction.

    The user row is locked before the calculation row, the order of users.services.anonymize_user: an account
    deletion either waits for this request or has already finished when ownership is checked.
    """
    access = ShareAccessSerializer(data=request.data)
    access.is_valid(raise_exception=True)
    user = request.user
    if user.is_authenticated:
        # The account may have been anonymized after this request was authenticated.
        if get_user_model().objects.select_for_update().filter(pk=user.pk, deleted_at__isnull=True).first() is None:
            raise _refusal(user)
    calculation = Calculation.objects.select_for_update().filter(pk=pk, is_shareable=True).first()
    if calculation is None or not may_use_calculation(calculation, user, access.validated_data['calculation_token']):
        raise _refusal(user)
    return calculation


class CalculationShareView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['pricing'],
        summary='Create a link to a calculation',
        description='The calculation owner or a guest with `calculation_token`. A repeated call returns the same token. '
                    '`expires_on` - the date from which the guest link does not open; '
                    'null for a user calculation.',
        request=ShareAccessSerializer,
        responses={
            200: inline_serializer('CalculationShareResponse', {
                'share_token': drf_serializers.CharField(),
                'expires_on': drf_serializers.DateField(allow_null=True),
            }),
            401: OpenApiResponse(description='Without a session: a calculation of another user, missing or expired'),
            404: OpenApiResponse(description='With a session: a calculation of another user, missing or expired'),
        },
    )
    @transaction.atomic
    def post(self, request, pk):
        calculation = _locked_calculation(request, pk)
        expires_at = guest_link_expires_at(calculation)
        if expires_at is not None and expires_at <= timezone.now():
            raise _refusal(request.user)
        if calculation.share_token is None:
            calculation.share_token = secrets.token_urlsafe(32)
            calculation.save(update_fields=['share_token'])
        return Response({
            'share_token': calculation.share_token,
            'expires_on': timezone.localdate(expires_at).isoformat() if expires_at else None,
        })

    @extend_schema(
        tags=['pricing'],
        summary='Revoke the calculation link',
        request=ShareAccessSerializer,
        responses={
            204: OpenApiResponse(description='The link no longer works'),
            401: OpenApiResponse(description='Without a session: a calculation of another user or a missing one'),
            404: OpenApiResponse(description='With a session: a calculation of another user or a missing one'),
        },
    )
    @transaction.atomic
    def delete(self, request, pk):
        calculation = _locked_calculation(request, pk)
        calculation.share_token = None
        calculation.save(update_fields=['share_token'])
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(
    tags=['pricing'],
    summary='Calculation by link (saved snapshot)',
    description='Public. Shows only the saved snapshot, recalculates nothing. The token is passed in the body '
                'so that it does not get into addresses and logs. Its own limit (scope `shared_calculation`).',
    request=SharedLookupSerializer,
    responses={
        200: OpenApiResponse(description='Calculation snapshot: dates, rates in percent, car, details'),
        404: OpenApiResponse(description='The link is revoked or expired, the calculation is deleted, or the token is invalid'),
        429: OpenApiResponse(description='View limit exceeded'),
    },
)
class SharedCalculationView(APIView):
    authentication_classes = []  # the answer is the same for everyone, so no session and no CSRF check
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]  # viewers behind one NAT do not spend the common `anon` limit
    throttle_scope = 'shared_calculation'

    def post(self, request):
        lookup = SharedLookupSerializer(data=request.data)
        lookup.is_valid(raise_exception=True)
        calculation = Calculation.objects.filter(share_token=lookup.validated_data['share_token']).first()
        if calculation is None:
            raise NotFound('Розрахунок не знайдено')
        expires_at = guest_link_expires_at(calculation)
        if expires_at is not None and expires_at <= timezone.now():
            raise NotFound('Розрахунок не знайдено')
        texts = pricing_cache.get_calculator_settings()
        response = Response({
            **shared_calculation(calculation),
            'exclusions': applicable_exclusions(texts.exclusions, calculation.breakdown),
            'warning': texts.result_warning,
            'estimate_note': texts.estimate_note,
            'demo_banner': {'title': texts.demo_banner_title, 'text': texts.demo_banner_text},
        })
        response['Cache-Control'] = 'no-store'  # a revoked link must not live on in a cache
        return response


@extend_schema(
    tags=['pricing'],
    summary='Table «engine × year» for /calculator',
    description='The figures are calculated by the calculator from the active rates; the auction price and axes come'
                ' from the calculator settings. '
                '`table: null` while the price is not set or there are no rates.',
    responses={200: inline_serializer('PriceTableResponse', {'table': drf_serializers.DictField(allow_null=True)})},
)
class PriceTableView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        today = timezone.localdate()
        return Response({'table': pricing_cache.cached_price_table(today, lambda: calculator_price_table(today))})


def calculator_price_table(today) -> dict | None:
    """The petrol table; `diesel_rows` holds the same cells for a diesel engine."""
    texts = pricing_cache.get_calculator_settings()
    if texts.table_auction_price_usd is None:
        return None
    # The form's own defaults: a car over the default auction and ports.
    example = CalculateInputSerializer(data={
        'auction_price_usd': texts.table_auction_price_usd, 'fuel_type': 'petrol',
        'engine_cc': 1, 'vehicle_year': today.year,
    })
    example.is_valid(raise_exception=True)
    petrol, diesel = (
        build_price_table(
            pricing_cache.get_catalog(), {**example.validated_data, **FORM_DEFAULTS, 'fuel_type': fuel_type},
            parse_table_axis(texts.table_engine_volumes),
            [today.year - age for age in parse_table_axis(texts.table_vehicle_ages)], today,
        )
        for fuel_type in ('petrol', 'diesel')
    )
    if petrol is None or diesel is None:
        return petrol
    return {
        **petrol,
        'is_demo': petrol['is_demo'] or diesel['is_demo'],
        'rates_valid_from': max(filter(None, (petrol['rates_valid_from'], diesel['rates_valid_from'])), default=None),
        'diesel_rows': diesel['rows'],
    }


def _missing_response(request, missing):
    """422: for a guest - without model names and tariff parameters (Q11), staff/broker - the list of what is
missing."""
    body = {'error': 'not_configured', 'missing_count': len(missing)}
    if _sees_full_grid(request.user):
        body['missing'] = missing
    return Response(body, status=status.HTTP_422_UNPROCESSABLE_ENTITY)


_GRID_FIELDS = {
    'auction_fee_tiers': drf_serializers.ListField(),
    'auction_fixed_fees': drf_serializers.ListField(),
    'us_land_routes': drf_serializers.ListField(),
    'ocean_freight': drf_serializers.ListField(),
    'eu_to_ua': drf_serializers.ListField(),
    'exchange_rates': drf_serializers.ListField(),
    'excise_rates': drf_serializers.ListField(),
    'pension_brackets': drf_serializers.ListField(),
}
_PUBLIC_FIELDS = {
    'ua_delivery_rates': drf_serializers.ListField(
        help_text='Гостям: id, destination, eu_port, quote_on_request (без сумм); staff/broker - с cost_usd'),
    'broker_service_fees': drf_serializers.ListField(
        help_text='Гостям: id, title (без сумм и процентов); staff/broker - с fee_mode, amount_usd, percent'),
    'repair_cost_ranges': drf_serializers.ListField(
        help_text='Гостям: id, damage_type (без сум); staff/broker - з min_usd, max_usd'),
    'usd_uah': drf_serializers.DictField(
        allow_null=True, help_text='USD/UAH rate for everyone: value, date; null when there is no rate'),
    'options': drf_serializers.DictField(help_text='Справочники формы без сумм (auctions, us_ports, eu_ports, …)'),
    'is_demo': drf_serializers.BooleanField(),
    'demo_banner': drf_serializers.DictField(),
}


@extend_schema(
    tags=['pricing'],
    summary='Calculator reference data (and tariffs for staff/broker)',
    description=(
        'For everyone: `options` (form values from the active tariffs, without amounts) and `is_demo` (Q11). '
        'staff and broker additionally get the full tariff grid for today.'
    ),
    responses={
        200: OpenApiResponse(
            response=inline_serializer(name='ActiveRatesResponse', fields={**_PUBLIC_FIELDS, **_GRID_FIELDS}),
            description='Grid keys (auction_fee_tiers etc.) - only for staff and broker.',
        ),
    },
)
class ActiveRatesView(PageDataMixin, APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        today = timezone.localdate()
        catalog = pricing_cache.get_catalog()
        texts = pricing_cache.get_calculator_settings()
        body = {
            'options': build_form_options(catalog, today, {**FORM_DEFAULTS, **ROUTE_DEFAULTS}, FORM_LABELS),
            # 2.7 (Q6, Q11): cities and service names without amounts; amounts - in the calculation and in the
            # staff/broker grid.
            **public_extra_options(catalog, today),
            'is_demo': catalog_is_demo(catalog, today),
            'demo_banner': {'title': texts.demo_banner_title, 'text': texts.demo_banner_text},
        }
        if _sees_full_grid(request.user):
            body.update(_full_grid(today))
        return Response(body)


def _active_on(qs, on_date=None):
    """ORM filter: valid on the date."""
    on_date = on_date or timezone.localdate()
    return qs.filter(valid_from__lte=on_date).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=on_date))


def _full_grid(today) -> dict:
    def active(qs):
        return _active_on(qs, today)

    return {
        'auction_fee_tiers': list(
            active(AuctionFeeTier.objects.all()).values(
                'id', 'auction', 'member_type', 'payment_type', 'title_type',
                'bid_min', 'bid_max', 'fee_flat', 'fee_percent', 'is_verified', 'source_url', 'checked_at',
            )
        ),
        'auction_fixed_fees': list(
            active(AuctionFixedFee.objects.all()).values('id', 'auction', 'fee_type', 'title_type', 'amount',
                                                         'bid_min', 'bid_max', 'is_verified', 'source_url',
                                                         'checked_at')
        ),
        'us_land_routes': list(
            active(UsLandRoute.objects.all()).values('id', 'auction_location', 'us_port', 'cost_usd', 'is_verified')
        ),
        'ocean_freight': list(
            active(OceanFreightRate.objects.all()).values('id', 'us_port', 'eu_port', 'cost_usd', 'is_verified')
        ),
        'eu_to_ua': list(active(EuToUaDeliveryRate.objects.all()).values('id', 'eu_port', 'cost_usd', 'is_verified')),
        'exchange_rates': list(
            ExchangeRate.objects.order_by('-date').values('from_currency', 'to_currency', 'rate', 'date', 'source')[:10]
        ),
        'excise_rates': list(
            active(CustomsExciseRate.objects.all()).values(
                'id', 'fuel_type', 'eur_per_100cc', 'ev_excise_eur_per_kwh', 'duty_rate', 'vat_rate', 'is_verified'
            )
        ),
        'pension_brackets': list(
            active(PensionFundBracket.objects.all()).values('id', 'min_value_uah', 'max_value_uah', 'rate',
                                                            'is_verified')
        ),
        'repair_cost_ranges': list(
            active(RepairCostRange.objects.all()).values('id', 'damage_type', 'min_usd', 'max_usd', 'is_verified')
        ),
        # 2.7: with amounts - instead of the public list without amounts
        'ua_delivery_rates': list(
            active(UaDeliveryRate.objects.all()).values('id', 'destination', 'eu_port', 'cost_usd',
                                                        'quote_on_request', 'is_verified')
        ),
        'broker_service_fees': list(
            active(BrokerServiceFee.objects.all()).values('id', 'title', 'fee_mode', 'amount_usd', 'percent',
                                                          'is_verified')
        ),
    }
