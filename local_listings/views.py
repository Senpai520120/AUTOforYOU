from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import (
    Avg,
    Count,
    FloatField,
    IntegerField,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
    Value,
)
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.cache import patch_cache_control
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics, permissions, serializers, status
from rest_framework.exceptions import NotAuthenticated, NotFound, PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from core.c2c import payments_enabled
from core.modules import module_enabled
from core.throttles import (
    FailOpenScopedRateThrottle,
    InternalSsrAnonRateThrottle,
    InternalSsrUserRateThrottle,
    PageDataMixin,
)
from core.uploads import ImageUploadError, allowed_formats, max_bytes_from_setting
from integrations.captcha import DisabledVerifier, get_captcha_verifier, require_captcha
from integrations.services import decode_vin
from integrations.validators import normalize_vin
from messaging.direct import seller_page_accepts
from metrics.models import MetricKey
from metrics.services import record_metric
from pricing.listing_estimate import listing_import_estimate
from users.display import public_display_name
from users.new_account import lock_users
from vehicles.catalog import resolve_make, resolve_model
from vehicles.models import VehicleMake, VehicleModel

from .dealer_limits import active_listing_limit
from .dealer_pages import public_slug
from .filters import LocalListingFilter, price_rates_date
from .hubs import find_city, find_make, find_model, hub_facts, indexable_hubs
from .models import (
    DOOR_COUNTS,
    City,
    ImportOrigin,
    LocalListing,
    LocalListingImage,
    PromotionTariff,
    Region,
    SoldWhereOption,
)
from .permissions import POSTING_CLOSED_DETAIL, CanPostLocalListing, posting_allowed
from .phone import effective_contact_phone
from .places import search_cities
from .seller_stats import build_report
from .serializers import (
    CATALOG_ORDERINGS,
    CitySearchSerializer,
    CitySerializer,
    HubListSerializer,
    HubQuerySerializer,
    HubSerializer,
    ListingStatsSerializer,
    LocalListingCreateSerializer,
    LocalListingDetailSerializer,
    LocalListingImageSerializer,
    LocalListingListSerializer,
    LocalListingOwnerSerializer,
    LocalListingUpdateSerializer,
    PhotoOrderSerializer,
    PromotionTariffSerializer,
    RegionSerializer,
    SoldWhereOptionSerializer,
    VehicleMakeSerializer,
    VehicleModelSerializer,
)
from .services import (
    ListingActionError,
    min_photos,
    public_prices,
    published_ads,
    record_contact_view,
    renew_listing_free,
    soft_delete_listing,
)
from .stats import is_countable_view, record_listing_event
from .submission import (
    SUBMIT_PERMISSIONS,
    SUBMIT_THROTTLES,
    add_photos,
    arrange_photos,
    check_not_blocked,
    check_photo_limit,
    listing_for_photos,
    prepare_photo,
    remoderate_photos,
    reorder_photos,
    rotate_photo,
    save_submission,
)
from .throttles import (
    ContactDailyThrottle,
    GuestAnonThrottle,
    GuestContactThrottle,
    ListingPhotoThrottle,
    enforce_throttles,
    ip_hash,
    throttled_error,
)


def _seller_stats_annotations():
    """
    Рейтинг і кількість підтверджених угод продавця — одним запитом.

    Раніше серіалізатор рахував це на кожне оголошення окремо: каталог з 20
    позицій давав 23 запити, з них 20 однакових COUNT по deals_deal. У кабінеті
    було гірше — LocalListingOwnerSerializer додає ще середню оцінку та
    лічильник угод, тобто по три запити на позицію.

    Підзапити, а не Count по зворотному зв'язку: рахувати треба угоди власника
    оголошення, а не самого оголошення.
    """
    from deals.models import Deal, Review

    deals_count = (
        Deal.objects
        .filter(seller=OuterRef('owner'), status=Deal.Status.CONFIRMED)
        .order_by()
        .values('seller')
        .annotate(total=Count('pk'))
        .values('total')[:1]
    )
    avg_rating = (
        Review.objects
        .filter(target=OuterRef('owner'))
        .order_by()
        .values('target')
        .annotate(avg=Avg('rating'))
        .values('avg')[:1]
    )
    # 8.6: число активных объявлений продавца - подзапросом, без N+1
    active_count = (
        LocalListing.objects
        .filter(owner=OuterRef('owner'), status=LocalListing.Status.ACTIVE)
        .order_by().values('owner').annotate(total=Count('pk')).values('total')[:1]
    )
    return {
        'seller_deals_count': Coalesce(
            Subquery(deals_count, output_field=IntegerField()), Value(0),
        ),
        'seller_avg_rating_agg': Subquery(avg_rating, output_field=FloatField()),
        'seller_active_count': Coalesce(Subquery(active_count, output_field=IntegerField()), Value(0)),
    }


def base_queryset(include_deleted=False):
    """Базовая выборка; мягко удалённые (05-S5) исключены, кроме запроса модератора (include_deleted)."""
    qs = LocalListing.objects if include_deleted else LocalListing.objects.exclude(status=LocalListing.Status.DELETED)
    return (
        qs
        .select_related('owner__dealer_page', 'region', 'city', 'make_ref')
        .prefetch_related('images', Prefetch('price_history', queryset=public_prices(), to_attr='public_prices'))
        .annotate(**_seller_stats_annotations())
    )


class IsOwnerOrAdmin(permissions.BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True
        return obj.owner == request.user or request.user.has_perm('local_listings.moderate_locallisting')


@extend_schema_view(
    get=extend_schema(
        tags=['local'],
        summary='Каталог Україна — список активних оголошень',
        parameters=[
            OpenApiParameter('make_id', OpenApiTypes.STR,
                             description='Марки з довідника (/local/makes/): номер або кілька через кому'),
            OpenApiParameter('model_id', OpenApiTypes.INT, description='Модель з довідника'),
            OpenApiParameter('make', OpenApiTypes.STR, description='Марка текстом або синонімом (старі посилання)'),
            OpenApiParameter('model', OpenApiTypes.STR),
            OpenApiParameter('year_min', OpenApiTypes.INT),
            OpenApiParameter('year_max', OpenApiTypes.INT),
            OpenApiParameter('price_min', OpenApiTypes.NUMBER,
                             description='Мінімальна ціна у валюті price_currency'),
            OpenApiParameter('price_max', OpenApiTypes.NUMBER,
                             description='Максимальна ціна у валюті price_currency'),
            OpenApiParameter('price_currency', OpenApiTypes.STR, enum=['UAH', 'USD', 'EUR'],
                             description='Валюта price_min/price_max (UAH за замовчуванням); '
                                         'ціни порівнюються в гривні за останнім курсом'),
            OpenApiParameter('fuel_type', OpenApiTypes.STR, enum=LocalListing.FuelType.values),
            OpenApiParameter('transmission', OpenApiTypes.STR, enum=LocalListing.Transmission.values),
            OpenApiParameter('body_type', OpenApiTypes.STR, enum=LocalListing.BodyType.values),
            OpenApiParameter('region', OpenApiTypes.INT),
            OpenApiParameter('city', OpenApiTypes.INT),
            OpenApiParameter('mileage_max', OpenApiTypes.INT),
            OpenApiParameter('engine_cc_min', OpenApiTypes.INT, description="Об'єм двигуна від, куб.см"),
            OpenApiParameter('engine_cc_max', OpenApiTypes.INT, description="Об'єм двигуна до, куб.см"),
            OpenApiParameter('with_photos', OpenApiTypes.STR, enum=['true']),
            OpenApiParameter('seller_type', OpenApiTypes.STR, enum=LocalListing.SellerType.values),
            OpenApiParameter('drive_type', OpenApiTypes.STR, enum=LocalListing.DriveType.values),
            OpenApiParameter('color', OpenApiTypes.STR, enum=LocalListing.Color.values),
            OpenApiParameter('customs_cleared', OpenApiTypes.STR, enum=['true', 'false']),
            OpenApiParameter('accident', OpenApiTypes.STR, enum=['true', 'false']),
            OpenApiParameter('doors', OpenApiTypes.INT, enum=DOOR_COUNTS),
            OpenApiParameter('import_origin', OpenApiTypes.STR, enum=ImportOrigin.values),
            OpenApiParameter('imported_from_usa', OpenApiTypes.STR, enum=['true', 'false'],
                             description='Старий параметр: те саме, що import_origin=usa'),
            OpenApiParameter('was_taxi', OpenApiTypes.STR, enum=['true', 'false']),
            OpenApiParameter('exchange', OpenApiTypes.STR, enum=['true', 'false']),
            OpenApiParameter('engine_power_min', OpenApiTypes.INT, description='Потужність від, к.с.'),
            OpenApiParameter('engine_power_max', OpenApiTypes.INT, description='Потужність до, к.с.'),
            OpenApiParameter('search', OpenApiTypes.STR),
            OpenApiParameter('ids', OpenApiTypes.STR,
                             description='Лише ці оголошення: номери через кому, враховуються перші 12'),
            OpenApiParameter('ordering', OpenApiTypes.STR, enum=list(CATALOG_ORDERINGS),
                             description='-created_at (за замовчуванням) | created_at | price | -price | year | -year '
                                         '| mileage_km | -mileage_km'),
        ],
    ),
    post=extend_schema(
        tags=['local'],
        summary='Подати місцеве оголошення (авторизований)',
        description='Нове оголошення отримує статус pending і проходить модерацію.',
    ),
)
class LocalListingListCreateView(generics.ListCreateAPIView):
    # права по методу в get_permissions: GET - AllowAny, POST - IsAuthenticated
    filter_backends = [LocalListingFilter]
    # 8.5: общие anon/user + лимит подачи (час и сутки), действует только на POST
    throttle_classes = [InternalSsrAnonRateThrottle, InternalSsrUserRateThrottle, *SUBMIT_THROTTLES]

    def check_throttles(self, request):
        enforce_throttles(self.get_throttles(), request, self)

    def get_permissions(self):
        if self.request.method == 'POST':
            return [permissions.IsAuthenticated(), *(permission() for permission in SUBMIT_PERMISSIONS)]
        return [permissions.AllowAny()]

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return LocalListingCreateSerializer
        return LocalListingListSerializer

    def get_queryset(self):
        return published_ads()

    def paginate_queryset(self, queryset):
        # Ids of the page first: joins and seller subqueries would otherwise run for every matching listing.
        page = super().paginate_queryset(queryset.values_list('pk', flat=True))
        listings = base_queryset().in_bulk(page)
        return [listings[pk] for pk in page if pk in listings]

    def get_paginated_response(self, data):
        response = super().get_paginated_response(data)
        # 4.4 (05-Q3): date of the exchange rate used for price filter/sorting, for "at NBU rate of <date>" in the UI
        rates_date = price_rates_date()
        response.data['price_currency_rates_date'] = rates_date.isoformat() if rates_date else None
        # 9.11: nothing matched the text query exactly, these are look-alikes
        response.data['search_similar'] = getattr(self.request, 'search_similar', False)
        return response

    def perform_create(self, serializer):
        save_submission(serializer)


@extend_schema_view(
    get=extend_schema(tags=['local'], summary='Деталі місцевого оголошення'),
    patch=extend_schema(tags=['local'], summary='Редагувати своє оголошення'),
    delete=extend_schema(tags=['local'], summary='Видалити своє оголошення'),
)
class LocalListingDetailView(generics.RetrieveUpdateDestroyAPIView):
    http_method_names = ['get', 'patch', 'delete', 'head', 'options']
    permission_classes = [permissions.IsAuthenticatedOrReadOnly, CanPostLocalListing, IsOwnerOrAdmin]

    def get_serializer_class(self):
        if self.request.method == 'PATCH':
            return LocalListingUpdateSerializer
        return LocalListingDetailSerializer

    @transaction.atomic
    def patch(self, request, *args, **kwargs):
        # 10.26: lock the row before it is read. The serializer saves the whole object, so a status set meanwhile
        # (photo upload -> pending, moderator -> blocked) would otherwise be overwritten with the stale one.
        ad = LocalListing.objects.filter(pk=kwargs['pk'])
        lock_users(*ad.values_list('owner_id', flat=True))  # before the ad, see no_place_error
        list(ad.select_for_update().values_list('pk'))
        return super().patch(request, *args, **kwargs)

    def get_queryset(self):
        """
        Не-ACTIVE оголошення бачать тільки власник і staff.

        Раніше фільтра не було зовсім: pending, rejected і hidden віддавалися
        анониму по прямому посиланню з HTTP 200. Через це адмін-екшен
        hide_listing (reports/admin.py) фактично нічого не приховував.

        Власнику свої оголошення потрібні в будь-якому статусі — інакше він
        не зможе відредагувати те, що відхилила модерація.
        """
        user = self.request.user
        # sold публичен (страница «Продано», F6); blocked/deleted/pending и т.д. - только владельцу, а deleted - только staff
        public = Q(status__in=[LocalListing.Status.ACTIVE, LocalListing.Status.SOLD])
        if not user.is_authenticated:
            return base_queryset().filter(public)
        if user.has_perm('local_listings.moderate_locallisting'):
            return base_queryset(include_deleted=True)
        return base_queryset().filter(public | Q(owner=user))

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        if request.method not in permissions.SAFE_METHODS:
            is_moderator = request.user.has_perm('local_listings.moderate_locallisting')
            if obj.owner != request.user and not is_moderator:
                self.permission_denied(
                    request,
                    message='Тільки власник може редагувати оголошення.',
                    code=403,
                )
            check_not_blocked(obj, request.user)

    def perform_destroy(self, instance):
        # 05-S5: DELETE - мягкое удаление; сделки, отзывы, жалобы, диалоги и платежи остаются
        soft_delete_listing(instance, actor=self.request.user)


# 9.12: statuses shown in the cabinet under «Архів»; the rest is the current list.
ARCHIVE_STATUSES = (LocalListing.Status.SOLD, LocalListing.Status.EXPIRED, LocalListing.Status.DELETED)

# 9.14: tabs of «Мої оголошення». «current» is everything outside the archive; a blocked ad sits with the rejected
# ones, since both wait for the owner to deal with a moderator's decision.
MY_SECTIONS = {
    'current': tuple(s for s in LocalListing.Status if s not in ARCHIVE_STATUSES),
    'active': (LocalListing.Status.ACTIVE,),
    'pending': (LocalListing.Status.PENDING,),
    'rejected': (LocalListing.Status.REJECTED, LocalListing.Status.BLOCKED),
    'draft': (LocalListing.Status.DRAFT,),
    'hidden': (LocalListing.Status.HIDDEN,),
    'archive': ARCHIVE_STATUSES,
}


@extend_schema(
    tags=['local'],
    summary='Мої оголошення (усі статуси)',
    description='Повертає всі оголошення поточного авторизованого користувача, включаючи pending та rejected. '
                'Видалені показуються лише в розділі archive.',
    parameters=[OpenApiParameter('section', OpenApiTypes.STR, enum=list(MY_SECTIONS),
                                 description='Вкладка кабінету. current - без проданих і завершених; rejected - '
                                             'відхилені та заблоковані; archive - продані, завершені та видалені. '
                                             'Відповідь містить counts - кількість оголошень по вкладках')],
)
class MyListingsView(generics.ListAPIView):
    serializer_class = LocalListingOwnerSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        section = self.request.query_params.get('section')
        if section is not None and section not in MY_SECTIONS:
            raise serializers.ValidationError({'section': f'Можливі значення: {", ".join(MY_SECTIONS)}.'})
        # deleted не показываются нигде, кроме архива владельца
        queryset = base_queryset(include_deleted=section == 'archive').filter(owner=self.request.user)
        if section:
            queryset = queryset.filter(status__in=MY_SECTIONS[section])
        return queryset.order_by('-created_at', '-pk')

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        # Counted over all own ads, whatever tab is asked for.
        response.data['counts'] = LocalListing.objects.filter(owner=request.user).aggregate(
            **{name: Count('pk', filter=Q(status__in=statuses)) for name, statuses in MY_SECTIONS.items()})
        return response


@extend_schema(
    tags=['local'],
    summary='Моє оголошення (для редагування)',
    description='Оголошення власника в будь-якому статусі разом із його телефоном (10-Q1). '
                'Чужим - 404, анониму - 401. Модератор бачить будь-яке.',
)
class MyListingDetailView(generics.RetrieveAPIView):
    serializer_class = LocalListingOwnerSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.has_perm('local_listings.moderate_locallisting'):
            return base_queryset(include_deleted=True)
        return base_queryset().filter(owner=user)


@extend_schema(
    tags=['local'],
    summary='Статистика мого оголошення',
    description='Перегляди, покази телефону, нові діалоги та додавання в обране по днях (Київ). '
                'Хто саме дивився, не повідомляється. Чужим - 404, анониму - 401.',
    responses=ListingStatsSerializer,
)
class MyListingStatsView(MyListingDetailView):
    """9.13: access is that of the ad in the cabinet."""
    serializer_class = ListingStatsSerializer

    def get_queryset(self):
        user = self.request.user
        ads = LocalListing.objects.annotate(photos_count=Count('images'))
        if user.has_perm('local_listings.moderate_locallisting'):
            return ads
        return ads.exclude(status=LocalListing.Status.DELETED).filter(owner=user)

    def retrieve(self, request, *args, **kwargs):
        return Response(self.get_serializer(build_report(self.get_object())).data)


class LocalConfigSerializer(serializers.Serializer):
    max_photos = serializers.IntegerField()
    photo_max_size_mb = serializers.FloatField()
    allowed_types = serializers.ListField(child=serializers.CharField())
    max_active_listings = serializers.IntegerField()
    posting_open = serializers.BooleanField()
    mileage_max = serializers.IntegerField()
    sale_notice = serializers.CharField(allow_blank=True)


@extend_schema(
    tags=['local'],
    summary='Ліміти форми оголошення',
    description='Ліміти фото й оголошень з налаштувань сервера (фронт не хардкодить). posting_open - чи може '
                'поточний користувач подавати оголошення (флаг C2C_PUBLIC_POSTING_ENABLED або staff).',
    responses=LocalConfigSerializer,
)
class LocalConfigView(PageDataMixin, APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        max_bytes = max_bytes_from_setting('LOCAL_LISTING_PHOTO_MAX_SIZE_MB')
        return Response({
            'max_photos': int(settings.LOCAL_LISTING_MAX_PHOTOS),
            'photo_max_size_mb': round(max_bytes / (1024 * 1024), 2),
            'allowed_types': [f'image/{fmt.lower()}' for fmt in allowed_formats()],
            # 9.19: the caller's own limit; 0 - no limit
            'max_active_listings': (active_listing_limit(request.user) if request.user.is_authenticated
                                    else int(settings.LOCAL_LISTING_MAX_ACTIVE or 0)),
            'min_photos': min_photos(),  # 8.4
            'mileage_max': int(settings.LOCAL_LISTING_MILEAGE_MAX),  # 8.3
            'sale_notice': settings.LOCAL_LISTING_SALE_NOTICE,  # 10.35
            'description_max': int(settings.LOCAL_LISTING_DESCRIPTION_MAX),  # 8.5
            'posting_open': posting_allowed(request.user),
            # 8.2: лимиты поиска населённого пункта - фронт их не хардкодит.
            'city_search_min_chars': int(settings.CITY_SEARCH_MIN_CHARS),
            'city_search_limit': int(settings.CITY_SEARCH_LIMIT),
        })


@extend_schema_view(
    get=extend_schema(
        tags=['local'],
        summary='VIN-автозаповнення (NHTSA vPIC)',
        description='Безкоштовно, без ключа. Повертає make/model/year/engine_cc/fuel_type з кешу або NHTSA; '
                    'make_id/model_id - якщо марку й модель знайдено в довіднику.',
    ),
)
class VinPrefillView(APIView):
    permission_classes = [permissions.AllowAny]
    # Тот же лимит, что у /vehicles/<vin>/decode/: оба ходят в NHTSA.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'expensive'

    def get(self, request, vin: str):
        # Помощник формы подачи: пока подача закрыта (6.7), недоступен (аноним в открытом режиме - как раньше).
        if not posting_allowed(request.user):
            if not request.user.is_authenticated:
                raise NotAuthenticated()
            raise PermissionDenied(POSTING_CLOSED_DETAIL)
        payload, http_status = decode_vin(normalize_vin(vin))
        make = resolve_make(payload.get('make'))
        model = resolve_model(make, payload.get('model'))
        # a copy: the decoder may hand out its cached dict
        payload = {**payload, 'make_id': make and make.pk, 'model_id': model and model.pk}
        return Response(payload, status=http_status)


class CatalogListView(PageDataMixin, generics.ListAPIView):
    """Public catalogue lists: no personal data, cacheable for a short time."""
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK:
            patch_cache_control(response, public=True, max_age=settings.LOCAL_MAKES_CACHE_SECONDS)
        return response


@extend_schema(tags=['local'], summary='Марки з довідника')
class MakeListView(CatalogListView):
    serializer_class = VehicleMakeSerializer
    queryset = VehicleMake.objects.filter(is_active=True).prefetch_related('aliases')


@extend_schema(tags=['local'], summary='Моделі марки')
class ModelListView(CatalogListView):
    serializer_class = VehicleModelSerializer

    def get_queryset(self):
        make = get_object_or_404(VehicleMake, pk=self.kwargs['make_id'], is_active=True)
        return VehicleModel.objects.filter(make=make, is_active=True).prefetch_related('aliases')


class PublicHubView(APIView):
    """9.9: figures of the search landing pages. No personal data; cached and throttled like the catalogue."""
    permission_classes = [permissions.AllowAny]
    throttle_classes = [InternalSsrAnonRateThrottle, InternalSsrUserRateThrottle]

    def cached_response(self, data):
        response = Response(data)
        patch_cache_control(response, public=True, max_age=settings.LOCAL_MAKES_CACHE_SECONDS)
        return response


class LocalHubView(PublicHubView):
    @extend_schema(
        tags=['local'], summary='Сторінка марки, моделі або марки в місті: цифри та сусідні сторінки',
        description='make і model - slug або інше написання з довідника; region і city - slug області та пункту. '
                    'У відповіді канонічні slug. 404 - такої марки, моделі чи пункту немає.',
        parameters=[HubQuerySerializer], responses=HubSerializer,
    )
    def get(self, request):
        query = HubQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        make = find_make(params['make'])
        if make is None:
            raise NotFound()
        model = city = None
        if 'model' in params:
            model = find_model(make, params['model'])
            if model is None:
                raise NotFound()
        if 'city' in params:
            city = find_city(params['region'], params['city'])
            if city is None:
                raise NotFound()
        return self.cached_response(HubSerializer(hub_facts(make, model, city)).data)


class LocalHubListView(PublicHubView):
    @extend_schema(
        tags=['local'], summary='Сторінки каталогу, яким вистачає оголошень для індексації (sitemap)',
        responses=HubListSerializer,
    )
    def get(self, request):
        return self.cached_response(HubListSerializer({'results': indexable_hubs()}).data)


@extend_schema(tags=['local'], summary='Список областей України')
class RegionListView(PageDataMixin, generics.ListAPIView):
    queryset = Region.objects.all()
    serializer_class = RegionSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None


def _int_param(request, name):
    raw = request.query_params.get(name)
    if raw in (None, ''):
        return None
    if not (raw.isascii() and raw.isdigit() and len(raw) <= 18):
        raise serializers.ValidationError({name: 'Очікується ціле число.'})
    return int(raw)


@extend_schema(
    tags=['local'], summary='Пошук населеного пункту',
    parameters=[
        OpenApiParameter('q', OpenApiTypes.STR, description='Частина назви (не коротше CITY_SEARCH_MIN_CHARS)'),
        OpenApiParameter('region', OpenApiTypes.INT, required=False),
        OpenApiParameter('limit', OpenApiTypes.INT, required=False),
    ],
)
class CitySearchView(generics.ListAPIView):
    """GET /api/v1/local/cities/?q=&region=&limit= - автодополнение населённого пункта (8.2)."""
    serializer_class = CitySearchSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'city_search'

    def get_queryset(self):
        return search_cities(
            self.request.query_params.get('q', ''),
            region_id=_int_param(self.request, 'region'),
            limit=_int_param(self.request, 'limit'),
        )


@extend_schema(tags=['local'], summary='Міста за областю',
               parameters=[OpenApiParameter('q', OpenApiTypes.STR, required=False)])
class CityListView(PageDataMixin, generics.ListAPIView):
    """Без q - только крупные города области (быстрый список); с q - поиск по области (8.2)."""
    serializer_class = CitySerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def get_queryset(self):
        region_id = self.kwargs.get('region_id')
        q = self.request.query_params.get('q', '')
        if q:
            return search_cities(q, region_id=region_id)
        return City.objects.filter(region_id=region_id, is_major=True, is_active=True).select_related('region')


# ─── Фото оголошень ───────────────────────────────────────────────────────────

@extend_schema(
    tags=['local'],
    summary='Завантажити фото до оголошення (multipart)',
    description='Завантажити одне або кілька фото. Перше фото стає головним, якщо головного ще немає.',
)
class LocalListingImageUploadView(APIView):
    permission_classes = [permissions.IsAuthenticated, CanPostLocalListing]
    parser_classes = [MultiPartParser, FormParser]
    # Каждый запрос декодирует и пересохраняет картинки (задача 1.10): отдельный лимит.
    throttle_classes = [UserRateThrottle, ListingPhotoThrottle]
    throttle_scope = 'uploads'

    def post(self, request, pk):
        listing = listing_for_photos(pk, request.user)

        files = request.FILES.getlist('images')
        if not files:
            return Response({'detail': 'Файли не передані (поле: images).'}, status=status.HTTP_400_BAD_REQUEST)
        # Cheap refusal before decoding; the authoritative check is repeated in add_photos under the row lock.
        check_photo_limit(listing.images.count(), len(files))

        # Сначала проверяются все файлы: всё или ничего.
        errors, prepared = [], []
        for f in files:
            try:
                prepared.append(prepare_photo(f))
            except ImageUploadError as exc:
                errors.append(f'{(f.name or "файл")[:100]}: {exc}')
        if errors:
            return Response({'detail': errors}, status=status.HTTP_400_BAD_REQUEST)

        created = add_photos(pk, request.user, prepared)
        return Response(
            LocalListingImageSerializer(created, many=True).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    tags=['local'],
    summary='Видалити або призначити головним фото оголошення',
)
class LocalListingImageDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated, CanPostLocalListing]

    def _get(self, pk, img_id, user):
        # Both writers run in a transaction: the minimum and the single primary photo hold under parallel requests.
        listing = listing_for_photos(pk, user, lock=True)
        return listing, get_object_or_404(LocalListingImage, pk=img_id, listing=listing)

    @transaction.atomic
    def delete(self, request, pk, img_id):
        listing, img = self._get(pk, img_id, request.user)
        # 8.4: не опускать число фото ниже минимума (главное можно сначала заменить загрузкой нового).
        need = min_photos()
        if need and listing.images.count() - 1 < need:
            return Response(
                {'detail': f'Не можна видалити: потрібно щонайменше {need} фото.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        was_primary = img.is_primary
        img.delete()
        # якщо видалили головне — зробити наступне головним
        if was_primary:
            arrange_photos(list(listing.images.all()))
        remoderate_photos(listing, request.user)  # B2: удаление фото тоже меняет опубликованное
        return Response(status=status.HTTP_204_NO_CONTENT)

    @transaction.atomic
    def patch(self, request, pk, img_id):
        """Призначити фото головним (is_primary=true). Знімає прапор з решти."""
        listing, img = self._get(pk, img_id, request.user)
        if not img.is_primary:  # смена главного фото = изменение витрины (B2)
            arrange_photos([img, *(other for other in listing.images.all() if other.pk != img.pk)])
            remoderate_photos(listing, request.user)
        return Response(LocalListingImageSerializer(img).data)


@extend_schema(
    tags=['local'], summary='Змінити порядок фото оголошення',
    description='Повний список id фото оголошення у новому порядку. Перше фото стає головним.',
    request=PhotoOrderSerializer, responses=LocalListingImageSerializer(many=True),
)
class LocalListingImageOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated, CanPostLocalListing]

    def put(self, request, pk):
        data = PhotoOrderSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        images = reorder_photos(pk, request.user, data.validated_data['ids'])
        return Response(LocalListingImageSerializer(images, many=True).data)


@extend_schema(
    tags=['local'], summary='Повернути фото на 90° за годинниковою стрілкою',
    request=None, responses=LocalListingImageSerializer,
)
class LocalListingImageRotateView(APIView):
    permission_classes = [permissions.IsAuthenticated, CanPostLocalListing]
    # The picture is decoded and saved again: the same limit as an upload.
    throttle_classes = [UserRateThrottle, ListingPhotoThrottle]
    throttle_scope = 'uploads'

    def post(self, request, pk, img_id):
        return Response(LocalListingImageSerializer(rotate_photo(pk, request.user, img_id)).data)


# ─── Контакт (захист телефону) ───────────────────────────────────────────────

class _ContactPhoneSerializer(serializers.Serializer):
    contact_phone = serializers.CharField(allow_null=True)


class _GuestContactSerializer(serializers.Serializer):
    captcha_token = serializers.CharField(required=False, allow_blank=True)
    website = serializers.CharField(required=False, allow_blank=True)


class LocalListingContactView(APIView):
    """Телефон продавця (4.5a, F3.2, 05-S6).

    GET - авторизованому: ліміти ``contact`` (година) і ``contact_daily`` (доба).
    POST - гостю після капчі: порядок перевірок throttle → honeypot → капча → active → журнал і номер;
    будь-яка відмова до останнього кроку номер не розкриває і журнал не пише.
    Номер віддається лише active-оголошенню (інакше 404, без запису). Кожен показ - у ``ContactView``.
    """
    guest_throttle = None

    def get_permissions(self):
        if self.request.method == 'POST':
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated()]

    def get_throttles(self):
        user = getattr(self.request, 'user', None)
        if user is not None and user.is_authenticated:
            self.throttle_scope = 'contact'
            return [ScopedRateThrottle(), ContactDailyThrottle()]
        # Гість: загальний anon (ключ - HMAC IP) проти перебору капчі; добовий ліміт показів - у post().
        return [GuestAnonThrottle()]

    def check_throttles(self, request):
        enforce_throttles(self.get_throttles(), request, self)

    def _active_listing(self, pk):
        # Тільки ACTIVE: pending/sold/hidden/expired/rejected - 404 (телефон не віддається до модерації).
        return get_object_or_404(LocalListing, pk=pk, status=LocalListing.Status.ACTIVE)

    def _reveal(self, listing, **who):
        record_contact_view(listing, **who)
        phone = effective_contact_phone(listing)  # 10.23: только подтверждённый номер владельца
        if phone:
            record_metric(MetricKey.PHONE_VIEW)
        return Response({'contact_phone': phone or None})

    @extend_schema(tags=['local'], summary='Телефон продавця (авторизованому)', responses=_ContactPhoneSerializer)
    def get(self, request, pk):
        return self._reveal(self._active_listing(pk), user=request.user)

    @extend_schema(tags=['local'], summary='Телефон продавця гостю після капчі', request=_GuestContactSerializer,
                   responses=_ContactPhoneSerializer)
    def post(self, request, pk):
        if request.user.is_authenticated:
            return self.get(request, pk)
        if not settings.PHONE_LOG_IP_SALT:
            # Без солі не порахувати ні ліміт, ні журнал гостя: показ закритий, номер не віддається.
            return Response(
                {'detail': 'Показ телефону гостям тимчасово недоступний. Увійдіть, щоб побачити номер.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if isinstance(get_captcha_verifier(), DisabledVerifier):
            # CAPTCHA_PROVIDER=off: гостю без перевірки номер не віддаємо (ревью 4.5a).
            return Response(
                {'detail': 'Показ телефону гостям тимчасово недоступний. Увійдіть, щоб побачити номер.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        throttle = GuestContactThrottle()
        if not throttle.allow_request(request, self):  # слот займається атомарно
            raise throttled_error(throttle)
        try:
            require_captcha(request, request.data, point='guest_phone')
            listing = self._active_listing(pk)
        except Exception:
            throttle.release()  # показу не було - слот повертається
            raise
        return self._reveal(listing, ip_hash=ip_hash(throttle.get_ident(request)))


@extend_schema(
    tags=['local'], summary='Зарахувати перегляд оголошення', request=None,
    responses={204: None},
    description='Завжди 204: чи зараховано перегляд, не повідомляється.',
)
class ListingViewEvent(APIView):
    """8.8: called by the listing page after it is mounted, so server rendering is not a view."""
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'listing_view'

    def post(self, request, pk):
        listing = LocalListing.objects.filter(pk=pk, status=LocalListing.Status.ACTIVE).only('pk', 'owner_id').first()
        if listing and is_countable_view(request, listing):
            record_listing_event(listing.pk, 'view')
        return Response(status=status.HTTP_204_NO_CONTENT)


# ─── Сторінка продавця (8.6, D3.1/J2.1) ──────────────────────────────────────

SELLER_REVIEWS_LIMIT = 10


class _ImportEstimateSerializer(serializers.Serializer):
    estimate = serializers.DictField(allow_null=True)
    reason = serializers.CharField(allow_null=True)


@extend_schema(
    tags=['local'], summary='Орієнтовна вартість пригону схожого авто',
    description='Лише для активного оголошення. Ціна аналога - з адмінки; немає її або ставок - `estimate: null` '
                'і `reason` (no_analog, insufficient_data, no_rates). Завжди `is_estimate: true`.',
    responses={200: _ImportEstimateSerializer},
)
class ListingImportEstimateView(APIView):
    """4.12: the landed cost of a similar car, to compare with the price of the ad."""
    permission_classes = [permissions.AllowAny]
    throttle_classes = [FailOpenScopedRateThrottle]
    throttle_scope = 'import_estimate'

    def get(self, request, pk):
        if not module_enabled('buy_vs_import'):
            raise Http404
        listing = get_object_or_404(LocalListing, pk=pk, status=LocalListing.Status.ACTIVE)
        return Response(listing_import_estimate(listing))


def _public_review_text(text: str) -> str:
    """Текст отзыва публичен с 8.6, но не модерируется: с контактами (телефон, email, ссылка) не показываем."""
    from .antispam import detect_contacts
    return '' if detect_contacts(text or '') else (text or '')


def seller_reviews(user):
    from deals.models import Review

    return Review.objects.filter(target=user).select_related('author').order_by('-created_at')


def seller_reputation(user, reviews) -> dict:
    """Deals, rating and latest reviews, shown on the seller page and on the dealer page."""
    from deals.models import Deal

    avg = reviews.aggregate(avg=Avg('rating'))['avg']
    return {
        'deal_count': Deal.objects.filter(seller=user, status=Deal.Status.CONFIRMED).count(),
        'avg_rating': round(avg, 2) if avg is not None else None,
        'reviews': [
            {'rating': r.rating, 'text': _public_review_text(r.text), 'created_at': r.created_at,
             'author_name': public_display_name(r.author)}
            for r in reviews[:SELLER_REVIEWS_LIMIT]
        ],
    }


@extend_schema(tags=['local'], summary='Публічна сторінка продавця', responses=None)
class SellerPublicView(APIView):
    """GET /api/v1/local/sellers/<id>/ - имя (public_display_name), «на сайті з», дилер, счётчики, отзывы, объявления.

    404: нет такого, неактивный/удалённый пользователь, нет ни одного активного объявления и отзыва.
    Email, телефон и фамилия целиком не отдаются.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request, pk):
        from .serializers import member_since

        # Один и тот же 404 для всех причин (нет, неактивен, удалён, без публичных данных): перебором id
        # нельзя узнать, какие аккаунты живые (ревью 8.6).
        user = (
            get_user_model().objects.filter(pk=pk, is_active=True, deleted_at__isnull=True)
            .select_related('dealer_page').first()
        )
        if user is None:
            raise NotFound()
        listings = base_queryset().filter(owner=user, status=LocalListing.Status.ACTIVE).order_by('-created_at')
        reviews = seller_reviews(user)
        if not listings.exists() and not reviews.exists():
            raise NotFound()
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(listings, request, view=self)
        return Response({
            'id': user.pk,
            'display_name': public_display_name(user),
            'member_since': member_since(user),
            'is_verified_dealer': bool(user.is_verified_dealer),
            'dealer_page_slug': public_slug(user),
            'accepts_messages': seller_page_accepts(user),
            'active_listings_count': listings.count(),
            **seller_reputation(user, reviews),
            'listings': paginator.get_paginated_response(
                LocalListingListSerializer(page, many=True, context={'request': request}).data,
            ).data,
        })


# ─── Тарифи просування ────────────────────────────────────────────────────────

PROMOTE_ONLY_ACTIVE = {'detail': 'Просування доступне лише для активних оголошень'}

@extend_schema(tags=['local'], summary='Тарифи просування оголошень')
class PromotionTariffListView(generics.ListAPIView):
    serializer_class = PromotionTariffSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def get_queryset(self):
        return PromotionTariff.objects.on_sale()


@extend_schema(
    tags=['local'],
    summary='Замовити просування оголошення (LiqPay SANDBOX)',
    description=(
        'Тільки власник оголошення (чуже - 404). ТОП/підняття - лише для активних (400 інакше); платного продовження немає. Body: `{"tariff": "<code>"}`. '
        'Повертає LiqPay checkout_url і form_data. '
        'Оплата в ТЕСТОВОМУ режимі (LIQPAY_SANDBOX=true).'
    ),
)
class LocalListingPromoteView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        if not payments_enabled():  # 6.7: платные услуги закрыты, платёж не создаётся
            raise Http404
        # Чужое и несуществующее объявление неразличимы (404): не раскрываем существование.
        listing = get_object_or_404(LocalListing, pk=pk, owner=request.user)

        tariff_code = request.data.get('tariff')
        if not tariff_code:
            return Response({'detail': "Поле tariff обов'язкове."}, status=status.HTTP_400_BAD_REQUEST)

        tariff = get_object_or_404(PromotionTariff.objects.on_sale(), code=tariff_code)
        if tariff.type == PromotionTariff.TariffType.RENEW:
            raise Http404  # Q9: продление бесплатное; платного тарифа нет, даже если его включили в админке

        # 05-Q5 / B10: TOP и BUMP - только для опубликованного; Payment не создаётся для pending/hidden/sold/... .
        # Платного продления нет (Q9): тариф RENEW деактивирован миграцией, выше он даёт 404.
        expired = listing.expires_at is not None and listing.expires_at <= timezone.now()
        if listing.status != LocalListing.Status.ACTIVE or expired:
            return Response(PROMOTE_ONLY_ACTIVE, status=status.HTTP_400_BAD_REQUEST)

        from payments.providers import get_payment_provider, unavailable_response
        from payments.services import (
            PRICES_NOT_CONFIRMED_DETAIL,
            PricesNotConfirmed,
            PromotionNotAvailable,
            ensure_tariff_payable,
            start_promotion_checkout,
        )

        if not get_payment_provider().is_configured():
            return unavailable_response()
        try:
            ensure_tariff_payable(tariff)  # N-20a: live payment only on owner-confirmed prices
        except PricesNotConfirmed:
            return Response({'detail': PRICES_NOT_CONFIRMED_DETAIL}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        try:
            payment, checkout = start_promotion_checkout(request.user, listing, tariff)
        except PromotionNotAvailable:
            return Response(PROMOTE_ONLY_ACTIVE, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                'payment_id': payment.pk,
                'order_id': payment.order_id,
                'tariff': tariff_code,
                'amount': str(payment.amount),
                'currency': payment.currency,
                **checkout,
            },
            status=status.HTTP_201_CREATED,
        )


# ─── Продление и опрос «Де продали?» (4.3a) ───────────────────────────────────

@extend_schema(
    tags=['local'],
    summary='Безкоштовно продовжити оголошення',
    description=(
        'Тільки власник (чуже - 404). Дозволено для завершених (`expired`, «Відновити») та для активних/прихованих, '
        'у яких до кінця строку не більше порога нагадування. Ліміт - `LISTING_FREE_RENEWALS` (0 = без ліміту): '
        'вичерпано - 400. Заблоковане модератором - 403. Завершене знову займає місце в ліміті активних (немає '
        'місця - 400), а якщо його VIN уже є в іншому активному оголошенні, повертається на модерацію (`pending`).'
    ),
    request=None,
    responses=LocalListingOwnerSerializer,
)
class LocalListingRenewView(APIView):
    permission_classes = [permissions.IsAuthenticated, CanPostLocalListing]

    def post(self, request, pk):
        # чужое, несуществующее и мягко удалённое неразличимы (404)
        listing = get_object_or_404(base_queryset(), pk=pk, owner=request.user)
        try:
            renew_listing_free(listing, actor=request.user)
        except ListingActionError as exc:
            return Response({'detail': exc.detail}, status=exc.status_code)
        listing = get_object_or_404(base_queryset(), pk=pk)
        return Response(LocalListingOwnerSerializer(listing, context={'request': request}).data)


@extend_schema(tags=['local'], summary='Варіанти опитування «Де продали?»')
class SoldWhereOptionListView(generics.ListAPIView):
    serializer_class = SoldWhereOptionSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def get_queryset(self):
        return SoldWhereOption.objects.filter(is_active=True).order_by('sort_order', 'pk')
