
from django.contrib import admin, messages
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from audit.models import AuditAction
from audit.services import log_action
from core.admin_actions import has_own_page
from local_listings.admin import waiting_text
from local_listings.phone import verified_phone
from reports.services import close_open_request_reports
from users.admin import ask_reason

from . import feed, workflow
from .models import (
    Booking,
    OpenRequest,
    OpenRequestPhoto,
    ProContactView,
    ProPhoto,
    ProProfile,
    ProReview,
    ProStatus,
    RequestOffer,
    ServiceCategory,
    ServiceRequest,
    WorkCard,
)

MODERATE = 'services.moderate_proprofile'
REASON_REQUIRED = 'Вкажіть причину.'
REVIEW_REQUIRED = 'Відкрийте профіль і перегляньте його: вміст ще не переглянуто або він змінився.'


@admin.register(ServiceCategory)
class ServiceCategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug', 'order', 'is_active']
    list_editable = ['order', 'is_active']
    prepopulated_fields = {'slug': ('name',)}


class _ReadOnlyInline(admin.TabularInline):
    extra = 0
    can_delete = False

    # The default asks for a model permission the group «Модератори» does not have: a moderator
    # would approve what he has not seen.
    def has_view_permission(self, request, obj=None):
        return request.user.has_perm(MODERATE)

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class ProPhotoInline(_ReadOnlyInline):
    model = ProPhoto
    fields = ['image', 'caption']

    def has_delete_permission(self, request, obj=None):
        return request.user.has_perm(MODERATE)

    can_delete = True


class WorkCardInline(_ReadOnlyInline):
    model = WorkCard
    fields = ['pictures', 'text', 'price_uah']
    readonly_fields = fields
    can_delete = True

    @admin.display(description='До / після')
    def pictures(self, obj):
        return format_html_join(
            ' ', '<a href="{0}" target="_blank"><img src="{1}" alt="" height="80"></a>',
            ((obj.before.url, obj.before_thumbnail.url), (obj.after.url, obj.after_thumbnail.url)))

    def has_delete_permission(self, request, obj=None):
        return request.user.has_perm(MODERATE)


def _seen_key(pk) -> str:
    return f'pro_profile_seen:{pk}'


def _apply(modeladmin, request, queryset, operation, done: str, *, needs_review=False):
    """Run the operation on locked rows. ``needs_review``: only on the version this moderator has opened."""
    count = 0
    for pk in list(queryset.values_list('pk', flat=True)):
        try:
            with transaction.atomic():
                profile = ProProfile.objects.select_for_update().get(pk=pk)
                if needs_review and request.session.get(_seen_key(pk)) != profile.content_revision:
                    raise workflow.TransitionError(REVIEW_REQUIRED)
                operation(profile)
        except workflow.TransitionError as error:
            modeladmin.message_user(request, f'#{pk}: {error.messages[0]}', messages.WARNING)
            continue
        modeladmin.log_change(request, profile, done)
        count += 1
    modeladmin.message_user(request, f'{done}: {count}.', messages.SUCCESS)


def _apply_with_reason(modeladmin, request, queryset, operation, *, title, done):
    reason, response = ask_reason(
        modeladmin, request, queryset, title=title, prompt='Вкажіть причину (її побачить майстер)',
        required_error=REASON_REQUIRED,
    )
    if response is not None:
        return response
    _apply(modeladmin, request, queryset, lambda profile: operation(profile, reason), done)
    return None


@admin.action(permissions=['moderate'], description='Опублікувати')
def publish(modeladmin, request, queryset):
    _apply(modeladmin, request, queryset, workflow.publish_profile, 'Опубліковано', needs_review=True)


@has_own_page
@admin.action(permissions=['moderate'], description='Відхилити (з причиною)')
def reject(modeladmin, request, queryset):
    return _apply_with_reason(
        modeladmin, request, queryset, workflow.reject_profile, title='Відхилення профілю', done='Відхилено')


@has_own_page
@admin.action(permissions=['moderate'], description='Заблокувати (з причиною)')
def block(modeladmin, request, queryset):
    return _apply_with_reason(
        modeladmin, request, queryset, workflow.block_profile, title='Блокування профілю', done='Заблоковано')


@admin.action(permissions=['moderate'], description='Розблокувати (повернути в чернетку)')
def unblock(modeladmin, request, queryset):
    _apply(modeladmin, request, queryset, workflow.unblock_profile, 'Розблоковано')


@admin.action(permissions=['moderate'], description='Позначити перевіреним')
def mark_verified(modeladmin, request, queryset):
    _apply(modeladmin, request, queryset,
           lambda profile: workflow.verify_profile(profile, request.user), 'Позначено перевіреним',
           needs_review=True)


@admin.action(permissions=['moderate'], description='Зняти позначку «перевірений»')
def unmark_verified(modeladmin, request, queryset):
    _apply(modeladmin, request, queryset, workflow.clear_verification, 'Позначку знято')


@admin.register(ProProfile)
class ProProfileAdmin(admin.ModelAdmin):
    """Content belongs to the master and state to the actions below, so the form is read only."""
    list_display = [
        'pk', 'display_name', 'specialities', 'kind', 'city', 'phone_state', 'status', 'waiting', 'is_verified']
    list_filter = ['status', 'services__category', 'is_verified', 'kind']
    search_fields = ['display_name', 'user__email', 'phone', 'services__category__name']
    list_select_related = ['city__region', 'user']  # a city is shown with its region
    inlines = [ProPhotoInline, WorkCardInline]
    actions = [publish, reject, block, unblock, mark_verified, unmark_verified]
    fieldsets = (
        ('На яку роль подається', {
            'fields': ('specialities_with_prices', 'kind', 'display_name', 'city', 'works_on_site'),
        }),
        ('Контакти', {'fields': ('user_link', 'phone', 'phone_state', 'region', 'address', 'schedule')}),
        ('Про себе', {'fields': ('description',)}),
        ('Модерація', {
            'fields': (
                'status', 'moderation_comment', 'submitted_at', 'is_verified', 'verified_at', 'verified_by',
                'content_revision',
            ),
        }),
        ('Статистика', {
            'fields': (
                'rating_avg', 'rating_count', 'jobs_done_count', 'last_job_done_at', 'notify_open_requests',
                'feed_seen_at', 'created', 'updated',
            ),
        }),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('services__category')

    def get_readonly_fields(self, request, obj=None):
        return [field for _, options in self.fieldsets for field in options['fields']]

    @admin.display(description='Ким працює')
    def specialities(self, obj):
        return ', '.join(service.category.name for service in obj.services.all()) or '—'

    @admin.display(description='Спеціальності')
    def specialities_with_prices(self, obj):
        return format_html_join('', '<p>{} — {}</p>', (
            (service.category.name,
             f'ціна від {service.price_from} {service.get_currency_display()}'
             if service.price_from is not None else 'ціну не вказано')
            for service in obj.services.all()
        )) or '—'

    @admin.display(description='Користувач')
    def user_link(self, obj):
        return format_html('<a href="{}">{}</a>', reverse('admin:users_customuser_change', args=[obj.user_id]),
                           obj.user)

    @admin.display(description='Підтвердження телефону')
    def phone_state(self, obj):
        # Without it the jobs of the master are not counted (workflow._count_job).
        return 'Телефон підтверджено' if verified_phone(obj.user) else 'Телефон не підтверджено'

    # The model gives these dates no name of their own.
    @admin.display(description='Створено')
    def created(self, obj):
        return obj.created_at

    @admin.display(description='Оновлено')
    def updated(self, obj):
        return obj.updated_at

    @admin.display(description='Чекає', ordering='submitted_at')
    def waiting(self, obj):
        if obj.status != ProStatus.MODERATION or obj.submitted_at is None:
            return '—'
        return waiting_text(obj.submitted_at)

    def object_actions(self, request, obj):
        allowed = {
            'publish': obj.status == ProStatus.MODERATION,
            'reject': obj.status in (ProStatus.MODERATION, ProStatus.PUBLISHED),
            'block': obj.status != ProStatus.BLOCKED,
            'unblock': obj.status == ProStatus.BLOCKED,
            'mark_verified': not obj.is_verified and obj.status != ProStatus.BLOCKED,
            'unmark_verified': obj.is_verified,
        }
        return [name for name, fits in allowed.items() if fits]

    def change_view(self, request, object_id, form_url='', extra_context=None):
        # Read before rendering: an edit in between makes the stored version older, so the action refuses.
        profile = self.get_object(request, object_id)
        response = super().change_view(request, object_id, form_url, extra_context)
        if profile is not None and response.status_code == 200:
            request.session[_seen_key(profile.pk)] = profile.content_revision
        return response

    def has_add_permission(self, request):
        return False

    def has_moderate_permission(self, request):
        return request.user.has_perm(MODERATE)


@admin.register(ProContactView)
class ProContactViewAdmin(admin.ModelAdmin):
    """Read-only log of phone reveals; the link in the anomaly notice opens it filtered by user."""
    list_display = ['created_at', 'user', 'profile']
    list_filter = [('created_at', admin.DateFieldListFilter)]
    search_fields = ['=user__id', '=profile__id']
    list_select_related = ['user', 'profile']

    def has_module_permission(self, request):
        return request.user.has_perm(MODERATE)

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm(MODERATE)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@has_own_page
@admin.action(permissions=['moderate'], description='Скасувати хибне підтвердження роботи (з причиною)')
def void_confirmations(modeladmin, request, queryset):
    reason, response = ask_reason(
        modeladmin, request, queryset, title='Скасування підтвердження', prompt='Вкажіть причину',
        required_error=REASON_REQUIRED,
    )
    if response is not None:
        return response
    count = 0
    for pk in list(queryset.values_list('pk', flat=True)):
        try:
            with transaction.atomic():
                service_request = workflow.void_confirmation(pk)
                log_action(request.user, AuditAction.JOB_CONFIRMATION_VOID, service_request, reason=reason,
                           request=request)
        except workflow.TransitionError as error:
            modeladmin.message_user(request, f'#{pk}: {error.messages[0]}', messages.WARNING)
            continue
        count += 1
    modeladmin.message_user(request, f'Скасовано: {count}.', messages.SUCCESS)
    return None


@admin.register(ServiceRequest)
class ServiceRequestAdmin(admin.ModelAdmin):
    list_display = ['pk', 'master', 'category', 'status', 'client_outcome', 'job_counted', 'created_at']
    list_filter = ['status', 'client_outcome', 'job_counted', 'category']
    search_fields = ['=pk', '=author__id', 'master__display_name']
    list_select_related = ['master', 'category']
    actions = [void_confirmations]

    def object_actions(self, request, obj):
        return ['void_confirmations'] if obj.job_counted else []

    def has_moderate_permission(self, request):
        return request.user.has_perm(MODERATE)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(ProReview)
class ProReviewAdmin(admin.ModelAdmin):
    """A moderator may only hide or restore a review; its words are never edited."""
    list_display = ['pk', 'request', 'quality', 'politeness', 'punctuality', 'is_published', 'created_at']
    list_filter = ['is_published']
    search_fields = ['text', 'request__master__display_name']
    fields = ['request', 'quality', 'politeness', 'punctuality', 'text', 'reply', 'is_published', 'created_at']
    readonly_fields = [f for f in fields if f != 'is_published']

    def has_add_permission(self, request):
        return False


class NoAnswersFilter(admin.SimpleListFilter):
    title = 'Відгуки'
    parameter_name = 'unanswered'

    def lookups(self, request, model_admin):
        return [('day', 'Немає відгуків понад 24 години')]

    def queryset(self, request, queryset):
        if self.value() != 'day':
            return queryset
        return queryset.filter(offers_count=0, created_at__lte=timezone.now() - feed.NO_OFFERS_AFTER)


class RequestOfferInline(_ReadOnlyInline):
    """The price is between the master and the client; a moderator reads only the text."""
    model = RequestOffer
    fields = ['master', 'text', 'status', 'created_at']
    readonly_fields = fields


class OpenRequestPhotoInline(_ReadOnlyInline):
    """Private files: shown through the checked address, never by their storage path."""
    model = OpenRequestPhoto
    fields = ['preview', 'created_at']
    readonly_fields = fields

    @admin.display(description='Фото')
    def preview(self, obj):
        return format_html(
            '<a href="{0}" target="_blank"><img src="{0}?thumb=1" alt="Фото" height="80"></a>',
            reverse('service-open-request-photo', args=[obj.pk]))


@has_own_page
@admin.action(permissions=['moderate'], description='Приховати зі стрічки (з причиною)')
def hide_open_requests(modeladmin, request, queryset):
    reason, response = ask_reason(
        modeladmin, request, queryset, title='Приховування заявки', prompt='Вкажіть причину',
        required_error=REASON_REQUIRED,
    )
    if response is not None:
        return response
    count = 0
    for pk in list(queryset.values_list('pk', flat=True)):
        with transaction.atomic():
            count += feed.hide(pk, request.user, reason, http_request=request)
            close_open_request_reports(pk, request.user, request=request)
    modeladmin.message_user(request, f'Приховано: {count}.', messages.SUCCESS)
    return None


@admin.action(permissions=['moderate'], description='Повернути в стрічку')
def unhide_open_requests(modeladmin, request, queryset):
    count = 0
    for pk in list(queryset.values_list('pk', flat=True)):
        with transaction.atomic():
            open_request = OpenRequest.objects.select_for_update().get(pk=pk)
            if open_request.hidden_at is None:
                continue
            open_request.hidden_at = open_request.hidden_by = None
            open_request.hidden_reason = ''
            open_request.save(update_fields=['hidden_at', 'hidden_by', 'hidden_reason'])
            log_action(request.user, AuditAction.OPEN_REQUEST_UNHIDE, open_request, request=request)
        count += 1
    modeladmin.message_user(request, f'Повернуто: {count}.', messages.SUCCESS)


@admin.register(OpenRequest)
class OpenRequestAdmin(admin.ModelAdmin):
    """The client's words are never edited; a moderator may only take the request out of the feed."""
    list_display = ['pk', 'category', 'city', 'status', 'offers_count', 'is_hidden', 'created_at', 'expires_at']
    list_filter = ['status', NoAnswersFilter, ('hidden_at', admin.EmptyFieldListFilter), 'category']
    search_fields = ['=pk', '=author__id', 'description']
    list_select_related = ['category', 'city__region']
    inlines = [OpenRequestPhotoInline, RequestOfferInline]
    actions = [hide_open_requests, unhide_open_requests]

    def object_actions(self, request, obj):
        return ['hide_open_requests' if obj.hidden_at is None else 'unhide_open_requests']

    def get_queryset(self, request):
        return feed.with_offers_count(super().get_queryset(request))

    @admin.display(description='Відгуків', ordering='offers_count')
    def offers_count(self, obj):
        return obj.offers_count

    @admin.display(description='Приховано', boolean=True)
    def is_hidden(self, obj):
        return obj.hidden_at is not None

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields if f.name != 'id']

    def has_module_permission(self, request):
        return request.user.has_perm(MODERATE)

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm(MODERATE)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_moderate_permission(self, request):
        return request.user.has_perm(MODERATE)


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    """Read only: the time is agreed between the master and the client."""
    # The list shows the account number: an e-mail of every client on one screen is more than the queue needs.
    list_display = ['pk', 'slot_time', 'master', 'client_number', 'status', 'created_at']
    list_filter = ['status']
    search_fields = ['=pk', '=client__id', 'slot__master__display_name']
    list_select_related = ['slot__master']
    fields = ['slot_time', 'master', 'client', 'status', 'created_at']
    readonly_fields = fields

    @admin.display(description='Час', ordering='slot__starts_at')
    def slot_time(self, obj):
        start, end = timezone.localtime(obj.slot.starts_at), timezone.localtime(obj.slot.ends_at)
        return f'{start:%d.%m.%Y %H:%M}–{end:%H:%M}'

    @admin.display(description='Майстер')
    def master(self, obj):
        return obj.slot.master

    @admin.display(description='Клієнт', ordering='client_id')
    def client_number(self, obj):
        return f'№{obj.client_id}'

    # The right of the other queues of this section: moderators have no model permission for this table.
    def has_module_permission(self, request):
        return request.user.has_perm(MODERATE)

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm(MODERATE)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
