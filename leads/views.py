import logging
import re
import uuid
from collections.abc import Mapping

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.db.models import Prefetch, Q
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import generics, permissions, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from core.phones import normalize_phone
from core.throttles import FailOpenScopedRateThrottle, PageDataMixin, _alert_once, cache_errors
from integrations.captcha import HONEYPOT_FIELD, require_captcha
from notifications.models import MarketingSettings
from pricing.models import Calculation
from pricing.services import may_use_calculation
from site_settings.models import SiteSettings
from users.authentication import session_ended
from users.permissions import IsBrokerOrAdmin

from . import client_mail, crm, deal_actual, exports
from .models import Lead, LeadCounter, LeadNote, LeadReminder, LeadSource, LeadStatus, ReminderStatus
from .serializers import (
    AssigneeSerializer,
    BrokerLeadDetailSerializer,
    BrokerLeadListSerializer,
    BrokerRefSerializer,
    DealActualSerializer,
    EmailOptionsSerializer,
    LeadCreatedSerializer,
    LeadCreateSerializer,
    LeadMineSerializer,
    NoteCreateSerializer,
    PartnerStatusSerializer,
    QualificationSerializer,
    ReminderSetSerializer,
    SendCalculationSerializer,
    StatusChangeSerializer,
    staff_ref,
)
from .services import (
    AccountGone,
    AlreadyTaken,
    InvalidTransition,
    KeyConflict,
    PartnerNotConfigured,
    broker_change_status,
    create_lead,
    find_replay,
    qualify_lead,
    set_partner_status,
    take_lead,
)

logger = logging.getLogger(__name__)

PARTNER_NOT_CONFIGURED = {'detail': 'Партнер не налаштований'}
CACHE_DOWN = {'detail': 'Тимчасово недоступно, спробуйте пізніше'}
KEY_CONFLICT = {'detail': 'Ця заявка вже надіслана з іншими даними. Оновіть сторінку та спробуйте ще раз.'}
IDEMPOTENCY_HEADER = 'Idempotency-Key'
REPLAY_HEADER = 'Idempotent-Replay'


def _idempotency_key(request):
    """UUID from the Idempotency-Key header; missing or invalid — None (the lead is created as usual)."""
    raw = request.headers.get(IDEMPOTENCY_HEADER)
    if not raw:
        return None
    try:
        return uuid.UUID(raw.strip())
    except (ValueError, AttributeError):
        return None


def _replay_response(lead):
    response = Response(LeadCreatedSerializer(lead).data, status=status.HTTP_200_OK)
    response[REPLAY_HEADER] = 'true'
    logger.info('lead.dedup reason=key public_id=%s', lead.public_id)
    return response


def _fake_public_id():
    """A plausible next number: the year counter + 1, without incrementing or writing."""
    year = timezone.now().year
    last = LeadCounter.objects.filter(year=year).values_list('last_number', flat=True).first() or 0
    return f'AFY-{year}-{last + 1:04d}'


@extend_schema(
    tags=['leads'],
    summary='Lead to the broker',
    description='Guest or logged-in user. Order: throttle, honeypot (filled: silent 201 without a record), '
                '503 when partner_name is empty, lookup by Idempotency-Key (before the captcha), captcha '
                    '(400 captcha_failed), fields. '
                'Same key and phone: 200 with the first lead and the Idempotent-Replay header, without a '
                    'new record. '
                'Same key and another phone: 409 without data. The same phone within '
                'LEAD_DUPLICATE_WINDOW_MINUTES: a new lead with the mark «повтор» (not visible in the '
                    'response). '
                'Personal data is not returned in the response.',
    parameters=[OpenApiParameter(
        name='Idempotency-Key', type=OpenApiTypes.UUID, location=OpenApiParameter.HEADER, required=False,
        description='UUID of one form submission. An invalid header is ignored.')],
    request=LeadCreateSerializer,
    responses={
        200: OpenApiResponse(response=LeadCreatedSerializer, description='Repeat submission: the first lead'),
        201: LeadCreatedSerializer,
        409: OpenApiResponse(description='The key is already used with other data'),
        400: OpenApiResponse(description='Field error or captcha_failed'),
        429: OpenApiResponse(description='Lead limit'),
        503: OpenApiResponse(description='Partner not configured'),
    },
)
class LeadCreateView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [FailOpenScopedRateThrottle]
    throttle_scope = 'lead'

    def post(self, request):
        # The throttle has already run in initial(). Next: honeypot -> 503 -> captcha -> fields -> creation.
        data = request.data
        if not isinstance(data, Mapping):
            raise ValidationError({'non_field_errors': ['Очікується JSON-обʼєкт.']})
        if data.get(HONEYPOT_FIELD):
            logger.warning('lead.honeypot_hit')
            return Response(
                {'public_id': _fake_public_id(), 'status': 'new', 'created_at': timezone.now()},
                status=status.HTTP_201_CREATED,
            )
        if not SiteSettings.load().partner_name.strip():
            return Response(PARTNER_NOT_CONFIGURED, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        key = _idempotency_key(request)
        if key is not None:
            # Before the captcha: the token is one-time; on a repeat submission it is already used.
            try:
                phone = normalize_phone(data.get('phone'))
            except DjangoValidationError:
                phone = None  # the regular validation below returns 400
            if phone:
                try:
                    replay = find_replay(key, phone)
                except KeyConflict:
                    return Response(KEY_CONFLICT, status=status.HTTP_409_CONFLICT)
                if replay is not None:
                    return _replay_response(replay)
        try:
            require_captcha(request, data, point='lead')
        except cache_errors() as exc:
            # The captcha (a one-time nonce in the cache) is not checked without Redis; we do NOT make it fail-open
            # (10.16).
            logger.warning('lead.captcha_cache_down (%s)', type(exc).__name__)
            _alert_once()
            return Response(CACHE_DOWN, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        serializer = LeadCreateSerializer(data=data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        validated = dict(serializer.validated_data)
        try:
            lead = create_lead(
                user=request.user, data=validated,
                calculation=validated['calculation'], listing=validated['listing'],
                landing=validated['landing'], local_listing=validated['local_listing'], idempotency_key=key,
            )
        except PartnerNotConfigured:
            return Response(PARTNER_NOT_CONFIGURED, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except AccountGone:
            raise session_ended() from None
        except IntegrityError:
            # Race: a parallel request with the same key got there first (unique index). Not our case — 500.
            if key is None:
                raise
            try:
                replay = find_replay(key, validated['phone'])
            except KeyConflict:
                return Response(KEY_CONFLICT, status=status.HTTP_409_CONFLICT)
            if replay is None:
                raise
            return _replay_response(replay)
        return Response(LeadCreatedSerializer(lead).data, status=status.HTTP_201_CREATED)


@extend_schema(
    tags=['leads'], summary='What to show in forms: email and mailing consent',
    description='email_available: email is configured. marketing_consent_text is empty: there is no mailing checkbox.',
    responses=EmailOptionsSerializer,
)
class EmailOptionsView(PageDataMixin, APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({
            'email_available': client_mail.email_available(),
            'marketing_consent_text': MarketingSettings.current_text(),
        })


@extend_schema(
    tags=['leads'], summary='Send the calculation to yourself',
    description='Guest or logged-in user. The letter template is fixed; the client sends only the address. '
                'A guest needs calculation_token; a calculation of another user gets 404. '
                'Captcha and limits by IP and by address.',
    request=SendCalculationSerializer,
    responses={204: None, 400: OpenApiResponse(description='Field error or captcha_failed'),
               404: OpenApiResponse(description='Calculation not found'),
               429: OpenApiResponse(description='Mail limit'),
               503: OpenApiResponse(description='Email not configured')},
)
class SendCalculationView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'calculation_email'

    def post(self, request):
        if not client_mail.email_available():
            return Response({'detail': 'Пошта не налаштована'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        require_captcha(request, request.data, point='calculation_email')
        serializer = SendCalculationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        calculation = Calculation.objects.filter(pk=data['calculation_id']).first()
        if calculation is None or not may_use_calculation(
                calculation, request.user, data.get('calculation_token', '')):
            raise NotFound('Розрахунок не знайдено')
        if not client_mail.send_calculation(data['email'], calculation):
            return Response({'detail': 'Не вдалося надіслати лист'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=['leads'], summary='My leads', responses=LeadMineSerializer(many=True))
class MyLeadsView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = LeadMineSerializer

    def get_queryset(self):
        return Lead.objects.filter(user=self.request.user).order_by('-created_at', '-pk')


# ---- Broker cabinet (task 2.4). Visible to: broker and admin; moderator/buyer/dealer - 403. ----

MAX_FILTER_LEN = 100
TAKEN_BY_OTHER = 'Заявку вже взяв інший брокер'
ERASED = 'Дані клієнта стерто: нотатки й нагадування більше не додаються'
ORDERINGS = {'created_at': ('created_at', 'pk'), '-created_at': ('-created_at', '-pk')}


class BrokerLeadPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100

    def get_paginated_response(self, data):
        response = super().get_paginated_response(data)
        response.data['new_count'] = Lead.objects.filter(status=LeadStatus.NEW).count()
        response.data['median_response_minutes'] = crm.median_response_minutes()
        return response


def _broker_queryset():
    return Lead.objects.select_related('assigned_to', 'duplicate_of').prefetch_related(Prefetch(
        'reminders', queryset=LeadReminder.objects.filter(status=ReminderStatus.OPEN)))


_BROKER_ERRORS = {
    401: OpenApiResponse(description='Not authenticated'),
    403: OpenApiResponse(description='Not broker and not admin'),
    404: OpenApiResponse(description='Lead not found'),
}


@extend_schema(
    tags=['broker'],
    summary='Leads (broker cabinet)',
    description='Only broker and admin. Filters by whitelist: status, source, assigned_to=me|none, '
                'reminder=today (an open reminder for today or earlier, Kyiv time), utm_source '
                '(exact match, up to 100 characters), search (name, phone or lead number), '
                    'ordering=created_at|-created_at. '
                'An unknown filter value or a too-long value gives 400. '
                'The response has new_count — the number of new leads, median_response_minutes — the '
                    'median minutes to the first '
                'status change by a person for leads over the last 30 days (null if there are none).',
    responses={200: BrokerLeadListSerializer(many=True), 401: _BROKER_ERRORS[401], 403: _BROKER_ERRORS[403]},
)
class BrokerLeadListView(generics.ListAPIView):
    permission_classes = [IsBrokerOrAdmin]
    serializer_class = BrokerLeadListSerializer
    pagination_class = BrokerLeadPagination

    def get_queryset(self):
        params = self.request.query_params
        qs = _broker_queryset()
        errors = {}

        def value(name):
            raw = params.get(name, '').strip()
            if len(raw) > MAX_FILTER_LEN:
                errors[name] = 'Занадто довге значення.'
                return ''
            return raw

        status_ = value('status')
        if status_:
            if status_ not in LeadStatus.values:
                errors['status'] = 'Невідомий статус.'
            else:
                qs = qs.filter(status=status_)
        source = value('source')
        if source:
            if source not in LeadSource.values:
                errors['source'] = 'Невідоме джерело.'
            else:
                qs = qs.filter(source=source)
        assigned = value('assigned_to')
        if assigned:
            if assigned == 'me':
                qs = qs.filter(assigned_to=self.request.user)
            elif assigned == 'none':
                qs = qs.filter(assigned_to__isnull=True)
            else:
                errors['assigned_to'] = 'Дозволено me або none.'
        reminder = value('reminder')
        if reminder:
            if reminder != 'today':
                errors['reminder'] = 'Дозволено лише today.'
            else:
                qs = qs.filter(crm.due_today())
        utm_source = value('utm_source')
        if utm_source:
            qs = qs.filter(utm__source=utm_source)
        search = value('search')
        if search:
            cond = Q(name__icontains=search) | Q(public_id__icontains=search)
            digits = re.sub(r'\D', '', search)
            if len(digits) >= 3:
                # Stored as +<code><number>: neither the «00» of an international call nor the «0» of a local one is there.
                cond |= Q(phone__contains=re.sub(r'^00?', '', digits))
            qs = qs.filter(cond)
        ordering = params.get('ordering', '-created_at')
        if ordering not in ORDERINGS:
            errors['ordering'] = 'Дозволено created_at або -created_at.'
        if errors:
            raise ValidationError(errors)
        return qs.order_by(*ORDERINGS[ordering])


class _BrokerLeadMixin:
    permission_classes = [IsBrokerOrAdmin]

    def get_lead(self, pk):
        lead = _broker_queryset().select_related('listing').filter(pk=pk).first()
        if lead is None:
            raise NotFound()
        return lead

    def detail(self, lead):
        lead = _broker_queryset().select_related('listing', 'deal_actual').prefetch_related(
            'status_changes__changed_by',
            Prefetch('notes', queryset=LeadNote.objects.select_related('author'))).get(pk=lead.pk)
        return Response(BrokerLeadDetailSerializer(lead, context={'request': self.request}).data)


@extend_schema(tags=['broker'], summary='Lead card (broker cabinet)',
               responses={200: BrokerLeadDetailSerializer, **_BROKER_ERRORS})
class BrokerLeadDetailView(_BrokerLeadMixin, APIView):
    def get(self, request, pk):
        return self.detail(self.get_lead(pk))


@extend_schema(tags=['broker'], summary='Change the lead status', request=StatusChangeSerializer,
               responses={200: BrokerLeadDetailSerializer, 400: OpenApiResponse(description='Invalid transition'),
                          409: OpenApiResponse(description='Lead already taken by another broker'), **_BROKER_ERRORS})
class BrokerLeadStatusView(_BrokerLeadMixin, APIView):
    def post(self, request, pk):
        lead = self.get_lead(pk)
        serializer = StatusChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            broker_change_status(lead, serializer.validated_data['status'], by=request.user,
                                 note=serializer.validated_data['note'], is_admin=request.user.is_admin_role)
        except AlreadyTaken:
            return Response({'detail': TAKEN_BY_OTHER}, status=status.HTTP_409_CONFLICT)
        except InvalidTransition as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return self.detail(lead)


@extend_schema(tags=['broker'], summary='Take the lead into work', request=None,
               responses={200: BrokerLeadDetailSerializer, 400: OpenApiResponse(description='Lead closed'),
                          409: OpenApiResponse(description='Lead already taken by another broker'), **_BROKER_ERRORS})
class BrokerLeadTakeView(_BrokerLeadMixin, APIView):
    def post(self, request, pk):
        lead = self.get_lead(pk)
        try:
            take_lead(lead, request.user)
        except AlreadyTaken:
            return Response({'detail': TAKEN_BY_OTHER}, status=status.HTTP_409_CONFLICT)
        except InvalidTransition as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return self.detail(lead)


@extend_schema(tags=['broker'], summary='Partner status (manually, separate from the lead status)',
               request=PartnerStatusSerializer,
               responses={200: BrokerLeadDetailSerializer, 400: OpenApiResponse(description='Unknown status'),
                          409: OpenApiResponse(description='Lead already taken by another broker'), **_BROKER_ERRORS})
class BrokerLeadPartnerStatusView(_BrokerLeadMixin, APIView):
    def post(self, request, pk):
        lead = self.get_lead(pk)
        serializer = PartnerStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            set_partner_status(lead, serializer.validated_data['partner_status'], by=request.user,
                               is_admin=request.user.is_admin_role)
        except AlreadyTaken:
            return Response({'detail': TAKEN_BY_OTHER}, status=status.HTTP_409_CONFLICT)
        return self.detail(lead)


@extend_schema(tags=['broker'], summary='Lead qualification (four yes/no answers)',
               request=QualificationSerializer,
               responses={200: BrokerLeadDetailSerializer,
                          409: OpenApiResponse(description='Lead already taken by another broker'), **_BROKER_ERRORS})
class BrokerLeadQualificationView(_BrokerLeadMixin, APIView):
    def post(self, request, pk):
        lead = self.get_lead(pk)
        serializer = QualificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            qualify_lead(lead, dict(serializer.validated_data), by=request.user,
                         is_admin=request.user.is_admin_role)
        except AlreadyTaken:
            return Response({'detail': TAKEN_BY_OTHER}, status=status.HTTP_409_CONFLICT)
        return self.detail(lead)


class _BrokerWriteView(_BrokerLeadMixin, APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'lead_crm'


_CRM_ERRORS = {
    409: OpenApiResponse(description='Lead already taken by another broker'),
    429: OpenApiResponse(description='Too many changes'),
    **_BROKER_ERRORS,
}


@extend_schema(tags=['broker'], summary='Add a note (visible only to brokers and administrators)',
               request=NoteCreateSerializer,
               responses={201: BrokerLeadDetailSerializer, 400: OpenApiResponse(description='Empty or too long'),
                          409: OpenApiResponse(description='Client data erased'),
                          429: _CRM_ERRORS[429], **_BROKER_ERRORS})
class BrokerLeadNoteView(_BrokerWriteView):
    def post(self, request, pk):
        lead = self.get_lead(pk)
        serializer = NoteCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            crm.add_note(lead, serializer.validated_data['text'], by=request.user)
        except crm.Erased:
            return Response({'detail': ERASED}, status=status.HTTP_409_CONFLICT)
        response = self.detail(lead)
        response.status_code = status.HTTP_201_CREATED
        return response


class BrokerLeadReminderView(_BrokerWriteView):
    @extend_schema(tags=['broker'], summary='Set or move the «зателефонувати» reminder',
                   request=ReminderSetSerializer,
                   responses={200: BrokerLeadDetailSerializer, 400: OpenApiResponse(description='Invalid time'),
                              **_CRM_ERRORS,
                              409: OpenApiResponse(description='Lead taken by another broker or client data erased')})
    def put(self, request, pk):
        lead = self.get_lead(pk)
        serializer = ReminderSetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            crm.set_reminder(lead, serializer.validated_data['remind_at'], by=request.user,
                             is_admin=request.user.is_admin_role)
        except AlreadyTaken:
            return Response({'detail': TAKEN_BY_OTHER}, status=status.HTTP_409_CONFLICT)
        except crm.Erased:
            return Response({'detail': ERASED}, status=status.HTTP_409_CONFLICT)
        return self.detail(lead)

    @extend_schema(tags=['broker'], summary='Cancel the reminder',
                   responses={200: BrokerLeadDetailSerializer, **_CRM_ERRORS})
    def delete(self, request, pk):
        return self._close(request, pk, ReminderStatus.CANCELLED)

    def _close(self, request, pk, outcome):
        lead = self.get_lead(pk)
        try:
            crm.close_reminder(lead, outcome, by=request.user, is_admin=request.user.is_admin_role)
        except AlreadyTaken:
            return Response({'detail': TAKEN_BY_OTHER}, status=status.HTTP_409_CONFLICT)
        except crm.NoOpenReminder:
            raise NotFound('Відкритого нагадування немає') from None
        return self.detail(lead)


class BrokerLeadReminderDoneView(BrokerLeadReminderView):
    http_method_names = ['post', 'options']

    @extend_schema(tags=['broker'], summary='Reminder done', request=None,
                   responses={200: BrokerLeadDetailSerializer, **_CRM_ERRORS})
    def post(self, request, pk):
        return self._close(request, pk, ReminderStatus.DONE)


@extend_schema(tags=['broker'], summary='Pass the lead to another broker or clear the responsible person',
               request=AssigneeSerializer,
               responses={200: BrokerLeadDetailSerializer,
                          400: OpenApiResponse(description='Not an active broker or lead closed'),
                          **_CRM_ERRORS})
class BrokerLeadAssigneeView(_BrokerWriteView):
    def post(self, request, pk):
        lead = self.get_lead(pk)
        serializer = AssigneeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            crm.hand_over(lead, serializer.validated_data['assignee'], by=request.user,
                          is_admin=request.user.is_admin_role)
        except AlreadyTaken:
            return Response({'detail': TAKEN_BY_OTHER}, status=status.HTTP_409_CONFLICT)
        except crm.NotABroker:
            raise ValidationError({'assignee': 'Оберіть активного брокера.'}) from None
        except InvalidTransition as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return self.detail(lead)


@extend_schema(tags=['broker'], summary='Actual costs of the sold car (compared with the calculation)',
               description='Replaces the record entirely: a skipped item becomes empty. Only the responsible broker '
                           'or an administrator, only for a sold lead.',
               request=DealActualSerializer,
               responses={200: BrokerLeadDetailSerializer,
                          400: OpenApiResponse(description='Invalid amount, personal data in the comment, or the car is not sold yet'),
                          **_CRM_ERRORS,
                          409: OpenApiResponse(description='Lead of another broker or client data erased')})
class BrokerLeadActualView(_BrokerWriteView):
    def put(self, request, pk):
        lead = self.get_lead(pk)
        serializer = DealActualSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            deal_actual.save_actual(lead, serializer.validated_data, by=request.user, request=request)
        except AlreadyTaken:
            return Response({'detail': TAKEN_BY_OTHER}, status=status.HTTP_409_CONFLICT)
        except crm.Erased:
            return Response({'detail': 'Дані клієнта стерто: фактичні витрати не зберігаються'},
                            status=status.HTTP_409_CONFLICT)
        except InvalidTransition as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return self.detail(lead)


@extend_schema(tags=['broker'], summary='Active brokers (to whom the lead can be passed)',
               responses={200: BrokerRefSerializer(many=True), 401: _BROKER_ERRORS[401], 403: _BROKER_ERRORS[403]})
class BrokerStaffListView(APIView):
    permission_classes = [IsBrokerOrAdmin]

    def get(self, request):
        refs = [staff_ref(user, request) for user in crm.active_brokers()]
        return Response(BrokerRefSerializer(refs, many=True).data)


@extend_schema(
    tags=['broker'], summary='CSV export of leads (no personal data)',
    description='Only broker and admin. Parameters: status, date_from, date_to (YYYY-MM-DD, UTC, inclusive). '
                'Columns without name, phone, email, comment, referrer and URL. Each export is written to '
                    'the audit.',
    responses={(200, 'text/csv'): OpenApiResponse(description='CSV file'),
               400: OpenApiResponse(description='Invalid filter'),
               401: _BROKER_ERRORS[401], 403: _BROKER_ERRORS[403], 429: OpenApiResponse(description='Export limit')},
)
class LeadExportView(APIView):
    permission_classes = [IsBrokerOrAdmin]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'lead_export'

    def get(self, request):
        params = request.query_params
        errors = {}
        status_ = params.get('status', '').strip()
        if status_ and status_ not in LeadStatus.values:
            errors['status'] = 'Невідомий статус.'
        days = {}
        for name in ('date_from', 'date_to'):
            raw = params.get(name, '').strip()
            if raw:
                try:
                    days[name] = exports.parse_day(raw)
                except ValueError:
                    errors[name] = 'Очікується дата у форматі РРРР-ММ-ДД.'
        if errors:
            raise ValidationError(errors)
        qs = exports.filter_leads(status_, days.get('date_from'), days.get('date_to'))
        filters = {'status': status_, **{k: v.isoformat() for k, v in days.items()}}
        return exports.csv_response(qs, user=request.user, channel='api', filters=filters)
