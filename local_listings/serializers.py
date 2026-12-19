import datetime
import re

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from users.display import public_display_name

from .models import City, LocalListing, LocalListingImage, PromotionTariff, Region, SoldChannel, SoldWhereOption
from .permissions import is_staff_or_admin
from .phone import PHONE_NEEDED, can_publish, effective_contact_phone, verified_phone
from .services import (
    BLOCKED_BY_MODERATOR_TEXT,
    EXPIRED_TEXT,
    REMODERATED_STATUSES,
    _normalized,
    expiry_warn_days,
    free_renewals_limit,
    is_sold_noindex,
    is_substantive_change,
    min_photos,
    notify_pending,
)

# Fields that may accompany status=sold (survey + phone substitution done by validate()).
SOLD_SIDE_FIELDS = frozenset({'status', 'sold_channel', 'sold_where', 'contact_phone'})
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


class LocalListingImageSerializer(serializers.ModelSerializer):
    # 8.4: thumbnail - миниатюра для карточек (null у фото до 8.4)
    class Meta:
        model = LocalListingImage
        fields = ['id', 'image', 'thumbnail', 'source_url', 'is_primary']


def public_seller_type(listing) -> str:
    """8.6: «dealer» отдаётся, только пока владелец верифицирован."""
    if listing.seller_type == LocalListing.SellerType.DEALER and listing.owner.is_verified_dealer:
        return LocalListing.SellerType.DEALER
    return LocalListing.SellerType.PRIVATE


def member_since(user) -> str | None:
    """Месяц регистрации «YYYY-MM» (фронт пишет «на сайті з березня 2026»)."""
    joined = getattr(user, 'created_at', None) or getattr(user, 'date_joined', None)
    return joined.strftime('%Y-%m') if joined else None


class LocalListingListSerializer(serializers.ModelSerializer):
    """Публічний список — тільки active, без телефону та причини відхилення."""
    images = LocalListingImageSerializer(many=True, read_only=True)
    region_name = serializers.CharField(source='region.name', read_only=True)
    city_name = serializers.CharField(source='city.name', read_only=True)
    owner_name = serializers.SerializerMethodField()
    seller_has_badge = serializers.SerializerMethodField()
    # 8.6 (D1.1): «дилер» - только пока владелец верифицирован (отзыв роли сразу убирает метку везде).
    seller_type = serializers.SerializerMethodField()

    class Meta:
        model = LocalListing
        fields = [
            'id', 'make', 'model', 'year', 'mileage_km', 'engine_cc',
            'fuel_type', 'transmission', 'body_type', 'condition',
            'price', 'currency', 'price_usd', 'price_type',
            'region', 'region_name', 'city', 'city_name',
            'description', 'status', 'seller_type',
            'owner_name', 'images',
            'expires_at', 'promoted_until', 'bumped_at',
            'created_at', 'updated_at',
            'seller_has_badge', 'source_channel',
        ]
        read_only_fields = ['source_channel', 'price_usd']  # 9.57: ставит только staff в админке
        # contact_phone intentionally excluded from public list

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
    seller_avg_rating = serializers.SerializerMethodField()
    seller_deal_count = serializers.SerializerMethodField()
    is_owner = serializers.SerializerMethodField()
    # 8.6 (D3.1): блок продавца - без email, телефона и фамилии целиком
    seller_id = serializers.IntegerField(source='owner_id', read_only=True)
    seller_member_since = serializers.SerializerMethodField()
    seller_active_listings_count = serializers.SerializerMethodField()
    # 4.3a (F6): страница «Продано» остаётся в индексе, noindex - через LOCAL_LISTING_SOLD_NOINDEX_DAYS после sold_at.
    sold_noindex = serializers.SerializerMethodField()

    class Meta(LocalListingListSerializer.Meta):
        fields = LocalListingListSerializer.Meta.fields + [
            'contact_phone', 'rejection_reason',
            'seller_avg_rating', 'seller_deal_count', 'is_owner',
            'seller_id', 'seller_member_since', 'seller_active_listings_count',
            'sold_at', 'sold_channel', 'sold_noindex', 'blocked_reason',
        ]

    @extend_schema_field(serializers.BooleanField())
    def get_sold_noindex(self, obj):
        return is_sold_noindex(obj)

    @extend_schema_field(serializers.CharField())
    def get_seller_member_since(self, obj):
        return member_since(obj.owner)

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

        # Phone is always None in detail — use /contact/ endpoint instead
        data['contact_phone'] = None

        # Причину відхилення бачить тільки власник або адмін
        # has_perm - только если не владелец: права не должны давать лишних запросов в кабинете
        if not (is_owner or (is_auth and request.user.has_perm('local_listings.moderate_locallisting'))):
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
        data['contact_phone'] = effective_contact_phone(instance) or None  # 10.23
        data['photos_count'] = len(data.get('images') or [])  # 8.4: для плашки «додайте фото»
        return data


def _listing_source(raw) -> dict:
    from core.attribution import clean_attribution
    try:
        data = clean_attribution(raw)
    except Exception:
        return {}
    return {'utm': data['utm'], 'referrer': data['referrer'], 'entry_page_url': data['entry_page_url']}


LEGAL_CONFIRM_REQUIRED = 'Підтвердіть, що авто не в розшуку, не в заставі, документи в наявності.'


# Free-text fields shown in public cards and the Telegram channel post (5.3): checked by antispam.
CONTACT_CHECKED_FIELDS = ('make', 'model', 'description')


def _contacts_in_fields(values: dict) -> tuple[str, list]:
    """(first field with a contact, detected types) or ('', [])."""
    from .antispam import detect_contacts

    for field in CONTACT_CHECKED_FIELDS:
        detected = detect_contacts(values.get(field) or '')
        if detected:
            return field, detected
    return '', []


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

    class Meta:
        model = LocalListing
        fields = [
            'id', 'make', 'model', 'year', 'mileage_km', 'engine_cc',
            'fuel_type', 'transmission', 'body_type', 'condition',
            'price', 'currency', 'price_type',
            'region', 'city',
            'description', 'status', 'seller_type', 'contact_phone',
            'images', 'created_at', 'updated_at',
            'agreed_to_rules', 'legal_confirmed', 'attribution',
        ]
        read_only_fields = ['id', 'status', 'created_at', 'updated_at', 'images', 'seller_type']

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
        city = attrs.get('city')
        if city is not None and not city.is_active:
            raise serializers.ValidationError({'city': CITY_INACTIVE})
        region = attrs.get('region')
        if city and region and city.region_id != region.id:
            raise serializers.ValidationError({'city': 'Місто не належить до вказаної області.'})
        self._check_active_limit()
        # 10.23 (F1): телефон объявления - подтверждённый номер владельца, присланный клиентом игнорируется
        owner = self.context['request'].user
        confirmed = verified_phone(owner)
        if confirmed:
            attrs['contact_phone'] = confirmed
        elif not can_publish(owner):
            raise serializers.ValidationError({'contact_phone': [PHONE_NEEDED]})
        return attrs

    def _check_active_limit(self):
        """Лимит active + pending (10-Q4: в validate, ответ - non_field_errors). 0 = без лимита.

        На staff не распространяется: в «засеве» объявления вносит staff (решение владельца после промта 02).
        Брокер - участник рынка, хоть и is_staff: лимит для него действует (ревью 4.2).
        """
        max_active = int(getattr(settings, 'LOCAL_LISTING_MAX_ACTIVE', 10) or 0)
        owner = self.context['request'].user
        if max_active <= 0 or (is_staff_or_admin(owner) and not owner.is_broker):
            return
        active_count = LocalListing.objects.filter(
            owner=owner, status__in=[LocalListing.Status.ACTIVE, LocalListing.Status.PENDING],
        ).count()
        if active_count >= max_active:
            raise serializers.ValidationError(
                f'Досягнуто ліміт активних оголошень ({max_active}). '
                f'Закрийте або видаліть існуючі перед подачею нового.'
            )


    def validate_year(self, value):
        current_year = datetime.date.today().year
        if value < 1900 or value > current_year + 1:
            raise serializers.ValidationError(f'Рік має бути між 1900 та {current_year + 1}.')
        return value

    def create(self, validated_data):
        from django.conf import settings as dj_settings

        from .antispam import contacts_error

        agreed = validated_data.pop('agreed_to_rules')
        validated_data.pop('legal_confirmed', None)
        validated_data['legal_confirmed'] = True  # validate() не пропускает без отметки
        validated_data['legal_confirmed_at'] = timezone.now()
        validated_data.update(_listing_source(validated_data.pop('attribution', None)))
        owner = self.context['request'].user

        validated_data['owner'] = owner
        validated_data['status'] = LocalListing.Status.PENDING
        # 8.6 (D1.1): тип продавца определяет сервер; присланный клиентом seller_type игнорируется
        validated_data['seller_type'] = (
            LocalListing.SellerType.DEALER if owner.is_verified_dealer else LocalListing.SellerType.PRIVATE
        )
        if agreed:
            validated_data['agreed_to_rules'] = True
            validated_data['agreed_to_rules_at'] = timezone.now()

        antispam_mode = getattr(dj_settings, 'ANTISPAM_MODE', 'soft')
        field, detected = _contacts_in_fields(validated_data) if antispam_mode != 'off' else ('', [])
        if detected:
            if antispam_mode == 'hard':
                raise serializers.ValidationError({field: contacts_error(detected)})
            validated_data['has_contact_in_text'] = True

        from .services import record_price_change
        listing = super().create(validated_data)
        record_price_change(listing)  # 8.6: первая запись истории цены
        notify_pending(listing)  # 4.5b (05-Q9)
        return listing


class LocalListingUpdateSerializer(serializers.ModelSerializer):
    # 4.3a (G4.3): опрос «Де продали?» - только вместе с status=sold; принимаются лишь активные варианты.
    sold_where = serializers.PrimaryKeyRelatedField(
        queryset=SoldWhereOption.objects.filter(is_active=True), required=False, allow_null=True,
    )

    class Meta:
        model = LocalListing
        fields = [
            'make', 'model', 'year', 'mileage_km', 'engine_cc',
            'fuel_type', 'transmission', 'body_type', 'condition',
            'price', 'currency', 'price_type',
            'region', 'city',
            'description', 'status', 'contact_phone',
            'sold_channel', 'sold_where',
        ]

    def validate_description(self, value):
        return _check_description_length(value)

    def validate(self, attrs):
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
        self._check_transition(attrs)
        if self.instance is not None and self.instance.status == LocalListing.Status.SOLD \
                and not self._is_moderator() and is_substantive_change(self.instance, attrs):
            raise serializers.ValidationError({'status': 'Продане оголошення не можна редагувати.'})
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
        # Владелец ставит только hidden/sold и возвращает hidden -> active; модерацию и блокировку ему не отдаём.
        instance = self.instance
        if instance is not None and instance.status == LocalListing.Status.BLOCKED and not self._is_moderator():
            raise PermissionDenied(BLOCKED_BY_MODERATOR_TEXT)
        if value == LocalListing.Status.BLOCKED:
            raise PermissionDenied('Статус «заблоковано» встановлює лише модератор.')
        allowed_owner = {LocalListing.Status.HIDDEN, LocalListing.Status.SOLD, LocalListing.Status.ACTIVE}
        if value not in allowed_owner:
            raise serializers.ValidationError('Можна встановити: hidden, sold, active.')
        return value

    def _is_moderator(self) -> bool:
        user = getattr(self.context.get('request'), 'user', None)
        return bool(user and user.is_authenticated and user.has_perm('local_listings.moderate_locallisting'))

    def _check_transition(self, attrs):
        """Переходы статуса владельца (05-Q7, B11): hidden<->active, sold/hidden из допустимых, sold финален."""
        target = attrs.get('status')
        current = self.instance.status
        if target is None or target == current:
            return
        Status = LocalListing.Status
        if target == Status.HIDDEN:
            if current not in (Status.ACTIVE, Status.PENDING, Status.REJECTED, Status.EXPIRED):
                raise serializers.ValidationError({'status': 'Приховати можна лише оголошення, що ще не продане.'})
        elif target == Status.SOLD:
            # B11: pending/rejected не уходят в sold (иначе выпадают из очереди модерации)
            if current not in (Status.ACTIVE, Status.HIDDEN, Status.EXPIRED):
                raise serializers.ValidationError({'status': 'Позначити проданим можна лише опубліковане оголошення.'})
            if current == Status.HIDDEN and self.instance.moderated_at is None:
                # pending -> hidden -> sold иначе публикует неодобренный контент на странице «Продано»
                raise serializers.ValidationError({'status': 'Оголошення не пройшло модерацію.'})
            changed = [
                f for f in attrs
                if f not in SOLD_SIDE_FIELDS and _normalized(f, attrs[f]) != _normalized(f, getattr(self.instance, f))
            ]
            if changed and not self._is_moderator():
                # «продано» - публичная страница; текст и цена не меняются вместе со статусом
                raise serializers.ValidationError({'status': 'Позначте проданим без зміни інших полів.'})
        elif target == Status.ACTIVE:
            if current == Status.EXPIRED:
                raise serializers.ValidationError({'status': EXPIRED_TEXT})
            if current != Status.HIDDEN:
                raise serializers.ValidationError({'status': 'Повернути в каталог можна лише приховане оголошення.'})
            expires = self.instance.expires_at
            if expires is not None and expires <= timezone.now():
                raise serializers.ValidationError({'status': EXPIRED_TEXT})

    def update(self, instance, validated_data):
        from django.conf import settings as dj_settings

        from .antispam import contacts_error

        Status = LocalListing.Status
        current_status = instance.status
        requested = validated_data.get('status')
        substantive_changed = is_substantive_change(instance, validated_data)

        if current_status == Status.BLOCKED and not self._is_moderator():
            # blocked правкой не снимается и не правится владельцем: иначе после разблокировки вернулся бы
            # неодобренный контент (G1.3)
            raise PermissionDenied(BLOCKED_BY_MODERATOR_TEXT)

        if requested == Status.SOLD:
            # sold финален для владельца; ремодерация не нужна. Канал по умолчанию - «поза сайтом» (через сделку его
            # ставит сервис сделки), sold_at - момент отметки.
            validated_data.setdefault('sold_channel', SoldChannel.OFF_SITE)
            if instance.sold_at is None:
                validated_data['sold_at'] = timezone.now()

        # Суттєва правка active/expired/hidden -> ремодерація (B1: expired + правка + продовження иначе опубликует
        # непроверенный контент; hidden -> active - тоже обход). moderated_at сбрасывается: контент не одобрен.
        elif substantive_changed and current_status in REMODERATED_STATUSES:
            validated_data['status'] = Status.PENDING
            validated_data['moderated_at'] = None
            validated_data['rejection_reason'] = ''

        # Будь-яка правка rejected -> ремодерація (власник виправив); «приховати» відхилене - лише приховати (B11)
        elif current_status == Status.REJECTED and requested == Status.HIDDEN:
            validated_data['moderated_at'] = None
        elif current_status == Status.REJECTED:
            # 10.30: фото отклонённого могли удалить через N дней - без них на модерацию не отправляем
            need = min_photos()
            if need and instance.images.count() < need:
                raise serializers.ValidationError({'images': [
                    f'Фото цього оголошення видалено. Завантажте фото заново: потрібно щонайменше {need}.'
                ]})
            validated_data['status'] = Status.PENDING
            validated_data['moderated_at'] = None
            validated_data['rejection_reason'] = ''

        # pending -> hidden: контент не одобрен, возврат в active пойдёт через модерацию (B11)
        elif current_status == Status.PENDING and requested == Status.HIDDEN:
            validated_data['moderated_at'] = None

        # hidden -> active (05-Q7): только если одобрено и без правок после модерации, иначе pending
        elif current_status == Status.HIDDEN and requested == Status.ACTIVE and instance.moderated_at is None:
            validated_data['status'] = Status.PENDING
            validated_data['rejection_reason'] = ''

        # 10.23 (F4): на модерацию уходит только объявление владельца с подтверждённым телефоном
        if validated_data.get('status') == LocalListing.Status.PENDING and not can_publish(instance.owner):
            raise serializers.ValidationError({'contact_phone': [PHONE_NEEDED]})

        antispam_mode = getattr(dj_settings, 'ANTISPAM_MODE', 'soft')
        if antispam_mode != 'off' and set(CONTACT_CHECKED_FIELDS) & set(validated_data):
            # Untouched fields keep their saved value: the flag reflects the whole ad.
            values = {f: validated_data.get(f, getattr(instance, f)) for f in CONTACT_CHECKED_FIELDS}
            field, detected = _contacts_in_fields(values)
            if detected:
                if antispam_mode == 'hard':
                    raise serializers.ValidationError({field: contacts_error(detected)})
                validated_data['has_contact_in_text'] = True
            else:
                validated_data['has_contact_in_text'] = False

        from .services import record_price_change
        with transaction.atomic():
            already_sold = current_status == Status.SOLD
            if requested == Status.SOLD:
                # Race with confirm_deal: decide on the locked row. A listing sold meanwhile keeps its channel/date.
                if LocalListing.objects.select_for_update().get(pk=instance.pk).status == Status.SOLD:
                    already_sold = True
                    validated_data.pop('sold_channel', None)
                    validated_data.pop('sold_at', None)
            listing = super().update(instance, validated_data)
            if requested == Status.SOLD and not already_sold:
                # 4.6: sold without a deal (off-site) - open proposals are void, buyers are told.
                from deals.models import CancelReason
                from deals.services import cancel_open_deals
                cancel_open_deals(listing, CancelReason.SOLD_ELSEWHERE)
        if 'price' in validated_data or 'currency' in validated_data:
            record_price_change(listing)  # 8.6: запись только при реальном изменении цены/валюты
        if listing.status == LocalListing.Status.PENDING and current_status != Status.PENDING:
            notify_pending(listing)  # 4.5b (05-Q9): ремодерация
        return listing


# 4.4 (05-Q4): the single list of catalog query parameters. Used by the catalog filter backend and by
# SavedSearchSerializer, so a saved search accepts exactly what the catalog accepts.
CATALOG_ORDERINGS = ('-created_at', 'created_at', 'price', '-price')
PRICE_CURRENCIES = ('UAH', 'USD', 'EUR')
_PARAM_TEXT_MAX_LEN = 100


class LocalListingQuerySerializer(serializers.Serializer):
    """Validates catalog query parameters. Invalid value -> 400 {"field": [...]}; unknown keys are ignored.

    Blank values ("?price_min=") count as "not set". Price bounds are expressed in `price_currency`
    (UAH when omitted); conversion to UAH happens in `local_listings.filters`.
    """
    make = serializers.CharField(required=False, max_length=_PARAM_TEXT_MAX_LEN)
    model = serializers.CharField(required=False, max_length=_PARAM_TEXT_MAX_LEN)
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
    region = serializers.IntegerField(required=False, min_value=1, max_value=2**31 - 1)
    city = serializers.IntegerField(required=False, min_value=1, max_value=2**31 - 1)
    mileage_max = serializers.IntegerField(required=False, min_value=0, max_value=10**7)
    ordering = serializers.ChoiceField(required=False, choices=CATALOG_ORDERINGS)

    def to_internal_value(self, data):
        # Drop blank values before field validation so "?region=" is not an error.
        if hasattr(data, 'keys'):
            data = {k: data.get(k) for k in data.keys() if k in self.fields and data.get(k) not in (None, '')}
        return super().to_internal_value(data)


def validate_catalog_params(params) -> dict:
    """Validated catalog parameters (ints, Decimals, strings); raises ValidationError {"field": [...]}."""
    serializer = LocalListingQuerySerializer(data=params)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)
