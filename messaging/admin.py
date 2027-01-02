from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html_join

from .models import Conversation, Message


@admin.display(description='Фото')
def photos(message):
    urls = (reverse('msg-photo', args=[image.pk]) for image in message.images.all())
    return format_html_join(
        ' ', '<a href="{0}" target="_blank"><img src="{0}?thumb=1" alt="Фото" height="80"></a>', ((u,) for u in urls))


# 9.71: the text of direct messages is not shown here. A moderator reads one dialog through its complaint,
# which leaves a row in the audit log (reports.admin).
def _without_direct(queryset):
    return queryset.filter(conversation__direct_key__isnull=True)


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    readonly_fields = ['sender', 'text', photos, 'created_at', 'read_at']
    can_delete = False

    def get_queryset(self, request):
        return _without_direct(super().get_queryset(request))


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ['id', 'initiator', 'local_listing', 'imported_listing', 'recipient_role', 'last_message_at']
    # Explicit: the default select_related() skips nullable foreign keys.
    list_select_related = ['initiator', 'local_listing', 'imported_listing__vehicle']
    list_filter = ['last_message_at']
    search_fields = ['initiator__email']
    readonly_fields = ['recipient_role', 'created_at', 'last_message_at']
    raw_id_fields = ['participants']  # a list of all the accounts would not open
    autocomplete_fields = ['initiator', 'local_listing', 'imported_listing']
    inlines = [MessageInline]


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ['id', 'conversation', 'sender', '_preview', 'created_at', 'read_at']
    list_select_related = ['sender', 'conversation__local_listing', 'conversation__imported_listing__vehicle']
    list_filter = ['created_at', 'read_at']
    search_fields = ['sender__email', 'text']
    readonly_fields = [photos, 'conversation', 'sender', 'text', 'read_at', 'created_at']  # nobody rewrites the words of a client

    def get_queryset(self, request):
        return _without_direct(super().get_queryset(request))

    @admin.display(description='Текст')
    def _preview(self, obj):
        return obj.text[:60] or 'Фото'
