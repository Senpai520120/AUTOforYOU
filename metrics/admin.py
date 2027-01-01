from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse

from core import switches
from core.c2c import PAUSE_NOTES
from leads import commission
from leads.models import LeadCommission
from local_listings.admin import waiting_text
from site_settings.models import SectionPause
from site_settings.sections import ClosedByEnvironment, pause_section, resume_section

from . import dashboard
from .models import DailyMetric


@admin.register(DailyMetric)
class DailyMetricAdmin(admin.ModelAdmin):
    """Read-only, admin role and superuser only. The owner's dashboard is dashboard_view."""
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
    switches.refresh()  # the table of sections must not lag behind a change made through another process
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


class SectionSwitchForm(forms.Form):
    """The action is sent explicitly: if someone has switched the section meanwhile, a repeat changes nothing."""
    PAUSE, RESUME = 'pause', 'resume'

    action = forms.ChoiceField(choices=[(PAUSE, 'Вимкнути'), (RESUME, 'Повернути')], widget=forms.HiddenInput)
    reason = forms.CharField(
        label='Причина', max_length=SectionPause._meta.get_field('reason').max_length,
        widget=forms.Textarea(attrs={'rows': 3, 'cols': 60}),
        help_text='Потрапить у журнал. Без імен, телефонів та інших персональних даних.')


SECTION_NOTES = {
    **PAUSE_NOTES,
    'SERVICES_ENABLED': 'Разом із розділом закриваються стрічка заявок, роботи майстрів і запис на час.',
    'GOOGLE_LOGIN_ENABLED': 'Хто входить лише через Google, не зможе увійти, доки не відновить пароль через email.',
    'TELEGRAM_LOGIN_ENABLED': (
        'Акаунти без email не зможуть увійти зовсім. Решта, хто входить лише через Telegram, — '
        'доки не відновить пароль через email.'),
}


def section_switch_view(request, flag):
    """9.36: pause a section the environment has switched on, or take the pause off. Every change is in the journal."""
    if not request.user.is_admin_role:
        raise PermissionDenied
    switches.refresh()
    section = next((row for row in dashboard.site_sections() if row['flag'] == flag), None)
    if section is None:
        raise Http404
    action = SectionSwitchForm.RESUME if section['pause'] else SectionSwitchForm.PAUSE
    form, status = SectionSwitchForm(initial={'action': action}), 200
    if request.method == 'POST':
        form = SectionSwitchForm(request.POST)
        if form.is_valid():
            try:
                messages.success(request, _switch_section(request, section, **form.cleaned_data))
                return redirect('owner_dashboard')
            except ClosedByEnvironment:
                status = 409
        else:
            status = 400
    return TemplateResponse(request, 'admin/metrics/section_switch.html', {
        **admin.site.each_context(request), 'title': f'Розділ «{section["label"]}»', 'section': section, 'form': form,
        'resuming': action == SectionSwitchForm.RESUME, 'note': SECTION_NOTES.get(flag, ''),
    }, status=status)


def _switch_section(request, section: dict, action: str, reason: str) -> str:
    """Does it and returns the message for the administrator."""
    label, flag = section['label'], section['flag']
    if action == SectionSwitchForm.PAUSE:
        changed = pause_section(flag, request.user, reason, request)
        return f'Розділ «{label}» вимкнено.' if changed else f'Розділ «{label}» уже був вимкнений.'
    if not resume_section(flag, request.user, reason, request):
        return f'Розділ «{label}» уже був повернутий.'
    if section['allowed']:
        return f'Розділ «{label}» повернуто.'
    return f'Вимкнення розділу «{label}» знято, але він не працює: {flag} вимкнено у файлі .env.'
