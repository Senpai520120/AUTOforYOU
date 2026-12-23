from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import filters, generics, permissions

from core.modules import module_enabled
from users.permissions import IsBrokerOrAdmin

from .filters import apply_listing_filters
from .models import Listing
from .permissions import IsVerifiedDealerOrAdmin, can_view_wholesale
from .serializers import ListingCreateSerializer, ListingFilterSerializer, ListingSerializer


def _base_queryset():
    return (
        Listing.objects.filter(is_hidden=False)
        .select_related('vehicle', 'seller', 'lot_source')
        .prefetch_related('vehicle__images')
    )


def _apply_filters(qs, params):
    """Фильтры каталога проверяет DRF-сериализатор: неверное значение - 400 с ошибкой поля, а не 500."""
    filters_ser = ListingFilterSerializer(data=params)
    filters_ser.is_valid(raise_exception=True)
    return apply_listing_filters(qs, filters_ser.validated_data)


def _can_see_wholesale(user):
    # Оптовые объявления: право роли И включённый модуль B2B (задача 2.8).
    return module_enabled('b2b') and can_view_wholesale(user)


@extend_schema_view(
    get=extend_schema(
        tags=['listings'],
        summary='Каталог объявлений (розница)',
        description='Возвращает только retail-листинги. Wholesale скрыт.',
        parameters=[
            OpenApiParameter('status', OpenApiTypes.STR, description='in_transit | in_stock | sold'),
            OpenApiParameter('channel', OpenApiTypes.STR, description='retail | wholesale'),
            OpenApiParameter('fuel_type', OpenApiTypes.STR, description='petrol | diesel | electric | hybrid'),
            OpenApiParameter('currency', OpenApiTypes.STR, description='USD | UAH | EUR'),
            OpenApiParameter('max_price', OpenApiTypes.NUMBER, description='Максимальная цена'),
            OpenApiParameter('min_price', OpenApiTypes.NUMBER, description='Минимальная цена'),
            OpenApiParameter('make', OpenApiTypes.STR, description='Марка (без учёта регистра)'),
            OpenApiParameter('model', OpenApiTypes.STR, description='Модель (часть названия)'),
            OpenApiParameter('year_min', OpenApiTypes.INT, description='Год выпуска от'),
            OpenApiParameter('year_max', OpenApiTypes.INT, description='Год выпуска до'),
            OpenApiParameter('source_auction', OpenApiTypes.STR, description='copart | iaai | other'),
            OpenApiParameter('damage', OpenApiTypes.STR, description='Повреждение (часть текста)'),
            OpenApiParameter('search', OpenApiTypes.STR, description='Поиск по марке, модели, VIN'),
        ],
    ),
)
class ListingListView(generics.ListAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = ListingSerializer
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ['price', 'created_at']
    ordering = ['-created_at']

    def get_queryset(self):
        user = self.request.user
        # Removed and sold lots leave the catalogue; their pages stay reachable by direct link (11.3).
        qs = _base_queryset().filter(availability=Listing.Availability.ACTIVE)
        if not _can_see_wholesale(user):
            qs = qs.filter(channel=Listing.Channel.RETAIL)
        return _apply_filters(qs, self.request.query_params)


@extend_schema_view(
    get=extend_schema(tags=['listings'], summary='Детали объявления'),
)
class ListingDetailView(generics.RetrieveAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = ListingSerializer

    def get_queryset(self):
        qs = _base_queryset()
        user = self.request.user
        # Wholesale только для дилеров/админов
        if not _can_see_wholesale(user):
            qs = qs.filter(channel=Listing.Channel.RETAIL)
        return qs


@extend_schema_view(
    post=extend_schema(tags=['listings'], summary='Создать объявление', description='Только брокер и администратор.'),
)
class ListingCreateView(generics.CreateAPIView):
    serializer_class = ListingCreateSerializer
    permission_classes = [IsBrokerOrAdmin]


@extend_schema_view(
    get=extend_schema(
        tags=['b2b'],
        summary='B2B-доска опта',
        description='Только для верифицированных перекупщиков (is_verified_dealer=true). '
                    'Возвращает wholesale-листинги, срочные выкупы вверху.',
    ),
)
class B2BBoardView(generics.ListAPIView):
    serializer_class = ListingSerializer
    permission_classes = [IsVerifiedDealerOrAdmin]
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ['price', 'created_at', 'is_express_buyout']
    ordering = ['-is_express_buyout', '-created_at']

    def get_queryset(self):
        qs = _base_queryset().filter(channel=Listing.Channel.WHOLESALE, availability=Listing.Availability.ACTIVE)
        return _apply_filters(qs, self.request.query_params)
