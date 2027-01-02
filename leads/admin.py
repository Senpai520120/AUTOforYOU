from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.template.response import TemplateResponse
from django.urls import path
from django.utils import timezone
from django.utils.html import format_html
from rest_framework.throttling import ScopedRateThrottle

from content.admin import AdminOnlyMixin
from core.admin_actions import has_own_page
from metrics.reports import unanswered_lead_queryset

from . import commission, deal_actual, exports, funnel
from .models import (
    CommissionState,
    CommissionTerms,
    DealActual,
    Lead,
    LeadCommission,
    LeadExportLog,
    LeadJournalSettings,
    LeadNotificationSettings,
    LeadPartnerStatusChange,
    LeadStatusChange,
)
from .services import (
    ALLOWED_TRANSITIONS,
    Q_FIELDS,
    change_status,
    erase_guest_leads,
    lock_accounts,
    qualify_lead,
    set_assignee,
    set_partner_status,
    without_live_account,
)

DIRECT = 'пряме'
RESEND_ACTION_LIMIT = 20  # protection from an accidental "select all": each lead is a Telegram message and an email


class _ExportScope:
    throttle_scope = 'lead_export'  # shared counter with the API export


class UtmSourceFilter(admin.SimpleListFilter):
    title = 'UTM source'
    parameter_name = 'utm_source'

    def lookups(self, request, model_admin):
        values = (
            Lead.objects.exclude(utm__source__isnull=True)
            .values_list('utm__source', flat=True).distinct()
        )
        return [(v, v) for v in sorted({v for v in values if v})]

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(utm__source=self.value())
        return queryset


class DuplicateFilter(admin.SimpleListFilter):
    title = 'Повтор'
    parameter_name = 'duplicate'

    def lookups(self, request, model_admin):
        return [('yes', 'Повтор'), ('no', 'Не повтор')]

    def queryset(self, request, queryset):
        if self.value() == 'yes':
            return queryset.filter(duplicate_of__isnull=False)
        if self.value() == 'no':
            return queryset.filter(duplicate_of__isnull=True)
        return queryset


class UnansweredFilter(admin.SimpleListFilter):
    title = 'Без відповіді'
    parameter_name = 'unanswered'

    def lookups(self, request, model_admin):
        return [('all', 'Усі без відповіді'),
                ('overdue', f'Понад {settings.LEAD_UNANSWERED_WARN_HOURS} год')]

    def queryset(self, request, queryset):
        if self.value() not in dict(self.lookup_choices):
            return queryset
        waiting = unanswered_lead_queryset()
        if self.value() == 'overdue':
            border = timezone.now() - timedelta(hours=int(settings.LEAD_UNANSWERED_WARN_HOURS))
            waiting = waiting.filter(created_at__lte=border)
        return queryset.filter(pk__in=waiting.values('pk'))


class LeadStatusChangeInline(admin.TabularInline):
    model = LeadStatusChange
    extra = 0
    can_delete = False
    fields = ('created_at', 'from_status', 'to_status', 'changed_by', 'note')
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class LeadPartnerStatusChangeInline(admin.TabularInline):
    model = LeadPartnerStatusChange
    extra = 0
    can_delete = False
    fields = ('created_at', 'from_status', 'to_status', 'changed_by')
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


def can_reopen(user) -> bool:
    return bool(user.is_superuser or getattr(user, 'is_admin_role', False))


class LeadAdminForm(forms.ModelForm):
    reopen = forms.BooleanField(
        required=False, label='Перевідкрити (обійти порядок статусів)',
        help_text='Лише адміністратор. Без галочки діє звичайний порядок переходів.',
    )
    request_user = None  # set by LeadAdmin.get_form

    class Meta:
        model = Lead
        fields = ('status', 'partner_status', 'assigned_to', *Q_FIELDS)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # changed_data then means «changed in this tab», not «differs from what a colleague has saved since».
        for name in self._meta.fields:
            if name in self.fields:
                self.fields[name].show_hidden_initial = True

    def clean(self):
        cleaned = super().clean()
        new = cleaned.get('status')
        old = self.instance.status
        if 'status' in self.changed_data and new != old:
            if cleaned.get('reopen') and not can_reopen(self.request_user):
                raise forms.ValidationError('Перевідкривати заявки може лише адміністратор.')
            if not cleaned.get('reopen') and new not in ALLOWED_TRANSITIONS.get(old, set()):
                raise forms.ValidationError(f'Перехід {old} -> {new} неприпустимий.')
        owner = self.instance.assigned_to_id
        user = self.request_user
        if (self.changed_data and owner not in (None, getattr(user, 'pk', None))
                and not can_reopen(user)):
            raise forms.ValidationError('Заявку вже взяв інший брокер: змінювати її може лише він або адміністратор.')
        return cleaned


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = ('public_id', 'created_at', 'name', 'phone', 'contact_method', 'source_display',
                    'status', 'is_duplicate', 'partner_status', 'qualification', 'total_uah', 'telegram_status', 'email_status', 'telegram_sent_at')
    list_filter = ('status', 'partner_status', 'qualification', 'source', 'telegram_status', 'email_status',
                   DuplicateFilter, UnansweredFilter, UtmSourceFilter)
    actions = ['resend_to_broker', 'export_csv', 'erase_data']
    search_fields = ('public_id', 'name', 'phone')
    date_hierarchy = 'created_at'
    inlines = [LeadStatusChangeInline, LeadPartnerStatusChangeInline]
    form = LeadAdminForm
    # Only status, partner_status, assigned_to and the broker's internal fields are editable.
    readonly_fields = (
        'public_id', 'duplicate_of', 'idempotency_key', 'user', 'name', 'phone', 'email', 'contact_method', 'contact_handle', 'comment',
        'source', 'landing_slug', 'budget_usd', 'needed_when', 'city', 'vehicle_label',
        'utm', 'referrer', 'entry_page_url', 'page_url', 'first_response_at',
        'qualification', 'attribution_until', 'journal_message_id', 'journal_sent_at',
        'client_answer', 'client_answered_at',
        'telegram_status', 'telegram_sent_at', 'telegram_error',
        'email_status', 'email_sent_at', 'email_error', 'notify_attempts', 'last_notify_attempt_at',
        'undelivered_alerted_at',
        'calculation', 'listing', 'local_listing', 'snapshot_summary', 'calculation_snapshot', 'total_usd', 'total_uah',
        'consent_at', 'partner_name', 'partner_consent_at', 'partner_consent_text',
        'marketing_unsubscribed_at', 'anonymized_at',
        'created_at', 'updated_at',
    )
    fields = (
        'public_id', 'duplicate_of', 'idempotency_key', 'status', 'reopen', 'partner_status', 'assigned_to', 'first_response_at',
        'client_answer', 'client_answered_at',
        'qualification', *Q_FIELDS, 'attribution_until', 'journal_message_id', 'journal_sent_at',
        'name', 'phone', 'email', 'contact_method', 'contact_handle', 'comment', 'user',
        'source', 'landing_slug', 'vehicle_label', 'budget_usd', 'needed_when', 'city',
        'utm', 'referrer', 'entry_page_url', 'page_url',
        'telegram_status', 'telegram_sent_at', 'telegram_error',
        'email_status', 'email_sent_at', 'email_error', 'notify_attempts', 'last_notify_attempt_at',
        'undelivered_alerted_at',
        'calculation', 'listing', 'local_listing', 'snapshot_summary', 'calculation_snapshot', 'total_usd', 'total_uah',
        'consent_at', 'partner_name', 'partner_consent_at', 'partner_consent_text',
        'marketing_unsubscribed_at', 'anonymized_at',
        'created_at', 'updated_at',
    )

    @admin.action(description='Надіслати брокеру повторно', permissions=['change'])
    def resend_to_broker(self, request, queryset):
        # force=True repeats Telegram, then the backup email (both channels).
        from .tasks import notify_broker_new_lead
        ids = list(queryset.values_list('pk', flat=True)[:RESEND_ACTION_LIMIT + 1])
        if len(ids) > RESEND_ACTION_LIMIT:
            self.message_user(
                request, f'Забагато заявок: повторно можна надіслати не більше {RESEND_ACTION_LIMIT} за раз.',
                messages.ERROR)
            return
        count = 0
        for lead_id in ids:
            notify_broker_new_lead.delay(lead_id, force=True)
            count += 1
        self.message_user(request, f'Поставлено в чергу: {count}', messages.SUCCESS)

    @admin.action(description='Завантажити CSV (без персональних даних)', permissions=['view'])
    def export_csv(self, request, queryset):
        if not ScopedRateThrottle().allow_request(request, _ExportScope()):
            self.message_user(request, 'Забагато експортів, спробуйте пізніше.', messages.ERROR)
            return None
        ids = list(queryset.values_list('pk', flat=True))
        qs = Lead.objects.filter(pk__in=ids).order_by('created_at', 'pk')
        # The search query q is not stored: it may be a name or a phone number.
        filters = {k: v for k, v in request.GET.dict().items() if k != 'q'}
        filters['selected'] = len(ids)
        return exports.csv_response(qs, user=request.user, channel='admin', filters=filters)

    def has_erase_permission(self, request):
        return can_reopen(request.user) and self.has_change_permission(request)

    @has_own_page
    @admin.action(description='Стерти дані заявки', permissions=['erase'])
    def erase_data(self, request, queryset):
        # Requests of a live account go with the account: its owner still sees them in the cabinet.
        guests = without_live_account(queryset)
        if request.POST.get('confirm') != 'yes':
            context = {
                **self.admin_site.each_context(request),
                'title': 'Стерти дані заявок?',
                'opts': self.model._meta,
                'leads': guests,
                'skipped': queryset.count() - guests.count(),
                'selected': request.POST.getlist(helpers.ACTION_CHECKBOX_NAME),
                'action_checkbox_name': helpers.ACTION_CHECKBOX_NAME,
            }
            return TemplateResponse(request, 'admin/leads/erase_confirm.html', context)
        count = erase_guest_leads(queryset, by=request.user)
        self.message_user(request, f'Стерто дані заявок: {count}', messages.SUCCESS)
        return None

    def get_urls(self):
        custom = [path('funnel/', self.admin_site.admin_view(self.funnel_view), name='leads_lead_funnel')]
        return custom + super().get_urls()

    def funnel_view(self, request):
        user = request.user
        if not (user.is_superuser or user.has_perm('leads.view_funnel')):
            raise PermissionDenied
        year, month = funnel.parse_month(request.GET.get('month'))
        context = {
            **self.admin_site.each_context(request),
            'title': 'Воронка за місяць',
            'opts': self.model._meta,
            'data': funnel.funnel(year, month),
        }
        return TemplateResponse(request, 'admin/leads/funnel.html', context)

    def changelist_view(self, request, extra_context=None):
        from telegram_bot.provider import telegram_configured

        from .notify import broker_chat_id, email_channel_configured
        cfg = LeadNotificationSettings.get_solo()
        tg_ok = bool(cfg.telegram_enabled and broker_chat_id() and telegram_configured())
        if not tg_ok:
            messages.warning(request, 'Telegram для заявок не налаштовано')
        if not tg_ok and not email_channel_configured():
            messages.warning(request, 'Жоден канал сповіщення брокера не налаштовано')
        return super().changelist_view(request, extra_context)

    @admin.display(description='Повтор', boolean=True)
    def is_duplicate(self, obj):
        return obj.duplicate_of_id is not None

    @admin.display(description='Джерело')
    def source_display(self, obj):
        return (obj.utm or {}).get('source') or DIRECT

    @admin.display(description='Підсумок розрахунку')
    def snapshot_summary(self, obj):
        snap = obj.calculation_snapshot or {}
        if not snap:
            return '—'
        inputs = snap.get('inputs_snapshot') or {}
        parts = [f'{k}: {inputs[k]}' for k in ('make', 'year', 'fuel_type', 'auction_price') if k in inputs]
        return format_html('Разом: ${} / {} грн. {}', snap.get('total_usd_full') or snap.get('total_usd'), snap.get('total_uah'),
                           '; '.join(parts))

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def get_object(self, request, object_id, from_field=None):
        obj = super().get_object(request, object_id, from_field)
        if obj is None or request.method != 'POST':
            return obj
        # The admin views run in a transaction: from here to the commit nobody else changes or erases the request.
        lock_accounts(request.user.pk, request.POST.get('assigned_to'))
        return self.get_queryset(request).select_for_update().get(pk=obj.pk)

    def get_form(self, request, obj=None, **kwargs):
        request.current_assignee_id = obj.assigned_to_id if obj else None
        form = super().get_form(request, obj, **kwargs)
        form.request_user = request.user
        return form

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'assigned_to':
            active = Q(is_staff=True, is_active=True, is_banned=False, deleted_at__isnull=True) & (
                Q(role='broker') | Q(role='admin') | Q(is_superuser=True))
            # The present value stays selectable, otherwise saving the form would release the request.
            current = Q(pk=getattr(request, 'current_assignee_id', None))
            kwargs['queryset'] = get_user_model().objects.filter(active | current)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not change:
            return super().save_model(request, obj, form, change)
        # Only what was changed in the form is written, onto the row locked in get_object: the rest of `obj`
        # may be older than a hand-over or an erasure.
        data, changed, by = form.cleaned_data, set(form.changed_data), request.user
        lead = Lead.objects.select_for_update().get(pk=obj.pk)
        if 'status' in changed and data['status'] != lead.status:
            change_status(lead, data['status'], by=by, force=bool(data.get('reopen')))
        if 'partner_status' in changed:
            set_partner_status(lead, data['partner_status'], by=by, is_admin=can_reopen(by))
        answers = {name: data[name] for name in Q_FIELDS if name in changed}
        if answers:
            qualify_lead(lead, answers, by=by, is_admin=can_reopen(by))
        # Last: a broker who hands the request over may no longer change it.
        if 'assigned_to' in changed and getattr(data['assigned_to'], 'pk', None) != lead.assigned_to_id:
            set_assignee(lead, data['assigned_to'], by=by)


@admin.register(LeadNotificationSettings)
class LeadNotificationSettingsAdmin(admin.ModelAdmin):
    # The lead recipients (chat_id, email) are set here: superuser only.
    def has_add_permission(self, request):
        return request.user.is_superuser and not LeadNotificationSettings.objects.exists()

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(LeadJournalSettings)
class LeadJournalSettingsAdmin(admin.ModelAdmin):
    # The thresholds affect qualification and the partner reconciliation: superuser only.
    def has_add_permission(self, request):
        return request.user.is_superuser and not LeadJournalSettings.objects.exists()

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(LeadExportLog)
class LeadExportLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'user', 'channel', 'row_count', 'filters')
    list_select_related = ('user',)  # nullable, skipped by the default select_related()
    readonly_fields = ('created_at', 'user', 'channel', 'row_count', 'filters')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class CommissionStateFilter(admin.SimpleListFilter):
    title = 'Стан'
    parameter_name = 'state'

    def lookups(self, request, model_admin):
        return [*CommissionState.choices, ('overdue', 'Прострочено')]

    def queryset(self, request, queryset):
        return commission.filter_state(queryset, self.value())


class DealMonthFilter(admin.SimpleListFilter):
    title = 'Місяць угоди'
    parameter_name = 'month'

    def lookups(self, request, model_admin):
        months = LeadCommission.objects.dates('deal_date', 'month', order='DESC')
        return [(f'{day:%Y-%m}', f'{day:%m.%Y}') for day in months]

    def queryset(self, request, queryset):
        if not self.value():
            return queryset
        start, end = funnel.month_bounds(*funnel.parse_month(self.value()))
        return queryset.filter(deal_date__gte=start.date(), deal_date__lt=end.date())


class LeadCommissionForm(forms.ModelForm):
    # updated_at of the record when the page was opened: a stale tab must not undo a payment.
    version = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = LeadCommission
        fields = (
            'lead', 'deal_date', 'deal_amount', 'deal_currency', 'commission_due', 'commission_currency',
            'due_date', 'commission_paid', 'paid_date', 'cancelled_at', 'document_ref', 'note',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, hint in (('commission_due', 'Порожньо - порахувати за умовами комісії на дату угоди.'),
                           ('commission_currency', 'Порожньо - за умовами комісії.')):
            if name in self.fields:
                self.fields[name].required = False
                self.fields[name].help_text = hint
        if 'commission_paid' in self.fields:
            self.fields['commission_paid'].help_text = (
                'Усе отримане за угодою однією сумою. Окремі платежі не зберігаються.')
        if 'paid_date' in self.fields:
            self.fields['paid_date'].help_text = 'Дата останньої оплати: попередні дати лишаються тільки в журналі аудиту.'
        if self.instance.pk:
            self.initial['version'] = self.instance.updated_at.isoformat()

    def _refuse_text_of_erased_client(self, cleaned):
        lead = cleaned.get('lead') or (self.instance.lead if self.instance.pk else None)
        # Locked before the commission row, the order of the erasure; an erasure in progress is waited for.
        if lead and Lead.objects.select_for_update().get(pk=lead.pk).anonymized_at:
            for name in commission.TEXT_FIELDS:
                if cleaned.get(name):
                    self.add_error(name, 'Дані клієнта стерто: це поле більше не заповнюється.')

    def clean(self):
        cleaned = super().clean()
        if 'commission_due' in self.fields:
            self._refuse_text_of_erased_client(cleaned)
        if 'commission_due' not in self.fields or 'commission_due' in self.errors:
            return cleaned  # view-only page, or the typed value is already rejected
        previous = (commission.lock_for_edit(self.instance.pk, cleaned.get('version'))
                    if self.instance.pk else None)
        resolved = commission.resolve_amounts(cleaned, previous)
        if resolved:
            self.instance.terms_snapshot = resolved.pop('terms_snapshot')
            cleaned.update(resolved)
        return cleaned


class CommissionAccessMixin:
    """Owner's money (10.11): no broker or moderator, whatever model permissions they were given."""

    def has_module_permission(self, request):
        return commission.can_manage_commission(request.user)

    def has_view_permission(self, request, obj=None):
        return commission.can_manage_commission(request.user)

    def has_add_permission(self, request):
        return commission.can_manage_commission(request.user)

    def has_change_permission(self, request, obj=None):
        return commission.can_manage_commission(request.user)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CommissionTerms)
class CommissionTermsAdmin(CommissionAccessMixin, admin.ModelAdmin):
    list_display = ('mode', 'percent', 'amount', 'currency', 'payment_days', 'valid_from', 'valid_to')
    exclude = ('is_verified',)  # the flag drives the calculator's demo banner, not used here

    def save_model(self, request, obj, form, change):
        commission.save_terms(obj, by=request.user, request=request)


@admin.register(LeadCommission)
class LeadCommissionAdmin(CommissionAccessMixin, admin.ModelAdmin):
    """Money records (10.11): every change audited, nothing is deleted."""
    form = LeadCommissionForm
    list_display = ('lead', 'deal_date', 'deal_sum', 'commission_due', 'commission_paid', 'balance_display',
                    'commission_currency', 'state_display', 'due_date', 'overdue_display')
    list_filter = (DealMonthFilter, CommissionStateFilter, 'commission_currency')
    list_select_related = ('lead',)
    search_fields = ('lead__public_id',)
    raw_id_fields = ('lead',)
    actions = ['export_act']

    def get_readonly_fields(self, request, obj=None):
        return ('lead', 'terms_summary') if obj else ()

    def save_model(self, request, obj, form, change):
        commission.save_commission(obj, by=request.user, request=request)

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        context = getattr(response, 'context_data', None)  # a redirect or a CSV has none
        if context and 'cl' in context:
            context['totals'] = commission.totals(context['cl'].queryset)
        return response

    @admin.display(description='Сума угоди')
    def deal_sum(self, obj):
        return f'{obj.deal_amount} {obj.deal_currency}'

    @admin.display(description='Залишок')
    def balance_display(self, obj):
        return obj.balance

    @admin.display(description='Стан')
    def state_display(self, obj):
        return obj.state.label

    @admin.display(description='Прострочено', boolean=True)
    def overdue_display(self, obj):
        return obj.is_overdue

    @admin.display(description='Застосовані умови')
    def terms_summary(self, obj):
        snap = obj.terms_snapshot
        if not snap:
            return 'Сума введена вручну'
        value = f'{snap["percent"]}%' if snap['percent'] else f'{snap["amount"]} {snap["currency"]}'
        return f'{value} (умови з {snap["valid_from"]})'

    @admin.action(description='Завантажити акт звірки (CSV)', permissions=['view'])
    def export_act(self, request, queryset):
        if not ScopedRateThrottle().allow_request(request, _ExportScope()):
            self.message_user(request, 'Забагато експортів, спробуйте пізніше.', messages.ERROR)
            return None
        filters = {k: v for k, v in request.GET.dict().items() if k != 'q'}
        return commission.act_response(queryset, user=request.user, filters=filters)


@admin.register(DealActual)
class DealActualAdmin(AdminOnlyMixin, admin.ModelAdmin):
    """Read-only: the broker writes the figures in the cabinet. The table above the list shows the calculator's
    accuracy per cost line."""

    list_display = ('lead', 'planned', 'actual', 'difference', 'case', 'updated_at')
    list_select_related = ('lead', 'case')
    search_fields = ('lead__public_id',)
    actions = ['create_case']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        # Only as a part of deleting the request itself, which a superuser may do; the list offers no deletion.
        return request.user.is_superuser

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions

    def has_create_case_permission(self, request):
        return self._allowed(request)

    def _total(self, obj, key):
        value = deal_actual.compare(obj.lead, obj)['total'][key]
        return '—' if value is None else value

    @admin.display(description='За розрахунком, $')
    def planned(self, obj):
        return self._total(obj, 'plan')

    @admin.display(description='Фактично, $')
    def actual(self, obj):
        return self._total(obj, 'actual')

    @admin.display(description='Різниця, $')
    def difference(self, obj):
        return self._total(obj, 'difference')

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        changelist = getattr(response, 'context_data', {}).get('cl')
        if changelist is not None:
            response.context_data['accuracy'] = deal_actual.accuracy(changelist.queryset)
        return response

    @admin.action(description='Створити кейс (вимкнена чернетка)', permissions=['create_case'])
    def create_case(self, request, queryset):
        created = 0
        for record in queryset:
            case = deal_actual.create_case(record)
            if case is not None:
                self.log_addition(request, case, 'Чернетка з фактичних витрат')
                created += 1
        self.message_user(
            request,
            f'Створено чернеток: {created}. Пропущено: {len(queryset) - created} (кейс уже є, немає розрахунку '
            'або заповнені не всі статті). Для публікації потрібна згода клієнта.',
            messages.SUCCESS if created else messages.WARNING)
