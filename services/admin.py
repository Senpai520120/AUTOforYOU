
from django.contrib import admin, messages
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from audit.models import AuditAction
from audit.services import log_action
from reports.services import close_open_request_reports
from users.admin import ask_reason

from . import feed, workflow
from .models import (
    OpenRequest,
    OpenRequestPhoto,
    ProContactView,
    ProPhoto,
    ProProfile,
    ProReview,
    ProService,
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


class ProServiceInline(_ReadOnlyInline):
    model = ProService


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


@admin.action(permissions=['moderate'], description='Відхилити (з причиною)')
def reject(modeladmin, request, queryset):
    return _apply_with_reason(
        modeladmin, request, queryset, workflow.reject_profile, title='Відхилення профілю', done='Відхилено')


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
    list_display = ['pk', 'display_name', 'kind', 'city', 'status', 'is_verified', 'submitted_at']
    list_filter = ['status', 'is_verified', 'kind']
    search_fields = ['display_name', 'user__email', 'phone']
    list_select_related = ['city']
    inlines = [ProServiceInline, ProPhotoInline, WorkCardInline]
    actions = [publish, reject, block, unblock, mark_verified, unmark_verified]

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields if f.name != 'id']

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
    list_select_related = ['master', 'category']
    actions = [void_confirmations]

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
    list_select_related = ['category', 'city']
    inlines = [OpenRequestPhotoInline, RequestOfferInline]
    actions = [hide_open_requests, unhide_open_requests]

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
