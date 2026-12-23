"""Payloads of the feed. Nothing that goes to masters carries the client's name, phone, address or account id."""
from decimal import Decimal

from rest_framework import serializers

from leads.validators import normalize_ua_phone
from local_listings.models import City

from .models import (
    LIFETIME_DAYS,
    FeedStatus,
    OfferPriceType,
    OpenRequest,
    ProProfile,
    RequestOffer,
    ServiceCategory,
    VisitType,
)
from .serializers import PublicProSerializer, reject_contacts

_PRICE = {'max_digits': 10, 'decimal_places': 2, 'min_value': Decimal('1')}

_REQUEST_FIELDS = [
    'id', 'category_name', 'category_slug', 'city', 'city_name', 'car_make', 'car_model', 'car_year', 'description',
    'visit', 'budget_uah', 'status', 'created_at', 'expires_at', 'offers_count',
]


class OpenRequestCreateSerializer(serializers.Serializer):
    category = serializers.PrimaryKeyRelatedField(queryset=ServiceCategory.objects.filter(is_active=True))
    city = serializers.PrimaryKeyRelatedField(queryset=City.objects.filter(is_active=True))
    car_make = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    car_model = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    car_year = serializers.IntegerField(min_value=1900, max_value=2100, required=False, allow_null=True)
    description = serializers.CharField(max_length=2000)
    visit = serializers.ChoiceField(choices=VisitType.choices)
    budget_uah = serializers.DecimalField(**_PRICE, required=False, allow_null=True)
    lifetime_days = serializers.ChoiceField(choices=LIFETIME_DAYS, default=LIFETIME_DAYS[-1])

    # Every free text of the request is read by all masters of the city.
    def validate_car_make(self, value):
        return reject_contacts(value)

    def validate_car_model(self, value):
        return reject_contacts(value)

    def validate_description(self, value):
        return reject_contacts(value)

    def validate(self, attrs):
        # A number split between the fields is read as one: they stand side by side in the feed.
        reject_contacts(' '.join([attrs['car_make'], attrs['car_model'], attrs['description']]))
        return attrs


class ExtendSerializer(serializers.Serializer):
    days = serializers.ChoiceField(choices=LIFETIME_DAYS)


class _RequestSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)
    category_slug = serializers.CharField(source='category.slug', read_only=True)
    city_name = serializers.CharField(source='city.name', read_only=True)
    offers_count = serializers.IntegerField(read_only=True)


class MyOpenRequestSerializer(_RequestSerializer):
    can_extend = serializers.SerializerMethodField()
    is_hidden = serializers.SerializerMethodField()

    class Meta:
        model = OpenRequest
        fields = [*_REQUEST_FIELDS, 'lifetime_days', 'can_extend', 'is_hidden', 'service_request']

    def get_can_extend(self, obj) -> bool:
        return obj.status == FeedStatus.OPEN and obj.extended_at is None and obj.hidden_at is None

    def get_is_hidden(self, obj) -> bool:
        return obj.hidden_at is not None


class _OwnOfferSerializer(serializers.ModelSerializer):
    class Meta:
        model = RequestOffer
        fields = ['id', 'price_uah', 'price_type', 'text', 'status', 'created_at']


class FeedItemSerializer(_RequestSerializer):
    my_offer = serializers.SerializerMethodField()

    class Meta:
        model = OpenRequest
        fields = [*_REQUEST_FIELDS, 'my_offer']

    def get_my_offer(self, obj) -> dict | None:
        offer = next(iter(obj.own_offers), None)
        return _OwnOfferSerializer(offer).data if offer else None


class OfferCreateSerializer(serializers.Serializer):
    price_uah = serializers.DecimalField(**_PRICE)
    price_type = serializers.ChoiceField(choices=OfferPriceType.choices)
    text = serializers.CharField(max_length=1000)

    def validate_text(self, value):
        return reject_contacts(value)


class ClientOfferSerializer(serializers.ModelSerializer):
    """An offer as the client sees it: the public card of the master, never the phone."""
    master = serializers.SerializerMethodField()

    class Meta:
        model = RequestOffer
        fields = ['id', 'price_uah', 'price_type', 'text', 'status', 'created_at', 'master']

    def get_master(self, obj) -> dict:
        return PublicProSerializer(self.context['public_profiles'][obj.master_id], context=self.context).data


class MyOfferSerializer(_OwnOfferSerializer):
    request = serializers.SerializerMethodField()

    class Meta(_OwnOfferSerializer.Meta):
        fields = [*_OwnOfferSerializer.Meta.fields, 'request']

    def get_request(self, obj) -> dict:
        data = FeedRequestSummarySerializer(obj.request).data
        if obj.request.hidden_at is not None:
            data.update(description='', car_make='', car_model='', car_year=None)
        return data


class FeedRequestSummarySerializer(_RequestSerializer):
    class Meta:
        model = OpenRequest
        fields = [name for name in _REQUEST_FIELDS if name != 'offers_count']


class ChooseSerializer(serializers.Serializer):
    contact_phone = serializers.CharField(max_length=32)
    agreed_to_share = serializers.BooleanField()

    def validate_contact_phone(self, value):
        return normalize_ua_phone(value)

    def validate_agreed_to_share(self, value):
        if not value:
            raise serializers.ValidationError('Потрібна згода на передачу телефону майстру.')
        return value


class ChosenSerializer(serializers.Serializer):
    service_request = serializers.IntegerField()


class FeedSettingsSerializer(serializers.ModelSerializer):
    city_name = serializers.CharField(source='city.name', read_only=True, default='')
    categories = serializers.SlugRelatedField(many=True, read_only=True, slug_field='slug')

    class Meta:
        model = ProProfile
        fields = ['notify_open_requests', 'city', 'city_name', 'works_on_site', 'categories']
        read_only_fields = ['city', 'works_on_site']
