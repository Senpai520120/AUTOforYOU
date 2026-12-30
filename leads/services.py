"""Lead business logic: creation, status change, number AFY-YYYY-NNNN, qualification, journal to the group."""
import calendar
import html
import logging
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import DatabaseError, connection, models, transaction
from django.db.models import F, Q, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from audit.models import AuditAction
from audit.services import log_action
from core.phones import normalize_phone
from landings.services import lead_calculation_snapshot
from local_listings.antispam import detect_contacts, visible
from metrics import services as metrics_services
from metrics.models import MetricKey
from notifications.models import MarketingSettings
from notifications.services import notify
from site_settings.models import SiteSettings
from users.consents import record_consents
from users.models import ConsentDocument, ConsentMethod

from .models import (
    DealActual,
    Lead,
    LeadCommission,
    LeadCounter,
    LeadJournalSettings,
    LeadNote,
    LeadPartnerStatusChange,
    LeadReminder,
    LeadSource,
    LeadStatus,
    LeadStatusChange,
    Qualification,
    ReminderStatus,
)
from .validators import clean_attribution

logger = logging.getLogger(__name__)

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    LeadStatus.NEW: {LeadStatus.IN_PROGRESS, LeadStatus.REJECTED, LeadStatus.SPAM},
    LeadStatus.IN_PROGRESS: {LeadStatus.CONTRACT, LeadStatus.REJECTED},
    LeadStatus.CONTRACT: {LeadStatus.CAR_BOUGHT, LeadStatus.REJECTED},
    LeadStatus.CAR_BOUGHT: {LeadStatus.IN_TRANSIT, LeadStatus.REJECTED},
    LeadStatus.IN_TRANSIT: {LeadStatus.CUSTOMS},
    LeadStatus.CUSTOMS: {LeadStatus.DELIVERED},
    LeadStatus.DELIVERED: set(),
    LeadStatus.REJECTED: set(),
    LeadStatus.SPAM: set(),
}

# Fields accepted from data (the service sets the rest itself).
_DATA_FIELDS = (
    'name', 'email', 'contact_method', 'contact_handle', 'comment', 'landing_slug',
    'budget_usd', 'needed_when', 'city', 'vehicle_label',
)

_PHONE_LOCK_SPACE = 9102  # advisory locks: 9101 is taken by the VIN in local_listings/services.py

PARTNER_CONSENT_TEMPLATE = 'Погоджуюсь на передачу моїх контактних даних партнеру: {partner}'


class InvalidTransition(Exception):
    pass


class AlreadyTaken(Exception):
    """Another broker has already taken the lead (the API answers 409)."""


class PartnerNotConfigured(Exception):
    """SiteSettings.partner_name is empty: leads are not accepted (the API answers 503)."""


class PartnerChanged(Exception):
    """The partner is no longer the one the caller showed for consent."""


class AccountGone(Exception):
    """The account of the sender was erased or switched off while the request was on its way (API answers 401)."""


class KeyConflict(Exception):
    """
    The idempotency key is already taken by a lead with another phone (the API answers 409, without the
    data of the other lead).
"""


def notify_new_lead(lead_id: int) -> None:
    """Personal notification to the broker (2.2). No personal data in the log."""
    from .tasks import notify_broker_new_lead
    notify_broker_new_lead.delay(lead_id)


def notify_journal(lead_id: int) -> None:
    """Journal to the partner group (2.15): a separate send, it does not affect the broker notification."""
    from .tasks import send_journal_task
    send_journal_task.delay(lead_id)


def confirm_to_client(lead_id: int) -> None:
    """Letter with the request code to the client's own address (10.14)."""
    from .client_mail import send_lead_confirmation
    send_lead_confirmation(lead_id)


def client_status(status: str) -> str:
    """The status as the client sees it: the service spam mark reads as a refusal."""
    return LeadStatus.REJECTED.value if status == LeadStatus.SPAM else status


def notify_client_status(user_id: int, public_id: str, status: str) -> None:
    """In-app and Telegram notice to the account of the request. No personal data in it."""
    try:
        notify(user_id, 'lead_status', {'number': public_id, 'status': LeadStatus(status).label}, '/me/leads')
    except Exception:
        logger.exception('lead.client_notify_failed public_id=%s', public_id)


def record_metric(event: str) -> None:
    """Server counters (8.7): 'lead_created' -> metrics.lead. Does not fail, no personal data."""
    if event == 'lead_created':
        metrics_services.record_metric(MetricKey.LEAD)
    else:
        logger.info('metric event=%s', event)


def _after_commit(lead_id: int, is_duplicate: bool = False) -> None:
    # A notification failure must not break lead creation; only lead_id goes into the log.
    # Repeat (10.13): the broker gets the notice with a mark and the partner gets a journal entry with a mark
    # (this is a transfer
    # of personal data; consent is recorded as for an ordinary lead), but it does not inflate the funnel (the
    # lead_created metric).
    hooks = [(notify_new_lead, (lead_id,)), (notify_journal, (lead_id,))]
    if not is_duplicate:
        hooks.append((record_metric, ('lead_created',)))
        hooks.append((confirm_to_client, (lead_id,)))
    for hook, args in hooks:
        try:
            hook(*args)
        except Exception:
            logger.exception('lead.hook_failed lead_id=%s hook=%s', lead_id, getattr(hook, '__name__', 'hook'))


def _next_public_id(year: int) -> str:
    counter, _ = LeadCounter.objects.get_or_create(year=year)
    counter = LeadCounter.objects.select_for_update().get(pk=year)
    counter.last_number += 1
    counter.save(update_fields=['last_number'])
    return f'AFY-{year}-{counter.last_number:04d}'


def add_months(dt: datetime, months: int) -> datetime:
    """dt + months; if that day does not exist (31 August + 6), the last day of the month is taken."""
    index = dt.month - 1 + months
    year, month = dt.year + index // 12, index % 12 + 1
    return dt.replace(year=year, month=month, day=min(dt.day, calendar.monthrange(year, month)[1]))


def lead_total_usd_full(lead) -> str | None:
    """Full sum «з розмитненням» from the snapshot (10.1); for old snapshots — the previous total_usd."""
    full = (lead.calculation_snapshot or {}).get('total_usd_full')
    if full:
        return str(full)
    return str(lead.total_usd) if lead.total_usd is not None else None


def build_calculation_snapshot(calculation) -> dict:
    if calculation is None:
        return {}
    return {
        'calculation_id': calculation.pk,
        'created_at': calculation.created_at.isoformat(),
        'is_estimate': calculation.is_estimate,
        'inputs_snapshot': calculation.inputs_snapshot,
        'rates_snapshot': calculation.rates_snapshot,
        'breakdown': calculation.breakdown,
        'total_usd': str(calculation.total_usd),
        'total_usd_full': (calculation.breakdown or {}).get('total_usd_full'),
        'total_uah': str(calculation.total_uah),
    }


def find_replay(key, phone: str) -> Lead | None:
    """Lead with this idempotency key (an exact resend) or None.
    The key is taken by another phone: KeyConflict (the data of the found lead is not revealed)."""
    lead = Lead.objects.filter(idempotency_key=key).first()
    if lead is None:
        return None
    if lead.phone != phone:
        raise KeyConflict()
    return lead


def _lock_phone(phone: str) -> None:
    """Two requests of one person sent at once wait for each other, or neither would see the other as its repeat."""
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s, hashtext(%s))', [_PHONE_LOCK_SPACE, phone])


def find_phone_duplicate(phone: str, now=None) -> Lead | None:
    """Root lead of the LEAD_DUPLICATE_WINDOW_MINUTES window with the same normalized phone, or None.
    Closed requests and repeats of a closed root do not count: nobody would answer such a repeat.
    Window 0 turns the check off. Boundary: a lead exactly N minutes ago is already outside the window. If
    the earliest lead
    of the window is itself a repeat, its root is taken (the chain does not grow)."""
    window = int(getattr(settings, 'LEAD_DUPLICATE_WINDOW_MINUTES', 0) or 0)
    if window <= 0 or not phone:
        return None
    now = now or timezone.now()
    first = Lead.objects.filter(phone=phone, created_at__gt=now - timedelta(minutes=window)) \
        .exclude(status__in=CLOSED_STATUSES).exclude(duplicate_of__status__in=CLOSED_STATUSES) \
        .select_related('duplicate_of').order_by('created_at', 'pk').first()
    if first is None:
        return None
    return first.duplicate_of or first


def lead_source(requested, *, calculation, listing, landing, local_listing):
    """Entry point of a request: a landing page or an ad decides it, then the client, then what is attached.

    None when nothing tells it.
    """
    if landing is not None:
        return LeadSource.LANDING
    if local_listing is not None:
        return LeadSource.LOCAL_LISTING
    if requested in LeadSource.values:
        return requested
    if calculation is not None:
        return LeadSource.CALCULATOR
    if listing is not None:
        return LeadSource.LISTING
    return None


def create_lead(*, user, data: dict, calculation=None, listing=None, landing=None, local_listing=None,
                idempotency_key=None, consent_method=ConsentMethod.LEAD_FORM, expected_partner=None) -> Lead:
    """Creates a lead. data is already validated by the serializer; the phone and attribution
    are normalized again (idempotently). Raises PartnerNotConfigured when partner_name is empty.
    idempotency_key (UUID) is saved; the same phone within the window gives a repeat lead (duplicate_of).
    The race on the key is caught by the caller (IntegrityError on the unique index)."""
    if calculation is not None and calculation.user_id is not None and (
            user is None or not getattr(user, 'is_authenticated', False) or calculation.user_id != user.pk):
        raise ValueError('Розрахунок належить іншому користувачу')
    partner_name = SiteSettings.load().partner_name.strip()
    if not partner_name:
        raise PartnerNotConfigured()
    if expected_partner is not None and expected_partner != partner_name:
        raise PartnerChanged()

    fields = {k: data[k] for k in _DATA_FIELDS if data.get(k) not in (None, '')}
    fields.update(clean_attribution(data))
    if user is not None and not getattr(user, 'is_authenticated', False):
        user = None

    source = lead_source(
        data.get('source'), calculation=calculation, listing=listing, landing=landing, local_listing=local_listing,
    ) or LeadSource.LANDING
    if listing is not None:
        # With a lot, the server builds the signature: the client's value is not trusted.
        vehicle = listing.vehicle
        fields['vehicle_label'] = f'{vehicle.make} {vehicle.model}'.strip()[:150]

    if local_listing is not None:
        fields['vehicle_label'] = f'{local_listing.make} {local_listing.model} {local_listing.year}'[:150]

    snapshot = build_calculation_snapshot(calculation)
    total_usd = calculation.total_usd if calculation else None
    total_uah = calculation.total_uah if calculation else None
    if landing is not None:
        # landing = (page, calculation): the server computes the amounts from the page inputs; client values are not
        # trusted.
        page, calc = landing
        snapshot = lead_calculation_snapshot(page, calc)
        total_usd, total_uah = Decimal(calc['total_usd']), Decimal(calc['total_uah'])
        fields['landing_slug'] = page.slug
        fields['vehicle_label'] = page.title[:150]

    now = timezone.now()
    journal_cfg = LeadJournalSettings.get_solo()
    budget = fields.get('budget_usd')
    if budget is not None:
        # Automatic answer to the budget question; the broker can correct it by hand.
        fields['q_budget_ok'] = Decimal(str(budget)) >= journal_cfg.hot_budget_usd
    phone = normalize_phone(data.get('phone'))
    with transaction.atomic():
        if user is not None:
            _lock_live_account(user.pk)
        _lock_phone(phone)
        original = find_phone_duplicate(phone, now)
        lead = Lead.objects.create(
            idempotency_key=idempotency_key,
            duplicate_of=original,
            attribution_until=add_months(now, journal_cfg.attribution_window_months),
            public_id=_next_public_id(now.year),
            user=user,
            phone=phone,
            source=source,
            calculation=calculation,
            listing=listing,
            local_listing=local_listing,
            calculation_snapshot=snapshot,
            total_usd=total_usd,
            total_uah=total_uah,
            status=LeadStatus.NEW,
            consent_at=now,
            partner_name=partner_name,
            partner_consent_at=now,
            partner_consent_text=PARTNER_CONSENT_TEMPLATE.format(partner=partner_name)[:500],
            **fields,
        )
        LeadStatusChange.objects.create(lead=lead, from_status='', to_status=LeadStatus.NEW, changed_by=user)
        # Consent log (1.14): the same documents as the snapshot on Lead; contacts are not copied.
        documents = [ConsentDocument.LEAD_PROCESSING, ConsentDocument.PARTNER_TRANSFER]
        # The mailing consent is separate and only counts with an address to mail to and a published text (10.14).
        # A repeat gets no letter, so its address would get no unsubscribe link. An address that has opted out stays
        # out: anybody can send a request with it, only the link in a letter takes the opt-out back.
        opted_out = lead.email and Lead.objects.filter(
            email__iexact=lead.email, marketing_unsubscribed_at__isnull=False).exists()
        if opted_out:
            lead.marketing_unsubscribed_at = now
            lead.save(update_fields=['marketing_unsubscribed_at'])
        elif data.get('marketing_consent') and lead.email and original is None and MarketingSettings.current_text():
            documents.append(ConsentDocument.MARKETING)
        record_consents(user, documents, consent_method, lead=lead, partner_name=partner_name)
        lead_id = lead.pk
        is_duplicate = original is not None
        transaction.on_commit(lambda: _after_commit(lead_id, is_duplicate))
    if is_duplicate:
        logger.info('lead.dedup reason=phone_window public_id=%s original=%s', lead.public_id, original.public_id)
    return lead


CLOSED_STATUSES = (LeadStatus.DELIVERED, LeadStatus.REJECTED, LeadStatus.SPAM)


def lock_accounts(*ids) -> None:
    """One lock order everywhere: accounts, then the request, then its reminder.

    users.services.anonymize_user holds the account while it goes through the rows below it. The lock is the one
    of a change of non-key fields: it waits for that erasure and lets the journals keep referring to the account.
    Ids that are not numbers (nothing chosen) are skipped.
    """
    wanted = [int(pk) for pk in ids if str(pk).isdigit()]
    list(get_user_model().objects.select_for_update(no_key=True).filter(pk__in=wanted)
         .order_by('pk').values_list('pk', flat=True))


def _lock_live_account(user_id) -> None:
    """Waits for a running erasure of the account and refuses: nothing may be stored for it afterwards."""
    lock_accounts(user_id)
    if not get_user_model().objects.filter(pk=user_id, is_active=True, deleted_at__isnull=True).exists():
        raise AccountGone()


def change_status(lead: Lead, new_status: str, *, by, note: str = '', force: bool = False) -> Lead:
    """Changes the status and writes the journal. force — reopening (admin only, the caller decides)."""
    if new_status not in LeadStatus.values:
        raise InvalidTransition(f'Невідомий статус: {new_status}')
    with transaction.atomic():
        lock_accounts(getattr(by, 'pk', None))
        locked = Lead.objects.select_for_update().get(pk=lead.pk)
        old = locked.status
        if old == new_status:
            raise InvalidTransition('Статус не змінився')
        if note and locked.anonymized_at:
            raise InvalidTransition('Дані клієнта стерто: статус можна змінити лише без нотатки')
        if not force and new_status not in ALLOWED_TRANSITIONS.get(old, set()):
            raise InvalidTransition(f'Перехід {old} -> {new_status} неприпустимий')
        locked.status = new_status
        fields = ['status', 'updated_at']
        if old == LeadStatus.NEW and new_status != LeadStatus.SPAM and locked.first_response_at is None:
            locked.first_response_at = timezone.now()
            fields.append('first_response_at')
        locked.save(update_fields=fields)
        if new_status in CLOSED_STATUSES:
            LeadReminder.objects.filter(lead=locked, status=ReminderStatus.OPEN).update(
                status=ReminderStatus.CANCELLED, updated_at=timezone.now())
        LeadStatusChange.objects.create(
            lead=locked, from_status=old, to_status=new_status,
            changed_by=by if getattr(by, 'is_authenticated', False) else None,
            note=(f'Відкрито знову: {note}' if force else note)[:500],
        )
        # A lead marked as spam is never written about; unmarking it to a refusal changes nothing for the client.
        if locked.user_id and new_status != LeadStatus.SPAM and client_status(old) != new_status:
            user_id, public_id = locked.user_id, locked.public_id
            transaction.on_commit(lambda: notify_client_status(user_id, public_id, new_status))
    lead.status = locked.status
    lead.first_response_at = locked.first_response_at
    lead.updated_at = locked.updated_at
    return lead


def allowed_transitions(status: str) -> list[str]:
    """
    Allowed transitions from a status, in LeadStatus order (for the cabinet, without duplication on the
    front end).
"""
    allowed = ALLOWED_TRANSITIONS.get(status, set())
    return [s for s in LeadStatus.values if s in allowed]


def take_lead(lead: Lead, by) -> Lead:
    """
    «Взяти в роботу» (take into work): assigns `by` and moves new -> in_progress. A repeat by the same
    user is idempotent.
"""
    with transaction.atomic():
        lock_accounts(by.pk)
        locked = Lead.objects.select_for_update().get(pk=lead.pk)
        if locked.assigned_to_id is not None and locked.assigned_to_id != by.pk:
            raise AlreadyTaken()
        if locked.status in CLOSED_STATUSES:
            raise InvalidTransition('Заявку закрито, взяти її в роботу не можна')
        if locked.assigned_to_id != by.pk:
            set_assignee(locked, by, by=by)
        if locked.status == LeadStatus.NEW:
            change_status(locked, LeadStatus.IN_PROGRESS, by=by)
    lead.assigned_to = locked.assigned_to
    lead.status = locked.status
    lead.first_response_at = locked.first_response_at
    lead.updated_at = locked.updated_at
    return lead


def check_owner(locked: Lead, by, is_admin: bool) -> None:
    """A request of another broker is changed by an admin only."""
    if not is_admin and locked.assigned_to_id not in (None, by.pk):
        raise AlreadyTaken()


def log_assignment(lead: Lead, before_id: int | None, after_id: int | None, *, by) -> None:
    """Who handed the request to whom and when; ids only, so the journal stays free of personal data."""
    log_action(by, AuditAction.LEAD_ASSIGN, lead,
               before={'assigned_to': before_id}, after={'assigned_to': after_id})


def set_assignee(locked: Lead, user, *, by) -> None:
    """The one place that changes the responsible person (None releases). The caller holds the locks."""
    before_id = locked.assigned_to_id
    locked.assigned_to = user
    locked.save(update_fields=['assigned_to', 'updated_at'])
    log_assignment(locked, before_id, locked.assigned_to_id, by=by)
    _move_reminder(locked, user)


def _move_reminder(locked: Lead, user) -> None:
    """The call is the responsible person's job, so is the notice about it; nobody responsible, no call."""
    reminder = LeadReminder.objects.select_for_update().filter(lead=locked, status=ReminderStatus.OPEN).first()
    if reminder is None:
        return
    if user is None:
        reminder.status = ReminderStatus.CANCELLED
    elif reminder.author_id != user.pk:
        reminder.author = user
        # Look at it again for the new author, unless the notice about this time has already gone out.
        if reminder.remind_at > timezone.now() or reminder.notified_at is None:
            reminder.handled_at = None
    reminder.save()


def broker_change_status(lead: Lead, new_status: str, *, by, note: str = '', is_admin: bool = False) -> Lead:
    """Status change from the cabinet: a lead assigned to someone else is changed only by admin.
    A move from new assigns the lead to `by` automatically (like take). force is not accepted."""
    with transaction.atomic():
        lock_accounts(by.pk)
        locked = Lead.objects.select_for_update().get(pk=lead.pk)
        check_owner(locked, by, is_admin)
        change_status(locked, new_status, by=by, note=note)
        if locked.assigned_to_id is None:
            set_assignee(locked, by, by=by)
    lead.assigned_to = locked.assigned_to
    lead.status = locked.status
    lead.first_response_at = locked.first_response_at
    lead.updated_at = locked.updated_at
    return lead


def set_partner_status(lead: Lead, value: str, *, by, is_admin: bool = False) -> Lead:
    """
    The partner status is set by hand; each change is written to the journal (the lead status does not
    change).
"""
    with transaction.atomic():
        lock_accounts(by.pk)
        locked = Lead.objects.select_for_update().get(pk=lead.pk)
        check_owner(locked, by, is_admin)
        old = locked.partner_status
        if old != value:
            locked.partner_status = value
            locked.save(update_fields=['partner_status', 'updated_at'])
            LeadStatusChange.objects.create(
                lead=locked, from_status=locked.status, to_status=locked.status, changed_by=by,
                note=f'partner: {old or "—"} → {value or "—"}'[:500],
            )
            LeadPartnerStatusChange.objects.create(lead=locked, from_status=old, to_status=value, changed_by=by)
    lead.partner_status = locked.partner_status
    lead.updated_at = locked.updated_at
    return lead


Q_FIELDS = ('q_budget_ok', 'q_term_ok', 'q_knows_repair', 'q_ready_deposit')


def compute_qualification(lead: Lead, cfg: LeadJournalSettings | None = None) -> str:
    """
    hot: «так» answers are at least hot_min_score out of four; cold: all answered, but fewer; otherwise
    unrated.
"""
    cfg = cfg or LeadJournalSettings.get_solo()
    answers = [getattr(lead, f) for f in Q_FIELDS]
    if any(a is None for a in answers):
        return Qualification.UNRATED
    return Qualification.HOT if sum(answers) >= cfg.hot_min_score else Qualification.COLD


def qualify_lead(lead: Lead, answers: dict, *, by, is_admin: bool = False) -> Lead:
    """Records the answers (keys Q_FIELDS; None clears them) and recalculates qualification by the admin
thresholds.
    If the budget question was not answered but the budget is known, the answer is computed automatically."""
    unknown = set(answers) - set(Q_FIELDS)
    if unknown:
        raise ValueError(f'Невідомі поля: {sorted(unknown)}')
    cfg = LeadJournalSettings.get_solo()
    with transaction.atomic():
        lock_accounts(by.pk)
        locked = Lead.objects.select_for_update().get(pk=lead.pk)
        check_owner(locked, by, is_admin)
        for key, value in answers.items():
            setattr(locked, key, value)
        if locked.q_budget_ok is None and locked.budget_usd is not None:
            locked.q_budget_ok = locked.budget_usd >= cfg.hot_budget_usd
        locked.qualification = compute_qualification(locked, cfg)
        locked.save(update_fields=[*Q_FIELDS, 'qualification', 'updated_at'])
    for f in (*Q_FIELDS, 'qualification', 'updated_at'):
        setattr(lead, f, getattr(locked, f))
    return lead


# Phone-like: 7+ digits with no letters between them, whatever else separates them; «Mazda 3 2019» has too few.
_PHONE_LIKE = re.compile(r'\d(?:[\W_]*\d){6,}')
# A nickname named by its network: detect_contacts() wants a space or a colon and knows messengers only.
_NETWORK_NICK = re.compile(
    r'(?<![^\W_])(?:instagram|інстаграм|insta|інста|facebook|фейсбук|fb|skype|скайп|tiktok|тікток'
    r'|telegram|телеграм|tg|viber|вайбер|whatsapp|ватсап)[\W_]+[a-z][a-z0-9_.]{2,}',
    re.IGNORECASE,
)
_LINK_MARKERS = ('/', 'http', 't.me', 'www.')
_CAR_YEAR = re.compile(r'(19|20)\d{2}')
NOT_SET = 'не вказано'


def journal_safe(value: str) -> str:
    """
    Free text to the group: 7+ digits in a row (with separators), @, e-mail, links and nicknames -> «не
    вказано».
"""
    value = (value or '').strip()
    text = visible(value)
    low = text.lower()
    if (not value or '@' in text or any(m in low for m in _LINK_MARKERS) or _PHONE_LIKE.search(text)
            or _NETWORK_NICK.search(text) or detect_contacts(text)):
        return NOT_SET
    return value[:100]


def _journal_car(lead: Lead) -> str:
    """Make/model only from the lot or the calculation, not from the client's vehicle_label."""
    if lead.listing_id:
        vehicle = lead.listing.vehicle
        return journal_safe(f'{vehicle.make} {vehicle.model}')
    if lead.local_listing_id:
        ad = lead.local_listing
        return _car_with_year(f'{ad.make} {ad.model}', ad.year)
    inputs = (lead.calculation_snapshot or {}).get('inputs_snapshot') or {}
    name = ' '.join(str(inputs[k]) for k in ('make', 'model') if inputs.get(k))
    return _car_with_year(name, inputs.get('year'))


def _car_with_year(name: str, year) -> str:
    """The year is added after the check: digits of a model next to it read as a phone («BMW 530 2021»)."""
    name = name.strip()
    year = str(year) if _CAR_YEAR.fullmatch(str(year)) else ''
    if not name:
        return year or NOT_SET
    safe = journal_safe(name)
    return safe if safe == NOT_SET else f'{safe} {year}'.strip()


def journal_text(lead: Lead) -> str:
    """Text for the partner group from an allowlist: AFY-ID, car, budget, city, UTC time.
    Name, phone, email, comment and links never go here."""
    from . import notify
    budget = f'${notify._money(lead.budget_usd)}' if lead.budget_usd is not None else NOT_SET
    when = lead.created_at.astimezone(UTC).strftime('%Y-%m-%d %H:%M')
    lines = [f'🧾 <b>Заявка {html.escape(lead.public_id)}</b>']
    if lead.duplicate_of_id:
        lines.append(f'🔁 Повтор заявки {html.escape(lead.duplicate_of.public_id)}')
    lines += [
        f'🚗 {html.escape(_journal_car(lead))}',
        f'💵 Бюджет: {html.escape(budget)}',
        f'📍 Місто: {html.escape(journal_safe(lead.city))}',
        f'🕒 {when} UTC',
    ]
    return '\n'.join(lines)


SENDING_STALE = timedelta(minutes=5)
_JOURNAL_SENT_KEY = 'lead:journal:sent:{}'
_JOURNAL_SENT_TTL = 8 * 24 * 3600  # longer than resend_journal looks back


def _save_journal_message(lead_id: int, message_id: int) -> None:
    Lead.objects.filter(pk=lead_id).update(
        journal_message_id=message_id, journal_sent_at=timezone.now(), journal_sending_at=None)


def send_journal_message(lead_id: int) -> str:
    """Sends the entry to LEAD_JOURNAL_CHAT_ID and saves journal_message_id.
    Returns: sent / already_sent / in_progress / disabled / not_found / failed (failed - retry) /
    unsaved (delivered, but the id is not saved: the next run will add it from the cache; no second message).
    The send runs outside the transaction: the journal_sending_at mark is set atomically before it.
    Exceptions are not propagated; only lead_id and the error class go into the log."""
    from telegram_bot import sender
    from telegram_bot.provider import telegram_configured

    chat_id = str(getattr(settings, 'LEAD_JOURNAL_CHAT_ID', '') or '').strip()
    if not chat_id or not telegram_configured():
        return 'disabled'
    now = timezone.now()
    claimed = Lead.objects.filter(pk=lead_id, journal_message_id__isnull=True).filter(
        Q(journal_sending_at__isnull=True) | Q(journal_sending_at__lt=now - SENDING_STALE),
    ).update(journal_sending_at=now)
    if not claimed:
        lead = Lead.objects.filter(pk=lead_id).values('journal_message_id').first()
        if lead is None:
            return 'not_found'
        return 'already_sent' if lead['journal_message_id'] is not None else 'in_progress'
    sent_key = _JOURNAL_SENT_KEY.format(lead_id)
    try:
        if (sent_id := cache.get(sent_key)) is not None:
            _save_journal_message(lead_id, sent_id)
            return 'already_sent'
        lead = Lead.objects.select_related('listing__vehicle', 'duplicate_of').get(pk=lead_id)
        result = sender.send_message(chat_id, journal_text(lead), demo_body=f'lead #{lead_id}')
        if not result.ok or result.message_id is None:
            logger.warning('lead.journal lead_id=%s reason=%s', lead_id, result.reason or 'no_message_id')
            raise RuntimeError('send_failed')
    except Exception as exc:
        if str(exc) != 'send_failed':
            logger.warning('lead.journal lead_id=%s error=%s', lead_id, type(exc).__name__)
        Lead.objects.filter(pk=lead_id).update(journal_sending_at=None)
        return 'failed'
    # Telegram has the message: from here on nothing may release the lead for another send.
    try:
        _save_journal_message(lead_id, result.message_id)
    except DatabaseError as exc:
        logger.error('lead.journal lead_id=%s sent, id not saved: %s', lead_id, type(exc).__name__)
        cache.set(sent_key, result.message_id, _JOURNAL_SENT_TTL)
        return 'unsaved'
    return 'sent'


# ─── Anonymization on account deletion (1.8) ─────────────────────────────────

def erase_leads(queryset) -> int:
    """Erases contacts in leads, unlinks them from the account and sets the anonymized_at mark.

    Does not touch what is needed for partner reconciliation and proof of consent (2.15):
    public_id, partner_name/partner_status, journal_message_id, attribution_until,
    calculation_snapshot, UTM, status journals (except the text of notes) and exports, ConsentRecord.
    Referrer and page addresses stay: core.attribution already stores them without query and fragment.
    Returns the number of leads.
    """
    from users.display import DELETED_NAME

    with transaction.atomic():
        # Locked first: a note being written for one of these requests waits, and is refused after the erasure.
        ids = list(queryset.select_for_update().order_by('pk').values_list('pk', flat=True))
        # Notes are free text about the client; the append-only manager is bypassed for this one case.
        models.QuerySet(model=LeadNote).filter(lead__in=ids).delete()
        LeadReminder.objects.filter(lead__in=ids).delete()
        # Money of one person's deal, linkable to them by the request number.
        DealActual.objects.filter(lead__in=ids).delete()
        # The journal keeps who, when and which status; the text next to it is about the client.
        # An entry with the same status twice is written by set_partner_status: no free text, needed to compare.
        LeadStatusChange.objects.filter(lead__in=ids).exclude(from_status=F('to_status')).update(note='')
        # The money record stays; the free text next to it may mention the client.
        # updated_at moves so that a form opened earlier cannot write the text back.
        LeadCommission.objects.filter(lead__in=ids).update(note='', document_ref='', updated_at=timezone.now())
        return Lead.objects.filter(pk__in=ids).update(
            name=DELETED_NAME, phone='', email='', contact_handle='', comment='', city='', vehicle_label='', user=None,
            anonymized_at=Coalesce(F('anonymized_at'), Value(timezone.now())),
        )


def anonymize_user_leads(user) -> int:
    """Erasure of the requests of an account that is being deleted."""
    with transaction.atomic():
        erased = erase_leads(Lead.objects.filter(user=user))
        # The account may be a broker's: nobody is left to call at their time.
        LeadReminder.objects.filter(author=user, status=ReminderStatus.OPEN).update(
            status=ReminderStatus.CANCELLED, updated_at=timezone.now())
    return erased


def without_live_account(queryset):
    """Requests not yet erased that no account can take with it: of guests and of accounts already deleted."""
    deleted = get_user_model().objects.filter(deleted_at__isnull=False)
    return queryset.filter(Q(user__isnull=True) | Q(user__in=deleted), anonymized_at__isnull=True)


def erase_guest_leads(queryset, *, by) -> int:
    """The same erasure for requests without a live account, on the person's demand (admin action)."""
    with transaction.atomic():
        lock_accounts(by.pk)
        # Locked by id: the changelist queryset may carry joins that FOR UPDATE refuses.
        leads = list(without_live_account(
            Lead.objects.select_for_update().filter(pk__in=queryset.values('pk'))).order_by('pk'))
        erase_leads(Lead.objects.filter(pk__in=[lead.pk for lead in leads]))
        for lead in leads:
            # The number of the request only: no text and no contacts.
            log_action(by, AuditAction.LEAD_ERASE, lead)
    return len(leads)
