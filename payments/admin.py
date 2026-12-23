from datetime import date

from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse
from django.urls import path
from django.utils import timezone

from local_listings.admin import SoldReportPeriodForm

from . import exports
from .models import Payment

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


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('order_id', 'user', 'amount', 'currency', 'purpose', 'status', 'liqpay_status', 'created_at')
    list_select_related = ('user',)  # nullable, skipped by the default select_related()
    list_filter = ('status', 'purpose', 'currency')
    search_fields = ('order_id', 'user__email', 'liqpay_payment_id')
    readonly_fields = ('order_id', 'liqpay_payment_id', 'liqpay_status', 'liqpay_raw', 'tariff_type', 'tariff_duration_days',
                       'tariff_confirmed', 'applied_at', 'reverted_at', 'effect_snapshot', 'created_at', 'updated_at')
    raw_id_fields = ('user', 'listing')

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
