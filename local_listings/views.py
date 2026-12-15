import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import (
    Avg,
    Count,
    FloatField,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Value,
)
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics, permissions, serializers, status
from rest_framework.exceptions import NotAuthenticated, NotFound, PermissionDenied, Throttled
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from core.c2c import payments_enabled
from core.throttles import InternalSsrAnonRateThrottle, InternalSsrUserRateThrottle
from core.uploads import (
    ImageUploadError,
    allowed_formats,
    make_thumbnail,
    max_bytes_from_setting,
    sanitize_image,
)
from integrations.captcha import DisabledVerifier, get_captcha_verifier, require_captcha
from integrations.services import decode_vin
from integrations.validators import normalize_vin
from metrics.models import MetricKey
from metrics.services import record_metric
from users.display import public_display_name
from users.permissions import IsEmailVerified

from .filters import LocalListingFilter, price_rates_date
from .models import City, LocalListing, LocalListingImage, PromotionTariff, Region, SoldWhereOption
from .permissions import POSTING_CLOSED_DETAIL, CanPostLocalListing, PhoneVerifiedForPosting, posting_allowed
from .phone import effective_contact_phone
from .serializers import (
    CATALOG_ORDERINGS,
    CitySearchSerializer,
    CitySerializer,
    LocalListingCreateSerializer,
    LocalListingDetailSerializer,
    LocalListingImageSerializer,
    LocalListingListSerializer,
    LocalListingOwnerSerializer,
    LocalListingUpdateSerializer,
    PromotionTariffSerializer,
    RegionSerializer,
    SoldWhereOptionSerializer,
)
from .services import (
    BLOCKED_BY_MODERATOR_TEXT,
    ListingActionError,
    min_photos,
    record_contact_view,
    renew_listing_free,
    send_back_to_moderation,
    soft_delete_listing,
)
from .throttles import (
    ContactDailyThrottle,
    GuestAnonThrottle,
    GuestContactThrottle,
    ListingCreateDailyThrottle,
    ListingCreateThrottle,
    ip_hash,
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


def _base_queryset(include_deleted=False):
    """Базовая выборка; мягко удалённые (05-S5) исключены, кроме запроса модератора (include_deleted)."""
    qs = LocalListing.objects if include_deleted else LocalListing.objects.exclude(status=LocalListing.Status.DELETED)
    return (
        qs
        .select_related('owner', 'region', 'city')
        .prefetch_related('images')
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
            OpenApiParameter('make', OpenApiTypes.STR),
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
            OpenApiParameter('search', OpenApiTypes.STR),
            OpenApiParameter('ordering', OpenApiTypes.STR, enum=list(CATALOG_ORDERINGS),
                             description='-created_at (за замовчуванням) | created_at | price | -price'),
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
    throttle_classes = [
        InternalSsrAnonRateThrottle, InternalSsrUserRateThrottle, ListingCreateThrottle, ListingCreateDailyThrottle,
    ]

    def check_throttles(self, request):
        for throttle in self.get_throttles():
            if not throttle.allow_request(request, self):
                raise _throttled(throttle)

    def get_permissions(self):
        if self.request.method == 'POST':
            return [permissions.IsAuthenticated(), CanPostLocalListing(), IsEmailVerified(), PhoneVerifiedForPosting()]
        return [permissions.AllowAny()]

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return LocalListingCreateSerializer
        return LocalListingListSerializer

    def get_queryset(self):
        # 05-Q13: срок мог выйти до ночного expire_listings; без срока (staff-вставка) остаётся в каталоге
        return _base_queryset().filter(status=LocalListing.Status.ACTIVE).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()),
        )

    def get_paginated_response(self, data):
        response = super().get_paginated_response(data)
        # 4.4 (05-Q3): date of the exchange rate used for price filter/sorting, for "at NBU rate of <date>" in the UI
        rates_date = price_rates_date()
        response.data['price_currency_rates_date'] = rates_date.isoformat() if rates_date else None
        return response

    def perform_create(self, serializer):
        serializer.save()
        record_metric(MetricKey.LISTING_SUBMITTED)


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
        list(LocalListing.objects.select_for_update().filter(pk=kwargs['pk']).values_list('pk'))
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
            return _base_queryset().filter(public)
        if user.has_perm('local_listings.moderate_locallisting'):
            return _base_queryset(include_deleted=True)
        return _base_queryset().filter(public | Q(owner=user))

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
            if obj.status == LocalListing.Status.BLOCKED and not is_moderator:
                # G1.3: заблокированное модератором владелец не правит и не удаляет
                self.permission_denied(request, message=BLOCKED_BY_MODERATOR_TEXT, code=403)

    def perform_destroy(self, instance):
        # 05-S5: DELETE - мягкое удаление; сделки, отзывы, жалобы, диалоги и платежи остаются
        soft_delete_listing(instance)


@extend_schema(
    tags=['local'],
    summary='Мої оголошення (усі статуси)',
    description='Повертає всі оголошення поточного авторизованого користувача, включаючи pending та rejected.',
)
class MyListingsView(generics.ListAPIView):
    serializer_class = LocalListingOwnerSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return _base_queryset().filter(owner=self.request.user).order_by('-created_at')  # deleted не показываются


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
            return _base_queryset(include_deleted=True)
        return _base_queryset().filter(owner=user)


class LocalConfigSerializer(serializers.Serializer):
    max_photos = serializers.IntegerField()
    photo_max_size_mb = serializers.FloatField()
    allowed_types = serializers.ListField(child=serializers.CharField())
    max_active_listings = serializers.IntegerField()
    posting_open = serializers.BooleanField()


@extend_schema(
    tags=['local'],
    summary='Ліміти форми оголошення',
    description='Ліміти фото й оголошень з налаштувань сервера (фронт не хардкодить). posting_open - чи може '
                'поточний користувач подавати оголошення (флаг C2C_PUBLIC_POSTING_ENABLED або staff).',
    responses=LocalConfigSerializer,
)
class LocalConfigView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        max_bytes = max_bytes_from_setting('LOCAL_LISTING_PHOTO_MAX_SIZE_MB')
        return Response({
            'max_photos': int(settings.LOCAL_LISTING_MAX_PHOTOS),
            'photo_max_size_mb': round(max_bytes / (1024 * 1024), 2),
            'allowed_types': [f'image/{fmt.lower()}' for fmt in allowed_formats()],
            'max_active_listings': int(settings.LOCAL_LISTING_MAX_ACTIVE or 0),
            'min_photos': min_photos(),  # 8.4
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
        description='Безкоштовно, без ключа. Повертає make/model/year/engine_cc/fuel_type з кешу або NHTSA.',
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
        return Response(payload, status=http_status)


@extend_schema(tags=['local'], summary='Список областей України')
class RegionListView(generics.ListAPIView):
    queryset = Region.objects.all()
    serializer_class = RegionSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None


def search_cities(q: str, region_id=None, limit=None):
    """Поиск пункта (8.2): сначала начало слова, затем вхождение; внутри - крупные выше, потом по имени.

    Короче CITY_SEARCH_MIN_CHARS - пусто. Только is_active. Не больше CITY_SEARCH_LIMIT.
    """
    from django.db.models import Case, When

    from .places import normalize_place_name

    term = normalize_place_name(q)
    if len(term) < int(settings.CITY_SEARCH_MIN_CHARS):
        return City.objects.none()
    cap = int(settings.CITY_SEARCH_LIMIT)
    limit = cap if limit is None else max(1, min(int(limit), cap))
    qs = City.objects.filter(is_active=True, search_name__contains=term).select_related('region')
    if region_id is not None:
        qs = qs.filter(region_id=region_id)
    word_start = Q(search_name__startswith=term) | Q(search_name__contains=f' {term}') | Q(
        search_name__contains=f'-{term}')
    return qs.annotate(
        _rank=Case(When(word_start, then=Value(0)), default=Value(1), output_field=IntegerField()),
    ).order_by('_rank', '-is_major', 'name', 'pk')[:limit]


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
class CityListView(generics.ListAPIView):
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

def _get_owned_listing(pk, user, *, lock=False):
    """Listing the user may manage, or an error response. ``lock=True`` (inside a transaction) serializes photo writes."""
    is_moderator = user.has_perm('local_listings.moderate_locallisting')
    queryset = LocalListing.objects.all() if is_moderator else LocalListing.objects.exclude(
        status=LocalListing.Status.DELETED)
    if lock:
        queryset = queryset.select_for_update()
    listing = get_object_or_404(queryset, pk=pk)
    if listing.owner != user and not is_moderator:
        return None, Response({'detail': 'Тільки власник може керувати фото.'}, status=status.HTTP_403_FORBIDDEN)
    if listing.status == LocalListing.Status.BLOCKED and not is_moderator:
        return None, Response({'detail': BLOCKED_BY_MODERATOR_TEXT}, status=status.HTTP_403_FORBIDDEN)
    if listing.status == LocalListing.Status.SOLD and not is_moderator:
        # публичная страница «Продано»: фото не меняются (иначе подмена после одобрения)
        return None, Response({'detail': 'Фото проданого оголошення не змінюються.'}, status=status.HTTP_400_BAD_REQUEST)
    return listing, None


@extend_schema(
    tags=['local'],
    summary='Завантажити фото до оголошення (multipart)',
    description='Завантажити одне або кілька фото. Перше фото стає головним, якщо головного ще немає.',
)
class LocalListingImageUploadView(APIView):
    @staticmethod
    def _limit_error(listing, adding):
        max_photos = settings.LOCAL_LISTING_MAX_PHOTOS
        current_count = listing.images.count()
        if current_count + adding > max_photos:
            return Response(
                {'detail': f'Перевищено ліміт {max_photos} фото. Зараз: {current_count}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return None

    permission_classes = [permissions.IsAuthenticated, CanPostLocalListing]
    parser_classes = [MultiPartParser, FormParser]
    # Каждый запрос декодирует и пересохраняет картинки (задача 1.10): отдельный лимит.
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'uploads'

    def post(self, request, pk):
        listing, err = _get_owned_listing(pk, request.user)
        if err:
            return err

        files = request.FILES.getlist('images')
        if not files:
            return Response({'detail': 'Файли не передані (поле: images).'}, status=status.HTTP_400_BAD_REQUEST)

        max_bytes = max_bytes_from_setting('LOCAL_LISTING_PHOTO_MAX_SIZE_MB')

        # Cheap refusal before decoding; the authoritative check is repeated below under the row lock.
        err = self._limit_error(listing, len(files))
        if err:
            return err

        # Тип — по содержимому (content_type и расширение клиента игнорируются), EXIF снимается,
        # имя — uuid (задача 1.10). Сначала проверяются все файлы: всё или ничего.
        errors, cleaned = [], []
        # 8.4: ресайз и миниатюра готовятся для всех файлов до записи (всё или ничего).
        max_side = int(settings.LOCAL_LISTING_PHOTO_MAX_SIDE)
        thumb_side = int(settings.LOCAL_LISTING_THUMB_MAX_SIDE)
        for f in files:
            try:
                content = sanitize_image(f, max_bytes=max_bytes, max_side=max_side)
                cleaned.append((content, make_thumbnail(content, max_side=thumb_side)))
            except ImageUploadError as exc:
                errors.append(f'{(f.name or "файл")[:100]}: {exc}')
        if errors:
            return Response({'detail': errors}, status=status.HTTP_400_BAD_REQUEST)

        created = []
        try:
            with transaction.atomic():
                # 10.26: parallel uploads queue on the listing row, and everything checked before the slow image
                # processing (owner, status, limit) is checked again on fresh data.
                listing, err = _get_owned_listing(pk, request.user, lock=True)
                err = err or self._limit_error(listing, len(files))
                if err:
                    return err
                has_primary = listing.images.filter(is_primary=True).exists()
                for i, (content, thumb) in enumerate(cleaned):
                    is_primary = not has_primary and i == 0
                    img = LocalListingImage(listing=listing, image=content, thumbnail=thumb, is_primary=is_primary)
                    created.append(img)  # до save(): файл пишется в pre_save, строка может не записаться
                    img.save()
                    if is_primary:
                        has_primary = True
                send_back_to_moderation(listing)  # 05-S9/B2: новые фото в опубликованном - на повторную модерацию
        except Exception:
            # Строки откатились — файлы, уже записанные в хранилище, не должны остаться сиротами.
            for img in created:
                for f in (img.image, img.thumbnail):
                    if f and f._committed:
                        f.storage.delete(f.name)
            raise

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
        listing, err = _get_owned_listing(pk, user, lock=True)
        if err:
            return None, None, err
        img = get_object_or_404(LocalListingImage, pk=img_id, listing=listing)
        return listing, img, None

    @transaction.atomic
    def delete(self, request, pk, img_id):
        listing, img, err = self._get(pk, img_id, request.user)
        if err:
            return err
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
            remaining = LocalListingImage.objects.filter(listing_id=pk).order_by('created_at').first()
            if remaining:
                remaining.is_primary = True
                remaining.save(update_fields=['is_primary'])
        send_back_to_moderation(listing)  # B2: удаление фото тоже меняет опубликованное
        return Response(status=status.HTTP_204_NO_CONTENT)

    @transaction.atomic
    def patch(self, request, pk, img_id):
        """Призначити фото головним (is_primary=true). Знімає прапор з решти."""
        listing, img, err = self._get(pk, img_id, request.user)
        if err:
            return err
        if not img.is_primary:  # смена главного фото = изменение витрины (B2)
            LocalListingImage.objects.filter(listing=listing, is_primary=True).update(is_primary=False)
            img.is_primary = True
            img.save(update_fields=['is_primary'])
            send_back_to_moderation(listing)
        return Response(LocalListingImageSerializer(img).data)


# ─── Контакт (захист телефону) ───────────────────────────────────────────────

def _throttled(throttle):
    """429 с текстом лимита без английского «Expected available in…»; Retry-After остаётся."""
    message = getattr(throttle, 'message', None)
    if message is None:
        return Throttled(wait=throttle.wait())
    exc = Throttled(detail=message)
    wait = throttle.wait()
    exc.wait = None if wait is None else max(1, int(wait))
    return exc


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
        for throttle in self.get_throttles():
            if not throttle.allow_request(request, self):
                raise _throttled(throttle)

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
            raise _throttled(throttle)
        try:
            require_captcha(request, request.data, point='guest_phone')
            listing = self._active_listing(pk)
        except Exception:
            throttle.release()  # показу не було - слот повертається
            raise
        return self._reveal(listing, ip_hash=ip_hash(throttle.get_ident(request)))


# ─── Сторінка продавця (8.6, D3.1/J2.1) ──────────────────────────────────────

SELLER_REVIEWS_LIMIT = 10


def _public_review_text(text: str) -> str:
    """Текст отзыва публичен с 8.6, но не модерируется: с контактами (телефон, email, ссылка) не показываем."""
    from .antispam import detect_contacts
    return '' if detect_contacts(text or '') else (text or '')


@extend_schema(tags=['local'], summary='Публічна сторінка продавця', responses=None)
class SellerPublicView(APIView):
    """GET /api/v1/local/sellers/<id>/ - имя (public_display_name), «на сайті з», дилер, счётчики, отзывы, объявления.

    404: нет такого, неактивный/удалённый пользователь, нет ни одного активного объявления и отзыва.
    Email, телефон и фамилия целиком не отдаются.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request, pk):
        from deals.models import Deal, Review

        from .serializers import member_since

        # Один и тот же 404 для всех причин (нет, неактивен, удалён, без публичных данных): перебором id
        # нельзя узнать, какие аккаунты живые (ревью 8.6).
        user = get_user_model().objects.filter(pk=pk, is_active=True, deleted_at__isnull=True).first()
        if user is None:
            raise NotFound()
        listings = _base_queryset().filter(owner=user, status=LocalListing.Status.ACTIVE).order_by('-created_at')
        reviews = Review.objects.filter(target=user).select_related('author').order_by('-created_at')
        if not listings.exists() and not reviews.exists():
            raise NotFound()
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(listings, request, view=self)
        avg = reviews.aggregate(avg=Avg('rating'))['avg']
        return Response({
            'id': user.pk,
            'display_name': public_display_name(user),
            'member_since': member_since(user),
            'is_verified_dealer': bool(user.is_verified_dealer),
            'active_listings_count': listings.count(),
            'deal_count': Deal.objects.filter(seller=user, status=Deal.Status.CONFIRMED).count(),
            'avg_rating': round(avg, 2) if avg is not None else None,
            'reviews': [
                {'rating': r.rating, 'text': _public_review_text(r.text), 'created_at': r.created_at,
                 'author_name': public_display_name(r.author)}
                for r in reviews[:SELLER_REVIEWS_LIMIT]
            ],
            'listings': paginator.get_paginated_response(
                LocalListingListSerializer(page, many=True, context={'request': request}).data,
            ).data,
        })


# ─── Тарифи просування ────────────────────────────────────────────────────────

@extend_schema(tags=['local'], summary='Тарифи просування оголошень')
class PromotionTariffListView(generics.ListAPIView):
    serializer_class = PromotionTariffSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def get_queryset(self):
        return PromotionTariff.objects.filter(active=True)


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

        tariff = get_object_or_404(PromotionTariff, code=tariff_code, active=True)
        if tariff.type == PromotionTariff.TariffType.RENEW:
            raise Http404  # Q9: продление бесплатное; платного тарифа нет, даже если его включили в админке

        # 05-Q5 / B10: TOP и BUMP - только для опубликованного; Payment не создаётся для pending/hidden/sold/... .
        # Платного продления нет (Q9): тариф RENEW деактивирован миграцией, выше он даёт 404.
        expired = listing.expires_at is not None and listing.expires_at <= timezone.now()
        if listing.status != LocalListing.Status.ACTIVE or expired:
            return Response(
                {'detail': 'Просування доступне лише для активних оголошень'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        order_id = f'promo-{listing.pk}-{tariff.code}-{uuid.uuid4().hex[:8]}'
        description = f'{tariff.name}: {listing.make} {listing.model} {listing.year}'

        from payments.models import Payment
        from payments.providers import get_payment_provider, unavailable_response
        from payments.services import (
            PRICES_NOT_CONFIRMED_DETAIL,
            PricesNotConfirmed,
            build_liqpay_urls,
            ensure_tariff_payable,
        )

        provider = get_payment_provider()
        if not provider.is_configured():
            return unavailable_response()
        try:
            ensure_tariff_payable(tariff)  # N-20a: live payment only on owner-confirmed prices
        except PricesNotConfirmed:
            return Response({'detail': PRICES_NOT_CONFIRMED_DETAIL}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        payment = Payment.objects.create(
            user=request.user,
            local_listing=listing,
            tariff=tariff,
            order_id=order_id,
            amount=tariff.price,
            currency=tariff.currency,
            description=description,
            purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE,
        )

        checkout = provider.create_checkout(
            order_id=order_id,
            amount=str(tariff.price),
            currency=tariff.currency,
            description=description,
            **build_liqpay_urls(order_id),  # F5: server_url/result_url только из SITE_URL
        )

        return Response(
            {
                'payment_id': payment.pk,
                'order_id': order_id,
                'tariff': tariff_code,
                'amount': str(tariff.price),
                'currency': tariff.currency,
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
        'вичерпано - 400. Заблоковане модератором - 403.'
    ),
    request=None,
    responses=LocalListingOwnerSerializer,
)
class LocalListingRenewView(APIView):
    permission_classes = [permissions.IsAuthenticated, CanPostLocalListing]

    def post(self, request, pk):
        # чужое, несуществующее и мягко удалённое неразличимы (404)
        listing = get_object_or_404(_base_queryset(), pk=pk, owner=request.user)
        try:
            renew_listing_free(listing)
        except ListingActionError as exc:
            return Response({'detail': exc.detail}, status=exc.status_code)
        listing = get_object_or_404(_base_queryset(), pk=pk)
        return Response(LocalListingOwnerSerializer(listing, context={'request': request}).data)


@extend_schema(tags=['local'], summary='Варіанти опитування «Де продали?»')
class SoldWhereOptionListView(generics.ListAPIView):
    serializer_class = SoldWhereOptionSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None

    def get_queryset(self):
        return SoldWhereOption.objects.filter(is_active=True).order_by('sort_order', 'pk')
