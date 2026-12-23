from django.contrib import admin, messages
from django.db import transaction

from users.admin import ask_reason

from . import workflow
from .models import ProContactView, ProPhoto, ProProfile, ProReview, ProService, ServiceCategory, ServiceRequest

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
    inlines = [ProServiceInline, ProPhotoInline]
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


@admin.register(ServiceRequest)
class ServiceRequestAdmin(admin.ModelAdmin):
    list_display = ['pk', 'master', 'category', 'status', 'created_at']
    list_filter = ['status', 'category']
    list_select_related = ['master', 'category']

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
