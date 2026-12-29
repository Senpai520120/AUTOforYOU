from django.db.models import Exists, OuterRef
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import filters, generics
from rest_framework.permissions import AllowAny

from listings.models import Listing
from listings.permissions import can_see_wholesale

from .models import Vehicle
from .serializers import VehicleSerializer


def visible_vehicles(user):
    """Cars that can be shown to the user (04-S2, 13-S5).

    Anonymous, buyer, broker, moderator: only cars with a retail listing.
    A verified dealer: also with a wholesale listing (when B2B_ENABLED).
    Admin (role=admin or superuser): everything, including cars without a listing and in containers.
    The VIN and the lot number are revealed only where the car is already visible in the catalog.
    """
    qs = Vehicle.objects.prefetch_related('images')
    if user.is_authenticated and user.is_admin_role:
        return qs
    channels = [Listing.Channel.RETAIL]
    if can_see_wholesale(user):
        channels.append(Listing.Channel.WHOLESALE)
    listed = Listing.objects.filter(
        vehicle=OuterRef('pk'), channel__in=channels, availability=Listing.Availability.ACTIVE,
        is_hidden=False,
    )
    return qs.filter(Exists(listed))


@extend_schema_view(
    get=extend_schema(tags=['vehicles'], summary='List of cars', description='Search by make, model, vin.'),
)
class VehicleListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = VehicleSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['make', 'model', 'vin']

    def get_queryset(self):
        return visible_vehicles(self.request.user)


@extend_schema_view(
    get=extend_schema(tags=['vehicles'], summary='Car details'),
)
class VehicleDetailView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = VehicleSerializer

    def get_queryset(self):
        return visible_vehicles(self.request.user)
