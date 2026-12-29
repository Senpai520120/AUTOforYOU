from django.db.models import Q
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from users.models import CustomUser
from vehicles.serializers import VehicleSerializer

from .models import Shipment, TrackingEvent


class TrackingEventSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    # A protected URL (TrackingEventPhotoView checks the rights), not a direct /media/ one (task 1.10).
    photo = serializers.SerializerMethodField()

    class Meta:
        model = TrackingEvent
        fields = ('id', 'status', 'status_display', 'note', 'photo', 'created_at')

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_photo(self, obj):
        return obj.get_photo_url()


def _sees_every_car(user) -> bool:
    return user.is_staff or user.is_broker or user.is_admin_role


def _has_several_clients(shipment) -> bool:
    """The database side of ``_sees_every_car``: two watchers it does not cover."""
    clients = shipment.watchers.exclude(Q(is_staff=True) | Q(is_superuser=True) | Q(role=CustomUser.Role.BROKER))
    return len(clients.values_list('pk', flat=True)[:2]) > 1


class ShipmentSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    arrival_port_eu_display = serializers.CharField(source='get_arrival_port_eu_display', read_only=True)
    events = TrackingEventSerializer(many=True, read_only=True)
    vehicles = VehicleSerializer(many=True, read_only=True)
    vehicle_count = serializers.SerializerMethodField()
    next_statuses = serializers.SerializerMethodField()

    class Meta:
        model = Shipment
        fields = (
            'id', 'container_no', 'vessel', 'us_warehouse',
            'departure_port_us', 'arrival_port_eu', 'arrival_port_eu_display',
            'eta', 'status', 'status_display', 'next_statuses',
            'vehicles', 'vehicle_count', 'events',
            'created_at', 'updated_at',
        )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Nothing ties a car to a client, so in a shared container none of them can be shown as the reader's own.
        cars = len(data['vehicles'])
        if (cars and not _sees_every_car(self.context['request'].user)
                and (cars > 1 or _has_several_clients(instance))):
            for car in data['vehicles']:
                car.update(vin=None, lot_number=None, images=[])
        return data

    @extend_schema_field(serializers.IntegerField())
    def get_vehicle_count(self, obj):
        # vehicles are prefetched - we use the prefetch_related cache
        if hasattr(obj, '_prefetched_objects_cache') and 'vehicles' in obj._prefetched_objects_cache:
            return len(obj._prefetched_objects_cache['vehicles'])
        return obj.vehicles.count()

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_next_statuses(self, obj):
        return Shipment.VALID_TRANSITIONS.get(obj.status, [])


class ShipmentListSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    arrival_port_eu_display = serializers.CharField(source='get_arrival_port_eu_display', read_only=True)
    vehicle_count = serializers.SerializerMethodField()

    class Meta:
        model = Shipment
        fields = (
            'id', 'container_no', 'vessel', 'arrival_port_eu', 'arrival_port_eu_display',
            'eta', 'status', 'status_display', 'vehicle_count', 'created_at',
        )

    @extend_schema_field(serializers.IntegerField())
    def get_vehicle_count(self, obj):
        if hasattr(obj, '_prefetched_objects_cache') and 'vehicles' in obj._prefetched_objects_cache:
            return len(obj._prefetched_objects_cache['vehicles'])
        return obj.vehicles.count()
