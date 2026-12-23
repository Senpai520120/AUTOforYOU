from collections import Counter

from django import forms
from django.contrib import admin, messages
from django.db import transaction

from audit.models import AuditAction
from audit.services import log_action
from instagram import service
from instagram.models import InstagramPost, InstagramPostStatus, InstagramSettings


@admin.register(InstagramSettings)
class InstagramSettingsAdmin(admin.ModelAdmin):
    """Singleton: one row, cannot be added twice or deleted."""
    fields = ['enabled', 'consent_from', 'token_rejected_at', 'paused_until', 'pause_reason', 'updated_at']
    readonly_fields = ['token_rejected_at', 'paused_until', 'pause_reason', 'updated_at']

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not InstagramSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


_HAND_CHECKED = (InstagramPostStatus.UNKNOWN, InstagramPostStatus.MANUAL_DELETE)


class MediaIdForm(forms.ModelForm):
    media_id = forms.RegexField(
        r'^[0-9]+$', max_length=64, label='ID поста', error_messages={'invalid': 'Лише цифри.'},
        help_text='Знайдений вручну. Невідомий пост стане опублікованим; для ручного видалення після '
                  'збереження запустіть «Видалити з Instagram».',
    )

    class Meta:
        model = InstagramPost
        fields = ['media_id']


@admin.register(InstagramPost)
class InstagramPostAdmin(admin.ModelAdmin):
    """Read-only log; publishing, removal and the media id found by hand need a separate right."""
    form = MediaIdForm
    list_display = ['id', 'local_listing', 'status', 'reason', 'media_id', 'is_demo', 'held', 'posted_at',
                    'updated_at']
    list_filter = ['status', 'is_demo', 'held']
    search_fields = ['media_id', 'reason', 'caption']
    list_select_related = ['local_listing']
    actions = ['publish_again', 'remove_from_instagram', 'mark_deleted_by_hand']

    def get_readonly_fields(self, request, obj=None):
        editable = 'media_id' if self.has_change_permission(request, obj) else None
        return [f.name for f in self.model._meta.fields if f.name != editable]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return obj is not None and obj.status in _HAND_CHECKED and self.has_publish_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        with transaction.atomic():
            service.set_media_id(obj, form.cleaned_data['media_id'])
            log_action(request.user, AuditAction.INSTAGRAM_RESOLVE, obj, reason='media id entered', request=request)

    def has_publish_permission(self, request):
        return request.user.has_perm('instagram.publish_instagrampost')

    @admin.action(description='Опублікувати в Instagram', permissions=['publish'])
    def publish_again(self, request, queryset):
        results = Counter()
        listings = {post.local_listing for post in queryset.select_related('local_listing__owner',
                                                                         'local_listing__city') if post.local_listing}
        for listing in listings:
            with transaction.atomic():
                post = service.request_publish(listing, manual=True)
                log_action(request.user, AuditAction.INSTAGRAM_PUBLISH, post, reason=post.reason, request=request)
            results[post.get_status_display() + (f' ({post.reason})' if post.reason else '')] += 1
        summary = ', '.join(f'{k}: {v}' for k, v in sorted(results.items())) or 'немає оголошень'
        self.message_user(request, f'Instagram: {summary}', messages.INFO)

    @admin.action(description='Видалити з Instagram', permissions=['publish'])
    def remove_from_instagram(self, request, queryset):
        for post in queryset:
            with transaction.atomic():
                service.request_removal(post, service.REASON_ADMIN, hold=True)
                log_action(request.user, AuditAction.INSTAGRAM_REMOVE, post, reason=service.REASON_ADMIN,
                           request=request)
        self.message_user(request, 'Прийнято. Статус постів оновиться після відповіді Instagram.', messages.INFO)

    @admin.action(description='Позначити видаленим вручну', permissions=['publish'])
    def mark_deleted_by_hand(self, request, queryset):
        count = 0
        with transaction.atomic():
            # The list joins the nullable ad, which PostgreSQL refuses to lock.
            for post in queryset.select_for_update(of=('self',)).filter(status=InstagramPostStatus.MANUAL_DELETE):
                post.status = InstagramPostStatus.DELETED
                post.save(update_fields=['status', 'updated_at'])
                log_action(request.user, AuditAction.INSTAGRAM_RESOLVE, post, reason='deleted by hand',
                           request=request)
                count += 1
        self.message_user(request, f'Позначено: {count}', messages.INFO)
