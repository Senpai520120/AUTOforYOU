from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse
from django.urls import reverse

from leads import commission
from leads.models import LeadCommission
from local_listings.admin import waiting_text

from . import dashboard
from .models import DailyMetric


@admin.register(DailyMetric)
class DailyMetricAdmin(admin.ModelAdmin):
    """Только просмотр, только admin-роль и superuser. Дашборд владельца - dashboard_view."""
    list_display = ('date', 'key', 'value')
    list_filter = ('key', 'date')
    date_hierarchy = 'date'
    actions = None

    def _is_admin(self, request):
        return bool(request.user.is_active and (request.user.is_superuser or request.user.is_admin_role))

    def has_module_permission(self, request):
        return self._is_admin(request)

    def has_view_permission(self, request, obj=None):
        return self._is_admin(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


def _admin_list_url(request, model, query: str) -> str:
    """Link to the filtered list, or '' when this user may not open that list."""
    model_admin = admin.site._registry[model]
    if not model_admin.has_view_permission(request):
        return ''
    url = reverse(f'admin:{model._meta.app_label}_{model._meta.model_name}_changelist')
    return f'{url}?{query}' if query else url


def waiting_items(request) -> list[dict]:
    """The queues with a link to the filtered list and the time the oldest row waits."""
    items = dashboard.action_items()
    for item in items:
        item['url'] = _admin_list_url(request, *item.pop('target'))
        item['waiting'] = waiting_text(item['oldest']) if item['oldest'] else ''
    return items


def dashboard_view(request):
    """9.32: one page for the owner. Money is on it, so admin role or superuser only, not every is_staff."""
    if not request.user.is_admin_role:
        raise PermissionDenied
    days = next((period for period in dashboard.PERIODS if str(period) == request.GET.get('days')),
                dashboard.PERIODS[0])
    data = dashboard.collect(days)
    charts = data['series'] + data['money']
    # None hides the section: the commission needs its own right on top of the admin role.
    commissions = (commission.totals(LeadCommission.objects.all())
                   if commission.can_manage_commission(request.user) else None)
    return TemplateResponse(request, 'admin/metrics/dashboard.html', {
        **admin.site.each_context(request), 'title': 'Дашборд власника', 'periods': dashboard.PERIODS,
        'days_selected': days, 'items': waiting_items(request), 'sections': dashboard.site_sections(), 'data': data, 'charts': charts,
        'commissions': commissions, 'table': list(zip(data['days'], zip(*[row['daily'] for row in charts]))),
    })
