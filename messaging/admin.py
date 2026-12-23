from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html_join

from .models import Conversation, Message


@admin.display(description='Фото')
def photos(message):
    urls = (reverse('msg-photo', args=[image.pk]) for image in message.images.all())
    return format_html_join(
        ' ', '<a href="{0}" target="_blank"><img src="{0}?thumb=1" alt="Фото" height="80"></a>', ((u,) for u in urls))


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    readonly_fields = ['sender', 'text', photos, 'created_at', 'read_at']
    can_delete = False


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ['id', 'initiator', 'local_listing', 'imported_listing', 'last_message_at']
    # Explicit: the default select_related() skips nullable foreign keys.
    list_select_related = ['initiator', 'local_listing', 'imported_listing__vehicle']
    list_filter = ['last_message_at']
    search_fields = ['initiator__email']
    readonly_fields = ['created_at', 'last_message_at']
    filter_horizontal = ['participants']
    inlines = [MessageInline]


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ['id', 'conversation', 'sender', '_preview', 'created_at', 'read_at']
    list_select_related = ['sender', 'conversation__local_listing', 'conversation__imported_listing__vehicle']
    list_filter = ['created_at', 'read_at']
    search_fields = ['sender__email', 'text']
    readonly_fields = [photos, 'created_at']

    @admin.display(description='Текст')
    def _preview(self, obj):
        return obj.text[:60] or 'Фото'
