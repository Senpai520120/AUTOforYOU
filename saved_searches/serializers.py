import json
from decimal import Decimal

from django.conf import settings
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound

from listings.filters import SAVED_LOT_FILTERS
from listings.serializers import ListingFilterSerializer
from local_listings.models import City
from local_listings.serializers import LocalListingQuerySerializer, validate_catalog_params
from vehicles.models import VehicleModel

from .kinds import available_kinds
from .models import SavedSearch, SavedSearchFrequency


def _validate_lot_params(filters) -> dict:
    serializer = ListingFilterSerializer(data={k: v for k, v in filters.items() if k in SAVED_LOT_FILTERS})
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def normalize_saved_filters(filters, kind=SavedSearch.Kind.LOCAL) -> dict:
    """Validate saved-search `filters` with the query serializer of the catalog of `kind`; returns a JSON-safe dict of strings.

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
    is_lot = kind == SavedSearch.Kind.LOT
    known = SAVED_LOT_FILTERS if is_lot else LocalListingQuerySerializer().fields
    if any(isinstance(v, (bool, list, dict)) for k, v in filters.items() if k in known):
        raise serializers.ValidationError('Потрібні прості значення (рядок або число).')
    validated = _validate_lot_params(filters) if is_lot else validate_catalog_params(filters)
    return {k: _saved_value(v) for k, v in validated.items()}


def _saved_value(value) -> str:
    """The string form the query serializer accepts back."""
    if isinstance(value, Decimal):
        return format(value, 'f')
    if isinstance(value, list):
        return ','.join(map(str, value))
    return str(value)


class SavedSearchSerializer(serializers.ModelSerializer):
    frequency = serializers.ChoiceField(choices=SavedSearchFrequency.choices, required=False)

    class Meta:
        model = SavedSearch
        fields = ['id', 'kind', 'name', 'filters', 'notify', 'email', 'frequency', 'last_notified_at', 'created_at']
        read_only_fields = ['last_notified_at', 'created_at']

    def to_representation(self, instance):
        return {**super().to_representation(instance), 'frequency': instance.effective_frequency,
                # for the description of the search: the filters keep only the id
                'city_name': self._names(instance, 'city', City),
                'model_name': self._names(instance, 'model_id', VehicleModel)}

    def _names(self, instance, key, model) -> str:
        """Name behind the id in `filters[key]`; one query per key for the whole list."""
        if key not in self.context:
            shown = self.parent.instance if self.parent else [self.instance]
            ids = {str(search.filters.get(key, '')) for search in shown}
            rows = model.objects.filter(pk__in=[i for i in ids if i.isdecimal()]).values_list('pk', 'name')
            self.context[key] = {str(pk): name for pk, name in rows}
        return self.context[key].get(str(instance.filters.get(key, '')), '')

    def validate_name(self, value):
        if '\x00' in value:
            raise serializers.ValidationError('Недопустимі символи.')
        return value

    def _validate_by_kind(self, attrs):
        """The kind is chosen at creation; it decides which filter rules apply."""
        if self.instance is not None:
            attrs.pop('kind', None)
            kind = self.instance.kind
        else:
            kind = attrs.get('kind', SavedSearch.Kind.LOCAL)
        if kind not in available_kinds():
            raise NotFound()
        if 'filters' in attrs:
            try:
                attrs['filters'] = normalize_saved_filters(attrs['filters'], kind)
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({'filters': exc.detail}) from None

    def update(self, instance, validated_data):
        # Alerts switched on again (or new filters) start from now, not with what was published before.
        switched_on = validated_data.get('notify') and not instance.notify
        if switched_on or validated_data.get('filters', instance.filters) != instance.filters:
            validated_data['notify_since'] = timezone.now()
        for field, value in validated_data.items():
            setattr(instance, field, value)
        # Only what was asked for: a whole save would undo an unsubscribe made meanwhile.
        instance.save(update_fields=list(validated_data))
        return instance

    def validate(self, attrs):
        self._validate_by_kind(attrs)
        # per-user limit applies to creation only (PATCH of an existing search never adds a row)
        request = self.context.get('request')
        if self.instance is None and request is not None and request.user.is_authenticated:
            limit = settings.SAVED_SEARCH_MAX_PER_USER
            if SavedSearch.objects.filter(user=request.user).count() >= limit:
                raise serializers.ValidationError(
                    {'detail': f'Можна зберегти не більше {limit} пошуків. Видаліть непотрібні.'})
        return attrs
