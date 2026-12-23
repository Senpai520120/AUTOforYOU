from django.contrib import admin

from .models import ContactMessage


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    """Access comes from the standard model permissions; only the status is edited."""

    list_display = ('__str__', 'topic', 'status', 'created_at')
    list_filter = ('status', 'topic')
    search_fields = ('name', 'reply_to')
    fields = ('status', 'topic', 'name', 'reply_to', 'text', 'user', 'consent_at', 'consent_doc_version', 'created_at')
    readonly_fields = fields[1:]

    def has_add_permission(self, request):
        return False
