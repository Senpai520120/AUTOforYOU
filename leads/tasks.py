import hashlib
import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from core.tasks import ResilientTask

from . import notify
from .models import Lead, LeadNotificationSettings, NotifyStatus

logger = logging.getLogger(__name__)

MAX_RETRIES = 3


def _mark(lead: Lead, status: str, error: str = '') -> None:
    lead.telegram_status = status
    lead.telegram_error = error[:200]
    fields = ['telegram_status', 'telegram_error']
    if status == NotifyStatus.SENT:
        lead.telegram_sent_at = timezone.now()
        fields.append('telegram_sent_at')
    lead.save(update_fields=fields)


def _release(lead: Lead) -> None:
    Lead.objects.filter(pk=lead.pk, telegram_status=NotifyStatus.SENDING).update(
        telegram_status=NotifyStatus.PENDING)


def _in_app_once(lead: Lead, cfg: LeadNotificationSettings) -> None:
    if not cfg.notify_brokers_in_app or lead.broker_in_app_sent:
        return
    # The flag is set atomically so that a task retry does not double the notifications.
    if Lead.objects.filter(pk=lead.pk, broker_in_app_sent=False).update(broker_in_app_sent=True):
        lead.broker_in_app_sent = True
        title = f'Повторна заявка {lead.public_id}' if lead.duplicate_of_id else f'Нова заявка {lead.public_id}'
        notify.notify_brokers_in_app(title, notify.cabinet_url(lead))


@shared_task(bind=True, name='leads.tasks.notify_broker_new_lead')
def notify_broker_new_lead(self, lead_id: int, force: bool = False):
    """
    Personal notification to the broker: Telegram, then (if Telegram did not deliver) the backup email
    (2.12).
"""
    lead = Lead.objects.select_related('duplicate_of').filter(pk=lead_id).first()
    if lead is None:
        logger.warning('lead.notify lead_id=%s not found', lead_id)
        return {'status': 'not_found'}
    cfg = LeadNotificationSettings.get_solo()
    _in_app_once(lead, cfg)

    result = _telegram_step(self, lead, cfg, force)
    # A Telegram retry (self.retry) does not reach here: the mail goes out after the final result.
    status = result['status']
    if status != 'in_progress':
        telegram_covered = status in ('already_sent', NotifyStatus.SENT) and not force
        # 9.56: «email завжди» (email always) - the mail goes out even when Telegram was delivered; the duplicate is
        # excluded
        # by the idempotency of notify_broker_email via email_status.
        if cfg.email_always or not telegram_covered:
            # The argument is only the lead id: the failed-task record (8.9) stores arguments.
            notify_broker_email.delay(lead_id, force=force)
    return result


def _telegram_step(self, lead: Lead, cfg: LeadNotificationSettings, force: bool) -> dict:
    from telegram_bot.provider import telegram_configured

    lead_id = lead.pk
    if lead.telegram_status == NotifyStatus.SENT and not force:
        return {'status': 'already_sent'}

    chat_id = notify.broker_chat_id()
    backup_id = notify.backup_chat_id()
    if backup_id == chat_id:
        backup_id = ''  # same recipient: no second send
    if not cfg.telegram_enabled or not (chat_id or backup_id) or not telegram_configured():
        logger.warning('lead.notify lead_id=%s telegram not configured', lead_id)
        _mark(lead, NotifyStatus.SKIPPED)
        return {'status': NotifyStatus.SKIPPED}

    try:
        text = notify.render_new_lead_text(lead, cfg.new_lead_template)
    except notify.MessageTooLong:
        logger.warning('lead.notify lead_id=%s message_too_long', lead_id)
        _mark(lead, NotifyStatus.FAILED, 'message_too_long')
        return {'status': NotifyStatus.FAILED}
    except Exception as exc:  # broken template from the admin: {0}, {x.y}
        logger.warning('lead.notify lead_id=%s template_error=%s', lead_id, type(exc).__name__)
        _mark(lead, NotifyStatus.FAILED, 'template_error')
        return {'status': NotifyStatus.FAILED}

    # Telegram rejects non-https links in buttons (dev/localhost), so without https there is no button.
    url = notify.cabinet_url(lead)
    buttons = [{'text': 'Відкрити заявку', 'url': url}] if url.startswith('https://') else None
    # Atomic claim: a second parallel run does not send a duplicate.
    claim = Lead.objects.filter(pk=lead.pk).exclude(telegram_status=NotifyStatus.SENDING)
    if not force:
        claim = claim.exclude(telegram_status=NotifyStatus.SENT)
    if not claim.update(telegram_status=NotifyStatus.SENDING):
        return {'status': 'in_progress'}
    # In eager mode (dev without Redis, tests) self.retry does not restart the task: we retry in a loop.
    eager = bool(getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False))
    if chat_id:
        status, error = _send_one(self, lead, chat_id, text, buttons, eager, allow_retry=True)
    else:
        status, error = NotifyStatus.FAILED, 'no_primary'
    if status == NotifyStatus.FAILED and backup_id:
        # 10.19: the main one did not accept after all attempts (or is not set) — the backup recipient. Only the
        # code goes into the journal.
        backup_status, _ = _send_one(self, lead, backup_id, text, buttons, eager, allow_retry=False)
        if backup_status == NotifyStatus.SENT:
            logger.warning('lead.notify lead_id=%s delivered via backup (%s)', lead_id, error)
            notify.alert_owner_backup_used(lead, error)
            status, error = NotifyStatus.SENT, f'via_backup:{error}'
        else:
            error = f'backup_failed:{error}'
    _mark(lead, status, '' if status == NotifyStatus.SKIPPED else error)
    return {'status': status}


def _send_one(self, lead: Lead, chat_id: str, text: str, buttons, eager: bool, allow_retry: bool) -> tuple[str, str]:
    """
    One delivery to one chat_id: (status, error code). A Celery retry (self.retry) applies only to the
    main one.
"""
    from telegram_bot import sender

    lead_id = lead.pk
    attempts = MAX_RETRIES + 1 if eager else 1
    try:
        for attempt in range(attempts):
            try:
                result = sender.send_message(chat_id, text, buttons=buttons, demo_body=f'lead #{lead_id}')
                break
            except (OSError, ConnectionError):
                if attempt == attempts - 1:
                    raise
    except (OSError, ConnectionError) as exc:
        if eager or not allow_retry or self.request.retries >= MAX_RETRIES:
            logger.warning('lead.notify lead_id=%s failed after retries', lead_id)
            return NotifyStatus.FAILED, type(exc).__name__
        _release(lead)
        raise self.retry(exc=exc, countdown=30, max_retries=MAX_RETRIES)
    except Exception as exc:  # incl. TelegramRetryAfter
        retry_after = getattr(exc, 'retry_after', None)
        if allow_retry and retry_after is not None and self.request.retries < MAX_RETRIES:
            # exc is not passed on: in TelegramRetryAfter the message text may contain personal data.
            _release(lead)
            raise self.retry(countdown=int(retry_after) + 1, max_retries=MAX_RETRIES)
        logger.warning('lead.notify lead_id=%s error=%s', lead_id, type(exc).__name__)
        return NotifyStatus.FAILED, type(exc).__name__

    if result.ok:
        return NotifyStatus.SENT, ''
    status = NotifyStatus.SKIPPED if result.reason == 'not_configured' else NotifyStatus.FAILED
    logger.warning('lead.notify lead_id=%s reason=%s', lead_id, result.reason)
    return status, '' if status == NotifyStatus.SKIPPED else result.reason


def _mark_email(lead: Lead, status: str, error: str = '') -> None:
    lead.email_status = status
    lead.email_error = error[:200]
    fields = ['email_status', 'email_error']
    if status == NotifyStatus.SENT:
        lead.email_sent_at = timezone.now()
        fields.append('email_sent_at')
    lead.save(update_fields=fields)


def _finish_round(lead: Lead) -> None:
    """End of the delivery round: if the lead is not delivered and there is something to retry, we count the
attempt.
    If both channels are not configured, the attempts do not grow (the resend does not loop)."""
    lead.refresh_from_db(fields=['telegram_status', 'email_status'])
    # A working mail must not hide a broken Telegram, and two switched-off channels must not pass unnoticed.
    if lead.telegram_status == NotifyStatus.FAILED and lead.email_status == NotifyStatus.SENT:
        notify.alert_owner_lead_channel(lead, 'telegram_failed')
    elif lead.telegram_status == lead.email_status == NotifyStatus.SKIPPED:
        notify.alert_owner_lead_channel(lead, 'no_channel')
    if NotifyStatus.SENT in (lead.telegram_status, lead.email_status):
        return
    if lead.telegram_status == lead.email_status == NotifyStatus.SKIPPED:
        return
    Lead.objects.filter(pk=lead.pk).update(
        notify_attempts=F('notify_attempts') + 1, last_notify_attempt_at=timezone.now())


@shared_task(bind=True, base=ResilientTask, name='leads.tasks.notify_broker_email')
def notify_broker_email(self, lead_id: int, force: bool = False):
    """Backup mail to the broker via integrations.email.send_email (the single point of sending mail).

    Idempotent by email_status == sent. It runs in the worker, so the mail goes out synchronously within
    the task (timeout EMAIL_TIMEOUT), and the result (sent/failed) is honestly written to the lead.
    The log and email_error hold only lead_id and the error class name, no addresses, name or phone.
    """
    from integrations.email import send_email

    lead = Lead.objects.select_related('duplicate_of').filter(pk=lead_id).first()
    if lead is None:
        return {'status': 'not_found'}
    if lead.email_status == NotifyStatus.SENT and not force:
        return {'status': 'already_sent'}
    claim = Lead.objects.filter(pk=lead.pk).exclude(email_status=NotifyStatus.SENDING)
    if not force:
        claim = claim.exclude(email_status=NotifyStatus.SENT)
    if not claim.update(email_status=NotifyStatus.SENDING):
        return {'status': 'in_progress'}

    status, error = NotifyStatus.FAILED, ''
    try:
        recipients = notify.broker_emails()
        if not recipients:
            status = NotifyStatus.SKIPPED
        else:
            try:
                subject, body = notify.render_new_lead_email(lead, LeadNotificationSettings.get_solo())
            except Exception as exc:  # broken template from the admin
                error = 'template_error'
                logger.warning('lead.email lead_id=%s template_error=%s', lead_id, type(exc).__name__)
            else:
                status, error = _send_to_all(send_email, recipients, subject, body, lead_id)
    except Exception as exc:
        status, error = NotifyStatus.FAILED, type(exc).__name__
        logger.warning('lead.email lead_id=%s error=%s', lead_id, type(exc).__name__)
    finally:
        # Any exit, including an exception: the status must not stay «sending».
        if Lead.objects.filter(pk=lead.pk, email_status=NotifyStatus.SENDING).exists():
            _mark_email(lead, status, error)
    if status == NotifyStatus.SKIPPED:
        logger.warning('lead.email lead_id=%s email not configured', lead_id)
    _finish_round(lead)
    return {'status': status}


def _send_to_all(send_email, recipients, subject, body, lead_id):
    """
    The mail goes to each address; the result is sent if at least one accepted it. Mail not configured —
    skipped.
"""
    ok, skipped, error = 0, 0, ''
    for address in recipients:
        try:
            res = send_email(address, subject, body, sync=True)
        except Exception as exc:
            error = type(exc).__name__
            continue
        if not res.get('configured'):
            skipped += 1
        elif res.get('queued'):
            ok += 1
        else:
            error = str(res.get('error') or 'send_failed')
    if ok:
        # Some addresses did not accept the mail: sent, but the error code is visible in the admin.
        return NotifyStatus.SENT, f'partial:{error}' if error else ''
    if skipped == len(recipients):
        return NotifyStatus.SKIPPED, ''
    logger.warning('lead.email lead_id=%s failed error=%s', lead_id, error)
    return NotifyStatus.FAILED, error or 'send_failed'


RESEND_NOTIFY_BATCH = 50


OWNER_ALERT_WINDOW = timedelta(days=1)  # leads flagged to admins more than a day ago are not sent to the owner
OWNER_ALERT_KEY = 'leads:owner_undelivered_alerted:{}'
OWNER_ALERT_KEY_TTL = 7 * 24 * 3600


def _alert_owner_pending(undelivered, max_attempts: int, now) -> None:
    """One combined alert to the owner about leads he does not know about yet (the sign is a cache key).

    Non-delivery to both channels does not set the key: the next run will retry.
    """
    recent = undelivered.filter(notify_attempts__gte=max_attempts, undelivered_alerted_at__gte=now - OWNER_ALERT_WINDOW)
    leads = list(recent.order_by('pk'))
    known = cache.get_many([OWNER_ALERT_KEY.format(lead.pk) for lead in leads])
    pending = [lead for lead in leads if OWNER_ALERT_KEY.format(lead.pk) not in known][:RESEND_NOTIFY_BATCH]
    if pending and notify.alert_owner_undelivered(pending):
        cache.set_many({OWNER_ALERT_KEY.format(lead.pk): 1 for lead in pending}, OWNER_ALERT_KEY_TTL)


# Batch task: the global limit of 120/180 s (CELERY_TASK_SOFT_TIME_LIMIT) is too small for a large volume,
# so it has its own limit.
@shared_task(base=ResilientTask, name='leads.tasks.resend_undelivered_leads', soft_time_limit=900, time_limit=960)
def resend_undelivered_leads():
    """Periodic resend of the personal notification to the broker (Telegram + email) and the warning to admins.

    Not delivered = no channel is sent. We do not retry if both channels are not configured (nothing to
    retry).
    The selection is under select_for_update(skip_locked) with the attempt timestamp: a second worker does
    not take the same leads.
    """
    now = timezone.now()
    cutoff = now - timedelta(minutes=int(settings.LEAD_NOTIFY_RETRY_MINUTES))
    max_attempts = int(settings.LEAD_NOTIFY_MAX_ATTEMPTS)
    skipped = NotifyStatus.SKIPPED
    undelivered = Lead.objects.exclude(telegram_status=NotifyStatus.SENT).exclude(
        email_status=NotifyStatus.SENT).exclude(telegram_status=skipped, email_status=skipped)

    with transaction.atomic():
        due = undelivered.filter(notify_attempts__lt=max_attempts).filter(
            Q(last_notify_attempt_at__lte=cutoff)
            | Q(last_notify_attempt_at__isnull=True, created_at__lte=cutoff))
        ids = list(due.select_for_update(skip_locked=True).order_by('created_at')
                   .values_list('pk', flat=True)[:RESEND_NOTIFY_BATCH])
        # A stuck «sending» (the worker died mid-send): we count the attempt and return it to «pending»,
        # otherwise claim sees SENDING, the task answers in_progress, and the attempts do not grow.
        stuck = Q(telegram_status=NotifyStatus.SENDING) | Q(email_status=NotifyStatus.SENDING)
        stuck_ids = list(Lead.objects.filter(pk__in=ids).filter(stuck).values_list('pk', flat=True))
        Lead.objects.filter(pk__in=stuck_ids).update(notify_attempts=F('notify_attempts') + 1)
        Lead.objects.filter(pk__in=ids, telegram_status=NotifyStatus.SENDING).update(
            telegram_status=NotifyStatus.PENDING)
        Lead.objects.filter(pk__in=ids, email_status=NotifyStatus.SENDING).update(
            email_status=NotifyStatus.PENDING)
        Lead.objects.filter(pk__in=ids).update(last_notify_attempt_at=now)

    alerted = 0
    exhausted = undelivered.filter(notify_attempts__gte=max_attempts, undelivered_alerted_at__isnull=True)
    for lead in exhausted[:RESEND_NOTIFY_BATCH]:
        # The mark is set atomically: a second run will not send the same warning.
        if Lead.objects.filter(pk=lead.pk, undelivered_alerted_at__isnull=True).update(undelivered_alerted_at=now):
            try:
                notify.alert_admins_undelivered(lead)
            except Exception as exc:  # an in-app failure must not silence the owner, the other leads, or the resend
                logger.warning('lead.undelivered lead_id=%s: in-app alert not created (%s)', lead.pk, type(exc).__name__)
            logger.warning('lead.undelivered lead_id=%s attempts=%s', lead.pk, lead.notify_attempts)
            alerted += 1
    try:
        _alert_owner_pending(undelivered, max_attempts, now)
    except Exception as exc:
        logger.warning('lead.undelivered: owner alert failed (%s)', type(exc).__name__)

    for lead_id in ids:
        notify_broker_new_lead.delay(lead_id)  # retries Telegram and, if it did not deliver, the email
    return {'resent': len(ids), 'alerted': alerted}


BROKER_REMINDED_KEY = 'leads:broker_reminded:{}'
BROKER_REMINDED_TTL = 90 * 24 * 3600


def _remind_broker(lead_ids: list[int]) -> None:
    """Once per lead (the sign is a cache key, set only after delivery)."""
    keys = {pk: BROKER_REMINDED_KEY.format(pk) for pk in lead_ids}
    try:
        known = cache.get_many(list(keys.values()))
    except Exception:  # Redis unavailable: better to repeat the reminder than to stay silent
        logger.warning('lead.reminder: cache unavailable, no deduplication')
        known = {}
    fresh = [pk for pk, key in keys.items() if key not in known][:RESEND_NOTIFY_BATCH]
    if not fresh:
        return
    if notify.remind_broker_unanswered(list(Lead.objects.filter(pk__in=fresh).order_by('pk'))):
        try:
            cache.set_many({keys[pk]: 1 for pk in fresh}, BROKER_REMINDED_TTL)
        except Exception:
            logger.warning('lead.reminder: cache unavailable')


@shared_task(base=ResilientTask, name='leads.tasks.alert_unanswered_leads', ignore_result=True)
def alert_unanswered_leads():
    """Once an hour: an alert to the owner about leads without a broker answer for longer than the thresholds
(10.6), and one reminder per lead to the broker.

    The definition of "without an answer" is metrics.reports.unanswered_leads. The same set is not sent
    more often than once in
    LEAD_UNANSWERED_ALERT_COOLDOWN_MINUTES (cache); a growing set gives a new alert; on non-delivery the
    key is rolled back.
    """
    from metrics.reports import unanswered_leads

    warn_ids, critical_ids = unanswered_leads()
    if not warn_ids:
        return
    try:
        _remind_broker(warn_ids)
    except Exception as exc:  # the owner must hear even when the reminder breaks
        logger.warning('lead.reminder failed (%s)', type(exc).__name__)
    if not notify.owner_channel_configured():
        # Before cache.add: otherwise the pause would be on without a send.
        logger.warning('lead.unanswered: %s leads without an answer, but the owner alert channel is not configured', len(warn_ids))
        return
    digest = hashlib.sha256(f'{warn_ids}|{critical_ids}'.encode()).hexdigest()[:16]
    cache_key = f'leads:unanswered_alert:{digest}'
    cooldown = int(settings.LEAD_UNANSWERED_ALERT_COOLDOWN_MINUTES) * 60
    try:
        if not cache.add(cache_key, 1, timeout=cooldown):
            return
    except Exception:  # Redis unavailable: better to repeat the alert than to stay silent
        logger.warning('lead.unanswered: cache unavailable, no deduplication')
    from core.tasks import _send_failed_task_alert
    text = notify.build_owner_unanswered_text(len(warn_ids), len(critical_ids))
    if not _send_failed_task_alert(text, notify.OWNER_UNANSWERED_SUBJECT, sync=True):
        try:
            cache.delete(cache_key)
        except Exception:
            logger.warning('lead.unanswered: cache unavailable')


@shared_task(bind=True, name='leads.tasks.send_journal')
def send_journal_task(self, lead_id: int):
    """
    Entry to the journal group; independent of the personal notification to the broker. A retry without
    the exception object.
"""
    from .services import send_journal_message
    result = send_journal_message(lead_id)
    eager = bool(getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False))
    if result == 'failed' and not eager and self.request.retries < MAX_RETRIES:
        # The next chance is the periodic task resend_journal.
        raise self.retry(countdown=60 * (self.request.retries + 1), max_retries=MAX_RETRIES)
    return {'status': result}


RESEND_BATCH = 50
RESEND_MAX_AGE = timedelta(days=7)


# Batch task: the global limit of 120/180 s (CELERY_TASK_SOFT_TIME_LIMIT) is too small for a large volume,
# so it has its own limit.
@shared_task(name='leads.tasks.resend_journal', soft_time_limit=900, time_limit=960)
def resend_journal():
    """
    Periodic resend of the journal for leads without journal_message_id (older than N minutes, from the
    admin).
"""
    from .models import LeadJournalSettings
    from .services import send_journal_message

    if not str(getattr(settings, 'LEAD_JOURNAL_CHAT_ID', '') or '').strip():
        return {'sent': 0}
    now = timezone.now()
    older = now - timedelta(minutes=LeadJournalSettings.get_solo().journal_retry_minutes)
    ids = list(Lead.objects.filter(
        journal_message_id__isnull=True, created_at__lte=older, created_at__gte=now - RESEND_MAX_AGE,
    ).order_by('created_at').values_list('pk', flat=True)[:RESEND_BATCH])
    sent = sum(1 for pk in ids if send_journal_message(pk) == 'sent')
    return {'sent': sent, 'tried': len(ids)}


@shared_task(base=ResilientTask, name='leads.tasks.send_lead_reminders', ignore_result=True)
def send_lead_reminders():
    """Every minute: the notice «зателефонувати» for reminders whose time has come (9.23)."""
    from .crm import send_due_reminders

    send_due_reminders()
