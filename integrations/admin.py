import logging

from django import forms
from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.http import Http404
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html
from django.views.decorators.http import require_POST

from core.modules import module_enabled
from vehicles.models import Vehicle

from . import registry
from .base import MODE_DEMO, MODE_OFF, mask_secrets, record_success, resolve_mode
from .importer import import_lot
from .lot_cleanup import delete_source_lots, delete_source_photos
from .lot_sources import CSV_FIELDS, CsvLotAdapter, SourceUnavailable
from .models import IntegrationHealth, LotSource, LotSyncRun, MvsImport, OutboxMessage, RegistryReport, VinReport
from .providers import LOT_URL_IMPORT_UNAVAILABLE, ManualLotProvider

logger = logging.getLogger(__name__)


@admin.register(VinReport)
class VinReportAdmin(admin.ModelAdmin):
    list_display = ('vin', 'provider', 'demo', 'created_at')
    list_filter = ('provider', 'demo')
    search_fields = ('vin',)
    readonly_fields = ('vin', 'provider', 'report_data', 'demo', 'created_at')


@admin.register(RegistryReport)
class RegistryReportAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'provider', 'vin', 'plate', 'demo', 'created_at')
    list_filter = ('provider', 'demo')
    search_fields = ('vin', 'plate')
    readonly_fields = ('vin', 'plate', 'provider', 'payload', 'demo', 'created_at')


# ─── Integration status (task 3.1) ───────────────────────────────────────────

STATUS_PERM = 'integrations.view_integrationhealth'


@admin.register(IntegrationHealth)
class IntegrationHealthAdmin(admin.ModelAdmin):
    """Health log of providers: read only."""
    list_display = ('provider_key', 'last_success_at', 'last_error_at', 'error_count', 'skipped_count')
    readonly_fields = ('provider_key', 'last_success_at', 'last_error_at', 'last_error', 'error_count',
                       'skipped_count')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(OutboxMessage)
class OutboxMessageAdmin(admin.ModelAdmin):
    """Demo sends (emails, Telegram): read only."""
    list_display = ('created_at', 'provider', 'recipient', 'subject')
    list_filter = ('provider',)
    readonly_fields = ('provider', 'recipient', 'subject', 'body', 'created_at')

    def has_view_permission(self, request, obj=None):
        # The body of emails contains password reset and confirmation links: superuser only.
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


def status_view(request):
    """/admin/integrations/status/: a table of providers. The key values are not shown."""
    if not request.user.has_perm(STATUS_PERM):
        raise PermissionDenied
    context = {
        **admin.site.each_context(request),
        'title': 'Статус інтеграцій',
        'statuses': registry.get_statuses(),
    }
    return TemplateResponse(request, 'admin/integrations/status.html', context)


def _check_status_perm(request):
    """Buttons start external calls and write emails: superuser only (and with the right to the page)."""
    if not (request.user.is_superuser and request.user.has_perm(STATUS_PERM)):
        raise PermissionDenied


@require_POST
def refresh_nbu_view(request):
    """Button «Оновити курс НБУ»: load the rate now. The result - an admin message."""
    _check_status_perm(request)
    from pricing.nbu import refresh_rates
    from pricing.rates_provider import NbuRateProvider

    mode = NbuRateProvider().resolution().mode
    try:
        updated = refresh_rates()
    except Exception as exc:  # noqa: BLE001 - any reason is shown to the admin, secrets are masked
        messages.error(request, f'Не вдалося оновити курс НБУ: {type(exc).__name__}: {mask_secrets(exc)[:200]}')
    else:
        if not updated and mode == MODE_OFF:
            messages.warning(request, 'Курс не оновлено: NBU_MODE вимикає завантаження.')
        elif not updated:
            messages.info(request, 'Курс оновлено 0: усі курси на сьогодні вже актуальні (ручні курси не перезаписуються).')
        else:
            demo = ' (демо-курс, не НБУ)' if mode == MODE_DEMO else ''
            messages.success(request, f'Курс оновлено{demo}: {", ".join(updated)}')
    return redirect('admin:integrations_status')


@require_POST
def test_email_view(request):
    """Button «Надіслати тестовий лист»: a letter to the current admin's email, delivered at once."""
    _check_status_perm(request)
    from .email import send_email

    to = request.user.email
    if not to:
        messages.error(request, 'У вашого облікового запису не вказано email.')
        return redirect('admin:integrations_status')
    result = send_email(
        to, 'AUTOforYOU: тестовий лист', 'Це тестовий лист зі сторінки «Статус інтеграцій». Відповідати не потрібно.',
        sync=True,
    )
    if not result['configured']:
        messages.warning(request, f'Лист не надіслано: {result["reason"]}')
    elif not result['queued']:
        messages.error(request, f'Не вдалося надіслати лист: {result.get("error", "помилка")}. Деталі - у «Остання помилка».')
    elif result['mode'] == MODE_DEMO:
        messages.success(request, 'Демо: лист записано в Outbox (посилання в тексті замасковані), у консоль потрапила лише тема; назовні не надсилався.')
    else:
        messages.success(request, f'Тестовий лист надіслано на {to}.')
    return redirect('admin:integrations_status')


@require_POST
def check_liqpay_view(request):
    """Button «Перевірити конфігурацію LiqPay»: only the settings, no requests to the LiqPay API."""
    _check_status_perm(request)
    from payments.providers import LiqPayProvider

    provider = LiqPayProvider()
    res = provider.resolution()
    if res.configured:
        kind = 'sandbox (реальні гроші не списуються)' if provider.is_sandbox else 'бойовий режим'
        messages.success(request, f'LiqPay налаштовано: {kind}. Запити до LiqPay не надсилалися.')
    else:
        messages.warning(request, f'LiqPay: {res.reason}')
    return redirect('admin:integrations_status')


@require_POST
def check_bot_view(request):
    """Button «Перевірити бота»: getMe and getWebhookInfo. The token does not get into the message."""
    _check_status_perm(request)
    from telegram_bot.provider import RealTelegramProvider, TelegramProvider

    res = TelegramProvider().resolution()
    if not res.configured:
        messages.warning(request, f'Telegram: {res.reason}')
    elif res.mode == MODE_DEMO:
        messages.success(request, 'Демо: бот не перевіряється, повідомлення пишуться в Outbox.')
    else:
        try:
            info = RealTelegramProvider().check()
        except Exception as exc:  # noqa: BLE001 - the reason is shown to the admin, the token is masked
            messages.error(request, f'Не вдалося перевірити бота: {mask_secrets(exc)[:200]}')
        else:
            webhook = info['webhook_url'] or 'не встановлено (polling)'
            messages.success(request, f'Бот: @{info["username"]}. Webhook: {webhook}.')
    return redirect('admin:integrations_status')


# ─── Lot sources (11.2) ──────────────────────────────────────────────────────

CSV_MAX_BYTES = 1024 * 1024
REPORT_MAX_ROWS = 50


class LotSourceForm(forms.ModelForm):
    csv_file = forms.FileField(required=False, label='Завантажити CSV', help_text='.csv, UTF-8, до 1 МБ. Замінює вміст.')

    class Meta:
        model = LotSource
        exclude = ('csv_data', 'csv_uploaded_at', 'last_report')

    def clean_column_mapping(self):
        mapping = self.cleaned_data['column_mapping'] or {}
        if not isinstance(mapping, dict) or not all(isinstance(v, str) and v.strip() for v in mapping.values()):
            raise forms.ValidationError('Очікується обʼєкт {"поле": "назва колонки"}.')
        unknown = sorted(set(mapping) - set(CSV_FIELDS))
        if unknown:
            raise forms.ValidationError(f'Невідомі поля: {", ".join(unknown)}. Дозволені: {", ".join(CSV_FIELDS)}.')
        return mapping

    def clean(self):
        cleaned = super().clean()
        upload = cleaned.get('csv_file')
        if upload and 'column_mapping' in cleaned:
            self._load_csv(upload, cleaned['column_mapping'])
        return cleaned

    def _load_csv(self, upload, mapping):
        """Accept the file only when it can be read; bad rows are reported, not fatal."""
        if not upload.name.lower().endswith('.csv'):
            return self.add_error('csv_file', 'Потрібен файл .csv.')
        if upload.size > CSV_MAX_BYTES:
            return self.add_error('csv_file', 'Файл більший за 1 МБ.')
        try:
            text = upload.read().decode('utf-8-sig')
        except UnicodeDecodeError:
            return self.add_error('csv_file', 'Файл не в кодуванні UTF-8.')
        if '\0' in text:
            return self.add_error('csv_file', 'Це не текстовий CSV-файл.')
        adapter = CsvLotAdapter(LotSource(csv_data=text, column_mapping=mapping))
        try:
            adapter.inventory()
        except SourceUnavailable as exc:
            return self.add_error('csv_file', str(exc))
        self.instance.csv_data = text
        self.instance.csv_uploaded_at = timezone.now()
        self.instance.last_report = '\n'.join(adapter.rejected[:REPORT_MAX_ROWS])
        self.rejected_count = len(adapter.rejected)


@admin.register(LotSource)
class LotSourceAdmin(admin.ModelAdmin):
    form = LotSourceForm
    list_display = ('title', 'code', 'adapter', 'enabled', 'photos_allowed', 'daily_limit')
    list_filter = ('enabled', 'adapter')
    raw_id_fields = ('seller',)
    readonly_fields = ('csv_uploaded_at', 'last_report')
    actions = ('delete_all_lots',)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # Only when the permission is withdrawn, not on every save of a source without photos.
        if change and 'photos_allowed' in form.changed_data and not obj.photos_allowed:
            delete_source_photos(obj)
        rejected = getattr(form, 'rejected_count', 0)
        if rejected:
            messages.warning(request, f'Файл прийнято, відхилених рядків: {rejected} (див. «Відхилені рядки файлу»).')

    def has_delete_lots_permission(self, request):
        return request.user.has_perm('listings.delete_listing')

    @admin.action(description='Видалити всі лоти джерела', permissions=['delete_lots'])
    def delete_all_lots(self, request, queryset):
        if request.POST.get('confirm') != 'yes':
            context = {
                **self.admin_site.each_context(request),
                'title': 'Видалити всі лоти джерела?',
                'sources': queryset.annotate(lots=Count('listings')),
                'action_checkbox_name': helpers.ACTION_CHECKBOX_NAME,
            }
            return TemplateResponse(request, 'admin/integrations/delete_source_lots.html', context)
        for source in queryset:
            deleted, kept = delete_source_lots(source)
            self.message_user(
                request, f'{source}: видалено лотів {deleted}, приховано (є посилання на них) {kept}. Джерело вимкнено.',
                messages.INFO,
            )


@admin.register(LotSyncRun)
class LotSyncRunAdmin(admin.ModelAdmin):
    list_display = ('started_at', 'source', 'kind', 'found', 'created', 'removed', 'sold', 'errors')
    list_filter = ('kind', 'source')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


# ─── Lot import (3.3) ────────────────────────────────────────────────────────


class LotImportForm(forms.Form):
    """Raw text only: LotDataSerializer validates, the same way as the API and CLI."""

    vin = forms.CharField(label='VIN', required=False)
    make = forms.CharField(label='Марка', required=False)
    model = forms.CharField(label='Модель', required=False)
    year = forms.CharField(label='Рік', required=False)
    fuel_type = forms.ChoiceField(label='Паливо', choices=Vehicle.FuelType.choices, required=False)
    engine_cc = forms.CharField(label='Обʼєм двигуна, см³', required=False)
    mileage_km = forms.CharField(label='Пробіг, км', required=False)
    auction = forms.ChoiceField(label='Аукціон', choices=Vehicle.SourceAuction.choices, required=False,
                                initial=Vehicle.SourceAuction.OTHER)
    lot_number = forms.CharField(label='Номер лота', required=False)
    damage_type = forms.CharField(label='Пошкодження', required=False)
    price = forms.CharField(label='Ціна, USD', required=False)
    lot_url = forms.CharField(label='За посиланням', required=False, disabled=True,
                              help_text=f'Не налаштовано. {LOT_URL_IMPORT_UNAVAILABLE}')


def lot_import_view(request):
    """/admin/integrations/import-lot/: manual lot entry, admin role only, hidden with the lots module."""
    if not module_enabled('lots'):
        raise Http404
    if not request.user.is_admin_role:
        raise PermissionDenied
    form = LotImportForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        if resolve_mode('lots', False, needs_credentials=False).mode == MODE_OFF:
            messages.error(request, 'Імпорт лотів вимкнено (LOTS_MODE).')
        else:
            data = {name: value for name, value in form.cleaned_data.items() if value}
            lot_data = ManualLotProvider().fetch_lot(data)
            if lot_data.get('error'):
                for field, text in lot_data['field_errors'].items():
                    form.add_error(field if field in form.fields else None, text)
            else:
                _, listing, created = import_lot(lot_data, seller=request.user)
                record_success('lots')
                url = reverse('admin:listings_listing_change', args=[listing.pk])
                text = 'Лот створено' if created else 'Лот вже існував, оновлено'
                messages.success(request, format_html('{}: <a href="{}">оголошення №{}</a>.', text, url, listing.pk))
                return redirect('admin:integrations_import_lot')
    context = {**admin.site.each_context(request), 'title': 'Імпорт лоту', 'form': form}
    return TemplateResponse(request, 'admin/integrations/import_lot.html', context)


_original_get_urls = admin.site.get_urls
_original_index = admin.site.index


def _get_urls():
    custom = [
        path('integrations/import-lot/', admin.site.admin_view(lot_import_view), name='integrations_import_lot'),
        path('integrations/status/', admin.site.admin_view(status_view), name='integrations_status'),
        path('integrations/status/refresh-nbu/', admin.site.admin_view(refresh_nbu_view),
             name='integrations_refresh_nbu'),
        path('integrations/status/test-email/', admin.site.admin_view(test_email_view),
             name='integrations_test_email'),
        path('integrations/status/check-liqpay/', admin.site.admin_view(check_liqpay_view),
             name='integrations_check_liqpay'),
        path('integrations/status/check-bot/', admin.site.admin_view(check_bot_view),
             name='integrations_check_bot'),
    ]
    return custom + _original_get_urls()


def _index(request, extra_context=None):
    # imported here: this module replaces the site's index while the admins of other apps are still being loaded
    from metrics.admin import waiting_items

    extra = dict(extra_context or {})
    if request.user.has_perm(STATUS_PERM):
        extra['integrations_status_link'] = True
        extra['integrations_attention'] = registry.attention_needed()
    # a queue is shown only to those who may open its list
    extra['waiting_items'] = [item for item in waiting_items(request) if item['count'] and item['url']]
    extra['dashboard_link'] = request.user.is_admin_role
    extra['lot_import_link'] = module_enabled('lots') and request.user.is_admin_role
    return _original_index(request, extra)


admin.site.get_urls = _get_urls
admin.site.index = _index
admin.site.index_template = 'admin/integrations/index.html'
admin.site.site_header = admin.site.site_title = 'AUTOforYOU: адміністрування'


@admin.register(MvsImport)
class MvsImportAdmin(admin.ModelAdmin):
    """Journal of loads of the open MVS register (9.62): read only."""

    list_display = ('source_year', 'status', 'slice_date', 'rows_stored', 'rows_read', 'rows_skipped', 'rows_bad',
                    'started_at', 'finished_at')
    list_filter = ('status', 'source_year')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
