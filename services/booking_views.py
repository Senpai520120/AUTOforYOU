"""API of the booking calendar (9.74). Rules live in booking.py; a foreign object is always 404."""
from django.core.exceptions import ObjectDoesNotExist
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions, serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from users.permissions import IsEmailVerified

from . import booking, workflow
from .booking_serializers import (
    FreeSlotSerializer,
    MasterSlotSerializer,
    MyBookingSerializer,
    SlotCreateSerializer,
)
from .models import Booking, BookingSlot, ProProfile
from .views import _own_profile

NOT_ELIGIBLE_TEXT = 'Записатися можна після того, як ви обрали майстра в стрічці або відкрили його телефон.'


def _run(operation, *args):
    """A refused state change is a 400 with its reason; a row deleted in the meantime is a 404."""
    try:
        return operation(*args)
    except workflow.TransitionError as error:
        raise serializers.ValidationError({'detail': error.messages[0]})
    except ObjectDoesNotExist:
        raise Http404


def _bookable_master(user, pk) -> ProProfile:
    profile = get_object_or_404(ProProfile.objects.public(), pk=pk)
    if not booking.may_book(user, profile):
        raise PermissionDenied(NOT_ELIGIBLE_TEXT)
    return profile


class MySlotListView(generics.ListAPIView):
    """The master's own upcoming slots; POST opens a new one."""
    serializer_class = MasterSlotSerializer
    pagination_class = None

    def get_permissions(self):
        if self.request.method == 'POST':
            return [permissions.IsAuthenticated(), IsEmailVerified()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        return booking.with_live_booking(booking.upcoming_slots(_own_profile(self.request.user)))

    @extend_schema(request=SlotCreateSerializer, responses={201: MasterSlotSerializer})
    def post(self, request):
        profile = get_object_or_404(ProProfile.objects.public(), user=request.user)
        data = SlotCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        slot = _run(booking.create_slot, profile, data.validated_data['starts_at'],
                    data.validated_data['duration_minutes'])
        return Response(MasterSlotSerializer(slot).data, status=status.HTTP_201_CREATED)


class MySlotDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        _own_profile(request.user)
        get_object_or_404(BookingSlot, pk=pk, master__user=request.user)
        _run(booking.delete_slot, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MasterFreeSlotListView(APIView):
    """Free time of one master, for a client who may book him."""
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses=FreeSlotSerializer(many=True))
    def get(self, request, pk):
        profile = _bookable_master(request.user, pk)
        return Response(FreeSlotSerializer(booking.free_slots(profile), many=True).data)


class BookSlotView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsEmailVerified]
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'service_booking'

    @extend_schema(request=None, responses={201: MyBookingSerializer})
    def post(self, request, pk):
        slot = get_object_or_404(BookingSlot.objects.filter(master__in=ProProfile.objects.public()), pk=pk)
        # 404, not 403: a stranger must not learn which slot numbers exist.
        if not booking.may_book(request.user, slot.master):
            raise Http404
        row = _run(booking.book, request.user, slot.pk)
        return Response(MyBookingSerializer(row).data, status=status.HTTP_201_CREATED)


class MyBookingListView(generics.ListAPIView):
    """The caller's bookings as a client."""
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = MyBookingSerializer

    def get_queryset(self):
        return (
            Booking.objects.filter(client=self.request.user)
            .select_related('slot__master').order_by('-slot__starts_at', '-pk')
        )


class _MasterDecisionView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    operation = None

    @extend_schema(request=None, responses=MyBookingSerializer)
    def post(self, request, pk):
        _own_profile(request.user)
        get_object_or_404(Booking, pk=pk, slot__master__user=request.user)
        return Response(MyBookingSerializer(_run(type(self).operation, pk)).data)


class ConfirmBookingView(_MasterDecisionView):
    permission_classes = [permissions.IsAuthenticated, IsEmailVerified]
    operation = staticmethod(booking.confirm)

    @extend_schema(request=None, responses=MyBookingSerializer)
    def post(self, request, pk):
        get_object_or_404(ProProfile.objects.public(), user=request.user)
        return super().post(request, pk)


class DeclineBookingView(_MasterDecisionView):
    operation = staticmethod(booking.decline)


class CancelBookingView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=None, responses=MyBookingSerializer)
    def post(self, request, pk):
        get_object_or_404(Booking, pk=pk, client=request.user)
        return Response(MyBookingSerializer(_run(booking.cancel, pk)).data)
