from django.contrib import admin

from .models import SavedSearch


@admin.register(SavedSearch)
class SavedSearchAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'name', 'kind', 'notify', 'last_notified_at', 'created_at']
    list_filter = ['kind', 'notify', 'created_at']
    search_fields = ['user__email', 'name']
    autocomplete_fields = ['user']
    # E-mail is the owner's own consent: staff must not switch it on.
    readonly_fields = ['email', 'created_at', 'last_notified_at']
