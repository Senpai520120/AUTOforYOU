from django.contrib import admin

from leads.commission import can_manage_commission

from .models import AuditLog

# Owner's money (10.11): the entries carry the sums, so they follow the right to the records themselves.
MONEY_TARGETS = ('leads.leadcommission', 'leads.commissionterms')


def can_read_audit(request) -> bool:
    # Only the admin role (with is_staff) or superuser (C7.2). A moderator cannot see the log, even their own
    # records.
    user = request.user
    return bool(user.is_active and user.is_staff and getattr(user, 'is_admin_role', False))


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'action', 'target_repr', 'actor', 'actor_role_snapshot', 'short_reason')
    list_filter = ('action', 'actor_role_snapshot', 'created_at')
    search_fields = ('target_repr',)
    date_hierarchy = 'created_at'
    list_select_related = ('actor',)

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if can_manage_commission(request.user):
            return queryset
        return queryset.exclude(target_type__in=MONEY_TARGETS)

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]

    @admin.display(description='Причина')
    def short_reason(self, obj):
        return (obj.reason[:60] + '…') if len(obj.reason) > 60 else obj.reason

    def has_module_permission(self, request):
        return can_read_audit(request)

    def has_view_permission(self, request, obj=None):
        return can_read_audit(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
