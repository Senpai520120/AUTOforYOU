import json
from decimal import Decimal

from django.conf import settings
from rest_framework import serializers

from local_listings.serializers import LocalListingQuerySerializer, validate_catalog_params

from .models import SavedSearch


def normalize_saved_filters(filters) -> dict:
    """Validate saved-search `filters` with the catalog query serializer; returns a JSON-safe dict of strings.

    Unknown keys are dropped (the catalog ignores them too); an invalid value is a 400 {"<field>": [...]}.
    """
    if not isinstance(filters, dict):
        raise serializers.ValidationError('Потрібен об’єкт з параметрами пошуку.')
    max_bytes = settings.SAVED_SEARCH_MAX_FILTERS_BYTES
    try:
        size = len(json.dumps(filters, ensure_ascii=False).encode('utf-8'))
    except (TypeError, ValueError):
        raise serializers.ValidationError('Некоректні параметри пошуку.') from None
    if size > max_bytes:
        raise serializers.ValidationError(f'Параметри пошуку завеликі (максимум {max_bytes} байт).')
    # values must be scalars: a list/dict is rejected by the field serializers; booleans are not numbers
    known = LocalListingQuerySerializer().fields
    if any(isinstance(v, (bool, list, dict)) for k, v in filters.items() if k in known):
        raise serializers.ValidationError('Потрібні прості значення (рядок або число).')
    validated = validate_catalog_params(filters)
    return {k: format(v, 'f') if isinstance(v, Decimal) else str(v) for k, v in validated.items()}


class SavedSearchSerializer(serializers.ModelSerializer):
    class Meta:
        model = SavedSearch
        fields = ['id', 'name', 'filters', 'notify', 'last_notified_at', 'created_at']
        read_only_fields = ['last_notified_at', 'created_at']

    def validate_name(self, value):
        if '\x00' in value:
            raise serializers.ValidationError('Недопустимі символи.')
        return value

    def validate_filters(self, value):
        return normalize_saved_filters(value)

    def validate(self, attrs):
        # per-user limit applies to creation only (PATCH of an existing search never adds a row)
        request = self.context.get('request')
        if self.instance is None and request is not None and request.user.is_authenticated:
            limit = settings.SAVED_SEARCH_MAX_PER_USER
            if SavedSearch.objects.filter(user=request.user).count() >= limit:
                raise serializers.ValidationError(
                    {'detail': f'Можна зберегти не більше {limit} пошуків. Видаліть непотрібні.'})
        return attrs
