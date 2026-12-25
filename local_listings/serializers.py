import re
from contextlib import contextmanager
from urllib.parse import unquote

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from users.display import public_display_name
from vehicles.models import VehicleMake, VehicleModel

from .dealer_pages import public_slug
from .geo import RADIUS_CHOICES_KM
from .models import (
    DOOR_COUNTS,
    VIN_NEEDED,
    City,
    ImportOrigin,
    ListingPriceHistory,
    LocalListing,
    LocalListingImage,
    PromotionTariff,
    Region,
    SoldWhereOption,
    StatusTrigger,
)
from .phone import PHONE_NEEDED, can_publish, effective_contact_phone, verified_phone
from .services import (
    ListingActionError,
    active_limit_error,
    claim_own_vin,
    expiry_warn_days,
    free_renewals_limit,
    is_price_reduced,
    is_sold_noindex,
    notify_pending,
    public_price_rows,
    sold_noindex_days,
)
from .status import journal_created
from .transitions import check_owner_edit, check_requested_status, resolve_owner_edit, save_owner_edit
from .validators import (
    normalize_plate,
    validate_auction_url,
    validate_engine_cc,
    validate_plate,
    validate_vin,
)

PHONE_FORMAT_ERROR = 'Телефон у форматі +380XXXXXXXXX або 0XXXXXXXXX.'
PHONE_RE = re.compile(r'^(\+380\d{9}|0\d{9})$')


def _confirmed_deals(obj) -> int:
    """
    Кількість підтверджених угод продавця.

    Спершу — з анотації queryset (див. _seller_stats_annotations у views):
    інакше на кожне оголошення йшов би окремий COUNT. Запит лишається
    запасним варіантом для одиночних об'єктів поза анотованим queryset —
    наприклад, у відповіді на створення оголошення.
    """
    annotated = getattr(obj, 'seller_deals_count', None)
    if annotated is not None:
        return annotated

    from deals.models import Deal
    return Deal.objects.filter(seller=obj.owner, status=Deal.Status.CONFIRMED).count()


def _avg_rating(obj):
    """Середня оцінка продавця. Логіка та сама, що й у _confirmed_deals."""
    if hasattr(obj, 'seller_avg_rating_agg'):
        value = obj.seller_avg_rating_agg
        return round(value, 1) if value else None

    from django.db.models import Avg

    from deals.models import Review
    agg = Review.objects.filter(target=obj.owner).aggregate(avg=Avg('rating'))
    return round(agg['avg'], 1) if agg['avg'] else None


class SoldWhereOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = SoldWhereOption
        fields = ['id', 'code', 'title']


class PromotionTariffSerializer(serializers.ModelSerializer):
    is_demo = serializers.SerializerMethodField()

    class Meta:
        model = PromotionTariff
        fields = ['id', 'code', 'name', 'type', 'price', 'currency', 'duration_days', 'description', 'is_demo']

    def get_is_demo(self, obj) -> bool:
        return not obj.is_confirmed


class VehicleMakeSerializer(serializers.ModelSerializer):
    """Catalogue item with its other spellings, so the form can find «VW» without a server round trip."""
    aliases = serializers.StringRelatedField(many=True, read_only=True)

    class Meta:
        model = VehicleMake
        fields = ['id', 'name', 'aliases']


class VehicleModelSerializer(VehicleMakeSerializer):
    class Meta(VehicleMakeSerializer.Meta):
        model = VehicleModel


class RegionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Region
        fields = ['id', 'name', 'slug']


class CitySerializer(serializers.ModelSerializer):
    region_name = serializers.CharField(source='region.name', read_only=True)

    class Meta:
        model = City
        fields = ['id', 'name', 'slug', 'region', 'region_name', 'district_name']


class CitySearchSerializer(serializers.ModelSerializer):
    """Подсказка автодополнения (8.2): без кодов КАТОТТГ и служебных полей."""
    region_name = serializers.CharField(source='region.name', read_only=True)
    label = serializers.CharField(read_only=True)

    class Meta:
        model = City
        fields = ['id', 'name', 'region', 'region_name', 'district_name', 'label']


CITY_INACTIVE = 'Населений пункт недоступний для вибору.'
MAKE_NEEDED = 'Оберіть марку зі списку'
MODEL_NEEDED = 'Оберіть модель зі списку'
MODEL_OF_OTHER_MAKE = 'Модель не належить обраній марці'


def _catalog_field(source, queryset, message, **kwargs):
    """`make_id` / `model_id`: id of an active catalogue record, one message for every way to get it wrong."""
    return serializers.PrimaryKeyRelatedField(
        source=source, queryset=queryset.filter(is_active=True),
        error_messages=dict.fromkeys(('required', 'null', 'does_not_exist', 'incorrect_type'), message), **kwargs,
    )


def _check_model_of_make(make, model):
    if make and model and model.make_id != make.pk:
        raise serializers.ValidationError({'model_id': MODEL_OF_OTHER_MAKE})


class LocalListingImageSerializer(serializers.ModelSerializer):
    # 8.4: thumbnail - миниатюра для карточек (null у фото до 8.4)
    class Meta:
        model = LocalListingImage
        fields = ['id', 'image', 'thumbnail', 'source_url', 'is_primary']


class PhotoOrderSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)


class ListingPriceHistorySerializer(serializers.ModelSerializer):
    changed_at = serializers.DateTimeField(source='published_at', read_only=True)  # when visitors first saw it

    class Meta:
        model = ListingPriceHistory
        fields = ['price', 'currency', 'changed_at']


def public_seller_type(listing) -> str:
    """8.6: «dealer» отдаётся, только пока владелец верифицирован."""
    if listing.seller_type == LocalListing.SellerType.DEALER and listing.owner.is_verified_dealer:
        return LocalListing.SellerType.DEALER
    return LocalListing.SellerType.PRIVATE


def member_since(user) -> str | None:
    """Месяц регистрации «YYYY-MM» (фронт пишет «на сайті з березня 2026»)."""
    joined = getattr(user, 'created_at', None) or getattr(user, 'date_joined', None)
    return joined.strftime('%Y-%m') if joined else None


class HubQuerySerializer(serializers.Serializer):
    make = serializers.CharField(max_length=100)
    model = serializers.CharField(max_length=100, required=False)
    region = serializers.CharField(max_length=100, required=False)
    city = serializers.CharField(max_length=100, required=False)

    def validate(self, attrs):
        if ('region' in attrs) != ('city' in attrs):
            raise serializers.ValidationError({'city': 'region і city передаються разом.'})
        if 'model' in attrs and 'city' in attrs:
            raise serializers.ValidationError({'city': 'Сторінки «модель у місті» немає.'})
        return attrs


class HubNameSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    slug = serializers.CharField()
    name = serializers.CharField()


class HubCitySerializer(HubNameSerializer):
    region = serializers.IntegerField(source='region_id')
    region_slug = serializers.CharField(source='region.slug')
    region_name = serializers.CharField(source='region.name')


class HubModelLinkSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()
    count = serializers.IntegerField()


class HubCityLinkSerializer(HubModelLinkSerializer):
    region_slug = serializers.CharField()
    region_name = serializers.CharField()


class HubSerializer(serializers.Serializer):
    make = HubNameSerializer()
    model = HubNameSerializer(allow_null=True)
    city = HubCitySerializer(allow_null=True)
    count = serializers.IntegerField()
    indexable = serializers.BooleanField(help_text='Оголошень досить, щоб сторінку індексували.')
    price_usd_min = serializers.DecimalField(max_digits=14, decimal_places=2, allow_null=True)
    price_usd_max = serializers.DecimalField(max_digits=14, decimal_places=2, allow_null=True)
    year_min = serializers.IntegerField(allow_null=True)
    year_max = serializers.IntegerField(allow_null=True)
    models = HubModelLinkSerializer(many=True)
    cities = HubCityLinkSerializer(many=True)


class HubAddressSerializer(serializers.Serializer):
    make = serializers.CharField()
    model = serializers.CharField(allow_null=True)
    region = serializers.CharField(allow_null=True)
    city = serializers.CharField(allow_null=True)


class HubListSerializer(serializers.Serializer):
    results = HubAddressSerializer(many=True)


class ListingStatsDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    views = serializers.IntegerField(allow_null=True)
    phone_reveals = serializers.IntegerField(allow_null=True)
    favorites_added = serializers.IntegerField(allow_null=True)
    dialogs = serializers.IntegerField(allow_null=True)


class ListingStatsTotalsSerializer(serializers.Serializer):
    views = serializers.IntegerField()
    phone_reveals = serializers.IntegerField()
    favorites_added = serializers.IntegerField()
    dialogs = serializers.IntegerField()


class ListingStatsPeriodSerializer(serializers.Serializer):
    days = serializers.IntegerField()
    current = ListingStatsTotalsSerializer()
    previous = ListingStatsTotalsSerializer(allow_null=True)


class ListingStatsTipSerializer(serializers.Serializer):
    code = serializers.CharField()
    text = serializers.CharField()


class ListingStatsSerializer(serializers.Serializer):
    """9.13: what the owner sees about one ad."""
    id = serializers.IntegerField()
    title = serializers.CharField()
    today = serializers.DateField()
    data_since = serializers.DateField()
    days = ListingStatsDaySerializer(many=True)
    periods = ListingStatsPeriodSerializer(many=True)
    tips = ListingStatsTipSerializer(many=True)


class LocalListingListSerializer(serializers.ModelSerializer):
    """Публічний список — тільки active, без телефону та причини відхилення."""
    images = LocalListingImageSerializer(many=True, read_only=True)
    region_name = serializers.CharField(source='region.name', read_only=True)
    city_name = serializers.CharField(source='city.name', read_only=True)
    owner_name = serializers.SerializerMethodField()
    seller_has_badge = serializers.SerializerMethodField()
    # 9.19: «Партнер AUTOforYOU», a mark of cooperation
    seller_is_partner = serializers.BooleanField(source='owner.is_partner', read_only=True)
    # 8.6 (D1.1): «дилер» - только пока владелец верифицирован (отзыв роли сразу убирает метку везде).
    seller_type = serializers.SerializerMethodField()
    make_id = serializers.IntegerField(source='make_ref_id', read_only=True, allow_null=True)
    model_id = serializers.IntegerField(source='model_ref_id', read_only=True, allow_null=True)
    published_at = serializers.SerializerMethodField()
    vin = serializers.SerializerMethodField()
    plate_number = serializers.SerializerMethodField()
    auction_history_url = serializers.SerializerMethodField()
    price_reduced = serializers.SerializerMethodField()
    # 9.8: only in a radius search, from the chosen city to the city of the ad (never an address)
    distance_km = serializers.SerializerMethodField()
    distance_from = serializers.SerializerMethodField()

    class Meta:
        model = LocalListing
        fields = [
            'id', 'make', 'model', 'make_id', 'model_id', 'year', 'mileage_km', 'engine_cc',
            'fuel_type', 'transmission', 'body_type', 'doors', 'condition',
            'drive_type', 'color', 'customs_cleared', 'accident',
            'import_origin', 'imported_from_usa', 'vin', 'plate_number', 'auction_history_url',
            'engine_power_hp', 'was_taxi', 'owners_count', 'exchange', 'exchange_note',
            'price', 'currency', 'price_usd', 'price_type', 'price_reduced',
            'region', 'region_name', 'city', 'city_name', 'distance_km', 'distance_from',
            'description', 'status', 'seller_type',
            'owner_name', 'images',
            'expires_at', 'promoted_until', 'bumped_at',
            'created_at', 'updated_at', 'published_at',
            'seller_has_badge', 'seller_is_partner', 'source_channel',
        ]
        read_only_fields = ['source_channel', 'price_usd']  # 9.57: ставит только staff в админке
        # contact_phone intentionally excluded from public list

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_distance_km(self, obj):
        radius = getattr(self.context.get('request'), 'radius', None)
        if not radius or obj.city_id == radius['city_id'] or obj.city_id not in radius['distances']:
            return None
        return max(1, round(radius['distances'][obj.city_id]))

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_distance_from(self, obj):
        return None if self.get_distance_km(obj) is None else self.context['request'].radius['city_name']

    @extend_schema_field(serializers.BooleanField())
    def get_price_reduced(self, obj):
        return is_price_reduced(obj, public_price_rows(obj))

    @extend_schema_field(serializers.CharField())
    def get_vin(self, obj):
        return mask_vin(obj.vin) if obj.show_vin else ''

    @extend_schema_field(serializers.CharField())
    def get_plate_number(self, obj):
        return obj.plate_number if obj.show_plate else ''

    @extend_schema_field(serializers.CharField())
    def get_auction_history_url(self, obj):
        # Such links often contain the VIN: the full number must not stand next to the masked one.
        url = obj.auction_history_url
        open_in_full = obj.show_vin and settings.LISTING_SHOW_VIN
        hidden = obj.vin and not open_in_full and obj.vin.lower() in re.sub(r'[\W_]', '', unquote(url).lower())
        return '' if hidden else url

    @extend_schema_field(serializers.DateTimeField())
    def get_published_at(self, obj):
        return serializers.DateTimeField().to_representation(obj.moderated_at or obj.created_at)

    @extend_schema_field(serializers.CharField())
    def get_owner_name(self, obj):
        return public_display_name(obj.owner)

    @extend_schema_field(serializers.ChoiceField(choices=LocalListing.SellerType.choices))
    def get_seller_type(self, obj):
        return public_seller_type(obj)

    @extend_schema_field(serializers.BooleanField())
    def get_seller_has_badge(self, obj):
        from django.conf import settings
        threshold = getattr(settings, 'SELLER_BADGE_THRESHOLD', 3)
        return _confirmed_deals(obj) >= threshold


class LocalListingDetailSerializer(LocalListingListSerializer):
    """
    Деталь: телефон і причина відхилення повертаються авторизованим/власнику.
    Повна реалізація захисту контактів — C2C-промт 6.
    """
    # 9.9: address of the make page; none for an ad outside the catalogue of makes
    make_slug = serializers.CharField(source='make_ref.slug', read_only=True, allow_null=True, default=None)
    seller_avg_rating = serializers.SerializerMethodField()
    seller_deal_count = serializers.SerializerMethodField()
    is_owner = serializers.SerializerMethodField()
    # 8.6 (D3.1): блок продавца - без email, телефона и фамилии целиком
    seller_id = serializers.IntegerField(source='owner_id', read_only=True)
    seller_member_since = serializers.SerializerMethodField()
    seller_active_listings_count = serializers.SerializerMethodField()
    dealer_page_slug = serializers.SerializerMethodField()
    # 4.3a (F6): страница «Продано» остаётся в индексе, noindex - через LOCAL_LISTING_SOLD_NOINDEX_DAYS после sold_at.
    sold_noindex = serializers.SerializerMethodField()
    price_history = serializers.SerializerMethodField()  # 9.7: newest first

    class Meta(LocalListingListSerializer.Meta):
        fields = LocalListingListSerializer.Meta.fields + [
            'make_slug', 'contact_phone', 'rejection_reason', 'price_history',
            'seller_avg_rating', 'seller_deal_count', 'is_owner',
            'seller_id', 'seller_member_since', 'seller_active_listings_count', 'dealer_page_slug',
            'sold_at', 'sold_channel', 'sold_noindex', 'blocked_reason',
        ]

    @extend_schema_field(ListingPriceHistorySerializer(many=True))
    def get_price_history(self, obj):
        if obj.status != LocalListing.Status.ACTIVE:
            return []
        rows = public_price_rows(obj)[:max(0, settings.LOCAL_LISTING_PRICE_HISTORY_ROWS)]
        return ListingPriceHistorySerializer(rows, many=True).data

    @extend_schema_field(serializers.BooleanField())
    def get_sold_noindex(self, obj):
        if obj.status != LocalListing.Status.SOLD:
            return False
        if 'noindex_days' not in self.context:  # one settings read per request, not per listing
            self.context['noindex_days'] = sold_noindex_days()
        return is_sold_noindex(obj, days=self.context['noindex_days'])

    @extend_schema_field(serializers.CharField())
    def get_seller_member_since(self, obj):
        return member_since(obj.owner)

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_dealer_page_slug(self, obj):
        return public_slug(obj.owner)

    @extend_schema_field(serializers.IntegerField())
    def get_seller_active_listings_count(self, obj):
        if hasattr(obj, 'seller_active_count'):
            return obj.seller_active_count or 0
        return LocalListing.objects.filter(owner_id=obj.owner_id, status=LocalListing.Status.ACTIVE).count()

    @extend_schema_field(serializers.BooleanField())
    def get_is_owner(self, obj):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        return bool(user and user.is_authenticated and user.pk == obj.owner_id)

    @extend_schema_field(serializers.FloatField(allow_null=True))
    def get_seller_avg_rating(self, obj):
        return _avg_rating(obj)

    @extend_schema_field(serializers.IntegerField())
    def get_seller_deal_count(self, obj):
        return _confirmed_deals(obj)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        is_auth = request and request.user and request.user.is_authenticated
        is_owner = is_auth and request.user == instance.owner

        is_moderator = is_auth and not is_owner and request.user.has_perm('local_listings.moderate_locallisting')
        if is_owner or is_moderator:
            data.update(_private_values(instance))

        # Phone is always None in detail — use /contact/ endpoint instead
        data['contact_phone'] = None

        # Причину відхилення бачить тільки власник або адмін
        # has_perm - только если не владелец: права не должны давать лишних запросов в кабинете
        if not (is_owner or is_moderator):
            data['rejection_reason'] = None
            data['blocked_reason'] = None  # 4.3a: причину блокировки видит только владелец и модератор

        return data


class LocalListingOwnerSerializer(LocalListingDetailSerializer):
    """Серіалізатор для кабінету власника — бачить всі статуси та причину відхилення."""
    can_renew = serializers.SerializerMethodField()

    class Meta(LocalListingDetailSerializer.Meta):
        fields = LocalListingDetailSerializer.Meta.fields + [
            'expiry_warned', 'free_renewals_used', 'blocked_at', 'sold_where', 'can_renew',
        ]

    @extend_schema_field(serializers.BooleanField())
    def get_can_renew(self, obj):
        """Показывать ли кнопку «Продовжити»/«Відновити» (Q9): та же логика, что в renew_listing_free."""
        from datetime import timedelta
        if obj.status == LocalListing.Status.EXPIRED:
            pass
        elif obj.status in (LocalListing.Status.ACTIVE, LocalListing.Status.HIDDEN):
            if 'warn_days' not in self.context:  # one settings read per request, not per listing
                self.context['warn_days'] = expiry_warn_days()
            if obj.expires_at is None or obj.expires_at - timezone.now() > timedelta(days=self.context['warn_days']):
                return False
        else:
            return False
        limit = free_renewals_limit()
        return not (limit and obj.free_renewals_used >= limit)

    def to_representation(self, instance):
        # 10-Q1: владельцу (и модератору) - его телефон; публичный detail по-прежнему отдаёт null.
        data = super().to_representation(instance)
        # The owner serializer only serves the owner and moderators.
        data.update(_private_values(instance))
        data['contact_phone'] = effective_contact_phone(instance) or None  # 10.23
        data['photos_count'] = len(data.get('images') or [])  # 8.4: для плашки «додайте фото»
        return data


def _private_values(listing) -> dict:
    """What only the owner and moderators get, whatever the «show on the site» marks say."""
    return {name: getattr(listing, name) for name in (
        'vin', 'plate_number', 'auction_history_url', 'show_vin', 'show_plate')}


def _listing_source(raw) -> dict:
    from core.attribution import clean_attribution
    try:
        data = clean_attribution(raw)
    except Exception:
        return {}
    return {'utm': data['utm'], 'referrer': data['referrer'], 'entry_page_url': data['entry_page_url']}


LEGAL_CONFIRM_REQUIRED = 'Підтвердіть, що авто не в розшуку, не в заставі, документи в наявності.'


# Free-text fields shown in public cards and the Telegram channel post (5.3): checked by antispam.
CONTACT_CHECKED_FIELDS = ('make', 'model', 'description', 'exchange_note', 'auction_history_url')


def _contacts_in_fields(values: dict) -> tuple[str, list]:
    """(first field with a contact, detected types) or ('', [])."""
    from .antispam import check_contacts

    for field in CONTACT_CHECKED_FIELDS:
        detected = check_contacts(values.get(field) or '')
        if field == 'auction_history_url':
            # it is a link by design, and lot numbers look like phones
            detected = [kind for kind in detected if kind in ('email', 'messenger')]
        if detected:
            return field, detected
    return '', []


# 8.3: mandatory when a listing is submitted; old listings are edited without them.
LAUNCH_FIELDS_REQUIRED = {
    'drive_type': {'required': True, 'allow_blank': False},
    'color': {'required': True, 'allow_blank': False},
    'customs_cleared': {'required': True, 'allow_null': False},
    'accident': {'required': True, 'allow_null': False},
}


def _vin_field():
    return serializers.CharField(required=False, allow_blank=True, validators=[validate_vin])


def _plate_field():
    # longer than the column: spaces and hyphens are dropped before it is stored
    return serializers.CharField(required=False, allow_blank=True, max_length=20, validators=[validate_plate])


def _drop_note_without_exchange(attrs, instance=None):
    """A wish about an exchange the seller does not offer must not stay on the page."""
    offered = attrs.get('exchange', getattr(instance, 'exchange', None))
    if not offered and ('exchange' in attrs or 'exchange_note' in attrs):
        attrs['exchange_note'] = ''


def _auction_url_field():
    return serializers.CharField(required=False, allow_blank=True, max_length=500, validators=[validate_auction_url])


def _legacy_usa_field():
    """The tick of the previous release: still accepted from its pages, see _read_legacy_usa()."""
    return serializers.BooleanField(required=False)


def _read_legacy_usa(attrs, instance=None):
    ticked = attrs.pop('imported_from_usa', None)
    if ticked is None or 'import_origin' in attrs:
        return
    if ticked:
        attrs['import_origin'] = ImportOrigin.USA
    elif getattr(instance, 'import_origin', '') == ImportOrigin.USA:
        attrs['import_origin'] = ''


def _check_engine_volume(value, instance=None):
    """A volume saved before the limits existed does not block the edit of the other fields."""
    if value != getattr(instance, 'engine_cc', None):
        try:
            validate_engine_cc(value)
        except DjangoValidationError as err:  # the bot calls validate_engine_cc() outside of DRF
            raise serializers.ValidationError(err.messages) from None
    return value


def _check_usa(attrs, instance=None):
    """4.11: the badge of a car from the USA needs a VIN.

    Ads of other sellers are not looked at: a different answer for a used VIN would let anybody guess the full number
    behind the mask. Only the seller's own second ad is refused, when it is saved (claim_own_vin).
    """
    vin = attrs.get('vin', getattr(instance, 'vin', ''))
    if attrs.get('import_origin', getattr(instance, 'import_origin', '')) == ImportOrigin.USA and not vin:
        raise serializers.ValidationError({'vin': VIN_NEEDED})


def mask_vin(vin: str) -> str:
    """Public form of a VIN: the last 6 characters, unless the owner of the site opened it in full."""
    if not vin or settings.LISTING_SHOW_VIN:
        return vin
    return '*' * (len(vin) - 6) + vin[-6:]


def _check_year(value):
    latest = timezone.localdate().year + 1
    if value < 1900 or value > latest:
        raise serializers.ValidationError(f'Рік має бути між 1900 та {latest}.')
    return value


def _check_mileage(value):
    limit = int(settings.LOCAL_LISTING_MILEAGE_MAX)
    if value > limit:
        raise serializers.ValidationError(f'Пробіг не може перевищувати {limit} км.')
    return value


def _check_description_length(value):
    """8.5 (B5.1): длина описания не больше LOCAL_LISTING_DESCRIPTION_MAX (и при создании, и при правке)."""
    limit = int(settings.LOCAL_LISTING_DESCRIPTION_MAX)
    if value and len(value) > limit:
        raise serializers.ValidationError(f'Опис не довше {limit} символів (зараз {len(value)}).')
    return value


class LocalListingCreateSerializer(serializers.ModelSerializer):
    images = LocalListingImageSerializer(many=True, read_only=True)
    agreed_to_rules = serializers.BooleanField(write_only=True)
    # 8.5 (N6.1): отдельная отметка «не в розшуку, не в заставі, документи є»; без неё - 400.
    legal_confirmed = serializers.BooleanField(write_only=True, required=False, default=False)
    # Источник визита на момент подачи (2.14): только запись, мусор тихо отбрасывается.
    attribution = serializers.JSONField(write_only=True, required=False, allow_null=True)
    # 8.1: make and model come from the catalogue; their text is filled by the model.
    make_id = _catalog_field('make_ref', VehicleMake.objects, MAKE_NEEDED)
    model_id = _catalog_field('model_ref', VehicleModel.objects, MODEL_NEEDED)
    vin = _vin_field()
    plate_number = _plate_field()
    auction_history_url = _auction_url_field()
    imported_from_usa = _legacy_usa_field()

    class Meta:
        model = LocalListing
        fields = [
            'id', 'make', 'model', 'make_id', 'model_id', 'year', 'mileage_km', 'engine_cc',
            'fuel_type', 'transmission', 'body_type', 'doors', 'condition',
            'drive_type', 'color', 'customs_cleared', 'accident',
            'import_origin', 'imported_from_usa', 'vin', 'auction_history_url', 'plate_number', 'show_vin', 'show_plate',
            'engine_power_hp', 'was_taxi', 'owners_count', 'exchange', 'exchange_note',
            'price', 'currency', 'price_type',
            'region', 'city',
            'description', 'status', 'seller_type', 'contact_phone',
            'images', 'created_at', 'updated_at',
            'agreed_to_rules', 'legal_confirmed', 'attribution',
        ]
        read_only_fields = ['id', 'make', 'model', 'status', 'created_at', 'updated_at', 'images', 'seller_type']
        extra_kwargs = LAUNCH_FIELDS_REQUIRED

    def validate_mileage_km(self, value):
        return _check_mileage(value)

    def validate_vin(self, value):
        return value.upper()

    def validate_plate_number(self, value):
        return normalize_plate(value)

    def validate_engine_cc(self, value):
        return _check_engine_volume(value, self.instance)

    def validate_description(self, value):
        return _check_description_length(value)

    def validate_agreed_to_rules(self, value):
        if not value:
            raise serializers.ValidationError(
                'Необхідно погодитися з правилами розміщення оголошень.'
            )
        return value

    def validate(self, attrs):
        if not attrs.get('legal_confirmed'):
            raise serializers.ValidationError({'legal_confirmed': [LEGAL_CONFIRM_REQUIRED]})
        _check_model_of_make(attrs['make_ref'], attrs['model_ref'])
        _read_legacy_usa(attrs)
        _check_usa(attrs)
        _drop_note_without_exchange(attrs)
        city = attrs.get('city')
        if city is not None and not city.is_active:
            raise serializers.ValidationError({'city': CITY_INACTIVE})
        region = attrs.get('region')
        if city and region and city.region_id != region.id:
            raise serializers.ValidationError({'city': 'Місто не належить до вказаної області.'})
        self.check_active_limit()
        # 10.23 (F1): телефон объявления - подтверждённый номер владельца, присланный клиентом игнорируется
        owner = self.context['request'].user
        confirmed = verified_phone(owner)
        if confirmed:
            attrs['contact_phone'] = confirmed
        elif not can_publish(owner):
            raise serializers.ValidationError({'contact_phone': [PHONE_NEEDED]})
        return attrs

    def check_active_limit(self):
        """Called from validate(), so the answer is in non_field_errors (10-Q4)."""
        error = active_limit_error(self.context['request'].user)
        if error:
            raise serializers.ValidationError({'non_field_errors': [error]})

    def validate_year(self, value):
        return _check_year(value)

    def create(self, validated_data):
        from .antispam import contacts_blocked, contacts_error

        agreed = validated_data.pop('agreed_to_rules')
        validated_data.pop('legal_confirmed', None)
        validated_data['legal_confirmed'] = True  # validate() не пропускает без отметки
        validated_data['legal_confirmed_at'] = timezone.now()
        validated_data.update(_listing_source(validated_data.pop('attribution', None)))
        owner = self.context['request'].user

        validated_data['owner'] = owner
        as_draft = self.context.get('as_draft', False)  # 9.22: imported ads are submitted later
        validated_data['status'] = LocalListing.Status.DRAFT if as_draft else LocalListing.Status.PENDING
        # 8.6 (D1.1): тип продавца определяет сервер; присланный клиентом seller_type игнорируется
        validated_data['seller_type'] = (
            LocalListing.SellerType.DEALER if owner.is_verified_dealer else LocalListing.SellerType.PRIVATE
        )
        if agreed:
            validated_data['agreed_to_rules'] = True
            validated_data['agreed_to_rules_at'] = timezone.now()

        field, detected = _contacts_in_fields(validated_data)
        if detected:
            if contacts_blocked():
                raise serializers.ValidationError({field: contacts_error(detected)})
            validated_data['has_contact_in_text'] = True

        from .services import record_price_change
        with _api_errors(), transaction.atomic():
            # A draft takes no VIN: submit_draft claims it. A CSV check would otherwise keep a global VIN lock
            # per row until the whole file is done, and two dealers could deadlock.
            if not as_draft:
                claim_own_vin(owner, validated_data.get('vin', ''))  # the lock is held until the ad is saved
            listing = super().create(validated_data)
            journal_created(listing, StatusTrigger.SUBMIT, actor=owner)
        record_price_change(listing)  # 8.6: первая запись истории цены
        if not as_draft:
            notify_pending(listing)  # 4.5b (05-Q9)
        return listing


@contextmanager
def _api_errors():
    """Refusals of the status rules as DRF errors."""
    try:
        yield
    except ListingActionError as err:
        if err.status_code == 403:
            raise PermissionDenied(err.detail) from err
        raise serializers.ValidationError({err.field: [err.detail]}) from err


class LocalListingUpdateSerializer(serializers.ModelSerializer):
    # 4.3a (G4.3): опрос «Де продали?» - только вместе с status=sold; принимаются лишь активные варианты.
    sold_where = serializers.PrimaryKeyRelatedField(
        queryset=SoldWhereOption.objects.filter(is_active=True), required=False, allow_null=True,
    )
    make_id = _catalog_field('make_ref', VehicleMake.objects, MAKE_NEEDED, required=False)
    model_id = _catalog_field('model_ref', VehicleModel.objects, MODEL_NEEDED, required=False)
    vin = _vin_field()
    plate_number = _plate_field()
    auction_history_url = _auction_url_field()
    imported_from_usa = _legacy_usa_field()

    class Meta:
        model = LocalListing
        fields = [
            'make', 'model', 'make_id', 'model_id', 'year', 'mileage_km', 'engine_cc',
            'fuel_type', 'transmission', 'body_type', 'doors', 'condition',
            'drive_type', 'color', 'customs_cleared', 'accident',
            'import_origin', 'imported_from_usa', 'vin', 'auction_history_url', 'plate_number', 'show_vin', 'show_plate',
            'engine_power_hp', 'was_taxi', 'owners_count', 'exchange', 'exchange_note',
            'price', 'currency', 'price_type',
            'region', 'city',
            'description', 'status', 'contact_phone',
            'sold_channel', 'sold_where',
        ]
        read_only_fields = ['make', 'model']
        # an answer once given cannot be taken back
        extra_kwargs = {name: {**kw, 'required': False} for name, kw in LAUNCH_FIELDS_REQUIRED.items()}

    def validate_year(self, value):
        return _check_year(value)

    def validate_mileage_km(self, value):
        return _check_mileage(value)

    def validate_vin(self, value):
        return value.upper()

    def validate_plate_number(self, value):
        return normalize_plate(value)

    def validate_engine_cc(self, value):
        return _check_engine_volume(value, self.instance)

    def validate_description(self, value):
        return _check_description_length(value)

    def validate(self, attrs):
        _read_legacy_usa(attrs, self.instance)
        _check_usa(attrs, self.instance)
        _drop_note_without_exchange(attrs, self.instance)
        if 'make_ref' in attrs or 'model_ref' in attrs:
            make = attrs.get('make_ref', self.instance.make_ref)
            model = attrs.get('model_ref', self.instance.model_ref)
            if make is None:
                raise serializers.ValidationError({'make_id': MAKE_NEEDED})
            if model is None:
                raise serializers.ValidationError({'model_id': MODEL_NEEDED})
            _check_model_of_make(make, model)
        city = attrs.get('city', getattr(self.instance, 'city', None))
        # 8.2: новый выбор - только активный пункт; старое объявление с отключённым пунктом правится как раньше.
        if 'city' in attrs and attrs['city'] is not None and not attrs['city'].is_active \
                and attrs['city'].pk != getattr(self.instance, 'city_id', None):
            raise serializers.ValidationError({'city': CITY_INACTIVE})
        region = attrs.get('region', getattr(self.instance, 'region', None))
        if city and region and city.region_id != region.id:
            raise serializers.ValidationError({'city': 'Місто не належить до вказаної області.'})
        # 10.23 (F1): правит владелец или модератор; номер берётся у владельца объявления, не у request.user
        owner = getattr(self.instance, 'owner', None)
        confirmed = verified_phone(owner)
        if confirmed:
            attrs['contact_phone'] = confirmed
        with _api_errors():
            check_owner_edit(self.instance, attrs, by_moderator=self._is_moderator())
        # G4.3: опрос и канал продажи принимаются только вместе с status=sold
        if ('sold_where' in attrs or 'sold_channel' in attrs) and attrs.get('status') != LocalListing.Status.SOLD:
            raise serializers.ValidationError({'sold_where': 'Опитування «Де продали?» доступне лише разом зі статусом sold.'})
        return attrs

    def validate_contact_phone(self, value):
        # 10-Q1: телефон не затирается пустой строкой; отсутствие поля в PATCH его не меняет.
        # 10.23: у владельца с подтверждённым номером присланное значение игнорируется (подставит validate()).
        confirmed = verified_phone(getattr(self.instance, 'owner', None))
        if confirmed:
            return confirmed
        value = (value or '').strip().replace(' ', '')
        if not value:
            raise serializers.ValidationError("Вкажіть телефон для зв'язку.")
        if not PHONE_RE.match(value):
            raise serializers.ValidationError(PHONE_FORMAT_ERROR)
        return value

    def validate_status(self, value):
        # Not _api_errors(): DRF puts the text under this field itself.
        try:
            check_requested_status(self.instance, value, by_moderator=self._is_moderator())
        except ListingActionError as err:
            if err.status_code == 403:
                raise PermissionDenied(err.detail) from err
            raise serializers.ValidationError(err.detail) from err
        return value

    def _is_moderator(self) -> bool:
        user = getattr(self.context.get('request'), 'user', None)
        return bool(user and user.is_authenticated and user.has_perm('local_listings.moderate_locallisting'))

    def update(self, instance, validated_data):
        from .antispam import contacts_blocked, contacts_error

        with _api_errors():
            validated_data = resolve_owner_edit(
                instance, validated_data, by_moderator=self._is_moderator(), actor=self.context['request'].user)

        if settings.ANTISPAM_MODE != 'off' and set(CONTACT_CHECKED_FIELDS) & set(validated_data):
            # Untouched fields keep their saved value: the flag reflects the whole ad.
            values = {f: validated_data.get(f, getattr(instance, f)) for f in CONTACT_CHECKED_FIELDS}
            field, detected = _contacts_in_fields(values)
            if detected:
                if contacts_blocked():
                    raise serializers.ValidationError({field: contacts_error(detected)})
                validated_data['has_contact_in_text'] = True
            else:
                validated_data['has_contact_in_text'] = False

        with _api_errors():
            return save_owner_edit(
                instance, validated_data, save=super().update, actor=self.context['request'].user)


# 4.4 (05-Q4): the single list of catalog query parameters. Used by the catalog filter backend and by
# SavedSearchSerializer, so a saved search accepts exactly what the catalog accepts.
CATALOG_ORDERINGS = ('-created_at', 'created_at', 'price', '-price', 'year', '-year', 'mileage_km', '-mileage_km')
PRICE_CURRENCIES = ('UAH', 'USD', 'EUR')
_PARAM_TEXT_MAX_LEN = 100


# Several makes at once (9.8): enough for a buyer comparing brands, small enough to keep the query cheap.
MAX_MAKE_IDS = 10


class _IdListField(serializers.Field):
    """«3» or «3,5» -> [3, 5] without repeats, so links with a single id keep working."""

    default_error_messages = {'too_many': 'Можна обрати не більше {limit} марок.'}

    def to_internal_value(self, data):
        # a list is the already validated value: the catalog filter passes it through this serializer twice
        parts = data if isinstance(data, list) else str(data).split(',')
        if len(parts) > MAX_MAKE_IDS:
            self.fail('too_many', limit=MAX_MAKE_IDS)
        item = serializers.IntegerField(min_value=1, max_value=2**31 - 1)
        return list(dict.fromkeys(item.run_validation(part) for part in parts))


class LocalListingQuerySerializer(serializers.Serializer):
    """Validates catalog query parameters. Invalid value -> 400 {"field": [...]}; unknown keys are ignored.

    Blank values ("?price_min=") count as "not set". Price bounds are expressed in `price_currency`
    (UAH when omitted); conversion to UAH happens in `local_listings.filters`.
    """
    make = serializers.CharField(required=False, max_length=_PARAM_TEXT_MAX_LEN)
    model = serializers.CharField(required=False, max_length=_PARAM_TEXT_MAX_LEN)
    make_id = _IdListField(required=False)
    model_id = serializers.IntegerField(required=False, min_value=1, max_value=2**31 - 1)
    search = serializers.CharField(required=False, max_length=_PARAM_TEXT_MAX_LEN)
    year_min = serializers.IntegerField(required=False, min_value=0, max_value=9999)
    year_max = serializers.IntegerField(required=False, min_value=0, max_value=9999)
    # max_digits=15 / 2 decimal places fits price column (12 digits) in any currency; also blocks 1e999 and NaN
    price_min = serializers.DecimalField(required=False, max_digits=15, decimal_places=2, min_value=0)
    price_max = serializers.DecimalField(required=False, max_digits=15, decimal_places=2, min_value=0)
    price_currency = serializers.ChoiceField(required=False, choices=PRICE_CURRENCIES)
    fuel_type = serializers.ChoiceField(required=False, choices=LocalListing.FuelType.choices)
    transmission = serializers.ChoiceField(required=False, choices=LocalListing.Transmission.choices)
    body_type = serializers.ChoiceField(required=False, choices=LocalListing.BodyType.choices)
    doors = serializers.ChoiceField(required=False, choices=DOOR_COUNTS)
    region = serializers.IntegerField(required=False, min_value=1, max_value=2**31 - 1)
    city = serializers.IntegerField(required=False, min_value=1, max_value=2**31 - 1)
    radius_km = serializers.ChoiceField(required=False, choices=RADIUS_CHOICES_KM)
    mileage_max = serializers.IntegerField(required=False, min_value=0, max_value=10**7)
    drive_type = serializers.ChoiceField(required=False, choices=LocalListing.DriveType.choices)
    color = serializers.ChoiceField(required=False, choices=LocalListing.Color.choices)
    customs_cleared = serializers.ChoiceField(required=False, choices=('true', 'false'))
    accident = serializers.ChoiceField(required=False, choices=('true', 'false'))
    import_origin = serializers.ChoiceField(required=False, choices=ImportOrigin.choices)
    # saved searches and links made before 9.65
    imported_from_usa = serializers.ChoiceField(required=False, choices=('true', 'false'))
    was_taxi = serializers.ChoiceField(required=False, choices=('true', 'false'))
    exchange = serializers.ChoiceField(required=False, choices=('true', 'false'))
    engine_power_min = serializers.IntegerField(required=False, min_value=0, max_value=10**4)
    engine_power_max = serializers.IntegerField(required=False, min_value=0, max_value=10**4)
    engine_cc_min = serializers.IntegerField(required=False, min_value=0, max_value=10**5)
    engine_cc_max = serializers.IntegerField(required=False, min_value=0, max_value=10**5)
    with_photos = serializers.ChoiceField(required=False, choices=('true',))
    seller_type = serializers.ChoiceField(required=False, choices=LocalListing.SellerType.choices)
    ordering = serializers.ChoiceField(required=False, choices=CATALOG_ORDERINGS)

    def to_internal_value(self, data):
        # Drop blank values before field validation so "?region=" is not an error.
        if hasattr(data, 'keys'):
            # `make_id` may be repeated in a query string; blank repeats are dropped like blank values
            repeated = data.getlist('make_id') if hasattr(data, 'getlist') else []
            data = {k: data.get(k) for k in data.keys() if k in self.fields and data.get(k) not in (None, '')}
            if len(repeated) > 1:
                data['make_id'] = ','.join(filter(None, repeated))
                if not data['make_id']:
                    del data['make_id']
        return super().to_internal_value(data)

    def validate(self, attrs):
        # a radius is measured from a city, like `price_currency` it selects nothing alone
        if 'city' not in attrs:
            attrs.pop('radius_km', None)
        return attrs


def validate_catalog_params(params) -> dict:
    """Validated catalog parameters (ints, Decimals, strings); raises ValidationError {"field": [...]}."""
    serializer = LocalListingQuerySerializer(data=params)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)
