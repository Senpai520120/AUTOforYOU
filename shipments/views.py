from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import filters, generics, permissions
from rest_framework.authentication import SessionAuthentication
from rest_framework.views import APIView

from core.uploads import private_file_response
from users.authentication import CookieJWTAuthentication

from .models import Shipment, TrackingEvent
from .serializers import ShipmentListSerializer, ShipmentSerializer


def _visible_to(user):
    """
    Containers the user is allowed to see.

    Earlier both views had no permission_classes, i.e. AllowAny by the default from settings,
    and ShipmentSerializer nests VehicleSerializer with the vin field - the body numbers were given
    to anonymous users. The model has an M2M watchers field and a private MyShipmentsView with a
    filter on it: access control was intended, but the public view ignored it.
    """
    if user.is_admin_role:
        return Shipment.objects.all()
    return Shipment.objects.filter(watchers=user)


@extend_schema_view(
    get=extend_schema(
        tags=['shipments'],
        summary='List of containers',
        description='Returns the containers the current user tracks. An administrator sees all.',
    ),
)
class ShipmentListView(generics.ListAPIView):
    serializer_class = ShipmentListSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [filters.SearchFilter]
    search_fields = ['container_no', 'vessel']

    def get_queryset(self):
        qs = _visible_to(self.request.user).prefetch_related('vehicles')
        status = self.request.query_params.get('status')
        if status:
            qs = qs.filter(status=status)
        return qs.distinct()


@extend_schema_view(
    get=extend_schema(
        tags=['shipments'],
        summary='Container details + event history',
        description='Available only to those who track the container, and to administrators.',
    ),
)
class ShipmentDetailView(generics.RetrieveAPIView):
    serializer_class = ShipmentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return _visible_to(self.request.user).prefetch_related('vehicles__images', 'events').distinct()


@extend_schema(
    tags=['shipments'],
    summary='Photo of a tracking event (private)',
    description=(
        'File photo from private storage. Access: who tracks the container, an administrator, '
        'or a staff member with the right to view tracking events in the admin. For others - 404.'
    ),
    responses={(200, 'image/*'): OpenApiTypes.BINARY},
    # The Django session (admin) is not described in the schema: otherwise there is a cookieAuth name conflict.
    auth=[{'jwtAuth': []}, {'cookieAuth': []}],
)
class TrackingEventPhotoView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    # JWT first: for an anonymous user 401 with WWW-Authenticate. The Django session is for the thumbnails
    # in the admin (GET only, so no CSRF is needed).
    authentication_classes = [CookieJWTAuthentication, SessionAuthentication]

    def get(self, request, pk, event_id):
        user = request.user
        if user.has_perm('shipments.view_trackingevent'):
            events = TrackingEvent.objects.all()
        else:
            events = TrackingEvent.objects.filter(shipment__in=_visible_to(user))
        event = get_object_or_404(events, pk=event_id, shipment_id=pk)
        if not event.photo:
            raise Http404
        return private_file_response(event.photo)
