from datetime import date

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse
from django.urls import path
from django.utils import timezone

from core.admin_actions import has_own_page
from local_listings.admin import SoldReportPeriodForm

from . import exports
from .models import Payment
from .services import apply_payment_effect, mark_refunded

# A file holds at most a year of rows; the year bounds also keep the date arithmetic of the export from overflowing.
EXPORT_MAX_DAYS = 366
EXPORT_FIRST_DAY = date(2000, 1, 1)
EXPORT_LAST_DAY = date(2100, 12, 31)


class ExportPeriodForm(SoldReportPeriodForm):
    def clean(self):
        data = super().clean()
        start, end = data.get('start'), data.get('end')
        if start and end:
            if start < EXPORT_FIRST_DAY or end > EXPORT_LAST_DAY:
                raise forms.ValidationError(f'Роки періоду: від {EXPORT_FIRST_DAY.year} до {EXPORT_LAST_DAY.year}.')
            if (end - start).days >= EXPORT_MAX_DAYS:
                raise forms.ValidationError(f'Період не довший за {EXPORT_MAX_DAYS} днів.')
        return data


class ServiceFilter(admin.SimpleListFilter):
    title = 'Послуга'
    parameter_name = 'service'

    def lookups(self, request, model_admin):
        return [('not_applied', 'Оплачено, але не увімкнено'), ('held', 'LiqPay тримає гроші')]

    def queryset(self, request, queryset):
        if self.value() == 'not_applied':
            return queryset.not_applied()
        return queryset.held() if self.value() == 'held' else queryset


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('order_id', 'user', 'amount', 'currency', 'purpose', 'status', 'service', 'liqpay_status', 'created_at')
    list_select_related = ('user',)  # nullable, skipped by the default select_related()
    list_filter = (ServiceFilter, 'status', 'purpose', 'currency')
    search_fields = ('order_id', 'user__email', 'liqpay_payment_id')
    # What was bought, by whom and for how much comes from LiqPay and the order: a hand edit would give a service for
    # free or leave it on after a refund. The state is changed by the actions.
    readonly_fields = ('user', 'listing', 'local_listing', 'tariff', 'amount', 'currency', 'purpose', 'description',
                       'status', 'order_id', 'liqpay_payment_id', 'liqpay_status', 'liqpay_raw', 'tariff_type', 'tariff_duration_days',
                       'tariff_confirmed', 'applied_at', 'reverted_at', 'effect_snapshot', 'created_at', 'updated_at')
    actions = ['switch_on', 'money_returned']

    def has_add_permission(self, request):
        return False

    @admin.display(description='Послуга')
    def service(self, payment):
        if payment.is_not_applied:
            return '⚠ не увімкнено'
        if payment.is_held:
            return 'LiqPay тримає гроші'
        if payment.reverted_at:
            return 'скасовано'
        return 'увімкнено' if payment.applied_at else '—'

    @admin.action(description='Увімкнути оплачену послугу', permissions=['change'])
    def switch_on(self, request, queryset):
        for payment in queryset.not_applied():
            if apply_payment_effect(payment):
                self.log_change(request, payment, 'Послугу увімкнено вручну')
                self.message_user(request, f'{payment.order_id}: послугу увімкнено.', messages.SUCCESS)
            else:
                self.message_user(
                    request, f'{payment.order_id}: увімкнути не вдалося (оголошення закрите, ціну тарифу не '
                    'підтверджено або сплачено іншу суму). Поверніть гроші в кабінеті LiqPay.', messages.ERROR)

    @has_own_page
    @admin.action(description='Гроші повернено вручну (вимкнути послугу)', permissions=['change'])
    def money_returned(self, request, queryset):
        if request.POST.get('confirm') != 'yes':
            return TemplateResponse(request, 'admin/payments/payment/money_returned.html', {
                **self.admin_site.each_context(request), 'opts': self.model._meta, 'title': 'Гроші повернено?',
                'payments': queryset, 'action_checkbox_name': ACTION_CHECKBOX_NAME,
            })
        for payment in queryset:
            if mark_refunded(payment):
                self.log_change(request, payment, 'Позначено: гроші повернено вручну')
                self.message_user(request, f'{payment.order_id}: позначено як повернення, послугу вимкнено.',
                                  messages.SUCCESS)
            else:
                self.message_user(request, f'{payment.order_id}: оплати немає або її вже повернено.', messages.ERROR)

    def get_urls(self):
        export = path('export/', self.admin_site.admin_view(self.export_view), name='payments_payment_export')
        return [export, *super().get_urls()]

    def export_view(self, request):
        """9.33: CSV of payments for a period. POST, because each download is written to the audit log."""
        if not request.user.has_perm('payments.export_payment'):
            raise PermissionDenied
        if request.method == 'POST':
            form = ExportPeriodForm(request.POST)
            if form.is_valid():
                return exports.csv_response(form.cleaned_data['start'], form.cleaned_data['end'], request=request)
        else:
            today = timezone.localdate()
            form = ExportPeriodForm(initial={'start': today.replace(day=1), 'end': today})
        return TemplateResponse(request, 'admin/payments/payment/export.html', {
            **self.admin_site.each_context(request), 'opts': self.model._meta, 'title': 'Експорт платежів (CSV)',
            'form': form,
        })
