"""The broker's working tools on a request (9.23): notes, the call reminder, hand-over, speed of the answer."""
import logging
from datetime import datetime, time, timedelta
from statistics import median
from zoneinfo import ZoneInfo

from celery.exceptions import SoftTimeLimitExceeded
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from audit.models import AuditAction, AuditLog
from audit.services import target_label
from notifications.models import Notification
from notifications.services import notify

from .models import Lead, LeadNote, LeadReminder, LeadStatus, ReminderStatus
from .services import CLOSED_STATUSES, InvalidTransition, check_owner, lock_accounts, set_assignee

logger = logging.getLogger(__name__)

KYIV = ZoneInfo('Europe/Kyiv')
REMINDER_MAX_AHEAD = timedelta(days=365)
REMINDER_BATCH = 200
RESPONSE_WINDOW = timedelta(days=30)


class NotABroker(Exception):
    """The chosen colleague is not an active broker (API answers 400)."""


class Erased(Exception):
    """The client's data were erased, nothing new is written about them (API answers 409)."""


class NoOpenReminder(Exception):
    """There is nothing to finish or cancel (API answers 404)."""


def active_brokers():
    user_model = get_user_model()
    return user_model.objects.filter(
        role=user_model.Role.BROKER, is_active=True, is_banned=False, deleted_at__isnull=True,
    ).order_by('first_name', 'last_name', 'pk')


def _locked(lead: Lead, *accounts) -> Lead:
    lock_accounts(*accounts)
    return Lead.objects.select_for_update().get(pk=lead.pk)


def _refuse_erased(locked: Lead) -> None:
    if locked.anonymized_at:
        raise Erased()


def add_note(lead: Lead, text: str, *, by) -> LeadNote:
    """Any broker may add one, also to a colleague's request: a note changes nothing that is already there."""
    with transaction.atomic():
        locked = _locked(lead, by.pk)
        _refuse_erased(locked)
        return LeadNote.objects.create(lead=locked, author=by, text=text)


def _open_reminder(lead: Lead) -> LeadReminder | None:
    return LeadReminder.objects.select_for_update().filter(lead=lead, status=ReminderStatus.OPEN).first()


def set_reminder(lead: Lead, remind_at: datetime, *, by, is_admin: bool = False) -> None:
    """Set the reminder or move the open one. Whoever sets the time gets the notice."""
    with transaction.atomic():
        locked = _locked(lead, by.pk)
        check_owner(locked, by, is_admin)
        _refuse_erased(locked)
        reminder = _open_reminder(locked) or LeadReminder(lead=locked)
        if reminder.remind_at != remind_at:
            reminder.handled_at = reminder.notified_at = None
        reminder.remind_at, reminder.author = remind_at, by
        reminder.save()


def close_reminder(lead: Lead, status: str, *, by, is_admin: bool = False) -> None:
    with transaction.atomic():
        locked = _locked(lead, by.pk)
        check_owner(locked, by, is_admin)
        reminder = _open_reminder(locked)
        if reminder is None:
            raise NoOpenReminder()
        reminder.status = status
        reminder.save(update_fields=['status', 'updated_at'])


def hand_over(lead: Lead, assignee_id: int | None, *, by, is_admin: bool = False) -> None:
    """Pass the request to another active broker, or release it (`assignee_id=None`). The status stays."""
    with transaction.atomic():
        locked = _locked(lead, by.pk, assignee_id)
        check_owner(locked, by, is_admin)
        if locked.status in CLOSED_STATUSES:
            raise InvalidTransition('Заявку закрито, змінити відповідального не можна')
        if assignee_id == locked.assigned_to_id:
            return
        assignee = None
        if assignee_id is not None:
            assignee = active_brokers().filter(pk=assignee_id).first()
            if assignee is None:
                raise NotABroker()
        set_assignee(locked, assignee, by=by)


def assignment_history(lead: Lead) -> list[dict]:
    """Newest first; `by`, `from_user` and `to_user` are users or None. Two queries whatever the length."""
    target_type, target_id, _ = target_label(lead)
    entries = list(AuditLog.objects.filter(
        target_type=target_type, target_id=target_id, action=AuditAction.LEAD_ASSIGN,
    ).order_by('-created_at', '-pk'))
    ids = {entry.actor_id for entry in entries}
    ids |= {side['assigned_to'] for entry in entries for side in (entry.before, entry.after)}
    users = get_user_model().objects.in_bulk(ids - {None})
    return [
        {
            'id': entry.pk, 'created_at': entry.created_at, 'by': users.get(entry.actor_id),
            'from_user': users.get(entry.before['assigned_to']), 'to_user': users.get(entry.after['assigned_to']),
        }
        for entry in entries
    ]


def end_of_today(now: datetime | None = None) -> datetime:
    """The next Kyiv midnight."""
    day = (now or timezone.now()).astimezone(KYIV).date()
    return datetime.combine(day + timedelta(days=1), time.min, tzinfo=KYIV)


def due_today() -> Q:
    """Requests with an open reminder for today or an earlier day."""
    return Q(pk__in=LeadReminder.objects.filter(
        status=ReminderStatus.OPEN, remind_at__lt=end_of_today()).values('lead_id'))


def median_response_minutes(now: datetime | None = None) -> int | None:
    """Median time to the first status change made by a person, over requests of the last 30 days.

    Repeats and spam do not count, as in the «unanswered» reports.
    """
    since = (now or timezone.now()) - RESPONSE_WINDOW
    rows = Lead.objects.filter(
        created_at__gte=since, first_response_at__isnull=False, duplicate_of__isnull=True,
    ).exclude(status=LeadStatus.SPAM).values_list('created_at', 'first_response_at')
    seconds = [(answered - created).total_seconds() for created, answered in rows]
    return round(median(seconds) / 60) if seconds else None


def _may_be_reminded(user) -> bool:
    """The role may have gone, or the account been closed, since the reminder was set."""
    return bool(user and user.is_active and not user.is_banned and user.deleted_at is None
                and (user.is_broker or user.is_admin_role))


def _send_one(pk: int, now: datetime) -> int:
    due = LeadReminder.objects.filter(pk=pk, status=ReminderStatus.OPEN, handled_at__isnull=True, remind_at__lte=now)
    seen = due.values('author_id', 'lead_id').first()
    if seen is None:
        return 0
    with transaction.atomic():
        # Account, request, reminder: the order of lock_accounts, so the notice cannot deadlock with an erasure.
        lock_accounts(seen['author_id'])
        lead = Lead.objects.select_for_update().get(pk=seen['lead_id'])
        # Read again under the locks: meanwhile it may be done, cancelled, sent or passed to another author
        # (then the next run takes it).
        reminder = due.select_for_update(of=('self',)).select_related('author').filter(
            author_id=seen['author_id']).first()
        if reminder is None:
            return 0
        allowed = _may_be_reminded(reminder.author)
        reminder.handled_at = now
        reminder.notified_at = now if allowed else None
        reminder.save(update_fields=['handled_at', 'notified_at', 'updated_at'])
        if not allowed:
            return 0
        # Only the code of the request: the notice goes to Telegram too.
        notify(reminder.author_id, Notification.Type.LEAD_REMINDER, {'number': lead.public_id},
               f'/broker/leads/{lead.pk}')
    return 1


def send_due_reminders(now: datetime | None = None) -> int:
    """One notice per due reminder. A handled one is not found again, also by a worker that waited for it."""
    now = now or timezone.now()
    due = LeadReminder.objects.filter(status=ReminderStatus.OPEN, handled_at__isnull=True, remind_at__lte=now)
    sent = 0
    for pk in list(due.order_by('remind_at', 'pk').values_list('pk', flat=True)[:REMINDER_BATCH]):
        try:
            sent += _send_one(pk, now)
        except SoftTimeLimitExceeded:
            raise
        except Exception as exc:  # one broken row does not stop the others
            logger.warning('lead.reminder pk=%s error=%s', pk, type(exc).__name__)
    return sent
