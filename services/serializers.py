import datetime
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from core.modules import module_enabled
from core.phones import normalize_phone
from local_listings.antispam import contacts_error, detect_contacts
from local_listings.models import City
from local_listings.phone import phone_exempt
from messaging.direct import master_page_accepts
from messaging.models import ContactBlock
from messaging.services import block_refusal, lock_contact
from reports.models import Report
from users.display import public_display_name

from . import workflow
from .models import (
    ALIVE_CHOSEN_STATUSES,
    MAX_WORK_CARDS,
    OPEN_REQUEST_STATUSES,
    ClientOutcome,
    PriceCurrency,
    ProPhoto,
    ProProfile,
    ProReview,
    ProService,
    ProStatus,
    RequestStatus,
    ServiceCategory,
    ServiceRequest,
    WorkCard,
)

DUPLICATE_REQUEST_TEXT = 'У вас уже є відкрита заявка цьому майстру за цією спеціальністю.'


def reject_contacts(value: str) -> str:
    """Public texts must not carry a phone or a link: the phone is shown only through the reveal endpoint.

    Whatever ANTISPAM_MODE says: nothing here is checked by a moderator before others read it.
    """
    found = detect_contacts(value)
    if found:
        raise serializers.ValidationError(contacts_error(found))
    return value


class CategorySerializer(serializers.ModelSerializer):
    pros_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = ServiceCategory
        fields = ['id', 'name', 'slug', 'icon', 'pros_count']


class OfferSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)
    category_slug = serializers.CharField(source='category.slug', read_only=True)

    class Meta:
        model = ProService
        fields = ['category', 'category_name', 'category_slug', 'price_from', 'currency']


class PhotoSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProPhoto
        fields = ['id', 'image', 'thumbnail', 'caption']
        read_only_fields = ['image', 'thumbnail']

    def validate_caption(self, value):
        return reject_contacts(value)


class WorkCardSerializer(serializers.ModelSerializer):
    price_uah = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal('1'), required=False, allow_null=True,
    )

    class Meta:
        model = WorkCard
        fields = ['id', 'before', 'before_thumbnail', 'after', 'after_thumbnail', 'text', 'price_uah', 'position']
        read_only_fields = ['before', 'before_thumbnail', 'after', 'after_thumbnail', 'position']

    def validate_text(self, value):
        return reject_contacts(value)


class WorkCardPatchSerializer(WorkCardSerializer):
    # The place in the list, counted from 0; the other cards move aside.
    position = serializers.IntegerField(min_value=0, max_value=MAX_WORK_CARDS - 1, required=False)

    class Meta(WorkCardSerializer.Meta):
        read_only_fields = ['before', 'before_thumbnail', 'after', 'after_thumbnail']


def _works_of(profile, context) -> list:
    if not module_enabled('service_works') or not profile.pk:
        return []
    return WorkCardSerializer(profile.works.all(), many=True, context=context).data


class PublicProSerializer(serializers.ModelSerializer):
    """Catalogue card. The phone is deliberately absent from every public serializer."""
    city_name = serializers.CharField(source='city.name', read_only=True, default='')
    region_name = serializers.CharField(source='region.name', read_only=True, default='')
    services = OfferSerializer(many=True, read_only=True)
    cover = serializers.SerializerMethodField()
    saves_count = serializers.IntegerField(read_only=True)
    accepts_messages = serializers.SerializerMethodField()
    # Only whether there is a number to ask for: the number itself stays behind the reveal endpoint.
    has_phone = serializers.SerializerMethodField()
    # A day, not a moment: the exact time of a client's confirmation is nobody else's business.
    last_job_done_on = serializers.SerializerMethodField()

    class Meta:
        model = ProProfile
        fields = [
            'id', 'display_name', 'kind', 'city', 'city_name', 'region_name', 'works_on_site', 'services',
            'is_verified', 'rating_avg', 'rating_count', 'saves_count', 'cover', 'jobs_done_count',
            'last_job_done_on', 'accepts_messages', 'has_phone',
        ]

    def get_has_phone(self, obj) -> bool:
        return bool(workflow.contact_phone(obj))

    def get_accepts_messages(self, obj) -> bool:
        return master_page_accepts(obj.user)

    def get_last_job_done_on(self, obj) -> datetime.date | None:
        return timezone.localdate(obj.last_job_done_at) if obj.last_job_done_at else None

    def get_cover(self, obj) -> str | None:
        photo = next(iter(obj.photos.all()), None)
        if photo is None:
            return None
        url = photo.thumbnail.url
        request = self.context.get('request')
        return request.build_absolute_uri(url) if request else url


class PublicProDetailSerializer(PublicProSerializer):
    photos = PhotoSerializer(many=True, read_only=True)
    works = serializers.SerializerMethodField()

    class Meta(PublicProSerializer.Meta):
        fields = [*PublicProSerializer.Meta.fields, 'description', 'address', 'schedule', 'photos', 'works', 'verified_at']

    @extend_schema_field(WorkCardSerializer(many=True))
    def get_works(self, obj):
        return _works_of(obj, self.context)


class SavedMasterSerializer(serializers.Serializer):
    """A row of «Мої майстри». An unavailable master carries nothing but the id of the record."""
    id = serializers.IntegerField()
    master = serializers.SerializerMethodField()

    @extend_schema_field(PublicProSerializer(allow_null=True))
    def get_master(self, obj):
        profile = self.context['public_profiles'].get(obj.profile_id)
        return PublicProSerializer(profile, context=self.context).data if profile else None


class SaveStateSerializer(serializers.Serializer):
    saved = serializers.BooleanField()
    saves_count = serializers.IntegerField()


class SaveStatusSerializer(SaveStateSerializer):
    id = serializers.IntegerField()
    own = serializers.BooleanField()


class OfferInputSerializer(serializers.Serializer):
    category = serializers.PrimaryKeyRelatedField(queryset=ServiceCategory.objects.filter(is_active=True))
    price_from = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, required=False, allow_null=True,
    )
    currency = serializers.ChoiceField(choices=PriceCurrency.choices, default=PriceCurrency.UAH)

    def validate(self, attrs):
        # A PATCH of the profile is partial for the nested list too: DRF then lets an offer without a category through.
        if 'category' not in attrs:
            raise serializers.ValidationError({'category': self.fields['category'].error_messages['required']})
        return attrs


class MyProfileSerializer(serializers.ModelSerializer):
    """The master's own profile. Status, rating and the verified mark are read only."""
    services = OfferInputSerializer(many=True, required=False, write_only=True)
    photos = PhotoSerializer(many=True, read_only=True)
    works = serializers.SerializerMethodField()
    missing = serializers.SerializerMethodField()
    region = serializers.PrimaryKeyRelatedField(read_only=True)
    city = serializers.PrimaryKeyRelatedField(
        queryset=City.objects.filter(is_active=True), required=False, allow_null=True,
    )
    city_name = serializers.CharField(source='city.name', read_only=True, default='')
    # True: the number comes from the Telegram confirmation and cannot be typed in the form.
    phone_locked = serializers.SerializerMethodField()

    class Meta:
        model = ProProfile
        fields = [
            'id', 'display_name', 'kind', 'phone', 'phone_locked', 'region', 'city', 'city_name', 'address', 'description',
            'schedule', 'works_on_site', 'services', 'photos', 'works', 'missing', 'status', 'moderation_comment',
            'is_verified', 'rating_avg', 'rating_count',
        ]
        read_only_fields = ['status', 'moderation_comment', 'is_verified', 'rating_avg', 'rating_count']

    @extend_schema_field(WorkCardSerializer(many=True))
    def get_works(self, obj):
        return _works_of(obj, self.context)

    def get_phone_locked(self, obj) -> bool:
        return not phone_exempt(obj.user)

    def get_missing(self, obj) -> list[str]:
        return workflow.missing_fields(obj)

    def validate_phone(self, value):
        return normalize_phone(value) if value else ''

    def validate_display_name(self, value):
        return reject_contacts(value)

    def validate_description(self, value):
        return reject_contacts(value)

    def validate_address(self, value):
        return reject_contacts(value)

    def validate_schedule(self, value):
        return reject_contacts(value)

    def validate_services(self, value):
        categories = [offer['category'].pk for offer in value]
        if len(categories) != len(set(categories)):
            raise serializers.ValidationError('Кожна спеціальність вказується один раз.')
        return value

    def to_representation(self, instance):
        data = super().to_representation(instance)
        offers = instance.services.select_related('category') if instance.pk else []
        data['services'] = OfferSerializer(offers, many=True).data
        data['phone'] = workflow.contact_phone(instance)
        return data

    @transaction.atomic
    def update(self, instance, validated_data):
        offers = validated_data.pop('services', None)
        if not phone_exempt(instance.user):
            validated_data.pop('phone', None)
        if 'city' in validated_data:
            city = validated_data['city']
            validated_data['region'] = city.region if city else None
        changed = {name for name, value in validated_data.items() if getattr(instance, name) != value}
        instance = super().update(instance, validated_data)
        if workflow.sync_phone(instance):
            changed.add('phone')
        if offers is not None:
            instance.services.all().delete()
            ProService.objects.bulk_create(ProService(profile=instance, **offer) for offer in offers)
            changed.add('services')
        workflow.after_owner_edit(instance, changed)
        return instance


class RequestCreateSerializer(serializers.ModelSerializer):
    master = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    category = serializers.PrimaryKeyRelatedField(queryset=ServiceCategory.objects.filter(is_active=True))
    contact_phone = serializers.CharField(max_length=32)
    agreed_to_share = serializers.BooleanField(write_only=True)
    description = serializers.CharField(max_length=2000)

    class Meta:
        model = ServiceRequest
        fields = [
            'id', 'master', 'category', 'car_make', 'car_model', 'car_year', 'description', 'desired_date',
            'contact_phone', 'agreed_to_share',
        ]

    def validate_master(self, value):
        profile = workflow.public_profile_or_none(value)
        if profile is None:
            raise serializers.ValidationError('Майстра не знайдено.')
        if profile.user_id == self.context['request'].user.pk:
            raise serializers.ValidationError('Не можна залишити заявку самому собі.')
        return profile

    def validate_contact_phone(self, value):
        return normalize_phone(value)

    def validate_agreed_to_share(self, value):
        if not value:
            raise serializers.ValidationError('Потрібна згода на передачу телефону майстру.')
        return value

    def validate_desired_date(self, value):
        if value and value < timezone.localdate():
            raise serializers.ValidationError('Дата вже минула.')
        return value

    def validate(self, attrs):
        master, category = attrs['master'], attrs['category']
        if not master.services.filter(category=category).exists():
            raise serializers.ValidationError({'category': 'Майстер не надає цю послугу.'})
        if ServiceRequest.objects.filter(
            author=self.context['request'].user, master=master, category=category,
            status__in=OPEN_REQUEST_STATUSES,
        ).exists():
            raise serializers.ValidationError(DUPLICATE_REQUEST_TEXT)
        return attrs

    def create(self, validated_data):
        validated_data.pop('agreed_to_share')
        author_id, master_user_id = self.context['request'].user.pk, validated_data['master'].user_id
        try:
            with transaction.atomic():
                # 9.14: a request is a new offer of contact, so a personal block stops it too.
                lock_contact(master_user_id)
                refusal = block_refusal(author_id, master_user_id)
                if refusal:
                    raise serializers.ValidationError({'non_field_errors': [refusal]})
                return ServiceRequest.objects.create(
                    author=self.context['request'].user, consent_at=timezone.now(), **validated_data,
                )
        except IntegrityError:
            # Two parallel submits passed validate(); the unique constraint decides.
            raise serializers.ValidationError(DUPLICATE_REQUEST_TEXT)

    def to_representation(self, instance):
        return {'id': instance.pk, 'status': instance.status}


class ReviewSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()
    category_name = serializers.CharField(source='request.category.name', read_only=True)
    score = serializers.DecimalField(max_digits=3, decimal_places=2, read_only=True)

    class Meta:
        model = ProReview
        fields = [
            'id', 'author_name', 'category_name', 'quality', 'politeness', 'punctuality', 'score', 'text',
            'reply', 'created_at',
        ]
        read_only_fields = ['reply', 'created_at']

    def get_author_name(self, obj) -> str:
        return public_display_name(obj.request.author)

    def validate_text(self, value):
        return reject_contacts(value)


class ReviewReplySerializer(serializers.Serializer):
    reply = serializers.CharField(max_length=1000)

    def validate_reply(self, value):
        return reject_contacts(value)


class ReviewReportSerializer(serializers.Serializer):
    # A car wanted or pledged is about an ad, a profile photo about a person: neither is about a review or a
    # request of the feed.
    reason = serializers.ChoiceField(choices=[
        c for c in Report.Reason.choices if c[0] not in (Report.Reason.WANTED_OR_PLEDGE, Report.Reason.PROFILE_PHOTO)])
    comment = serializers.CharField(required=False, allow_blank=True, default='', max_length=1000)


class _RequestSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)
    review = serializers.SerializerMethodField()

    class Meta:
        model = ServiceRequest
        fields = [
            'id', 'category_name', 'car_make', 'car_model', 'car_year', 'description', 'desired_date',
            'status', 'created_at', 'review', 'client_outcome',
        ]
        read_only_fields = ['client_outcome']

    def get_review(self, obj) -> dict | None:
        review = getattr(obj, 'review', None)
        return ReviewSerializer(review).data if review else None


class ClientRequestSerializer(_RequestSerializer):
    master = serializers.IntegerField(source='master_id', read_only=True)
    master_name = serializers.CharField(source='master.display_name', read_only=True)
    master_is_public = serializers.SerializerMethodField()
    can_review = serializers.BooleanField(source='can_be_reviewed', read_only=True)

    class Meta(_RequestSerializer.Meta):
        fields = [*_RequestSerializer.Meta.fields, 'master', 'master_name', 'master_is_public', 'can_review']

    def get_master_is_public(self, obj) -> bool:
        return obj.master.status == ProStatus.PUBLISHED


class IncomingRequestSerializer(_RequestSerializer):
    client_name = serializers.SerializerMethodField()
    contact_phone = serializers.SerializerMethodField()

    class Meta(_RequestSerializer.Meta):
        fields = [*_RequestSerializer.Meta.fields, 'client_name', 'contact_phone']

    def to_representation(self, obj):
        data = super().to_representation(obj)
        # The words of a feed request were written for everybody who offers a price: a master whose job did not
        # happen loses them here as well, not only among his offers.
        if obj.from_feed and obj.status not in ALIVE_CHOSEN_STATUSES:
            data.update(description='', car_make='', car_model='', car_year=None)
        return data

    def get_client_name(self, obj) -> str:
        return public_display_name(obj.author)

    def get_contact_phone(self, obj) -> str:
        closed = obj.status in (RequestStatus.DECLINED, RequestStatus.CANCELLED)
        # A blocked master (fraud, for one) no longer gets clients' phones, whatever the request status.
        if closed or obj.master.status == ProStatus.BLOCKED or obj.author_id in self._blocked_pairs(obj.master):
            return ''
        return obj.contact_phone

    def _blocked_pairs(self, master) -> set[int]:
        """Accounts with a personal block with the master, in either direction; read once for a whole list."""
        key = f'blocked_with_{master.user_id}'
        if key not in self.context:
            rows = ContactBlock.objects.filter(
                Q(blocker_id=master.user_id) | Q(blocked_id=master.user_id)).values_list('blocker_id', 'blocked_id')
            self.context[key] = {pk for row in rows for pk in row if pk != master.user_id}
        return self.context[key]


class ClientOutcomeSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=ClientOutcome.choices)


class MasterStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[RequestStatus.ACCEPTED, RequestStatus.DECLINED, RequestStatus.DONE],
    )
