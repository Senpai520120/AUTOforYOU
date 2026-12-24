"""Plan against fact of a delivered import (9.52).

The plan is read from the calculation snapshot frozen in the request, never recalculated: a later change of
tariffs does not move it.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from audit.models import AuditAction
from audit.services import log_action
from content.models import ImportCase
from content.personal_data import find_personal_data

from .crm import Erased
from .models import DealActual, Lead, LeadStatus
from .services import AlreadyTaken, InvalidTransition, lock_accounts

CENT = Decimal('0.01')
TENTH = Decimal('0.1')
ZERO = Decimal('0')

# Field of DealActual -> label of the line, in the order of the calculation.
LINES = {
    'auction_price_usd': 'Ціна на аукціоні',
    'auction_fee_usd': 'Аукціонні збори',
    'us_delivery_usd': 'Доставка по США',
    'ocean_freight_usd': 'Морський фрахт',
    'eu_delivery_usd': 'Доставка з Європи в Україну',
    'customs_usd': 'Розмитнення та пенсійний збір',
    'ua_delivery_usd': 'Доставка по Україні',
    'services_usd': 'Послуги',
    'other_usd': 'Інше',
}
# Lines the calculator keeps under one key of its breakdown; the order is that of the sum before customs.
_BEFORE_CUSTOMS = {
    'auction_price_usd': 'auction_price_usd',
    'auction_fee_usd': 'auction_fee_usd',
    'us_delivery_usd': 'us_land_usd',
    'ocean_freight_usd': 'ocean_freight_usd',
    'eu_delivery_usd': 'eu_to_ua_usd',
}


def _money(value) -> Decimal | None:
    return None if value is None else Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def plan_of(lead: Lead) -> tuple[dict, Decimal | None]:
    """(amount per line, total «під ключ») of the frozen calculation; None where it has no figure."""
    breakdown = (lead.calculation_snapshot or {}).get('breakdown') or {}
    plan = dict.fromkeys(LINES)
    if not breakdown:
        return plan, None
    for field, key in _BEFORE_CUSTOMS.items():
        plan[field] = _money(breakdown.get(key))
    plan['ua_delivery_usd'] = _money(breakdown.get('ua_delivery_usd'))
    if not breakdown.get('broker_services_pending', True):
        plan['services_usd'] = _money(breakdown.get('broker_services_total_usd'))
    # Old snapshots have no full total (10.1): their customs in USD is unknown.
    total = _money(breakdown.get('total_usd_full')) or None
    if total is not None:
        others = [plan[field] for field in (*_BEFORE_CUSTOMS, 'ua_delivery_usd')]
        services = _money(breakdown.get('broker_services_total_usd')) or ZERO
        # The rest of the full total: duty, excise, VAT and the pension fee, at the rate of the snapshot.
        plan['customs_usd'] = total - sum((x for x in others if x is not None), ZERO) - services
    return plan, total


def _deviation(plan: Decimal | None, actual: Decimal | None) -> dict:
    difference = None if plan is None or actual is None else actual - plan
    percent = None
    if difference is not None and plan:
        percent = (difference / plan * 100).quantize(TENTH, rounding=ROUND_HALF_UP)
    return {'plan': plan, 'actual': actual, 'difference': difference, 'percent': percent}


def compare(lead: Lead, record: DealActual | None) -> dict:
    """Lines and total. The totals are compared only when plan and fact cover the same lines:
    a part of the costs against the whole plan would look like a saving."""
    plan, planned_total = plan_of(lead)
    actual = {field: getattr(record, field) if record else None for field in LINES}
    filled = [x for x in actual.values() if x is not None]
    actual_total = sum(filled, ZERO) if filled else None
    # «Інше» never has a plan; any other fact without one (a service still pending) would look like overspending.
    complete = bool(filled) and all(
        (actual[field] is None) == (plan[field] is None) for field in LINES if field != 'other_usd')
    total = _deviation(planned_total, actual_total)
    if not complete:
        total.update(difference=None, percent=None)
    return {
        'lines': [{'key': field, 'label': label, **_deviation(plan[field], actual[field])}
                  for field, label in LINES.items()],
        'total': total,
        'has_calculation': bool((lead.calculation_snapshot or {}).get('breakdown')),
        'complete': complete,
    }


def may_edit(lead: Lead, user) -> bool:
    return (lead.status == LeadStatus.DELIVERED and not lead.anonymized_at
            and (user.is_admin_role or lead.assigned_to_id == user.pk))


def save_actual(lead: Lead, values: dict, *, by, request=None) -> None:
    """Replaces the whole record: a line left out of `values` becomes empty."""
    with transaction.atomic():
        lock_accounts(by.pk)
        locked = Lead.objects.select_for_update().get(pk=lead.pk)
        if not by.is_admin_role and locked.assigned_to_id != by.pk:
            raise AlreadyTaken()
        if locked.anonymized_at:
            raise Erased()
        if locked.status != LeadStatus.DELIVERED:
            raise InvalidTransition('Фактичні витрати вносять після видачі авто')
        record = (DealActual.objects.filter(lead=locked).first()
                  or DealActual(lead=locked, calculation_id=locked.calculation_id))
        new = {field: values.get(field) for field in LINES}
        new['comment'] = values.get('comment', '')
        changed = [field for field, value in new.items() if getattr(record, field) != value]
        if record.pk and not changed:
            return
        for field, value in new.items():
            setattr(record, field, value)
        record.save()
        # Names of the lines only: the audit log outlives an erasure, the figures must not.
        log_action(by, AuditAction.DEAL_ACTUAL_SAVE, locked, after={'changed': changed}, request=request)


def accuracy(records) -> list[dict]:
    """Average deviation per line over the records that have both figures; the last row is the total."""
    rows = {key: {'label': label, 'money': [], 'percent': []}
            for key, label in {**LINES, 'total': 'Разом'}.items()}
    for record in records.select_related('lead'):
        result = compare(record.lead, record)
        for line in [*result['lines'], {'key': 'total', **result['total']}]:
            if line['difference'] is not None:
                rows[line['key']]['money'].append(line['difference'])
            if line['percent'] is not None:
                rows[line['key']]['percent'].append(line['percent'])

    def mean(values, step):
        return (sum(values, ZERO) / len(values)).quantize(step, rounding=ROUND_HALF_UP) if values else None

    return [{
        'label': row['label'],
        'count': len(row['money']),
        'difference': mean(row['money'], CENT),
        'percent': mean(row['percent'], TENTH),
        'percent_abs': mean([abs(x) for x in row['percent']], TENTH),
    } for row in rows.values()]


def _car_title(lead: Lead) -> str:
    """Make, model and year from our own data; never the client's free text, it may hold a name or a VIN."""
    inputs = (lead.calculation_snapshot or {}).get('inputs_snapshot') or {}
    car = lead.listing.vehicle if lead.listing_id else lead.local_listing
    if car:
        parts = (car.make, car.model, car.year)
    else:
        parts = (inputs.get('make'), inputs.get('model'), inputs.get('year') or inputs.get('vehicle_year'))
    title = ' '.join(str(x) for x in parts if x)[:200]
    if not (car or inputs.get('make')):
        title = f'Авто {title} року' if title else 'Авто з пригону'
    return 'Авто з пригону' if find_personal_data(title) else title


def create_case(record: DealActual) -> ImportCase | None:
    """An inactive draft for an admin to finish; publishing still needs the client's consent.

    None where there is nothing to compare or a draft was made before.
    """
    with transaction.atomic():
        locked = Lead.objects.select_for_update().get(pk=record.lead_id)
        record = DealActual.objects.filter(pk=record.pk).first()
        if record is None or record.case_id or locked.anonymized_at or locked.status != LeadStatus.DELIVERED:
            return None
        total = compare(locked, record)['total']
        if total['difference'] is None:
            return None
        record.case = ImportCase.objects.create(
            title=_car_title(locked), planned_usd=total['plan'], actual_usd=total['actual'])
        record.save(update_fields=['case', 'updated_at'])
    return record.case
