from django.contrib import admin

from .models import DeliveryLog, MarketingSettings, Notification, NotificationTemplate


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ['id', 'user', 'type', 'title', 'is_read', 'created_at']
    list_filter = ['type', 'is_read', 'created_at']
    search_fields = ['user__email', 'title', 'text']
    readonly_fields = ['created_at']
    actions = ['mark_all_read']
    autocomplete_fields = ['user']

    @admin.action(permissions=['change'], description='Позначити прочитаними')
    def mark_all_read(self, request, queryset):
        queryset.update(is_read=True)


@admin.register(NotificationTemplate)
class NotificationTemplateAdmin(admin.ModelAdmin):
    list_display = ['code', 'title', 'updated_at']
    readonly_fields = ['updated_at']


@admin.register(MarketingSettings)
class MarketingSettingsAdmin(admin.ModelAdmin):
    # A consent text is a legal text: superuser only.
    def has_add_permission(self, request):
        return request.user.is_superuser and not MarketingSettings.objects.exists()

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DeliveryLog)
class DeliveryLogAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'user_id', 'channel', 'group', 'status']
    list_filter = ['channel', 'status', 'group']
    search_fields = ['=user__id']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
