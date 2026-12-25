from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from content.models import PERSONAL_DATA_ERROR
from content.personal_data import find_personal_data
from core.c2c import c2c_enabled
from core.modules import module_enabled
from core.phones import normalize_phone
from landings.services import get_published_page
from listings.models import Listing
from listings.permissions import can_view_wholesale
from local_listings.models import LocalListing
from pricing.models import Calculation
from pricing.services import may_use_calculation

from .crm import KYIV, REMINDER_MAX_AHEAD, assignment_history
from .deal_actual import LINES, compare, may_edit
from .models import (
    LEAD_NOTE_MAX_LENGTH,
    ContactMethod,
    DealActual,
    Lead,
    LeadNote,
    LeadSource,
    LeadStatus,
    LeadStatusChange,
    NeededWhen,
    PartnerStatus,
    ReminderStatus,
)
from .services import allowed_transitions, client_status, lead_total_usd_full
from .validators import (
    CONTROL_CHARS,
    CONTROL_CHARS_MESSAGE,
    CONTROL_CHARS_MULTILINE,
    clean_attribution,
)

# Чужой и несуществующий объект неразличимы: нет утечки существования.
_INVALID_CALCULATION = 'Розрахунок не знайдено.'
_INVALID_LISTING = 'Лот не знайдено.'
_INVALID_LOCAL_LISTING = 'Оголошення не знайдено.'
_INVALID_LANDING = 'Сторінку не знайдено.'


class LeadCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    phone = serializers.CharField(max_length=32)
    email = serializers.EmailField(required=False, allow_blank=True, max_length=254)
    contact_method = serializers.ChoiceField(choices=ContactMethod.choices, required=False, allow_blank=True)
    contact_handle = serializers.CharField(max_length=64, required=False, allow_blank=True)
    comment = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    source = serializers.ChoiceField(choices=LeadSource.choices, required=False)
    landing_slug = serializers.CharField(max_length=100, required=False, allow_blank=True)
    calculation_id = serializers.IntegerField(required=False, allow_null=True)
    calculation_token = serializers.CharField(max_length=100, required=False, allow_blank=True, write_only=True)
    listing_id = serializers.IntegerField(required=False, allow_null=True)
    local_listing_id = serializers.IntegerField(required=False, allow_null=True)
    budget_usd = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, required=False, allow_null=True,
    )
    needed_when = serializers.ChoiceField(choices=NeededWhen.choices, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    vehicle_label = serializers.CharField(max_length=150, required=False, allow_blank=True)
    # Атрибуция нормализуется тихо (clean_attribution): 400 из-за неё невозможен.
    utm = serializers.JSONField(required=False, write_only=True)
    referrer = serializers.JSONField(required=False, write_only=True)
    entry_page_url = serializers.JSONField(required=False, write_only=True)
    page_url = serializers.JSONField(required=False, write_only=True)
    consent = serializers.BooleanField()
    partner_consent = serializers.BooleanField()
    marketing_consent = serializers.BooleanField(required=False, default=False)
    # Honeypot и капчу обрабатывает view; поля здесь только для схемы.
    website = serializers.CharField(required=False, allow_blank=True, write_only=True)
    captcha_token = serializers.CharField(required=False, allow_blank=True, write_only=True)

    def validate_source(self, value):
        if value == LeadSource.TELEGRAM and not self.context.get('telegram_bot'):
            raise serializers.ValidationError('Це джерело доступне лише боту.')
        return value

    def validate_name(self, value):
        if CONTROL_CHARS.search(value):
            raise serializers.ValidationError(CONTROL_CHARS_MESSAGE)
        return value

    def validate_contact_handle(self, value):
        if CONTROL_CHARS.search(value):
            raise serializers.ValidationError(CONTROL_CHARS_MESSAGE)
        return value

    def validate_comment(self, value):
        if CONTROL_CHARS_MULTILINE.search(value):
            raise serializers.ValidationError(CONTROL_CHARS_MESSAGE)
        return value

    def validate_phone(self, value):
        try:
            return normalize_phone(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate_consent(self, value):
        if value is not True:
            raise serializers.ValidationError('Потрібна згода на обробку персональних даних.')
        return value

    def validate_partner_consent(self, value):
        if value is not True:
            raise serializers.ValidationError('Потрібна згода на передачу даних партнеру.')
        return value

    def validate(self, attrs):
        user = getattr(self.context.get('request'), 'user', None)

        calculation = listing = None
        calc_id = attrs.get('calculation_id')
        listing_id = attrs.get('listing_id')
        if calc_id is not None:
            calculation = Calculation.objects.filter(pk=calc_id).first()
            if calculation is None or not may_use_calculation(
                    calculation, user, attrs.get('calculation_token', '')):
                raise serializers.ValidationError({'calculation_id': _INVALID_CALCULATION})
        if listing_id is not None:
            # Only a lot on offer: a hidden, demo, removed or sold one is answered like an unknown id.
            listing = Listing.objects.select_related('vehicle').filter(
                pk=listing_id, is_hidden=False, is_demo=False, availability=Listing.Availability.ACTIVE,
            ).exclude(status=Listing.ListingStatus.SOLD).first()
            if (
                listing is None
                or not module_enabled('lots')
                or (
                    listing.channel == Listing.Channel.WHOLESALE
                    and not (module_enabled('b2b') and can_view_wholesale(user))
                )
            ):
                raise serializers.ValidationError({'listing_id': _INVALID_LISTING})

        local_listing = None
        local_listing_id = attrs.get('local_listing_id')
        if local_listing_id is not None:
            if c2c_enabled() and module_enabled('buy_vs_import'):
                local_listing = LocalListing.objects.filter(
                    pk=local_listing_id, status=LocalListing.Status.ACTIVE).first()
            if local_listing is None:
                raise serializers.ValidationError({'local_listing_id': _INVALID_LOCAL_LISTING})
            if listing is not None:
                raise serializers.ValidationError({'local_listing_id': 'Не поєднується з лотом.'})
            attrs['source'] = LeadSource.LOCAL_LISTING  # set by the ad, not by the client

        landing = None
        slug = (attrs.get('landing_slug') or '').strip()
        if slug:
            landing = get_published_page(slug)
            if landing is None:
                raise serializers.ValidationError({'landing_slug': _INVALID_LANDING})
            if calculation is not None or listing is not None or local_listing is not None:
                raise serializers.ValidationError({'landing_slug': 'Не поєднується з розрахунком чи лотом.'})
            attrs['source'] = LeadSource.LANDING  # точка входу задана сторінкою, а не клієнтом
            attrs['landing_slug'] = slug
            attrs['entry_page_url'] = f'/prigon/{slug}'
        attrs['landing'] = landing

        source = attrs.get('source')
        if source is None:
            if calculation is not None:
                source = LeadSource.CALCULATOR
            elif listing is not None:
                source = LeadSource.LISTING
            else:
                raise serializers.ValidationError({'source': 'Вкажіть точку входу заявки.'})
        if source == LeadSource.CALCULATOR and calculation is None:
            raise serializers.ValidationError({'calculation_id': 'Потрібен розрахунок.'})
        if source == LeadSource.LOCAL_LISTING and local_listing is None:
            raise serializers.ValidationError({'local_listing_id': 'Потрібне оголошення.'})
        if source == LeadSource.LISTING and listing is None:
            raise serializers.ValidationError({'listing_id': 'Потрібен лот.'})
        attrs['source'] = source
        attrs['calculation'] = calculation
        attrs['listing'] = listing
        attrs['local_listing'] = local_listing
        attrs.update(clean_attribution(attrs))
        return attrs


class LeadCreatedSerializer(serializers.ModelSerializer):
    """Ответ на создание: без ПДн."""

    class Meta:
        model = Lead
        fields = ['public_id', 'status', 'created_at']
        read_only_fields = fields


class LeadMineSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    listing_id = serializers.IntegerField(read_only=True, allow_null=True)
    total_usd_full = serializers.SerializerMethodField()

    class Meta:
        model = Lead
        fields = [
            'id', 'public_id', 'status', 'status_display', 'source', 'vehicle_label',
            'total_usd', 'total_usd_full', 'total_uah', 'listing_id', 'created_at',
        ]
        read_only_fields = fields

    def get_total_usd_full(self, obj) -> str | None:
        return lead_total_usd_full(obj)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Служебный spam клиенту не показываем: для него это отказ.
        shown = client_status(data['status'])
        if shown != data['status']:
            data['status'] = shown
            data['status_display'] = LeadStatus(shown).label
        return data


def staff_ref(user, request) -> dict | None:
    """Сотрудник для кабинета: отображаемое имя; email только себе и admin-роли."""
    if user is None:
        return None
    ref = {'id': user.pk, 'name': f'{user.first_name} {user.last_name}'.strip() or f'Брокер #{user.pk}'}
    viewer = getattr(request, 'user', None)
    if viewer is not None and viewer.is_authenticated and (viewer.pk == user.pk or viewer.is_admin_role):
        ref['email'] = user.email
    return ref


class _AssigneeMixin:
    def get_assigned_to(self, obj) -> dict | None:
        return staff_ref(obj.assigned_to, self.context.get('request'))


class ReminderSerializer(serializers.Serializer):
    remind_at = serializers.DateTimeField(read_only=True)
    is_due = serializers.SerializerMethodField()

    def get_is_due(self, obj) -> bool:
        return obj.remind_at <= timezone.now()


class LeadNoteSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()

    class Meta:
        model = LeadNote
        fields = ['id', 'text', 'author', 'created_at']
        read_only_fields = fields

    def get_author(self, obj) -> dict | None:
        return staff_ref(obj.author, self.context.get('request'))


class AssignmentSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    by = serializers.SerializerMethodField()
    from_user = serializers.SerializerMethodField()
    to_user = serializers.SerializerMethodField()

    def get_by(self, obj) -> dict | None:
        return staff_ref(obj['by'], self.context.get('request'))

    def get_from_user(self, obj) -> dict | None:
        return staff_ref(obj['from_user'], self.context.get('request'))

    def get_to_user(self, obj) -> dict | None:
        return staff_ref(obj['to_user'], self.context.get('request'))


class BrokerLeadListSerializer(_AssigneeMixin, serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    source_display = serializers.CharField(source='get_source_display', read_only=True)
    partner_status_display = serializers.CharField(source='get_partner_status_display', read_only=True)
    qualification_display = serializers.CharField(source='get_qualification_display', read_only=True)
    utm_source = serializers.SerializerMethodField()
    car = serializers.SerializerMethodField()
    total_usd_full = serializers.SerializerMethodField()
    assigned_to = serializers.SerializerMethodField()
    duplicate_of = serializers.SlugRelatedField(
        slug_field='public_id', read_only=True, allow_null=True, label='Повтор заявки',
        help_text='Номер першої заявки, якщо це повтор; лише в кабінеті брокера.')
    reminder = serializers.SerializerMethodField()

    class Meta:
        model = Lead
        fields = [
            'id', 'public_id', 'duplicate_of', 'created_at', 'name', 'phone', 'contact_method', 'status', 'status_display',
            'partner_status', 'partner_status_display', 'total_usd', 'total_usd_full', 'total_uah', 'source', 'source_display',
            'utm_source', 'first_response_at', 'assigned_to', 'car', 'qualification', 'qualification_display',
            'reminder',
        ]
        read_only_fields = fields

    @extend_schema_field(ReminderSerializer(allow_null=True))
    def get_reminder(self, obj):
        # Filtered here as well as in the prefetch of the broker queryset: at most one is open (unique constraint).
        opened = next((r for r in obj.reminders.all() if r.status == ReminderStatus.OPEN), None)
        return ReminderSerializer(opened).data if opened else None

    def get_total_usd_full(self, obj) -> str | None:
        return lead_total_usd_full(obj)

    def get_utm_source(self, obj) -> str:
        value = (obj.utm or {}).get('source')
        return value if isinstance(value, str) else ''

    def get_car(self, obj) -> str:
        if obj.vehicle_label:
            return obj.vehicle_label
        inputs = (obj.calculation_snapshot or {}).get('inputs_snapshot') or {}
        return ' '.join(str(inputs[k]) for k in ('make', 'model', 'year') if inputs.get(k))


class BrokerStatusChangeSerializer(serializers.ModelSerializer):
    from_status_display = serializers.SerializerMethodField()
    to_status_display = serializers.SerializerMethodField()
    changed_by = serializers.SerializerMethodField()

    class Meta:
        model = LeadStatusChange
        fields = ['id', 'from_status', 'from_status_display', 'to_status', 'to_status_display',
                  'changed_by', 'note', 'created_at']
        read_only_fields = fields

    def get_from_status_display(self, obj) -> str:
        return LeadStatus(obj.from_status).label if obj.from_status in LeadStatus.values else ''

    def get_to_status_display(self, obj) -> str:
        return LeadStatus(obj.to_status).label if obj.to_status in LeadStatus.values else obj.to_status

    def get_changed_by(self, obj) -> dict | None:
        return staff_ref(obj.changed_by, self.context.get('request')) if obj.changed_by_id else None


class DealLineSerializer(serializers.Serializer):
    key = serializers.CharField(required=False)
    label = serializers.CharField(required=False)
    plan = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)
    actual = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)
    difference = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)
    # Wide on purpose: a plan of a cent against a real price must not break the card.
    percent = serializers.DecimalField(max_digits=16, decimal_places=1, allow_null=True)


class DealComparisonSerializer(serializers.Serializer):
    editable = serializers.BooleanField()
    has_calculation = serializers.BooleanField()
    complete = serializers.BooleanField()
    comment = serializers.CharField(allow_blank=True)
    lines = DealLineSerializer(many=True)
    total = DealLineSerializer()


class DealActualSerializer(serializers.ModelSerializer):
    """The whole record: a line left out or null is empty."""

    class Meta:
        model = DealActual
        fields = [*LINES, 'comment']

    def validate_comment(self, value):
        if CONTROL_CHARS_MULTILINE.search(value):
            raise serializers.ValidationError(CONTROL_CHARS_MESSAGE)
        kind = find_personal_data(value)
        if kind:
            raise serializers.ValidationError(PERSONAL_DATA_ERROR % {'kind': kind})
        return value


class BrokerLeadDetailSerializer(BrokerLeadListSerializer):
    deal_actual = serializers.SerializerMethodField()
    listing = serializers.SerializerMethodField()
    history = BrokerStatusChangeSerializer(source='status_changes', many=True, read_only=True)
    allowed_transitions = serializers.SerializerMethodField()
    needed_when_display = serializers.CharField(source='get_needed_when_display', read_only=True)
    contact_method_display = serializers.CharField(source='get_contact_method_display', read_only=True)
    notes = LeadNoteSerializer(many=True, read_only=True)
    assignments = serializers.SerializerMethodField()

    class Meta(BrokerLeadListSerializer.Meta):
        fields = BrokerLeadListSerializer.Meta.fields + [
            'email', 'contact_method_display', 'contact_handle', 'comment', 'budget_usd', 'needed_when',
            'needed_when_display', 'city', 'utm', 'referrer', 'entry_page_url', 'page_url',
            'calculation_snapshot', 'listing', 'history', 'allowed_transitions', 'partner_name', 'updated_at',
            'q_budget_ok', 'q_term_ok', 'q_knows_repair', 'q_ready_deposit', 'attribution_until',
            'notes', 'assignments', 'anonymized_at', 'deal_actual',
        ]
        read_only_fields = fields

    @extend_schema_field(DealComparisonSerializer(allow_null=True))
    def get_deal_actual(self, obj):
        # Shown once the car is delivered; a record made before a reopening stays visible.
        record = getattr(obj, 'deal_actual', None)
        if obj.anonymized_at or (record is None and obj.status != LeadStatus.DELIVERED):
            return None
        return DealComparisonSerializer({
            **compare(obj, record),
            'editable': may_edit(obj, self.context['request'].user),
            'comment': record.comment if record else '',
        }).data

    @extend_schema_field(AssignmentSerializer(many=True))
    def get_assignments(self, obj):
        return AssignmentSerializer(assignment_history(obj), many=True, context=self.context).data

    def get_listing(self, obj) -> dict | None:
        if obj.listing_id is None:
            return None
        return {'id': obj.listing_id, 'url': f'/listings/{obj.listing_id}'}

    def get_allowed_transitions(self, obj) -> list[str]:
        return allowed_transitions(obj.status)


class StatusChangeSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=LeadStatus.choices)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')

    def validate_note(self, value):
        if CONTROL_CHARS_MULTILINE.search(value):
            raise serializers.ValidationError(CONTROL_CHARS_MESSAGE)
        return value


class NoteCreateSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=LEAD_NOTE_MAX_LENGTH)

    def validate_text(self, value):
        if CONTROL_CHARS_MULTILINE.search(value):
            raise serializers.ValidationError(CONTROL_CHARS_MESSAGE)
        return value


class ReminderSetSerializer(serializers.Serializer):
    # A value without a zone, as the date and time field of a form sends it, is Kyiv time.
    remind_at = serializers.DateTimeField(default_timezone=KYIV)

    def validate_remind_at(self, value):
        if value <= timezone.now():
            raise serializers.ValidationError('Оберіть час у майбутньому.')
        if value > timezone.now() + REMINDER_MAX_AHEAD:
            raise serializers.ValidationError('Нагадування можна поставити не далі ніж на рік.')
        return value


class AssigneeSerializer(serializers.Serializer):
    assignee = serializers.IntegerField(allow_null=True, min_value=1)


class BrokerRefSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)


class PartnerStatusSerializer(serializers.Serializer):
    partner_status = serializers.ChoiceField(choices=PartnerStatus.choices, allow_blank=True)


class QualificationSerializer(serializers.Serializer):
    """Частичное обновление: переданные ключи записываются (null очищает), остальные не трогаются."""
    q_budget_ok = serializers.BooleanField(allow_null=True, required=False)
    q_term_ok = serializers.BooleanField(allow_null=True, required=False)
    q_knows_repair = serializers.BooleanField(allow_null=True, required=False)
    q_ready_deposit = serializers.BooleanField(allow_null=True, required=False)


class SendCalculationSerializer(serializers.Serializer):
    """Only the address comes from the visitor; everything in the letter is taken from the saved calculation."""
    email = serializers.EmailField(max_length=254)
    calculation_id = serializers.IntegerField()
    calculation_token = serializers.CharField(max_length=100, required=False, allow_blank=True)
    website = serializers.CharField(required=False, allow_blank=True, write_only=True)
    captcha_token = serializers.CharField(required=False, allow_blank=True, write_only=True)


class EmailOptionsSerializer(serializers.Serializer):
    email_available = serializers.BooleanField()
    marketing_consent_text = serializers.CharField(allow_blank=True)
