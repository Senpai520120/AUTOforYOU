import hashlib
import json
from datetime import timedelta

from django import forms
from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Case, Count, Min, Value, When, prefetch_related_objects
from django.db.models.functions import Coalesce, Now
from django.http import HttpResponseRedirect
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from core.admin_actions import has_own_page
from users.admin import ask_reason
from users.new_account import lock_users

from . import dealer_feed, dealer_pages
from .models import (
    AuctionHost,
    BlockedSource,
    City,
    ContactView,
    DealerContactView,
    DealerFeed,
    DealerFeedRun,
    DealerPage,
    DealerPageStatus,
    DealerPlan,
    DealerSubscription,
    ListingDailyStat,
    ListingPriceHistory,
    LocalListing,
    LocalListingImage,
    ModerationHintSettings,
    ModerationThresholds,
    PendingLocalListingProxy,
    PromotionTariff,
    Region,
    RejectionTemplate,
    SoldWhereOption,
    StatusTrigger,
    TariffPeriodClash,
)
from .moderation_hints import collect_hints
from .registry_admin import RegistryCheckMixin
from .reports import sold_where_counts
from .services import (
    NOT_SEEN,
    ListingNotReadyError,
    approve_listing,
    listing_version,
    min_photos,
    reject_listing,
    unblock_listing,
)
from .stats import EVENT_FIELDS
from .status import journal_created

# ─── Promotion tariffs ───────────────────────────────────────────────────────

# What the buyer pays and gets: the owner's confirmation covers exactly these.
CONFIRMED_TARIFF_FIELDS = ('price', 'currency', 'type', 'duration_days')
AUDITED_TARIFF_FIELDS = (*CONFIRMED_TARIFF_FIELDS, 'active', 'is_confirmed', 'valid_from', 'valid_to')


def _tariff_snapshot(tariff) -> dict:
    return {'code': tariff.code, **{f: _audit_value(getattr(tariff, f)) for f in AUDITED_TARIFF_FIELDS}}


def _audit_value(value):
    return value if value is None or isinstance(value, bool) else str(value)


@admin.register(PromotionTariff)
class PromotionTariffAdmin(admin.ModelAdmin):
    list_display = ['code', 'name', 'type', 'price', 'currency', 'duration_days', 'valid_from', 'valid_to',
                    'active', 'is_confirmed']
    list_filter = ['type', 'active', 'currency', 'is_confirmed']
    list_editable = ['price', 'active', 'is_confirmed']
    search_fields = ['code', 'name']
    ordering = ['type', 'price']
    actions = ['confirm_prices']

    # 4.1 (N-20a): tariffs are changed only by a superuser or the admin role; broker/moderator get 403.
    @staticmethod
    def _allowed(request) -> bool:
        user = request.user
        return bool(user.is_active and (user.is_superuser or getattr(user, 'is_admin_role', False)))

    def has_module_permission(self, request):
        return self._allowed(request)

    def has_view_permission(self, request, obj=None):
        return self._allowed(request)

    def has_change_permission(self, request, obj=None):
        return self._allowed(request)

    def has_add_permission(self, request):
        return self._allowed(request)

    def has_delete_permission(self, request, obj=None):
        return False  # payments reference tariffs; switch a tariff off with `active` instead

    def save_model(self, request, obj, form, change):
        from audit.models import AuditAction
        from audit.services import log_action

        before = None
        if change and any(f in form.changed_data for f in AUDITED_TARIFF_FIELDS):
            before = {f: _audit_value(form.initial[f])
                      for f in AUDITED_TARIFF_FIELDS if f in form.initial}
            before['code'] = obj.code
        terms_changed = any(f in form.changed_data for f in CONFIRMED_TARIFF_FIELDS)
        if change and terms_changed and 'is_confirmed' not in form.changed_data:
            obj.is_confirmed = False  # new terms are a demo price again until the owner confirms them
        with transaction.atomic():
            obj.lock_and_check_period()
            super().save_model(request, obj, form, change)
            if before is not None or not change:
                reason = 'promotion tariff changed' if change else 'promotion tariff created'
                log_action(request.user, AuditAction.SETTINGS_CHANGE, obj, reason=reason,
                           before=before, after=_tariff_snapshot(obj), request=request)

    def changeform_view(self, request, *args, **kwargs):
        return self._reporting_period_race(super().changeform_view, request, *args, **kwargs)

    def changelist_view(self, request, *args, **kwargs):
        return self._reporting_period_race(super().changelist_view, request, *args, **kwargs)

    def _reporting_period_race(self, view, request, *args, **kwargs):
        """`save_model` refused because another admin saved first: the view has rolled back, show why."""
        if request.method != 'POST':  # nothing is saved, and a redirect to the same page would loop
            return view(request, *args, **kwargs)
        try:
            return view(request, *args, **kwargs)
        except TariffPeriodClash as exc:
            self.message_user(request, ' '.join(exc.messages), messages.ERROR)
            return HttpResponseRedirect(request.get_full_path())

    @admin.action(description='Підтвердити ціни')
    def confirm_prices(self, request, queryset):
        from audit.models import AuditAction
        from audit.services import log_action

        if not self._allowed(request):
            raise PermissionDenied
        count = 0
        with transaction.atomic():
            for tariff in queryset.select_for_update().filter(is_confirmed=False):
                before = _tariff_snapshot(tariff)
                tariff.is_confirmed = True
                tariff.save(update_fields=['is_confirmed'])
                log_action(request.user, AuditAction.SETTINGS_CHANGE, tariff, reason='prices confirmed',
                           before=before, after=_tariff_snapshot(tariff), request=request)
                count += 1
        self.message_user(request, f'Підтверджено цін: {count}.', messages.SUCCESS)


class _AdminRoleOnly(admin.ModelAdmin):
    """Money terms: a superuser or the admin role, as with promotion tariffs."""

    def _allowed(self, request) -> bool:
        return bool(request.user.is_active and request.user.is_admin_role)

    def has_module_permission(self, request):
        return self._allowed(request)

    def has_view_permission(self, request, obj=None):
        return self._allowed(request)

    def has_delete_permission(self, request, obj=None):
        return False  # subscriptions reference plans: switch a plan off with `active`


@admin.register(DealerPlan)
class DealerPlanAdmin(_AdminRoleOnly):
    list_display = ['name', 'price_uah', 'duration_days', 'max_active_listings', 'valid_from', 'valid_to', 'active']
    list_filter = ['active']

    def has_add_permission(self, request):
        return self._allowed(request)

    def has_change_permission(self, request, obj=None):
        return self._allowed(request)

    def save_model(self, request, obj, form, change):
        from audit.models import AuditAction
        from audit.services import log_action

        with transaction.atomic():
            super().save_model(request, obj, form, change)
            log_action(
                request.user, AuditAction.SETTINGS_CHANGE, obj, request=request,
                reason='dealer plan changed' if change else 'dealer plan created',
                before={f: _audit_value(form.initial.get(f)) for f in form.changed_data} if change else None,
                after={f: _audit_value(getattr(obj, f)) for f in form.changed_data})


@admin.register(DealerSubscription)
class DealerSubscriptionAdmin(_AdminRoleOnly):
    """Read only: a package is granted by the action in the list of users."""
    list_display = ['user', 'plan_name', 'price_uah', 'max_active_listings', 'starts_at', 'ends_at', 'granted_by']
    search_fields = ['user__email']
    list_select_related = ['user', 'granted_by']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class DealerFeedRunInline(admin.TabularInline):
    model = DealerFeedRun
    fields = readonly_fields = [
        'started_at', 'trigger', 'status', 'error', 'total', 'created', 'updated', 'hidden', 'submitted', 'problems',
    ]
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return bool(request.user.is_active and request.user.is_admin_role)


@admin.register(DealerFeed)
class DealerFeedAdmin(_AdminRoleOnly):
    """9.22: read only, with a switch. The address may hold the dealer's key, so the list shows its host alone."""
    list_display = ['user', 'address', 'submit_new', 'paused', 'switched_off', 'next_run_at']
    list_filter = ['switched_off', 'paused']
    search_fields = ['user__email']
    list_select_related = ['user']
    fields = ['user', 'url', 'submit_new', 'confirmed_at', 'paused', 'switched_off', 'failures', 'next_run_at',
              'created_at']
    inlines = [DealerFeedRunInline]
    actions = ['switch_off', 'switch_on']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.action(description='Вимкнути оновлення з файлу', permissions=['view'])
    def switch_off(self, request, queryset):
        self._switch(request, queryset, off=True)

    @admin.action(description='Дозволити оновлення з файлу', permissions=['view'])
    def switch_on(self, request, queryset):
        self._switch(request, queryset, off=False)

    @admin.display(description='Адреса')
    def address(self, obj):
        return obj.masked_url

    def _switch(self, request, queryset, *, off):
        changed = sum(dealer_feed.switch_feed(feed, off, request.user, request) for feed in queryset)
        self.message_user(request, f'Змінено: {changed}.', messages.SUCCESS)


class SoldReportPeriodForm(forms.Form):
    start = forms.DateField(label='З', widget=forms.DateInput(attrs={'type': 'date'}))
    end = forms.DateField(label='По', widget=forms.DateInput(attrs={'type': 'date'}))

    def clean(self):
        data = super().clean()
        if data.get('start') and data.get('end') and data['start'] > data['end']:
            raise forms.ValidationError('Початок періоду пізніше за кінець.')
        return data


SOLD_REPORT_DEFAULT_DAYS = 30


@admin.register(SoldWhereOption)
class SoldWhereOptionAdmin(admin.ModelAdmin):
    """Options of the «Де продали?» poll: add, rename, disable; a used option is not deleted."""
    list_display = ['title', 'code', 'sort_order', 'is_active']
    list_editable = ['sort_order', 'is_active']
    ordering = ['sort_order', 'pk']

    def get_urls(self):
        report = path('report/', self.admin_site.admin_view(self.report_view),
                      name='local_listings_soldwhereoption_report')
        return [report, *super().get_urls()]

    def report_view(self, request):
        """9.12: counts of sold ads by the seller's answer for a period, without personal data."""
        if not self.has_view_permission(request):
            raise PermissionDenied
        today = timezone.localdate()
        period = request.GET or {'start': today - timedelta(days=SOLD_REPORT_DEFAULT_DAYS - 1), 'end': today}
        form = SoldReportPeriodForm(period)
        rows = sold_where_counts(form.cleaned_data['start'], form.cleaned_data['end']) if form.is_valid() else []
        return TemplateResponse(request, 'admin/local_listings/soldwhereoption/report.html', {
            **self.admin_site.each_context(request), 'opts': self.model._meta, 'title': 'Де продали?',
            'form': form, 'rows': rows, 'total': sum(row['count'] for row in rows),
        })


# ─── Regions / Cities ────────────────────────────────────────────────────────

@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug', 'katottg', 'is_active']
    list_filter = ['is_active']
    prepopulated_fields = {'slug': ('name',)}
    search_fields = ['name', 'katottg']

    def get_readonly_fields(self, request, obj=None):
        # 8.2: the KATOTTG code is changed after the import only by import_katottg
        return ['katottg'] if obj is not None and obj.katottg else []


class CityInline(admin.TabularInline):
    model = City
    extra = 1
    prepopulated_fields = {'slug': ('name',)}


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ['name', 'district_name', 'region', 'category', 'is_major', 'is_active']
    list_filter = ['region', 'is_major', 'is_active']
    list_select_related = ['region']
    list_per_page = 100
    prepopulated_fields = {'slug': ('name',)}
    search_fields = ['name', 'search_name', 'katottg', 'region__name']
    exclude = ['search_name']

    def get_readonly_fields(self, request, obj=None):
        return ['katottg'] if obj is not None and obj.katottg else []


# ─── Moderation actions ──────────────────────────────────────────────────────

def _can_moderate(request):
    return request.user.has_perm('local_listings.moderate_locallisting')


# The version of each ad as the moderator saw it: a hidden field of the list row and, for an opened card, the session.
_SEEN_FIELD = 'seen_version'
_SEEN_SESSION_KEY = 'moderation_seen'
_SEEN_SESSION_LIMIT = 200


def _remember_seen_card(request, listing):
    seen = request.session.get(_SEEN_SESSION_KEY, {})
    seen.pop(str(listing.pk), None)  # re-inserted as the newest
    seen[str(listing.pk)] = listing_version(listing)
    request.session[_SEEN_SESSION_KEY] = dict(list(seen.items())[-_SEEN_SESSION_LIMIT:])


def _seen_card_is_current(request, pk) -> bool:
    """Whether the stored ad is still the one of the opened card. Locks the row until the save is committed."""
    seen = request.session.get(_SEEN_SESSION_KEY, {}).get(str(pk))
    return seen is not None and seen == listing_version(LocalListing.objects.select_for_update().get(pk=pk))


def _seen_versions(request) -> dict:
    """{pk as text: versions seen}. Both sources must match: a reloaded list does not replace a reviewed card."""
    seen = {pk: [version] for pk, version in request.session.get(_SEEN_SESSION_KEY, {}).items()}
    for value in request.POST.getlist(_SEEN_FIELD):
        pk, _, version = value.partition(':')
        seen.setdefault(pk, []).append(version)
    return seen


# An empty href reloads the card itself, whichever of the two lists it was opened from.
CARD_CHANGED = mark_safe(
    'Оголошення змінилося, поки сторінка була відкрита. '
    '<a href="">Відкрийте картку ще раз</a> і внесіть зміни.'
)

# Written by the site itself; a moderator neither judges nor edits them, so they do not make a card stale.
_SERVICE_FIELDS = (
    'autohide_deferred_at', 'expiry_warned', 'expiry_final_warned', 'pending_since', 'price_usd', 'updated_at',
)


def _card_state(listing) -> str:
    """Everything a moderator sees on the card or a save of it would write back, and the photos."""
    values = [getattr(listing, field.attname) for field in listing._meta.concrete_fields
              if field.attname not in _SERVICE_FIELDS]
    return hashlib.sha256(json.dumps([listing_version(listing), values], default=str).encode()).hexdigest()


class ListingCardForm(forms.ModelForm):
    """Refuses a card opened before the ad changed: the form posts every field back, the old price with it."""
    seen_state = forms.CharField(widget=forms.HiddenInput, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields['seen_state'].initial = _card_state(self.instance)

    def clean(self):
        cleaned = super().clean()
        if self.instance.pk:
            # The admin saves inside a transaction, so the row stays locked until the changes are written.
            stored = type(self.instance).objects.select_for_update().get(pk=self.instance.pk)
            if cleaned.get('seen_state') != _card_state(stored):
                raise forms.ValidationError(CARD_CHANGED)
            for field in _SERVICE_FIELDS:  # the save writes the whole row: keep what was written meanwhile
                setattr(self.instance, field, getattr(stored, field))
        return cleaned


class SeenVersionMixin:
    """Lets approve_listings refuse an ad changed after the moderator looked at it, and the card refuse its save."""
    form = ListingCardForm

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is not None and self.has_change_permission(request, obj):
            fieldsets = (*fieldsets, (None, {'fields': ('seen_state',)}))
        return fieldsets

    def action_checkbox(self, obj):
        return super().action_checkbox(obj) + format_html(
            '<input type="hidden" name="{}" value="{}:{}">', _SEEN_FIELD, obj.pk, listing_version(obj))

    def get_changelist_instance(self, request):
        changelist = super().get_changelist_instance(request)
        prefetch_related_objects(list(changelist.result_list), 'images')  # one query for the whole page
        return changelist

    def render_change_form(self, request, context, add=False, change=False, form_url='', obj=None):
        if obj is not None and request.method == 'GET':
            _remember_seen_card(request, obj)
        return super().render_change_form(request, context, add, change, form_url, obj)

    def save_model(self, request, obj, form, change):
        # Asked before the write: a parallel edit by the owner must stay unseen after the moderator's save.
        request._refresh_seen_card = change and _seen_card_is_current(request, obj.pk)
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        if request._refresh_seen_card:  # after the inlines: photos are part of the version
            _remember_seen_card(request, LocalListing.objects.get(pk=form.instance.pk))


def approve_listings(modeladmin, request, queryset):
    """Mass-approve the selected listings (pending only)."""
    if not _can_moderate(request):
        modeladmin.message_user(request, 'Немає права модерувати оголошення.', messages.ERROR)
        return
    count = unseen = 0
    seen = _seen_versions(request)
    for listing in queryset.filter(status=LocalListing.Status.PENDING):
        versions = seen.get(str(listing.pk))
        if not versions:  # «select all» across pages or a request without the hidden fields
            unseen += 1
            continue
        try:
            approve_listing(listing, request.user, request=request, seen_versions=versions)
        except ListingNotReadyError as exc:  # 8.4: too few photos — the status does not change
            modeladmin.message_user(request, f'#{listing.pk}: {exc}', messages.ERROR)
            continue
        count += 1
    if unseen:  # one message: «select all» can leave thousands of ads unseen
        modeladmin.message_user(request, f'{NOT_SEEN} Пропущено: {unseen}.', messages.ERROR)
    modeladmin.message_user(request, f'Опубліковано оголошень: {count}.', messages.SUCCESS)


approve_listings.short_description = 'Схвалити й опублікувати'


@has_own_page
def reject_with_reason(modeladmin, request, queryset):
    """Reject the selected listings with a reason — an intermediate form."""
    if not _can_moderate(request):
        modeladmin.message_user(request, 'Немає права модерувати оголошення.', messages.ERROR)
        return None
    templates = list(RejectionTemplate.objects.filter(is_active=True))
    reason = request.POST.get('reason', '').strip()
    if 'confirm' in request.POST:
        reason = reason or 'Не відповідає правилам розміщення.'
        count = 0
        for listing in queryset.filter(status=LocalListing.Status.PENDING):
            reject_listing(listing, request.user, reason, request=request)
            count += 1
        modeladmin.message_user(request, f'Відхилено оголошень: {count}.', messages.WARNING)
        return HttpResponseRedirect(request.get_full_path())

    if 'insert_template' in request.POST:  # a server round trip: the moderator edits the text before sending it
        chosen = request.POST.get('template')
        texts = [template.text for template in templates if str(template.pk) == chosen]
        reason = '\n'.join(filter(None, [reason, *texts]))

    return TemplateResponse(
        request,
        'admin/local_listings/reject_reason.html',
        {
            'queryset': queryset,
            'templates': templates,
            'reason': reason,
            'action_checkbox_name': helpers.ACTION_CHECKBOX_NAME,
            'title': 'Відхилити оголошення — вказати причину',
            'opts': modeladmin.model._meta,
        },
    )


reject_with_reason.short_description = 'Відхилити (з причиною)'


@admin.display(description='Створено', ordering='created_at')
def created(listing):
    return listing.created_at  # the model gives the date no name of its own


# ─── Listing list (all) ──────────────────────────────────────────────────────

class EnoughPhotosFilter(admin.SimpleListFilter):
    """8.4: the «Достатньо фото» check — the number of photos against LOCAL_LISTING_MIN_PHOTOS."""
    title = 'Достатньо фото'
    parameter_name = 'enough_photos'

    def lookups(self, request, model_admin):
        return [('yes', 'Так'), ('no', 'Ні')]

    def queryset(self, request, queryset):
        from django.db.models import Count
        if self.value() not in ('yes', 'no'):
            return queryset
        qs = queryset.annotate(_photos=Count('images', distinct=True))
        need = min_photos()
        return qs.filter(_photos__gte=need) if self.value() == 'yes' else qs.filter(_photos__lt=need)


class ListingPriceHistoryInline(admin.TabularInline):
    """8.6: price history — read only."""
    model = ListingPriceHistory
    extra = 0
    fields = ['price', 'currency', 'changed_at', 'published_at']
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


STATUS_JOURNAL_SHOWN = 50  # an ad that is edited for years must not make its page endless


class LocalListingImageInline(admin.TabularInline):
    model = LocalListingImage
    extra = 1
    fields = ['preview', 'image', 'is_primary', 'created_at']
    readonly_fields = ['preview', 'created_at']

    @admin.display(description='Мініатюра')
    def preview(self, obj):
        from django.utils.html import format_html
        f = obj.thumbnail or obj.image
        return format_html('<img src="{}" style="max-height:60px">', f.url) if f else '—'


@admin.register(LocalListing)
class LocalListingAdmin(RegistryCheckMixin, SeenVersionMixin, admin.ModelAdmin):
    list_display = [
        'short_title', 'owner', 'status', 'region', 'city',
        'seller_type', 'agreed_to_rules', 'has_contact_in_text', 'moderated_by', 'telegram_status', created,
    ]
    list_filter = ['status', EnoughPhotosFilter, 'import_origin', 'customs_cleared', 'accident', 'drive_type', 'color', 'fuel_type', 'body_type', 'doors', 'transmission', 'seller_type', 'region',
                   'has_contact_in_text']
    search_fields = ['make', 'model', 'vin', 'plate_number', 'owner__email', 'contact_phone', 'source_channel']
    list_select_related = ['owner', 'region', 'city__region', 'moderated_by']
    show_full_result_count = False  # skip the extra COUNT(*) over the whole table on the changelist
    readonly_fields = ['created_at', 'updated_at', 'moderated_at', 'agreed_to_rules_at', 'legal_confirmed', 'legal_confirmed_at',
                       'expiry_warned', 'expiry_final_warned', 'free_renewals_used', 'bumped_at',
                       'seller_type',  # 8.6: the server determines the seller type
                       'blocked_reason', 'blocked_at', 'blocked_source', 'status_before_block', 'sold_at',
                       'status_journal']

    @admin.display(description='Журнал статусів')
    def status_journal(self, obj):
        # Not an inline: its formset would have to come back with every POST of the form.
        rows = []
        if obj and obj.pk:
            latest = obj.status_changes.select_related('actor').order_by('-created_at', '-pk')
            rows = reversed(latest[:STATUS_JOURNAL_SHOWN])
        return format_html_join('', '<p>{} · {} → {} · {} · {}{}</p>', (
            (
                timezone.localtime(row.created_at).strftime('%Y-%m-%d %H:%M'),
                row.get_from_status_display() or '—', row.get_to_status_display(), row.get_trigger_display(),
                row.actor or 'система', f' · «{row.reason}»' if row.reason else '',
            )
            for row in rows
        )) or '—'

    def save_model(self, request, obj, form, change):
        if {'price', 'currency'} & set(form.changed_data):  # a price set by staff needs no second check
            obj.approved_price, obj.approved_currency = obj.price, obj.currency
        super().save_model(request, obj, form, change)
        if not change:  # the only moment the form sets a status: it is read only afterwards
            journal_created(obj, StatusTrigger.STAFF_CREATE, actor=request.user)
        if not change or {'price', 'currency', 'status'} & set(form.changed_data):  # status: may publish the price
            from .services import record_price_change
            record_price_change(obj)  # 8.6: price history is also recorded on edits in the admin
    inlines = [LocalListingImageInline, ListingPriceHistoryInline]
    raw_id_fields = ['owner', 'moderated_by']
    # 8.2: tens of thousands of items — search instead of a list
    autocomplete_fields = ['region', 'city', 'make_ref', 'model_ref']
    actions = [approve_listings, reject_with_reason, 'unblock', 'publish_to_telegram', 'republish_to_telegram',
               'remove_from_telegram']

    def get_queryset(self, request):
        from django.db.models import OuterRef, Subquery

        from telegram_bot.models import ChannelPost

        latest = ChannelPost.objects.filter(local_listing=OuterRef('pk')).order_by('-updated_at', '-pk')
        return super().get_queryset(request).annotate(_tg_status=Subquery(latest.values('status')[:1]))

    @admin.display(description='Telegram')
    def telegram_status(self, obj):
        return getattr(obj, '_tg_status', None) or '—'

    def has_moderate_permission(self, request):
        return _can_moderate(request)

    def object_actions(self, request, obj):
        pending = obj.status == LocalListing.Status.PENDING
        active = obj.status == LocalListing.Status.ACTIVE
        allowed = {
            'approve_listings': pending,
            'reject_with_reason': pending,
            'unblock': obj.status == LocalListing.Status.BLOCKED and obj.blocked_source != BlockedSource.USER_BAN,
            'publish_to_telegram': active,
            'republish_to_telegram': active,
            'remove_from_telegram': getattr(obj, '_tg_status', None) is not None,
        }
        return [name for name, fits in allowed.items() if fits]

    @admin.action(description='Розблокувати оголошення', permissions=['moderate'])
    def unblock(self, request, queryset):
        """A block by a report or a moderator only: the ads of a banned owner come back with the unban."""
        count = banned = own = 0
        for listing in queryset.filter(status=LocalListing.Status.BLOCKED).select_related('owner'):
            if listing.blocked_source == BlockedSource.USER_BAN or listing.owner.is_banned:
                banned += 1
            elif listing.owner_id == request.user.pk:  # it closes the complaints: nobody decides their own
                own += 1
            else:
                unblock_listing(listing, request.user, request=request)
                count += 1
        self.message_user(request, f'Розблоковано оголошень: {count}.', messages.SUCCESS)
        if banned:
            self.message_user(
                request, f'Власника заблоковано, спочатку розблокуйте користувача. Пропущено: {banned}.',
                messages.WARNING)
        if own:
            self.message_user(request, f'Власні оголошення розблоковує інший модератор: {own}.', messages.WARNING)

    def has_publish_permission(self, request):
        # A separate right (admins group), not «change listing»: moderators cannot post (5.2, 07-S1).
        return request.user.has_perm('telegram_bot.publish_channelpost')

    @admin.action(description='Опублікувати в Telegram-канал', permissions=['publish'])
    def publish_to_telegram(self, request, queryset):
        """5.3: only active ads are posted (others are recorded as skipped `not_active`)."""
        self._publish(request, queryset, force=False)

    @admin.action(description='Опублікувати в Telegram повторно', permissions=['publish'])
    def republish_to_telegram(self, request, queryset):
        """5.3b: the old post is deleted from the channel and the ad is published anew (active ads only)."""
        self._publish(request, queryset, force=True)

    @admin.action(description='Видалити з Telegram-каналу', permissions=['publish'])
    def remove_from_telegram(self, request, queryset):
        from telegram_bot.channel import REASON_REMOVED_BY_ADMIN, request_delete

        count = sum(len(request_delete(listing, REASON_REMOVED_BY_ADMIN)) for listing in queryset)
        self.message_user(request, f'Видалення з Telegram: постів у черзі {count}', messages.INFO)

    def _publish(self, request, queryset, force):
        from collections import Counter

        from telegram_bot.channel import request_publish

        results = Counter()
        for listing in queryset:
            post = request_publish(listing, force=force)
            if post is None:
                results['c2c_disabled'] += 1
                continue
            results[f'{post.status}' + (f' ({post.reason})' if post.reason else '')] += 1
        summary = ', '.join(f'{k}: {v}' for k, v in sorted(results.items()))
        self.message_user(request, f'Публікація в Telegram: {summary}', messages.INFO)

    fieldsets = (
        ('Оголошення', {
            'fields': (
                'owner', 'make_ref', 'model_ref', 'make', 'model', 'year', 'mileage_km', 'engine_cc',
                'fuel_type', 'transmission', 'body_type', 'doors', 'condition',
                'drive_type', 'color', 'customs_cleared', 'accident',
                'import_origin', 'vin', 'show_vin', 'plate_number', 'show_plate', 'auction_history_url',
                'engine_power_hp', 'was_taxi', 'owners_count', 'exchange', 'exchange_note',
                'price', 'currency', 'price_type',
                'region', 'city', 'description', 'contact_phone', 'seller_type', 'source_channel',
            ),
        }),
        ('Статус і модерація', {
            'fields': (
                'status', 'rejection_reason',
                'moderated_by', 'moderated_at',
            ),
            'description': 'Статус змінюється лише діями «Схвалити» / «Відхилити» (і блокуванням модератора).',
        }),
        ('Блокування', {
            'fields': ('blocked_reason', 'blocked_at', 'blocked_source', 'status_before_block'),
            'classes': ('collapse',),
        }),
        ('Продано', {
            'fields': ('sold_at', 'sold_channel', 'sold_where'),
            'classes': ('collapse',),
        }),
        ('Антиспам', {
            'fields': ('has_contact_in_text',),
            'classes': ('collapse',),
        }),
        ('Журнал статусів', {
            'fields': ('status_journal',),
            'classes': ('collapse',),
        }),
        ('Згода з правилами', {
            'fields': ('agreed_to_rules', 'agreed_to_rules_at', 'legal_confirmed', 'legal_confirmed_at'),
            'classes': ('collapse',),
        }),
        ('Термін дії і просування', {
            'fields': ('expires_at', 'expiry_warned', 'expiry_final_warned', 'free_renewals_used',
                       'promoted_until', 'bumped_at'),
            'classes': ('collapse',),
        }),
        ('Дати', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',),
        }),
    )

    # A moderator (not superuser) changes the status only via actions, not via the form: otherwise through the
    # form
    # the owner, status, moderation marks, phone and seller type could be rewritten.
    _MODERATOR_READONLY = [
        'owner', 'status', 'moderated_by', 'moderated_at', 'promoted_until',
        'expires_at', 'seller_type', 'contact_phone', 'source_channel',
    ]

    ATTRIBUTION_FIELDS = ('utm', 'referrer', 'entry_page_url')

    def _can_see_attribution(self, request):
        user = request.user
        # Only the permission: access can be revoked even from the admin role («Адміністратори» group gets it in the
        # migration).
        return bool(user.is_active and user.has_perm('users.view_attribution'))

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is not None and self._can_see_attribution(request):
            # Visit source at the time of submission (2.14): admin only, read only.
            fieldsets = (*fieldsets, ('Джерело візиту', {'fields': self.ATTRIBUTION_FIELDS, 'classes': ('collapse',)}))
        return fieldsets

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        field = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name in ('make', 'model'):
            field.required = False  # filled from make_ref / model_ref (8.1)
        return field

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        # 05-Q14: the status of an existing listing is not changed by the form (otherwise approve/reject and the
        # audit are bypassed);
        # on creation (staff seeding) the status choice stays.
        if obj is not None and 'status' not in fields:
            fields.append('status')
        if not request.user.is_superuser:
            fields += [f for f in self._MODERATOR_READONLY if f not in fields]
        if self._can_see_attribution(request):
            fields += [f for f in self.ATTRIBUTION_FIELDS if f not in fields]
        return fields

    @admin.display(description='Оголошення')
    def short_title(self, obj):
        return f'{obj.make} {obj.model} {obj.year}'


# ─── Moderation queue (pending only) ─────────────────────────────────────────

# Ads saved around LocalListing.save() have no pending_since.
_WAITING_SINCE = Coalesce('pending_since', 'created_at')
_ACCOUNT_AGE_DAYS = (7, 30)


def waiting_text(since) -> str:
    hours = int((timezone.now() - since).total_seconds() // 3600)
    if hours < 1:
        return 'менше години'
    days, hours = divmod(hours, 24)
    return f'{days} дн. {hours} год' if days else f'{hours} год'


class WaitingTimeFilter(admin.SimpleListFilter):
    title = 'Чекає в черзі'
    parameter_name = 'waiting'

    def lookups(self, request, model_admin):
        return [('1', 'понад добу'), ('3', 'понад 3 доби'), ('7', 'понад тиждень')]

    def queryset(self, request, queryset):
        if self.value() not in dict(self.lookup_choices):
            return queryset
        border = timezone.now() - timedelta(days=int(self.value()))
        return queryset.alias(_since=_WAITING_SINCE).filter(_since__lte=border)


class AccountAgeFilter(admin.SimpleListFilter):
    title = 'Вік акаунта власника'
    parameter_name = 'account_age'

    def lookups(self, request, model_admin):
        young, old = _ACCOUNT_AGE_DAYS
        return [('new', f'до {young} днів'), ('month', f'{young}-{old} днів'), ('old', f'понад {old} днів')]

    def queryset(self, request, queryset):
        young, old = (timezone.now() - timedelta(days=days) for days in _ACCOUNT_AGE_DAYS)
        ranges = {
            'new': {'owner__created_at__gt': young},
            'month': {'owner__created_at__lte': young, 'owner__created_at__gt': old},
            'old': {'owner__created_at__lte': old},
        }
        return queryset.filter(**ranges.get(self.value(), {}))

@admin.register(PendingLocalListingProxy)
class ModerationQueueAdmin(RegistryCheckMixin, SeenVersionMixin, admin.ModelAdmin):
    list_display = ['short_title', 'owner_email', 'region', 'price', 'currency', 'has_contact_in_text', 'waiting',
                    'paid_top', created]
    list_filter = [WaitingTimeFilter, 'seller_type', AccountAgeFilter, EnoughPhotosFilter, 'region', 'fuel_type',
                   'has_contact_in_text']
    change_list_template = 'admin/local_listings/pendinglocallistingproxy/change_list.html'
    search_fields = ['make', 'model', 'owner__email']
    readonly_fields = [
        'owner', 'make', 'model', 'year', 'mileage_km', 'engine_cc',
        'fuel_type', 'transmission', 'body_type', 'doors', 'condition',
        'price', 'currency', 'price_type', 'region', 'city',
        'description', 'contact_phone', 'seller_type',
        'drive_type', 'color', 'customs_cleared', 'accident', 'import_origin', 'vin', 'show_vin', 'plate_number',
        'show_plate', 'auction_history_url', 'engine_power_hp', 'was_taxi', 'owners_count', 'exchange', 'exchange_note',
        'agreed_to_rules', 'agreed_to_rules_at',
        'has_contact_in_text',
        'created_at', 'updated_at', 'status_journal',
    ]
    actions = [approve_listings, reject_with_reason]
    inlines = [LocalListingImageInline]
    status_journal = LocalListingAdmin.status_journal

    fieldsets = (
        ('Оголошення', {
            'fields': (
                'owner', 'make', 'model', 'year', 'mileage_km', 'engine_cc',
                'fuel_type', 'transmission', 'body_type', 'doors', 'condition',
                'drive_type', 'color', 'customs_cleared', 'accident',
                'import_origin', 'vin', 'show_vin', 'plate_number', 'show_plate', 'auction_history_url',
                'engine_power_hp', 'was_taxi', 'owners_count', 'exchange', 'exchange_note',
                'price', 'currency', 'price_type',
                'region', 'city', 'description', 'contact_phone', 'seller_type',
            ),
        }),
        ('Антиспам', {'fields': ('has_contact_in_text',)}),
        ('Дата подачі', {'fields': ('created_at',)}),
        ('Журнал статусів', {'fields': ('status_journal',), 'classes': ('collapse',)}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            status=LocalListing.Status.PENDING
        ).select_related('owner', 'region', 'city')

    def get_ordering(self, request):
        # Paid TOP keeps running while an edited ad waits (only an active ad can buy it), so it is checked first.
        # Then the longest waiting. get_ordering, because the changelist would order by the model's -created_at.
        paid_first = Case(When(promoted_until__gt=Now(), then=Value(0)), default=Value(1))
        return [paid_first.asc(), _WAITING_SINCE.asc(), 'pk']

    def changelist_view(self, request, extra_context=None):
        # The whole queue, whatever the filters: the line must not look better than things are.
        queue = self.get_queryset(request).aggregate(total=Count('pk'), oldest=Min(_WAITING_SINCE))
        summary = f'Чекають на перевірку: {queue["total"]}.'
        if queue['oldest']:
            summary += f' Найдовше чекає: {waiting_text(queue["oldest"])}.'
        return super().changelist_view(request, {**(extra_context or {}), 'queue_summary': summary})

    @admin.display(description='Чекає', ordering=_WAITING_SINCE)
    def waiting(self, obj):
        return waiting_text(obj.pending_since or obj.created_at)

    @admin.display(description='ТОП оплачено', boolean=True, ordering='promoted_until')
    def paid_top(self, obj):
        return obj.promoted_until is not None and obj.promoted_until > timezone.now()

    # 9.3: hints are for moderators only; the «view» permission of the queue alone does not show them.
    def get_list_display(self, request):
        fields = super().get_list_display(request)
        return [*fields, 'hints'] if _can_moderate(request) else fields

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return [*fields, 'hints'] if _can_moderate(request) else fields

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if _can_moderate(request):
            fieldsets = (('Підказки модератору', {'fields': ('hints',)}), *fieldsets)
        return fieldsets

    def get_changelist_instance(self, request):
        changelist = super().get_changelist_instance(request)
        if _can_moderate(request):
            # One pass for the whole page instead of queries per row.
            found = collect_hints(changelist.result_list)
            for obj in changelist.result_list:
                obj.moderation_hints = found[obj.pk]
        return changelist

    @admin.display(description='Підказки')
    def hints(self, obj):
        found = getattr(obj, 'moderation_hints', None)
        if found is None:  # the change page
            found = collect_hints([obj])[obj.pk]
        return format_html_join('', '<div>{}</div>', ((text,) for text in found)) or '—'

    def has_add_permission(self, request):
        return False

    @admin.display(description='Оголошення')
    def short_title(self, obj):
        return f'{obj.make} {obj.model} {obj.year}'

    @admin.display(description='Власник')
    def owner_email(self, obj):
        return obj.owner.email


class AdminRoleOnlyMixin:
    """Moderation rules are changed by a superuser or the admin role, not by every moderator."""

    @staticmethod
    def _allowed(request) -> bool:
        user = request.user
        return bool(user.is_active and (user.is_superuser or getattr(user, 'is_admin_role', False)))

    def has_module_permission(self, request):
        return self._allowed(request)

    def has_view_permission(self, request, obj=None):
        return self._allowed(request)

    def has_change_permission(self, request, obj=None):
        return self._allowed(request)

    def has_add_permission(self, request):
        return self._allowed(request)

    def has_delete_permission(self, request, obj=None):
        return self._allowed(request)


@admin.register(RejectionTemplate)
class RejectionTemplateAdmin(AdminRoleOnlyMixin, admin.ModelAdmin):
    list_display = ['title', 'text', 'sort_order', 'is_active']
    list_editable = ['sort_order', 'is_active']


class SingletonSettingsAdmin(AdminRoleOnlyMixin, admin.ModelAdmin):
    """One row (pk=1), opened straight from the menu."""

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        if not self._allowed(request):
            raise PermissionDenied
        obj = self.model.load()
        return redirect(reverse(f'admin:local_listings_{self.model._meta.model_name}_change', args=[obj.pk]))


@admin.register(ModerationHintSettings)
class ModerationHintSettingsAdmin(SingletonSettingsAdmin):
    """9.3: whoever knows the thresholds can stay under them."""


@admin.register(ModerationThresholds)
class ModerationThresholdsAdmin(SingletonSettingsAdmin):
    """9.4: these switch automatic actions on, so every change is in the audit log."""

    def save_model(self, request, obj, form, change):
        from audit.models import AuditAction
        from audit.services import log_action

        before = ModerationThresholds.objects.filter(pk=obj.pk).values(*form.changed_data).first()
        super().save_model(request, obj, form, change)
        if form.changed_data:
            log_action(
                request.user, AuditAction.SETTINGS_CHANGE, obj, request=request,
                before=before, after={name: form.cleaned_data[name] for name in form.changed_data},
            )


# ─── Phone views (4.5a, 05-S6) ───────────────────────────────────────────────

@admin.register(ContactView)
class ContactViewAdmin(admin.ModelAdmin):
    """Log of phone views: read only, only a moderator (moderate_locallisting permission) or superuser.

    No phone number, user agent or IP is here; for a guest only the IP hash. The filter by user/listing comes
    from the notification link (?user__id__exact=…) or a search for «=id».
    """
    list_display = ['created_at', 'who', 'listing', 'views_per_day']
    list_filter = [('created_at', admin.DateFieldListFilter), 'is_guest']
    search_fields = ['=user__id', '=listing__id', 'ip_hash']
    list_select_related = ['user', 'listing']
    date_hierarchy = 'created_at'
    list_per_page = 100

    def get_queryset(self, request):
        from datetime import timedelta

        from django.db.models import Count, OuterRef, Subquery
        from django.utils import timezone

        since = timezone.now() - timedelta(days=1)
        per_user = (
            ContactView.objects.filter(user=OuterRef('user'), created_at__gte=since)
            .order_by().values('user').annotate(n=Count('pk')).values('n')
        )
        per_guest = (
            ContactView.objects.filter(is_guest=True, ip_hash=OuterRef('ip_hash'), created_at__gte=since)
            .order_by().values('ip_hash').annotate(n=Count('pk')).values('n')
        )
        return super().get_queryset(request).annotate(
            _per_user=Subquery(per_user[:1]), _per_guest=Subquery(per_guest[:1]),
        )

    @admin.display(description='Хто')
    def who(self, obj):
        if obj.is_guest:
            return f'Гість (хеш {obj.ip_hash[:8]}…)'
        return obj.user or '—'

    @admin.display(description='Переглядів за добу')
    def views_per_day(self, obj):
        return (obj._per_guest if obj.is_guest else obj._per_user) or 0

    def _allowed(self, request):
        user = request.user
        return user.is_active and (user.is_superuser or user.has_perm('local_listings.moderate_locallisting'))

    def has_module_permission(self, request):
        return self._allowed(request)

    def has_view_permission(self, request, obj=None):
        return self._allowed(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AuctionHost)
class AuctionHostAdmin(admin.ModelAdmin):
    list_display = ['domain']
    search_fields = ['domain']


@admin.register(ListingDailyStat)
class ListingDailyStatAdmin(admin.ModelAdmin):
    """8.8: read only; totals of the rows on the page."""
    list_display = ['date', 'listing', 'views', 'phone_reveals', 'favorites_added', 'dialogs']
    list_filter = [('date', admin.DateFieldListFilter)]
    list_select_related = ['listing']
    search_fields = ['=listing__id']
    date_hierarchy = 'date'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        changelist = getattr(response, 'context_data', {}).get('cl')
        if changelist is not None:
            rows = list(changelist.result_list)
            response.context_data['totals'] = {
                field: sum(getattr(row, field) for row in rows) for field in EVENT_FIELDS.values()
            }
        return response


# ─── Dealer pages (9.21): moderated like master profiles ─────────────────────

_DEALER_SEEN_KEY = 'dealer_page_seen:{}'
_DEALER_REVIEW_REQUIRED = 'Відкрийте сторінку і перегляньте її: вміст ще не переглянуто або він змінився.'


def _apply_to_dealer_pages(modeladmin, request, queryset, operation, done: str, *, needs_review=False):
    """Run the operation on locked rows. ``needs_review``: only on the version this moderator has opened."""
    count = 0
    for pk in list(queryset.values_list('pk', flat=True)):
        try:
            with transaction.atomic():
                # The account before the page, the order of the dealer's cabinet and of the account erasure.
                lock_users(*DealerPage.objects.filter(pk=pk).values_list('user_id', flat=True))
                page = DealerPage.objects.select_for_update().filter(pk=pk).first()
                if page is None:  # erased with the account while we waited
                    continue
                if needs_review and request.session.get(_DEALER_SEEN_KEY.format(pk)) != page.content_revision:
                    raise dealer_pages.TransitionError(_DEALER_REVIEW_REQUIRED)
                operation(page)
        except dealer_pages.TransitionError as error:
            modeladmin.message_user(request, f'#{pk}: {error.messages[0]}', messages.WARNING)
            continue
        modeladmin.log_change(request, page, done)
        count += 1
    modeladmin.message_user(request, f'{done}: {count}.', messages.SUCCESS)


def _apply_to_dealer_pages_with_reason(modeladmin, request, queryset, operation, *, title, done):
    reason, response = ask_reason(
        modeladmin, request, queryset, title=title, prompt='Вкажіть причину (її побачить дилер)',
        required_error='Вкажіть причину.')
    if response is not None:
        return response
    _apply_to_dealer_pages(modeladmin, request, queryset, lambda page: operation(page, reason), done)
    return None


@admin.action(permissions=['moderate'], description='Опублікувати')
def publish_dealer_pages(modeladmin, request, queryset):
    _apply_to_dealer_pages(
        modeladmin, request, queryset, dealer_pages.publish, 'Опубліковано', needs_review=True)


@has_own_page
@admin.action(permissions=['moderate'], description='Відхилити (з причиною)')
def reject_dealer_pages(modeladmin, request, queryset):
    return _apply_to_dealer_pages_with_reason(
        modeladmin, request, queryset, dealer_pages.reject, title='Відхилення сторінки', done='Відхилено')


@has_own_page
@admin.action(permissions=['moderate'], description='Заблокувати (з причиною)')
def block_dealer_pages(modeladmin, request, queryset):
    return _apply_to_dealer_pages_with_reason(
        modeladmin, request, queryset, dealer_pages.block, title='Блокування сторінки', done='Заблоковано')


@admin.action(permissions=['moderate'], description='Розблокувати (повернути в чернетку)')
def unblock_dealer_pages(modeladmin, request, queryset):
    _apply_to_dealer_pages(modeladmin, request, queryset, dealer_pages.unblock, 'Розблоковано')


@admin.register(DealerPage)
class DealerPageAdmin(admin.ModelAdmin):
    """Content belongs to the dealer and state to the actions, so the form is read only."""
    list_display = ['pk', 'name', 'city', 'status', 'submitted_at']
    list_filter = ['status']
    search_fields = ['name', 'slug', 'user__email']
    list_select_related = ['city__region']
    fields = [
        'user', 'slug', 'name', 'description', 'city', 'address', 'working_hours', 'logo_preview', 'status',
        'moderation_comment', 'submitted_at', 'created_at', 'updated_at',
    ]
    readonly_fields = fields
    actions = [publish_dealer_pages, reject_dealer_pages, block_dealer_pages, unblock_dealer_pages]

    @admin.display(description='Логотип')
    def logo_preview(self, obj):
        if not obj.logo:
            return '—'
        return format_html('<img src="{}" alt="" height="120">', obj.logo.url)

    def change_view(self, request, object_id, form_url='', extra_context=None):
        # Read before rendering: an edit in between makes the stored version older, so the action refuses.
        page = self.get_object(request, object_id)
        response = super().change_view(request, object_id, form_url, extra_context)
        if page is not None and response.status_code == 200:
            request.session[_DEALER_SEEN_KEY.format(page.pk)] = page.content_revision
        return response

    # Moderators have the right of the ads queue, no model permission of their own for this table.
    def has_module_permission(self, request):
        return _can_moderate(request)

    def has_view_permission(self, request, obj=None):
        return _can_moderate(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_moderate_permission(self, request):
        return _can_moderate(request)

    def object_actions(self, request, obj):
        status = obj.status
        allowed = {
            'publish_dealer_pages': status == DealerPageStatus.MODERATION,
            'reject_dealer_pages': status in (DealerPageStatus.MODERATION, DealerPageStatus.PUBLISHED),
            'block_dealer_pages': status != DealerPageStatus.BLOCKED,
            'unblock_dealer_pages': status == DealerPageStatus.BLOCKED,
        }
        return [name for name, fits in allowed.items() if fits]


@admin.register(DealerContactView)
class DealerContactViewAdmin(admin.ModelAdmin):
    """Read-only log of phone reveals; the link in the anomaly notice opens it filtered by user."""
    list_display = ['created_at', 'user', 'page']
    list_filter = [('created_at', admin.DateFieldListFilter)]
    search_fields = ['=user__id', '=page__id']
    list_select_related = ['user', 'page']

    def has_module_permission(self, request):
        return _can_moderate(request)

    def has_view_permission(self, request, obj=None):
        return _can_moderate(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
