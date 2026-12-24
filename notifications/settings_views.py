"""The settings page of the cabinet (9.20): always the signed-in user's own."""
import datetime

from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .preferences import EMAIL, GROUPS, get_settings, update_settings

TIME_FORMAT = '%H:%M'
MIN_OPEN = datetime.timedelta(hours=1)


class ChannelsSerializer(serializers.Serializer):
    site = serializers.BooleanField(required=False)
    telegram = serializers.BooleanField(required=False)
    email = serializers.BooleanField(required=False)


class GroupsSerializer(serializers.Serializer):
    def get_fields(self):
        return {group: ChannelsSerializer(required=False) for group in GROUPS}


class QuietHoursSerializer(serializers.Serializer):
    enabled = serializers.BooleanField(required=False)
    start = serializers.TimeField(required=False, format=TIME_FORMAT, input_formats=[TIME_FORMAT])
    end = serializers.TimeField(required=False, format=TIME_FORMAT, input_formats=[TIME_FORMAT])


class NotificationSettingsSerializer(serializers.Serializer):
    groups = GroupsSerializer(required=False)
    quiet_hours = QuietHoursSerializer(required=False)
    telegram_linked = serializers.BooleanField(read_only=True)

    def validate_groups(self, groups):
        for group, channels in groups.items():
            if EMAIL in channels and EMAIL not in GROUPS[group]:
                raise serializers.ValidationError(f'Для «{group}» листи не надсилаються.')
        return groups

    def validate_quiet_hours(self, quiet_hours):
        current = get_settings(self.context['request'].user)['quiet_hours']
        start, end = (
            quiet_hours.get(name) or datetime.datetime.strptime(current[name], TIME_FORMAT).time()
            for name in ('start', 'end')
        )
        if start == end:
            raise serializers.ValidationError('Початок і кінець тихих годин не можуть збігатися.')
        # A window that leaves no gap would hold every message for ever.
        day = datetime.date.min
        quiet = (datetime.datetime.combine(day, end) - datetime.datetime.combine(day, start)) % datetime.timedelta(days=1)
        if quiet > datetime.timedelta(days=1) - MIN_OPEN:
            raise serializers.ValidationError('Залиште хоча б одну годину на добу без тихого режиму.')
        return quiet_hours


class NotificationSettingsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=NotificationSettingsSerializer)
    def get(self, request):
        return Response(get_settings(request.user))

    @extend_schema(request=NotificationSettingsSerializer, responses=NotificationSettingsSerializer)
    def patch(self, request):
        serializer = NotificationSettingsSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            update_settings(request.user, **serializer.validated_data)
        return Response(get_settings(request.user))


