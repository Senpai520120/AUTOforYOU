from django import forms
from django.contrib import admin

from .models import BotText, ChannelPost, ChannelPublishingSettings, TelegramLinkToken
from .texts import REGISTRY


@admin.register(TelegramLinkToken)
class TelegramLinkTokenAdmin(admin.ModelAdmin):
    """Только просмотр: токен - одноразовый секрет привязки, в базе только его хэш, в админке не показывается."""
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
        if 'key' not in self.fields:  # при изменении ключ только для чтения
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
    fields = ['enabled', 'autopost_listings', 'autopost_local_listings', 'on_sold', 'updated_at']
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
