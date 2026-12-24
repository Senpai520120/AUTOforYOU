"""Payloads of the booking calendar. Nobody's phone is in any of them."""
from rest_framework import serializers

from users.display import public_display_name

from .models import Booking, BookingSlot, BookingStatus


class SlotCreateSerializer(serializers.Serializer):
    # A time without an offset is Kyiv time (TIME_ZONE).
    starts_at = serializers.DateTimeField()
    duration_minutes = serializers.IntegerField(min_value=15, max_value=480, default=60)


class FreeSlotSerializer(serializers.ModelSerializer):
    class Meta:
        model = BookingSlot
        fields = ['id', 'starts_at', 'ends_at']


class _SlotBookingSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    status = serializers.ChoiceField(choices=BookingStatus.choices)
    client_name = serializers.CharField()


class MasterSlotSerializer(FreeSlotSerializer):
    """The master's own slot with the live booking on it, if any."""
    booking = serializers.SerializerMethodField()

    class Meta(FreeSlotSerializer.Meta):
        fields = [*FreeSlotSerializer.Meta.fields, 'booking']

    def get_booking(self, obj) -> dict | None:
        booking = next(iter(getattr(obj, 'live_bookings', [])), None)
        if booking is None:
            return None
        return _SlotBookingSerializer(
            {'id': booking.pk, 'status': booking.status, 'client_name': public_display_name(booking.client)}).data


class MyBookingSerializer(serializers.ModelSerializer):
    starts_at = serializers.DateTimeField(source='slot.starts_at', read_only=True)
    ends_at = serializers.DateTimeField(source='slot.ends_at', read_only=True)
    master = serializers.IntegerField(source='slot.master_id', read_only=True)
    master_name = serializers.CharField(source='slot.master.display_name', read_only=True)

    class Meta:
        model = Booking
        fields = ['id', 'status', 'starts_at', 'ends_at', 'master', 'master_name']
