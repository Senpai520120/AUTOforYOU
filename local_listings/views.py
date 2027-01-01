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
from users.display import public_avatar_url, public_display_name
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
from .seller_stats import build_report, seller_reputation, seller_reviews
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
    The seller's rating and the number of confirmed deals — in one query.

    Before, the serializer counted this separately for each listing: a catalog of 20
    items made 23 queries, 20 of them identical COUNTs over deals_deal. In the cabinet
    it was worse — LocalListingOwnerSerializer adds the average rating and the
    deal counter too, i.e. three queries per item.

    Subqueries, not a Count over the reverse relation: the deals of the listing's
    owner must be counted, not those of the listing itself.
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
    # 8.6: the number of the seller's active listings — as a subquery, without N+1
    active_count = (
        published_ads()
        .filter(owner=OuterRef('owner'))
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
    """
    The base selection; soft-deleted ones (05-S5) are excluded, except for a moderator's query
    (include_deleted).
"""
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
        summary='Cars in Ukraine — list of active listings',
        parameters=[
            OpenApiParameter('make_id', OpenApiTypes.STR,
                             description='Makes from the directory (/local/makes/): a number or several separated by commas'),
            OpenApiParameter('model_id', OpenApiTypes.INT, description='Model from the directory'),
            OpenApiParameter('make', OpenApiTypes.STR, description='Make as text or a synonym (old links)'),
            OpenApiParameter('model', OpenApiTypes.STR),
            OpenApiParameter('year_min', OpenApiTypes.INT),
            OpenApiParameter('year_max', OpenApiTypes.INT),
            OpenApiParameter('price_min', OpenApiTypes.NUMBER,
                             description='Minimum price in the currency of price_currency'),
            OpenApiParameter('price_max', OpenApiTypes.NUMBER,
                             description='Maximum price in the currency of price_currency'),
            OpenApiParameter('price_currency', OpenApiTypes.STR, enum=['UAH', 'USD', 'EUR'],
                             description='Currency of price_min/price_max (UAH by default); '
                                         'prices are compared in hryvnias at the latest rate'),
            OpenApiParameter('fuel_type', OpenApiTypes.STR, enum=LocalListing.FuelType.values),
            OpenApiParameter('transmission', OpenApiTypes.STR, enum=LocalListing.Transmission.values),
            OpenApiParameter('body_type', OpenApiTypes.STR, enum=LocalListing.BodyType.values),
            OpenApiParameter('region', OpenApiTypes.INT),
            OpenApiParameter('city', OpenApiTypes.INT),
            OpenApiParameter('mileage_max', OpenApiTypes.INT),
            OpenApiParameter('engine_cc_min', OpenApiTypes.INT, description="Engine volume from, cc"),
            OpenApiParameter('engine_cc_max', OpenApiTypes.INT, description="Engine volume to, cc"),
            OpenApiParameter('with_photos', OpenApiTypes.STR, enum=['true']),
            OpenApiParameter('seller_type', OpenApiTypes.STR, enum=LocalListing.SellerType.values),
            OpenApiParameter('drive_type', OpenApiTypes.STR, enum=LocalListing.DriveType.values),
            OpenApiParameter('color', OpenApiTypes.STR, enum=LocalListing.Color.values),
            OpenApiParameter('customs_cleared', OpenApiTypes.STR, enum=['true', 'false']),
            OpenApiParameter('accident', OpenApiTypes.STR, enum=['true', 'false']),
            OpenApiParameter('doors', OpenApiTypes.INT, enum=DOOR_COUNTS),
            OpenApiParameter('import_origin', OpenApiTypes.STR, enum=ImportOrigin.values),
            OpenApiParameter('imported_from_usa', OpenApiTypes.STR, enum=['true', 'false'],
                             description='Old parameter: same as import_origin=usa'),
            OpenApiParameter('was_taxi', OpenApiTypes.STR, enum=['true', 'false']),
            OpenApiParameter('exchange', OpenApiTypes.STR, enum=['true', 'false']),
            OpenApiParameter('engine_power_min', OpenApiTypes.INT, description='Power from, hp'),
            OpenApiParameter('engine_power_max', OpenApiTypes.INT, description='Power to, hp'),
            OpenApiParameter('search', OpenApiTypes.STR),
            OpenApiParameter('ids', OpenApiTypes.STR,
                             description='Only these listings: numbers separated by commas, the first 12 are taken into account'),
            OpenApiParameter('ordering', OpenApiTypes.STR, enum=list(CATALOG_ORDERINGS),
                             description='-created_at (default) | created_at | price | -price | year | -year '
                                         '| mileage_km | -mileage_km'),
        ],
    ),
    post=extend_schema(
        tags=['local'],
        summary='Submit a local listing (authenticated)',
        description='A new listing gets the pending status and goes through moderation.',
    ),
)
class LocalListingListCreateView(generics.ListCreateAPIView):
    # rights by method in get_permissions: GET — AllowAny, POST — IsAuthenticated
    filter_backends = [LocalListingFilter]
    # 8.5: the common anon/user + submission limit (hour and day), applies only to POST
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
    get=extend_schema(tags=['local'], summary='Details of a local listing'),
    patch=extend_schema(tags=['local'], summary='Edit your listing'),
    delete=extend_schema(tags=['local'], summary='Delete your listing'),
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
        Non-ACTIVE listings are seen only by the owner and staff.

        Before, there was no filter at all: pending, rejected and hidden were served
        to anonymous users by direct link with HTTP 200. Because of this the admin action
        hide_listing (reports/admin.py) effectively hid nothing.

        The owner needs their own listings in any status — otherwise they could not
        edit what moderation rejected.
        """
        user = self.request.user
        # sold is public («Продано» page, F6); blocked/deleted/pending etc. — only to the owner, and deleted — only
        # to staff
        public = Q(status=LocalListing.Status.SOLD) | Q(pk__in=published_ads().values('pk'))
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
        # 05-S5: DELETE is a soft deletion; deals, reviews, complaints, dialogs and payments stay
        soft_delete_listing(instance, actor=self.request.user)


# 9.12: statuses shown in the cabinet under «Архів» (archive); the rest is the current list.
ARCHIVE_STATUSES = (LocalListing.Status.SOLD, LocalListing.Status.EXPIRED, LocalListing.Status.DELETED)

# 9.14: tabs of «Мої оголошення» (my listings). «current» is everything outside the archive; a blocked ad
# sits with the rejected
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
    summary='My listings (all statuses)',
    description='Returns all listings of the current authenticated user, including pending and rejected. '
                'Deleted ones are shown only in the archive section.',
    parameters=[OpenApiParameter('section', OpenApiTypes.STR, enum=list(MY_SECTIONS),
                                 description='Account tab. current - without sold and finished; rejected - '
                                             'rejected and blocked; archive - sold, finished and deleted. '
                                             'The response contains counts - number of listings per tab')],
)
class MyListingsView(generics.ListAPIView):
    serializer_class = LocalListingOwnerSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        section = self.request.query_params.get('section')
        if section is not None and section not in MY_SECTIONS:
            raise serializers.ValidationError({'section': f'Можливі значення: {", ".join(MY_SECTIONS)}.'})
        # deleted are not shown anywhere except the owner's archive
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
    summary='My listing (for editing)',
    description='The listing of the owner in any status, together with the phone (10-Q1). '
                'For others - 404, for anonymous - 401. A moderator sees any.',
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
    summary='Statistics of my listing',
    description='Views, phone reveals, new dialogs and favorites additions by day (Kyiv). '
                'Who viewed is not reported. For others - 404, for anonymous - 401.',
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
    min_photos = serializers.IntegerField()
    mileage_max = serializers.IntegerField()
    sale_notice = serializers.CharField(allow_blank=True)
    description_max = serializers.IntegerField()
    posting_open = serializers.BooleanField()
    city_search_min_chars = serializers.IntegerField()
    city_search_limit = serializers.IntegerField()


@extend_schema(
    tags=['local'],
    summary='Listing form limits',
    description='Photo and listing limits from server settings (the frontend does not hardcode them). '
                'posting_open - whether the current user can submit listings '
                '(C2C_PUBLIC_POSTING_ENABLED flag or staff).',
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
            # 8.2: locality search limits — the front end does not hard-code them.
            'city_search_min_chars': int(settings.CITY_SEARCH_MIN_CHARS),
            'city_search_limit': int(settings.CITY_SEARCH_LIMIT),
        })


@extend_schema_view(
    get=extend_schema(
        tags=['local'],
        summary='VIN auto-fill (NHTSA vPIC)',
        description='Free, no key. Returns make/model/year/engine_cc/fuel_type from cache or NHTSA; '
                    'make_id/model_id - if the make and model are found in the directory.',
    ),
)
class VinPrefillView(APIView):
    permission_classes = [permissions.AllowAny]
    # The same limit as /vehicles/<vin>/decode/: both call NHTSA.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'expensive'

    def get(self, request, vin: str):
        # The submission form helper: while submission is closed (6.7), it is unavailable (an anonymous user in open
        # mode — as before).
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


@extend_schema(tags=['local'], summary='Makes from the directory')
class MakeListView(CatalogListView):
    serializer_class = VehicleMakeSerializer
    queryset = VehicleMake.objects.filter(is_active=True).prefetch_related('aliases')


@extend_schema(tags=['local'], summary='Models of a make')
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
        tags=['local'], summary='Page of a make, a model or a make in a city: numbers and neighboring pages',
        description='make and model - slug or another spelling from the directory; region and city - slug of the region '
                    'and locality. The response has canonical slugs. 404 - no such make, model or locality.',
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
        tags=['local'], summary='Catalog pages that have enough listings for indexing (sitemap)',
        responses=HubListSerializer,
    )
    def get(self, request):
        return self.cached_response(HubListSerializer({'results': indexable_hubs()}).data)


@extend_schema(tags=['local'], summary='List of Ukrainian regions')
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
    tags=['local'], summary='Locality search',
    parameters=[
        OpenApiParameter('q', OpenApiTypes.STR, description='Part of the name (not shorter than CITY_SEARCH_MIN_CHARS)'),
        OpenApiParameter('region', OpenApiTypes.INT, required=False),
        OpenApiParameter('limit', OpenApiTypes.INT, required=False),
    ],
)
class CitySearchView(generics.ListAPIView):
    """GET /api/v1/local/cities/?q=&region=&limit= — autocomplete of a locality (8.2)."""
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


@extend_schema(tags=['local'], summary='Cities by region',
               parameters=[OpenApiParameter('q', OpenApiTypes.STR, required=False)])
class CityListView(PageDataMixin, generics.ListAPIView):
    """Without q — only the major cities of the region (quick list); with q — a search within the region (8.2)."""
    serializer_class = CitySerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def get_queryset(self):
        region_id = self.kwargs.get('region_id')
        q = self.request.query_params.get('q', '')
        if q:
            return search_cities(q, region_id=region_id)
        return City.objects.filter(region_id=region_id, is_major=True, is_active=True).select_related('region')


# ─── Listing photos ──────────────────────────────────────────────────────────

@extend_schema(
    tags=['local'],
    summary='Upload photos to a listing (multipart)',
    description='Upload one or several photos. The first photo becomes the main one if there is no main one yet.',
)
class LocalListingImageUploadView(APIView):
    permission_classes = [permissions.IsAuthenticated, CanPostLocalListing]
    parser_classes = [MultiPartParser, FormParser]
    # Each request decodes and re-saves the images (task 1.10): a separate limit.
    throttle_classes = [UserRateThrottle, ListingPhotoThrottle]
    throttle_scope = 'uploads'

    def post(self, request, pk):
        listing = listing_for_photos(pk, request.user)

        files = request.FILES.getlist('images')
        if not files:
            return Response({'detail': 'Файли не передані (поле: images).'}, status=status.HTTP_400_BAD_REQUEST)
        # Cheap refusal before decoding; the authoritative check is repeated in add_photos under the row lock.
        check_photo_limit(listing.images.count(), len(files))

        # All files are checked first: all or nothing.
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
    summary='Delete or make main a listing photo',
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
        # 8.4: do not drop the number of photos below the minimum (the main one can be replaced by uploading a new
        # one first).
        need = min_photos()
        if need and listing.images.count() - 1 < need:
            return Response(
                {'detail': f'Не можна видалити: потрібно щонайменше {need} фото.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        was_primary = img.is_primary
        img.delete()
        # if the main one was deleted — make the next one the main one
        if was_primary:
            arrange_photos(list(listing.images.all()))
        remoderate_photos(listing, request.user)  # B2: deleting a photo also changes what is published
        return Response(status=status.HTTP_204_NO_CONTENT)

    @transaction.atomic
    def patch(self, request, pk, img_id):
        """Make the photo the main one (is_primary=true). Clears the flag on the others."""
        listing, img = self._get(pk, img_id, request.user)
        if not img.is_primary:  # changing the main photo = changing the showcase (B2)
            arrange_photos([img, *(other for other in listing.images.all() if other.pk != img.pk)])
            remoderate_photos(listing, request.user)
        return Response(LocalListingImageSerializer(img).data)


@extend_schema(
    tags=['local'], summary='Change the order of listing photos',
    description='Full list of listing photo ids in the new order. The first photo becomes the main one.',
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
    tags=['local'], summary='Rotate the photo 90° clockwise',
    request=None, responses=LocalListingImageSerializer,
)
class LocalListingImageRotateView(APIView):
    permission_classes = [permissions.IsAuthenticated, CanPostLocalListing]
    # The picture is decoded and saved again: the same limit as an upload.
    throttle_classes = [UserRateThrottle, ListingPhotoThrottle]
    throttle_scope = 'uploads'

    def post(self, request, pk, img_id):
        return Response(LocalListingImageSerializer(rotate_photo(pk, request.user, img_id)).data)


# ─── Contact (phone protection) ──────────────────────────────────────────────

class _ContactPhoneSerializer(serializers.Serializer):
    contact_phone = serializers.CharField(allow_null=True)


class _GuestContactSerializer(serializers.Serializer):
    captcha_token = serializers.CharField(required=False, allow_blank=True)
    website = serializers.CharField(required=False, allow_blank=True)


class LocalListingContactView(APIView):
    """Seller's phone (4.5a, F3.2, 05-S6).

    GET — for authenticated users: limits ``contact`` (hour) and ``contact_daily`` (day).
    POST — for a guest after the captcha: the order of checks throttle → honeypot → captcha → active → log
    and number;
    any refusal before the last step reveals no number and writes no log.
    The number is returned only for an active listing (otherwise 404, without a record). Each view — in
    ``ContactView``.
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
        # Guest: the common anon limit (key — HMAC IP) against captcha brute force; the daily view limit is in post().
        return [GuestAnonThrottle()]

    def check_throttles(self, request):
        enforce_throttles(self.get_throttles(), request, self)

    def _active_listing(self, pk):
        # ACTIVE only: pending/sold/hidden/expired/rejected — 404 (the phone is not returned before moderation).
        return get_object_or_404(published_ads(), pk=pk)

    def _reveal(self, listing, **who):
        record_contact_view(listing, **who)
        phone = effective_contact_phone(listing)  # 10.23: only the owner's confirmed number
        if phone:
            record_metric(MetricKey.PHONE_VIEW)
        return Response({'contact_phone': phone or None})

    @extend_schema(tags=['local'], summary='Phone of the seller (for authenticated users)', responses=_ContactPhoneSerializer)
    def get(self, request, pk):
        return self._reveal(self._active_listing(pk), user=request.user)

    @extend_schema(tags=['local'], summary='Seller phone for a guest after captcha', request=_GuestContactSerializer,
                   responses=_ContactPhoneSerializer)
    def post(self, request, pk):
        if request.user.is_authenticated:
            return self.get(request, pk)
        if not settings.PHONE_LOG_IP_SALT:
            # Without the salt neither the guest's limit nor the log can be computed: viewing is closed, the number is
            # not returned.
            return Response(
                {'detail': 'Показ телефону гостям тимчасово недоступний. Увійдіть, щоб побачити номер.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if isinstance(get_captcha_verifier(), DisabledVerifier):
            # CAPTCHA_PROVIDER=off: we do not return the number to a guest without a check (review 4.5a).
            return Response(
                {'detail': 'Показ телефону гостям тимчасово недоступний. Увійдіть, щоб побачити номер.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        throttle = GuestContactThrottle()
        if not throttle.allow_request(request, self):  # the slot is taken atomically
            raise throttled_error(throttle)
        try:
            require_captcha(request, request.data, point='guest_phone')
            listing = self._active_listing(pk)
        except Exception:
            throttle.release()  # the view did not happen — the slot is returned
            raise
        return self._reveal(listing, ip_hash=ip_hash(throttle.get_ident(request)))


@extend_schema(
    tags=['local'], summary='Count a view of the listing', request=None,
    responses={204: None},
    description='Always 204: whether the view was counted is not reported.',
)
class ListingViewEvent(APIView):
    """8.8: called by the listing page after it is mounted, so server rendering is not a view."""
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'listing_view'

    def post(self, request, pk):
        listing = published_ads().filter(pk=pk).only('pk', 'owner_id').first()
        if listing and is_countable_view(request, listing):
            record_listing_event(listing.pk, 'view')
        return Response(status=status.HTTP_204_NO_CONTENT)


# ─── Seller page (8.6, D3.1/J2.1) ────────────────────────────────────────────



class _ImportEstimateSerializer(serializers.Serializer):
    estimate = serializers.DictField(allow_null=True)
    reason = serializers.CharField(allow_null=True)


@extend_schema(
    tags=['local'], summary='Approximate import cost of a similar car',
    description='Only for an active listing. The analog price comes from the admin; if it is missing or there are no rates - '
                '`estimate: null` and `reason` (no_analog, insufficient_data, no_rates). '
                'Always `is_estimate: true`.',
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
        listing = get_object_or_404(published_ads(), pk=pk)
        return Response(listing_import_estimate(listing))


@extend_schema(tags=['local'], summary='Public seller page', responses=None)
class SellerPublicView(APIView):
    """GET /api/v1/local/sellers/<id>/ — name (public_display_name), «на сайті з» (on the site since), dealer,
counters, reviews, listings.

    404: no such user, an inactive/deleted user, no active listing and no review.
    Email, phone and the full surname are not returned.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request, pk):
        from .serializers import member_since

        # The same 404 for all reasons (absent, inactive, deleted, without public data): by enumerating ids
        # one cannot tell which accounts are alive (review 8.6).
        user = (
            get_user_model().objects.filter(pk=pk, is_active=True, deleted_at__isnull=True)
            .select_related('dealer_page').first()
        )
        if user is None:
            raise NotFound()
        listings = published_ads(base_queryset()).filter(owner=user).order_by('-created_at')
        reviews = seller_reviews(user)
        if not listings.exists() and not reviews.exists():
            raise NotFound()
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(listings, request, view=self)
        return Response({
            'id': user.pk,
            'display_name': public_display_name(user),
            'avatar_url': public_avatar_url(user, request),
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


# ─── Promotion tariffs ───────────────────────────────────────────────────────

PROMOTE_ONLY_ACTIVE = {'detail': 'Просування доступне лише для активних оголошень'}

@extend_schema(tags=['local'], summary='Listing promotion tariffs')
class PromotionTariffListView(generics.ListAPIView):
    serializer_class = PromotionTariffSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def get_queryset(self):
        return PromotionTariff.objects.on_sale()


@extend_schema(
    tags=['local'],
    summary='Order promotion of a listing (LiqPay SANDBOX)',
    description=(
        'Only the listing owner (others get 404). TOP/boost - only for active listings (otherwise 400); '
        'there is no paid extension. Body: `{"tariff": "<code>"}`. '
        'Returns LiqPay checkout_url and form_data. '
        'Payment in TEST mode (LIQPAY_SANDBOX=true).'
    ),
)
class LocalListingPromoteView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        if not payments_enabled():  # 6.7: paid services are closed, no payment is created
            raise Http404
        # A foreign and a non-existent listing look the same (404): we do not reveal existence.
        listing = get_object_or_404(LocalListing, pk=pk, owner=request.user)

        tariff_code = request.data.get('tariff') if isinstance(request.data, dict) else None
        if not tariff_code:
            return Response({'detail': "Поле tariff обов'язкове."}, status=status.HTTP_400_BAD_REQUEST)

        tariff = get_object_or_404(PromotionTariff.objects.on_sale(), code=tariff_code)
        if tariff.type == PromotionTariff.TariffType.RENEW:
            raise Http404  # Q9: renewal is free; there is no paid tariff, even if it was enabled in the admin

        # 05-Q5 / B10: TOP and BUMP — only for published listings; no Payment is created for pending/hidden/sold/... .
        # There is no paid renewal (Q9): the RENEW tariff is deactivated by a migration, above it gives 404.
        expired = listing.expires_at is not None and listing.expires_at <= timezone.now()
        if listing.status != LocalListing.Status.ACTIVE or expired:
            return Response(PROMOTE_ONLY_ACTIVE, status=status.HTTP_400_BAD_REQUEST)

        from payments.providers import get_payment_provider, unavailable_response
        from payments.services import (
            PAYMENT_HELD_DETAIL,
            PRICES_NOT_CONFIRMED_DETAIL,
            PaymentHeld,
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
        except PaymentHeld:
            return Response({'detail': PAYMENT_HELD_DETAIL}, status=status.HTTP_409_CONFLICT)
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


# ─── Renewal and the «Де продали?» poll (4.3a) ───────────────────────────────

@extend_schema(
    tags=['local'],
    summary='Renew the listing for free',
    description=(
        'Only the owner (others get 404). Allowed for finished (`expired`, «Відновити») and for active/hidden '
        'ones whose remaining term is within the reminder threshold. '
        'Limit - `LISTING_FREE_RENEWALS` (0 = no limit): used up - 400. Blocked by a moderator - 403. '
        'A finished listing takes a slot in the active limit again (no slot - 400), '
        'and if its VIN is already in another active listing, it returns to moderation (`pending`).'
    ),
    request=None,
    responses=LocalListingOwnerSerializer,
)
class LocalListingRenewView(APIView):
    permission_classes = [permissions.IsAuthenticated, CanPostLocalListing]

    def post(self, request, pk):
        # a foreign, non-existent and soft-deleted one look the same (404)
        listing = get_object_or_404(base_queryset(), pk=pk, owner=request.user)
        try:
            renew_listing_free(listing, actor=request.user)
        except ListingActionError as exc:
            return Response({'detail': exc.detail}, status=exc.status_code)
        listing = get_object_or_404(base_queryset(), pk=pk)
        return Response(LocalListingOwnerSerializer(listing, context={'request': request}).data)


@extend_schema(tags=['local'], summary='Options for the «Де продали?» poll')
class SoldWhereOptionListView(generics.ListAPIView):
    serializer_class = SoldWhereOptionSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def get_queryset(self):
        return SoldWhereOption.objects.filter(is_active=True).order_by('sort_order', 'pk')
