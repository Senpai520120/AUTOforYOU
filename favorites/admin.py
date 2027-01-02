from django.contrib import admin

from .models import Favorite


@admin.register(Favorite)
class FavoriteAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'local_listing', 'imported_listing', 'created_at']
    # Explicit: the default select_related() skips nullable foreign keys.
    list_select_related = ['user', 'local_listing', 'imported_listing__vehicle']
    list_filter = ['created_at']
    search_fields = ['user__email']
    autocomplete_fields = ['user', 'local_listing', 'imported_listing']
    readonly_fields = ['created_at']
