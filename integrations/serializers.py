from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from vehicles.models import Vehicle

from .validators import VIN_ERROR_MESSAGE, is_valid_vin, normalize_vin

NO_PRICE_MESSAGE = 'Не вказано ціну'


class LotDataSerializer(serializers.Serializer):
    """
    One lot, validated the same way for the API, CLI, admin form and sources.

    Nothing is invented: a missing or unreadable value is a field error, never a default.
    """
    vin = serializers.CharField()
    make = serializers.CharField(max_length=50)
    model = serializers.CharField(max_length=50)
    year = serializers.IntegerField(min_value=1950)
    fuel_type = serializers.ChoiceField(choices=Vehicle.FuelType.choices)
    mileage_km = serializers.IntegerField(min_value=0, max_value=2_000_000)
    engine_cc = serializers.IntegerField(min_value=0, max_value=10_000, required=False)
    auction = serializers.ChoiceField(choices=Vehicle.SourceAuction.choices, default=Vehicle.SourceAuction.OTHER)
    lot_number = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    damage_type = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0'), required=False)
    final_bid = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0'), required=False)
    photos = serializers.ListField(child=serializers.CharField(), required=False, default=list)

    def validate_vin(self, value):
        vin = normalize_vin(value)
        if not is_valid_vin(vin):
            raise serializers.ValidationError(VIN_ERROR_MESSAGE)
        return vin

    def validate_year(self, value):
        if value > timezone.localdate().year + 1:
            raise serializers.ValidationError('Рік випуску з майбутнього.')
        return value

    def validate(self, attrs):
        if not attrs.get('engine_cc'):
            if attrs['fuel_type'] != Vehicle.FuelType.ELECTRIC:
                raise serializers.ValidationError({'engine_cc': 'Вкажіть об’єм двигуна.'})
            attrs['engine_cc'] = 0
        attrs['price'] = attrs.get('price') or attrs.get('final_bid')
        if not attrs['price']:
            raise serializers.ValidationError({'price': NO_PRICE_MESSAGE})
        return attrs


class LotImportRequestSerializer(serializers.Serializer):
    """
    Body of POST /api/v1/lots/import/.

    source='manual' (default) → lot_data is required.
    source='apify'            → import by link: currently not configured (the auction source is not chosen,
    11.1).
    """
    source = serializers.ChoiceField(choices=['manual', 'apify'], default='manual')
    lot_data = serializers.DictField(required=False, help_text='JSON лота для ручного импорта')
    lot_url = serializers.URLField(required=False, help_text='URL лота (импорт по ссылке не настроен)')

    def validate(self, attrs):
        if attrs['source'] == 'manual' and not attrs.get('lot_data'):
            raise serializers.ValidationError({'lot_data': 'Обязателен при source=manual'})
        return attrs
