"""CSV export of payments for a period (9.33). Personal data: only the order number and the user id."""
import csv
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta

from django.db import models
from django.http import StreamingHttpResponse
from django.utils import timezone

from audit.models import AuditAction
from audit.services import log_action
from leads.exports import csv_safe

from .models import Payment

COLUMNS = ['order_id', 'created_at', 'user_id', 'purpose', 'tariff_code', 'status', 'amount', 'currency']
FIELDS = ['order_id', 'created_at', 'user_id', 'purpose', 'tariff__code', 'status', 'amount', 'currency']


def payments_of_period(start: date, end: date) -> models.QuerySet:
    """Both days included, in the site time zone, so the period matches the dates the admin shows."""
    since = timezone.make_aware(datetime.combine(start, time.min))
    until = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min))
    return Payment.objects.filter(created_at__gte=since, created_at__lt=until).order_by('created_at', 'pk')


class _Echo:
    def write(self, value):
        return value


def _iter_csv(queryset) -> Iterator[str]:
    writer = csv.writer(_Echo())
    yield '\ufeff' + writer.writerow(COLUMNS)  # BOM: otherwise Excel does not read the file as UTF-8
    rows = queryset.values_list(*FIELDS).iterator(chunk_size=500)
    for order_id, created_at, user_id, purpose, tariff_code, status, amount, currency in rows:
        yield writer.writerow([
            csv_safe(order_id), timezone.localtime(created_at).isoformat(sep=' ', timespec='seconds'), user_id,
            csv_safe(purpose), csv_safe(tariff_code), csv_safe(status), f'{amount:.2f}', csv_safe(currency),
        ])


def csv_response(start: date, end: date, *, request) -> StreamingHttpResponse:
    """Streamed file; who downloaded which period and how many rows goes to the audit log first."""
    queryset = payments_of_period(start, end)
    log_action(request.user, AuditAction.PAYMENTS_EXPORT, request=request,
               after={'start': start.isoformat(), 'end': end.isoformat(), 'rows': queryset.count()})
    response = StreamingHttpResponse(_iter_csv(queryset), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="payments-{start:%Y%m%d}-{end:%Y%m%d}.csv"'
    response['Cache-Control'] = 'no-store'
    return response
