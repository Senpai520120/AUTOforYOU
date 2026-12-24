"""Commission accounting (10.11): audited saving, the client's answer and the reconciliation act."""
import csv
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, DecimalField, F, Q, Sum
from django.http import HttpResponse
from django.utils import timezone

from audit.models import AuditAction
from audit.services import log_action

from .exports import csv_safe
from .models import ClientAnswer, CommissionMode, CommissionState, CommissionTerms, Lead, LeadCommission, LeadExportLog

CENT = Decimal('0.01')
AUDITED_FIELDS = (
    'deal_date', 'deal_amount', 'deal_currency', 'commission_due', 'commission_paid', 'commission_currency',
    'due_date', 'paid_date', 'cancelled_at', 'terms_snapshot',
)
# Free text may name a person: the audit log gets only the fact that it changed.
TEXT_FIELDS = ('document_ref', 'note')
TERMS_FIELDS = ('mode', 'percent', 'amount', 'currency', 'payment_days', 'valid_from', 'valid_to')
ACT_COLUMNS = [
    'Номер заявки', 'Партнер', 'Дата угоди', 'Сума угоди', 'Валюта угоди', 'Комісія до сплати',
    'Комісія сплачена', 'Залишок', 'Валюта комісії', 'Стан', 'Сплатити до', 'Дата оплати', 'Документ',
]


def can_manage_commission(user) -> bool:
    """Owner's money: the admin role and a separate right, so that it can be taken away from one admin."""
    return bool(user.is_active and user.is_staff and user.is_admin_role and user.has_perm('leads.manage_commission'))


def terms_on(day: date) -> CommissionTerms | None:
    return (CommissionTerms.objects.filter(Q(valid_to__isnull=True) | Q(valid_to__gte=day), valid_from__lte=day)
            .order_by('-valid_from', '-pk').first())


def _snapshot(terms: CommissionTerms) -> dict:
    return {
        'terms_id': terms.pk, 'mode': terms.mode,
        'percent': None if terms.percent is None else f'{terms.percent:.2f}',
        'amount': None if terms.amount is None else f'{terms.amount:.2f}',
        'currency': terms.currency, 'payment_days': terms.payment_days,
        'valid_from': terms.valid_from.isoformat(),
        'valid_to': terms.valid_to.isoformat() if terms.valid_to else None,
    }


def _snapshot_on(day: date) -> dict:
    terms = terms_on(day)
    return _snapshot(terms) if terms else {}


def _left_period(snapshot: dict, day: date) -> bool:
    """The frozen dates alone are not enough: old terms are usually closed after a deal was recorded."""
    start, end = date.fromisoformat(snapshot['valid_from']), snapshot.get('valid_to')
    if day < start or (end and day > date.fromisoformat(end)):
        return True
    current = terms_on(day)
    return current is not None and current.pk != snapshot['terms_id']


def _due_date(snapshot: dict, day: date) -> date | None:
    days = snapshot.get('payment_days')
    return None if days is None else day + timedelta(days=days)


def _amount_by(snapshot: dict, deal_amount: Decimal, deal_currency: str) -> tuple[Decimal, str]:
    """(commission, currency). A percent stays in the deal currency: nothing is converted without a rate."""
    if snapshot['mode'] == CommissionMode.PERCENT:
        amount = (deal_amount * Decimal(snapshot['percent']) / 100).quantize(CENT, rounding=ROUND_HALF_UP)
        return amount, deal_currency
    return Decimal(snapshot['amount']), snapshot['currency']


def resolve_amounts(data: dict, previous: LeadCommission | None) -> dict:
    """Fills an empty commission from the terms of the deal date and freezes what was applied.

    `data` is the cleaned input; returns the values to store. A commission typed by a person drops the snapshot.
    A computed one follows a corrected deal by the frozen terms, unless the new date belongs to other terms.
    """
    day, deal_amount, deal_currency = data.get('deal_date'), data.get('deal_amount'), data.get('deal_currency')
    due, currency = data.get('commission_due'), data.get('commission_currency')
    if not (day and deal_amount and deal_currency):
        return {}
    snapshot = previous.terms_snapshot if previous else {}
    day_moved = previous is not None and day != previous.deal_date
    if due is None or (snapshot and due == previous.commission_due):
        if due is None or (day_moved and _left_period(snapshot, day)):
            snapshot = _snapshot_on(day)
            if not snapshot:
                raise ValidationError(
                    {'commission_due': 'На дату угоди немає умов комісії: введіть суму вручну або додайте умови.'})
        due, by_terms = _amount_by(snapshot, deal_amount, deal_currency)
        # The form of an existing record always carries a currency: only a changed one is the person's choice.
        typed = currency and (previous is None or currency != previous.commission_currency)
        if typed and currency != by_terms:
            raise ValidationError({'commission_currency': (
                f'За умовами комісія рахується в {by_terms}. Для іншої валюти введіть вручну і суму, і валюту.')})
        currency = by_terms
    else:
        snapshot = {}
    if not currency:
        raise ValidationError({'commission_currency': 'Вкажіть валюту комісії.'})
    return {'commission_due': due, 'commission_currency': currency, 'terms_snapshot': snapshot,
            'due_date': _resolve_due_date(data.get('due_date'), day, previous, snapshot)}


def _resolve_due_date(typed: date | None, day: date, previous: LeadCommission | None, snapshot: dict) -> date | None:
    """A computed date follows the deal date; a date typed by a person stays."""
    if previous is None:
        return typed or _due_date(snapshot or _snapshot_on(day), day)
    if day == previous.deal_date or typed != previous.due_date:
        return typed
    old = previous.terms_snapshot or _snapshot_on(previous.deal_date)
    if typed != _due_date(old, previous.deal_date):
        return typed
    new = snapshot or _snapshot_on(day)
    return _due_date(new, day) if new else typed


def lock_for_edit(pk: int, version: str) -> LeadCommission:
    """The row, locked until the end of the request's transaction, if nobody saved it since the form was opened."""
    current = LeadCommission.objects.select_for_update().get(pk=pk)
    if current.updated_at.isoformat() != version:
        raise ValidationError('Запис змінено, оновіть сторінку.')
    return current


def filter_state(queryset, state: str):
    """The same states as LeadCommission.state, plus `overdue`."""
    active = queryset.filter(cancelled_at__isnull=True)
    unpaid = active.filter(commission_paid__lt=F('commission_due'))
    if state == CommissionState.CANCELLED:
        return queryset.filter(cancelled_at__isnull=False)
    if state == CommissionState.PAID:
        return active.filter(commission_paid__gte=F('commission_due'))
    if state == CommissionState.PARTLY:
        return unpaid.filter(commission_paid__gt=0)
    if state == CommissionState.DUE:
        return unpaid.filter(commission_paid=0)
    if state == 'overdue':
        return unpaid.filter(due_date__lt=timezone.localdate())
    return queryset


def totals(queryset) -> list[dict]:
    """Per currency, never added across currencies; cancelled deals are not money."""
    rows = (queryset.filter(cancelled_at__isnull=True).order_by().values('commission_currency').annotate(
        deals=Count('pk'), due=Sum('commission_due'), paid=Sum('commission_paid'),
        overdue=Sum(F('commission_due') - F('commission_paid'), filter=Q(due_date__lt=timezone.localdate()),
                    output_field=DecimalField()),
    ).order_by('commission_currency'))
    return [{
        'currency': row['commission_currency'], 'deals': row['deals'],
        'due': row['due'].quantize(CENT), 'paid': row['paid'].quantize(CENT),
        'balance': (row['due'] - row['paid']).quantize(CENT),
        'overdue': (row['overdue'] or Decimal('0')).quantize(CENT),
    } for row in rows]


def _values(obj, fields) -> dict:
    """JSON-safe values; Decimal goes as a two-digit string."""
    result = {}
    for name in fields:
        value = obj._meta.get_field(name).to_python(getattr(obj, name))
        if isinstance(value, Decimal):
            value = f'{value:.2f}'
        result[name] = value if value is None or isinstance(value, dict) else str(value)
    return result


def save_commission(commission: LeadCommission, *, by, request=None) -> None:
    """Saves and writes the change to the audit log in one transaction; an unchanged save is not logged."""
    with transaction.atomic():
        old = LeadCommission.objects.select_for_update().filter(pk=commission.pk).first()
        before = _values(old, AUDITED_FIELDS) if old else None
        text_changed = [name for name in TEXT_FIELDS if getattr(commission, name) != getattr(old, name, '')]
        commission.save()
        after = _values(commission, AUDITED_FIELDS)
        if before != after or text_changed:
            if text_changed:
                after['text_changed'] = text_changed
            log_action(by, AuditAction.COMMISSION_CHANGE, commission, before=before, after=after, request=request)


def save_terms(terms: CommissionTerms, *, by, request=None) -> None:
    with transaction.atomic():
        old = CommissionTerms.objects.select_for_update().filter(pk=terms.pk).first()
        before = _values(old, TERMS_FIELDS) if old else None
        terms.save()
        after = _values(terms, TERMS_FIELDS)
        if before != after:
            log_action(by, AuditAction.SETTINGS_CHANGE, terms, before=before, after=after, request=request)


def record_client_answer(lead_id: int, answer: str) -> None:
    """Stores the client's own answer about the outcome. The caller (bot) must have identified the client."""
    if answer not in ClientAnswer.values:
        raise ValueError(f'Unknown answer: {answer}')
    Lead.objects.filter(pk=lead_id).update(client_answer=answer, client_answered_at=timezone.now())


def _date(value: date | None) -> str:
    return value.isoformat() if value else ''


def _act_totals(commissions) -> list[tuple]:
    """(currency, due, paid, balance) of exactly the rows in the file: a second query could see other data."""
    sums: dict[str, list[Decimal]] = {}
    for item in commissions:
        if item.cancelled_at:
            continue
        total = sums.setdefault(item.commission_currency, [Decimal('0')] * 3)
        for index, amount in enumerate((item.commission_due, item.commission_paid, item.balance)):
            total[index] += amount
    return [(currency, *amounts) for currency, amounts in sorted(sums.items())]


def _act_rows(commissions) -> Iterator[list[str]]:
    yield ACT_COLUMNS
    for item in commissions:
        yield [csv_safe(value) for value in (
            item.lead.public_id, item.lead.partner_name, _date(item.deal_date), f'{item.deal_amount:.2f}',
            item.deal_currency, f'{item.commission_due:.2f}', f'{item.commission_paid:.2f}', f'{item.balance:.2f}',
            item.commission_currency, item.state.label, _date(item.due_date), _date(item.paid_date),
            item.document_ref,
        )]
    for currency, due, paid, balance in _act_totals(commissions):
        yield ['Разом', '', '', '', '', f'{due:.2f}', f'{paid:.2f}', f'{balance:.2f}', currency, '', '', '', '']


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
