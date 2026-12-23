"""Manual retry of a failed Celery task (9.35).

Only tasks from RETRYABLE_TASKS can be repeated: running them twice neither charges anyone nor sends a second
message to a client (lead notifications go to the broker and skip what is already delivered). The ledger keeps
personal data masked, so a task whose arguments were masked cannot be rebuilt and is refused.
"""
from celery import current_app
from django.db import transaction
from django.utils import timezone

from audit.models import AuditAction
from audit.services import log_action

from .models import FailedTask

# Retention cleanups: a retry deletes what the nightly run would delete; the confirmation page says so.
DELETING_TASKS = frozenset({
    'pricing.tasks.purge_anonymous_calculations',
    'pricing.tasks.purge_user_calculations',
    'notifications.tasks.purge_old_notifications',
    'local_listings.tasks.cleanup_contact_views',
    'local_listings.tasks.purge_closed_listing_photos',
    'services.tasks.cleanup_pro_contact_views',
    'users.tasks.flush_expired_tokens',
    'task_ledger.tasks.purge_failed_tasks',
    'audit.tasks.purge_audit_log',
})

# Add a task only after checking that a second run is harmless. Never payments or messages to clients.
RETRYABLE_TASKS = DELETING_TASKS | {
    'leads.tasks.notify_broker_new_lead',
    'leads.tasks.notify_broker_email',
    'leads.tasks.send_journal',
    'pricing.tasks.fetch_nbu_rates_task',
}


def registered_tasks():
    # A web process has not imported the task modules yet: only a worker does that by itself.
    current_app.loader.import_default_modules()
    return current_app.tasks


def refusal_reason(failed: FailedTask) -> str | None:
    if failed.task_name not in RETRYABLE_TASKS or failed.task_name not in registered_tasks():
        return 'завдання не входить до списку безпечних для повтору'
    values = [*failed.args, *failed.kwargs.values()]
    # Ids, flags and None are stored as they are; anything masked is a string.
    if not all(value is None or isinstance(value, int) for value in values):
        return 'аргументи приховані в журналі, відновити їх неможливо'
    # `force` is the only flag of these tasks: it resends what was already delivered.
    if any(value is True for value in values):
        return 'примусове повторне надсилання (force) не повторюється'
    return None


def retry(failed: FailedTask, actor, request=None) -> bool:
    """Enqueues the task again, once per ledger row. False if the row was already retried.

    The claim, the audit record and the enqueue share a transaction: if the broker refuses the task,
    the row stays retryable and no record claims otherwise.
    """
    with transaction.atomic():
        claimed = FailedTask.objects.filter(pk=failed.pk, retried_at__isnull=True).update(retried_at=timezone.now())
        if not claimed:
            return False
        log_action(actor, AuditAction.TASK_RETRY, failed, after={'task': failed.task_name}, request=request)
        # Queued before the commit on purpose: a refused publish must roll back the claim and the audit record.
        registered_tasks()[failed.task_name].apply_async(args=failed.args, kwargs=failed.kwargs)
    return True
