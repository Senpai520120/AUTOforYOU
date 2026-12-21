from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse

from .models import (
    City,
    ContactView,
    ListingPriceHistory,
    LocalListing,
    LocalListingImage,
    PendingLocalListingProxy,
    PromotionTariff,
    Region,
    SoldWhereOption,
)
from .services import ListingNotReadyError, approve_listing, min_photos, reject_listing

# ─── Тарифи просування ────────────────────────────────────────────────────────

AUDITED_TARIFF_FIELDS = ('price', 'active', 'is_confirmed')


def _tariff_snapshot(tariff) -> dict:
    return {'code': tariff.code, 'price': str(tariff.price), 'active': tariff.active,
            'is_confirmed': tariff.is_confirmed}


@admin.register(PromotionTariff)
class PromotionTariffAdmin(admin.ModelAdmin):
    list_display = ['code', 'name', 'type', 'price', 'currency', 'duration_days', 'active', 'is_confirmed']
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
            before = {f: (str(form.initial[f]) if f == 'price' else form.initial[f])
                      for f in AUDITED_TARIFF_FIELDS if f in form.initial}
            before['code'] = obj.code
        if change and 'price' in form.changed_data and 'is_confirmed' not in form.changed_data:
            obj.is_confirmed = False  # a new price is a demo price again until the owner confirms it
        with transaction.atomic():
            super().save_model(request, obj, form, change)
            if before is not None:
                log_action(request.user, AuditAction.SETTINGS_CHANGE, obj, reason='promotion tariff changed',
                           before=before, after=_tariff_snapshot(obj), request=request)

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


@admin.register(SoldWhereOption)
class SoldWhereOptionAdmin(admin.ModelAdmin):
    """Варіанти опитування «Де продали?»: додавати, перейменовувати, вимикати; використаний варіант не видаляється."""
    list_display = ['title', 'code', 'sort_order', 'is_active']
    list_editable = ['sort_order', 'is_active']
    ordering = ['sort_order', 'pk']


# ─── Регіони / Міста ──────────────────────────────────────────────────────────

@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug', 'katottg', 'is_active']
    list_filter = ['is_active']
    prepopulated_fields = {'slug': ('name',)}
    search_fields = ['name', 'katottg']

    def get_readonly_fields(self, request, obj=None):
        # 8.2: код КАТОТТГ после импорта меняет только import_katottg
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


# ─── Дії модерації ────────────────────────────────────────────────────────────

def _can_moderate(request):
    return request.user.has_perm('local_listings.moderate_locallisting')


def approve_listings(modeladmin, request, queryset):
    """Масово одобрити вибрані оголошення (тільки pending)."""
    if not _can_moderate(request):
        modeladmin.message_user(request, 'Немає права модерувати оголошення.', messages.ERROR)
        return
    count = 0
    for listing in queryset.filter(status=LocalListing.Status.PENDING):
        try:
            approve_listing(listing, request.user, request=request)
        except ListingNotReadyError as exc:  # 8.4: мало фото - статус не меняется
            modeladmin.message_user(request, f'#{listing.pk}: {exc}', messages.ERROR)
            continue
        count += 1
    modeladmin.message_user(request, f'Опубліковано оголошень: {count}.', messages.SUCCESS)


approve_listings.short_description = 'Одобрити (→ active)'


def reject_with_reason(modeladmin, request, queryset):
    """Відхилити вибрані оголошення з вказанням причини — проміжна форма."""
    if not _can_moderate(request):
        modeladmin.message_user(request, 'Немає права модерувати оголошення.', messages.ERROR)
        return None
    if 'confirm' in request.POST:
        reason = request.POST.get('reason', '').strip() or 'Не відповідає правилам розміщення.'
        count = 0
        for listing in queryset.filter(status=LocalListing.Status.PENDING):
            reject_listing(listing, request.user, reason, request=request)
            count += 1
        modeladmin.message_user(request, f'Відхилено оголошень: {count}.', messages.WARNING)
        return HttpResponseRedirect(request.get_full_path())

    return TemplateResponse(
        request,
        'admin/local_listings/reject_reason.html',
        {
            'queryset': queryset,
            'action_checkbox_name': helpers.ACTION_CHECKBOX_NAME,
            'title': 'Відхилити оголошення — вказати причину',
            'opts': modeladmin.model._meta,
        },
    )


reject_with_reason.short_description = 'Відхилити (з причиною)'


# ─── Список оголошень (усі) ───────────────────────────────────────────────────

class EnoughPhotosFilter(admin.SimpleListFilter):
    """8.4: «Достатньо фото» - число фото против LOCAL_LISTING_MIN_PHOTOS."""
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
    """8.6: история цены - только чтение."""
    model = ListingPriceHistory
    extra = 0
    fields = ['price', 'currency', 'changed_at']
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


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
class LocalListingAdmin(admin.ModelAdmin):
    list_display = [
        'short_title', 'owner', 'status', 'region', 'city',
        'seller_type', 'agreed_to_rules', 'has_contact_in_text', 'moderated_by', 'telegram_status', 'created_at',
    ]
    list_filter = ['status', EnoughPhotosFilter, 'fuel_type', 'body_type', 'transmission', 'seller_type', 'region',
                   'has_contact_in_text']
    search_fields = ['make', 'model', 'owner__email', 'contact_phone', 'source_channel']
    list_select_related = ['owner', 'region', 'city', 'moderated_by']
    show_full_result_count = False  # skip the extra COUNT(*) over the whole table on the changelist
    readonly_fields = ['created_at', 'updated_at', 'moderated_at', 'agreed_to_rules_at', 'legal_confirmed', 'legal_confirmed_at',
                       'expiry_warned', 'expiry_final_warned', 'free_renewals_used', 'bumped_at',
                       'seller_type',  # 8.6: тип продавца определяет сервер
                       'blocked_reason', 'blocked_at', 'blocked_source', 'status_before_block', 'sold_at']

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change or {'price', 'currency'} & set(form.changed_data):
            from .services import record_price_change
            record_price_change(obj)  # 8.6: история цены и при правке в админке
    inlines = [LocalListingImageInline, ListingPriceHistoryInline]
    raw_id_fields = ['owner', 'moderated_by']
    # 8.2: десятки тысяч пунктов - поиск вместо списка
    autocomplete_fields = ['region', 'city']
    actions = [approve_listings, reject_with_reason, 'publish_to_telegram', 'republish_to_telegram',
               'remove_from_telegram']

    def get_queryset(self, request):
        from django.db.models import OuterRef, Subquery

        from telegram_bot.models import ChannelPost

        latest = ChannelPost.objects.filter(local_listing=OuterRef('pk')).order_by('-updated_at', '-pk')
        return super().get_queryset(request).annotate(_tg_status=Subquery(latest.values('status')[:1]))

    @admin.display(description='Telegram')
    def telegram_status(self, obj):
        return getattr(obj, '_tg_status', None) or '—'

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
                'owner', 'make', 'model', 'year', 'mileage_km', 'engine_cc',
                'fuel_type', 'transmission', 'body_type', 'condition',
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

    # Модератор (не superuser) змінює статус лише actions, а не формою: інакше через форму
    # можна переписати власника, статус, відмітки модерації, телефон і тип продавця.
    _MODERATOR_READONLY = [
        'owner', 'status', 'moderated_by', 'moderated_at', 'promoted_until',
        'expires_at', 'seller_type', 'contact_phone', 'source_channel',
    ]

    ATTRIBUTION_FIELDS = ('utm', 'referrer', 'entry_page_url')

    def _can_see_attribution(self, request):
        user = request.user
        # Только право: доступ можно отозвать и у admin-роли (группа «Адміністратори» получает его в миграции).
        return bool(user.is_active and user.has_perm('users.view_attribution'))

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is not None and self._can_see_attribution(request):
            # Источник визита на момент подачи (2.14): только admin, только чтение.
            fieldsets = (*fieldsets, ('Джерело візиту', {'fields': self.ATTRIBUTION_FIELDS, 'classes': ('collapse',)}))
        return fieldsets

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        # 05-Q14: статус существующего объявления формой не меняется (иначе обход approve/reject и аудита);
        # при создании (засев staff) выбор статуса остаётся.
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


# ─── Черга модерації (тільки pending) ────────────────────────────────────────

@admin.register(PendingLocalListingProxy)
class ModerationQueueAdmin(admin.ModelAdmin):
    list_display = ['short_title', 'owner_email', 'region', 'price', 'currency', 'has_contact_in_text', 'created_at']
    list_filter = [EnoughPhotosFilter, 'region', 'fuel_type', 'has_contact_in_text']
    search_fields = ['make', 'model', 'owner__email']
    readonly_fields = [
        'owner', 'make', 'model', 'year', 'mileage_km', 'engine_cc',
        'fuel_type', 'transmission', 'body_type', 'condition',
        'price', 'currency', 'price_type', 'region', 'city',
        'description', 'contact_phone', 'seller_type',
        'agreed_to_rules', 'agreed_to_rules_at',
        'has_contact_in_text',
        'created_at', 'updated_at',
    ]
    actions = [approve_listings, reject_with_reason]
    inlines = [LocalListingImageInline]

    fieldsets = (
        ('Оголошення', {
            'fields': (
                'owner', 'make', 'model', 'year', 'mileage_km', 'engine_cc',
                'fuel_type', 'transmission', 'body_type', 'condition',
                'price', 'currency', 'price_type',
                'region', 'city', 'description', 'contact_phone', 'seller_type',
            ),
        }),
        ('Антиспам', {'fields': ('has_contact_in_text',)}),
        ('Дата подачі', {'fields': ('created_at',)}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            status=LocalListing.Status.PENDING
        ).select_related('owner', 'region', 'city').order_by('created_at')

    def has_add_permission(self, request):
        return False

    @admin.display(description='Оголошення')
    def short_title(self, obj):
        return f'{obj.make} {obj.model} {obj.year}'

    @admin.display(description='Власник')
    def owner_email(self, obj):
        return obj.owner.email


# ─── Перегляди телефонів (4.5a, 05-S6) ────────────────────────────────────────

@admin.register(ContactView)
class ContactViewAdmin(admin.ModelAdmin):
    """Журнал показів телефону: лише читання, лише модератор (право moderate_locallisting) або superuser.

    Номера, user-agent і IP тут немає; у гостя - тільки хеш IP. Фільтр за користувачем/оголошенням -
    з посилання сповіщення (?user__id__exact=…) або пошуком «=id».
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
