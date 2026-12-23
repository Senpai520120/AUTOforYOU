"""Commission accounting (10.11): audited saving, the client's answer and the reconciliation act."""
import csv
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone

from audit.models import AuditAction
from audit.services import log_action

from .exports import csv_safe
from .models import ClientAnswer, Lead, LeadCommission, LeadExportLog

AUDITED_FIELDS = (
    'deal_date', 'deal_amount', 'deal_currency', 'commission_due', 'commission_paid', 'commission_currency',
    'paid_date', 'document_url',
)
ACT_COLUMNS = [
    'Номер заявки', 'Партнер', 'Дата угоди', 'Сума угоди', 'Валюта угоди', 'Комісія до сплати',
    'Комісія сплачена', 'Залишок', 'Валюта комісії', 'Дата оплати', 'Документ',
]


def _values(commission: LeadCommission) -> dict:
    """JSON-safe values; Decimal goes as a two-digit string."""
    result = {}
    for name in AUDITED_FIELDS:
        value = commission._meta.get_field(name).to_python(getattr(commission, name))
        if isinstance(value, Decimal):
            value = f'{value:.2f}'
        result[name] = None if value is None else str(value)
    return result


def save_commission(commission: LeadCommission, *, by, request=None) -> None:
    """Saves and writes the change to the audit log in one transaction; an unchanged save is not logged."""
    with transaction.atomic():
        old = LeadCommission.objects.select_for_update().filter(pk=commission.pk).first()
        before = _values(old) if old else None
        commission.save()
        after = _values(commission)
        if before != after:
            log_action(by, AuditAction.COMMISSION_CHANGE, commission, before=before, after=after, request=request)


def record_client_answer(lead_id: int, answer: str) -> None:
    """Stores the client's own answer about the outcome. The caller (bot) must have identified the client."""
    if answer not in ClientAnswer.values:
        raise ValueError(f'Unknown answer: {answer}')
    Lead.objects.filter(pk=lead_id).update(client_answer=answer, client_answered_at=timezone.now())


def _act_rows(commissions) -> Iterator[list[str]]:
    totals: dict[str, list[Decimal]] = {}
    yield ACT_COLUMNS
    for item in commissions:
        balance = item.commission_due - item.commission_paid
        total = totals.setdefault(item.commission_currency, [Decimal('0')] * 3)
        for index, amount in enumerate((item.commission_due, item.commission_paid, balance)):
            total[index] += amount
        row = (
            item.lead.public_id, item.lead.partner_name, item.deal_date.isoformat(), f'{item.deal_amount:.2f}',
            item.deal_currency, f'{item.commission_due:.2f}', f'{item.commission_paid:.2f}', f'{balance:.2f}',
            item.commission_currency, item.paid_date.isoformat() if item.paid_date else '', item.document_url,
        )
        # The balance may be negative (overpaid): a number must not get the formula prefix.
        yield [value if index == 7 else csv_safe(value) for index, value in enumerate(row)]
    for currency, (due, paid, balance) in sorted(totals.items()):
        yield ['Разом', '', '', '', '', f'{due:.2f}', f'{paid:.2f}', f'{balance:.2f}', currency, '', '']


def act_response(queryset, *, user, filters: dict) -> HttpResponse:
    """Reconciliation act as CSV for the partner, without the client's personal data and answer; the download is logged like lead exports."""
    commissions = list(queryset.select_related('lead').order_by('deal_date', 'pk'))
    LeadExportLog.objects.create(user=user, channel='act', filters=filters, row_count=len(commissions))
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="act-{datetime.now(UTC):%Y%m%d-%H%M}.csv"'
    response['Cache-Control'] = 'no-store'
    response.write('\ufeff')
    csv.writer(response).writerows(_act_rows(commissions))
    return response
