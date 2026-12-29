from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import filters, generics, permissions

from users.permissions import IsBrokerOrAdmin

from .filters import apply_listing_filters
from .models import Listing
from .permissions import IsVerifiedDealerOrAdmin, can_see_wholesale
from .serializers import ListingCreateSerializer, ListingFilterSerializer, ListingSerializer


def _base_queryset():
    return (
        Listing.objects.filter(is_hidden=False)
        .select_related('vehicle', 'seller', 'lot_source')
        .prefetch_related('vehicle__images')
    )


def _apply_filters(qs, params):
    """The DRF serializer checks the catalog filters: an invalid value gives 400 with the field error, not 500."""
    filters_ser = ListingFilterSerializer(data=params)
    filters_ser.is_valid(raise_exception=True)
    return apply_listing_filters(qs, filters_ser.validated_data)


@extend_schema_view(
    get=extend_schema(
        tags=['listings'],
        summary='Listing catalog (retail)',
        description='Returns only retail listings. Wholesale is hidden.',
        parameters=[
            OpenApiParameter('status', OpenApiTypes.STR, description='in_transit | in_stock | sold'),
            OpenApiParameter('channel', OpenApiTypes.STR, description='retail | wholesale'),
            OpenApiParameter('fuel_type', OpenApiTypes.STR, description='petrol | diesel | electric | hybrid'),
            OpenApiParameter('currency', OpenApiTypes.STR, description='USD | UAH | EUR'),
            OpenApiParameter('max_price', OpenApiTypes.NUMBER, description='Maximum price'),
            OpenApiParameter('min_price', OpenApiTypes.NUMBER, description='Minimum price'),
            OpenApiParameter('make', OpenApiTypes.STR, description='Make (case-insensitive)'),
            OpenApiParameter('model', OpenApiTypes.STR, description='Model (part of the name)'),
            OpenApiParameter('year_min', OpenApiTypes.INT, description='Year from'),
            OpenApiParameter('year_max', OpenApiTypes.INT, description='Year to'),
            OpenApiParameter('source_auction', OpenApiTypes.STR, description='copart | iaai | other'),
            OpenApiParameter('damage', OpenApiTypes.STR, description='Damage (part of the text)'),
            OpenApiParameter('search', OpenApiTypes.STR, description='Search by make, model, VIN'),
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
        if not can_see_wholesale(user):
            qs = qs.filter(channel=Listing.Channel.RETAIL)
        return _apply_filters(qs, self.request.query_params)


@extend_schema_view(
    get=extend_schema(tags=['listings'], summary='Listing details'),
)
class ListingDetailView(generics.RetrieveAPIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = ListingSerializer

    def get_queryset(self):
        qs = _base_queryset()
        user = self.request.user
        # Wholesale only for dealers/admins
        if not can_see_wholesale(user):
            qs = qs.filter(channel=Listing.Channel.RETAIL)
        return qs


@extend_schema_view(
    post=extend_schema(tags=['listings'], summary='Create a listing', description='Only broker and administrator.'),
)
class ListingCreateView(generics.CreateAPIView):
    serializer_class = ListingCreateSerializer
    permission_classes = [IsBrokerOrAdmin]


@extend_schema_view(
    get=extend_schema(
        tags=['b2b'],
        summary='B2B wholesale board',
        description='Only for verified dealers (is_verified_dealer=true). '
                    'Returns wholesale listings, urgent buyouts on top.',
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
