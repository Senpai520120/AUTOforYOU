from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse
from django.urls import path
from django.utils import timezone

from . import channel, digest
from .models import BotText, ChannelPost, ChannelPublishingSettings, DailyDigest, TelegramLinkToken
from .text_registry import REGISTRY


@admin.register(TelegramLinkToken)
class TelegramLinkTokenAdmin(admin.ModelAdmin):
    """Read-only: the token is a one-time binding secret, only its hash is in the DB, it is not shown in the
admin."""
    list_display = ['user', 'expires_at', 'used', 'created_at']
    list_filter = ['used']
    fields = ['user', 'expires_at', 'used', 'created_at']
    readonly_fields = fields
    search_fields = ['user__email']

    def has_add_permission(self, request):
        return False


class BotTextForm(forms.ModelForm):
    class Meta:
        model = BotText
        fields = ['key', 'text']
        widgets = {'text': forms.Textarea(attrs={'rows': 8, 'cols': 90})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'key' not in self.fields:  # when changing, the key is read-only
            return
        self.fields['key'] = forms.ChoiceField(
            label='Ключ', choices=[(k, f'{k} — {d.description}') for k, d in REGISTRY.items()],
        )


@admin.register(BotText)
class BotTextAdmin(admin.ModelAdmin):
    form = BotTextForm
    list_display = ['key', 'description', 'short_text', 'updated_at']
    search_fields = ['key', 'text']
    readonly_fields = ['description', 'allowed_placeholders', 'updated_at']

    def get_fields(self, request, obj=None):
        if obj:
            return ['key', 'description', 'allowed_placeholders', 'text', 'updated_at']
        return ['key', 'text']

    def get_readonly_fields(self, request, obj=None):
        base = list(super().get_readonly_fields(request, obj))
        return base + ['key'] if obj else base

    @admin.display(description='Опис')
    def description(self, obj):
        definition = REGISTRY.get(obj.key)
        return definition.description if definition else '— (ключа немає в реєстрі)'

    @admin.display(description='Дозволені плейсхолдери')
    def allowed_placeholders(self, obj):
        definition = REGISTRY.get(obj.key)
        if not definition or not definition.placeholders:
            return 'немає'
        kind = 'HTML: теги b, i, u, s, a, code, pre' if definition.kind == 'html' else 'звичайний текст, без тегів'
        return ', '.join('{%s}' % p for p in definition.placeholders) + f' ({kind})'

    @admin.display(description='Текст')
    def short_text(self, obj):
        return obj.text[:80]


@admin.register(ChannelPublishingSettings)
class ChannelPublishingSettingsAdmin(admin.ModelAdmin):
    """Singleton: one row, cannot be added twice or deleted (5.2)."""
    fields = ['enabled', 'autopost_listings', 'autopost_local_listings', 'on_sold',
              'digest_enabled', 'digest_time', 'digest_size', 'updated_at']
    readonly_fields = ['updated_at']

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not ChannelPublishingSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ChannelPost)
class ChannelPostAdmin(admin.ModelAdmin):
    """Read-only log of channel posts: posts are created by publishing actions, not by hand."""
    list_display = ['id', 'listing', 'local_listing', 'chat_id', 'status', 'reason', 'message_id',
                    'is_demo', 'posted_at', 'updated_at']
    list_filter = ['status', 'is_demo']
    search_fields = ['chat_id', 'reason']
    list_select_related = ['listing__vehicle', 'local_listing']
    raw_id_fields = ['listing', 'local_listing']

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DailyDigest)
class DailyDigestAdmin(admin.ModelAdmin):
    """Read-only journal of the daily digest (9.44) and a preview that sends nothing."""
    change_list_template = 'admin/telegram_bot/dailydigest/change_list.html'
    list_display = ['date', 'status', 'reason', 'attempts', 'message_id', 'is_demo', 'posted_at']
    list_filter = ['status', 'is_demo']
    fields = ['date', 'status', 'reason', 'chat_id', 'message_id', 'lots', 'attempts', 'retry_at',
              'is_demo', 'created_at', 'updated_at', 'posted_at']
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        preview = path('preview/', self.admin_site.admin_view(self.preview_view),
                       name='telegram_bot_dailydigest_preview')
        return [preview, *super().get_urls()]

    def preview_view(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied
        config = ChannelPublishingSettings.load()
        picked = digest.pick_lots(config.digest_size)
        return TemplateResponse(request, 'admin/telegram_bot/dailydigest/preview.html', {
            **self.admin_site.each_context(request),
            'title': 'Добірка на сьогодні (нічого не відправляється)',
            'opts': self.model._meta,
            'config': config,
            'blocker': channel._publish_blocker(None),
            'today': DailyDigest.objects.filter(date=timezone.localdate()).first(),
            'text': digest.render(picked) if picked else '',
        })

