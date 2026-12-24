"""Payloads of the feed. Nothing that goes to masters carries the client's name, phone, address or account id."""
from decimal import Decimal

from django.urls import reverse
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from core.modules import module_enabled
from leads.validators import normalize_ua_phone
from local_listings.models import City

from .models import (
    ALIVE_CHOSEN_STATUSES,
    LIFETIME_DAYS,
    FeedStatus,
    OfferPriceType,
    OfferStatus,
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
    'visit', 'budget_uah', 'status', 'created_at', 'expires_at', 'offers_count', 'photos',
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


class RequestPhotoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    url = serializers.CharField()
    thumbnail_url = serializers.CharField()


def photo_link(photo) -> dict:
    """The address answers only those who may see the request."""
    url = reverse('service-open-request-photo', args=[photo.pk])
    return {'id': photo.pk, 'url': url, 'thumbnail_url': f'{url}?thumb=1'}


class _RequestSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)
    category_slug = serializers.CharField(source='category.slug', read_only=True)
    city_name = serializers.CharField(source='city.name', read_only=True)
    offers_count = serializers.IntegerField(read_only=True)
    photos = serializers.SerializerMethodField()

    @extend_schema_field(RequestPhotoSerializer(many=True))
    def get_photos(self, obj):
        if not module_enabled('service_feed_photos'):
            return []
        return [photo_link(photo) for photo in obj.photos.all()]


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
    # Whether this master has complained about the request already.
    reported = serializers.BooleanField(read_only=True)

    class Meta:
        model = OpenRequest
        fields = [*_REQUEST_FIELDS, 'my_offer', 'reported']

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
        job = obj.request.service_request
        # The chosen master keeps the client's words and photos only while the job is alive or done.
        dropped = obj.status == OfferStatus.CHOSEN and (job is None or job.status not in ALIVE_CHOSEN_STATUSES)
        closed = dropped or obj.request.hidden_at is not None
        if closed:
            data.update(description='', car_make='', car_model='', car_year=None)
        # Photos stay with a master who is still in the game.
        if closed or obj.status not in (OfferStatus.ACTIVE, OfferStatus.CHOSEN):
            data['photos'] = []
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


class FeedUnseenSerializer(serializers.Serializer):
    count = serializers.IntegerField()


class FeedSettingsSerializer(serializers.ModelSerializer):
    city_name = serializers.CharField(source='city.name', read_only=True, default='')
    categories = serializers.SlugRelatedField(many=True, read_only=True, slug_field='slug')

    class Meta:
        model = ProProfile
        fields = ['notify_open_requests', 'city', 'city_name', 'works_on_site', 'categories']
        read_only_fields = ['city', 'works_on_site']
