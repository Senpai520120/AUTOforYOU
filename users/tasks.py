"""Background tasks of users (task 1.7)."""
import logging

from celery import shared_task
from django.core.management import call_command

from core.tasks import ResilientTask
from integrations.tasks import EMAIL_MAX_RETRIES, EMAIL_RETRY_BACKOFF, EMAIL_RETRY_BACKOFF_MAX

logger = logging.getLogger(__name__)


# Batch task: the global limit 120/180 s (CELERY_TASK_SOFT_TIME_LIMIT) is too small for a large volume, so it
# has its own limit.
@shared_task(soft_time_limit=900, time_limit=960)
def flush_expired_tokens():
    """Cleans expired JWTs from the blacklist and Django sessions (01-Q1). Once a day."""
    from . import email_change, sessions

    email_change.purge_expired()
    sessions.purge_expired()
    call_command('flushexpiredtokens')
    call_command('clearsessions')


@shared_task(base=ResilientTask, soft_time_limit=900, time_limit=960)
def purge_orphan_avatars():
    """Profile photo files that no account refers to. Once a day."""
    from .avatars import delete_orphan_files

    return delete_orphan_files()


@shared_task(soft_time_limit=900, time_limit=960)
def lift_expired_bans():
    """Ends temporary blocks whose term is over (9.5). Sign-ins do the same, this covers who does not try."""
    from django.utils import timezone

    from .models import UserBlock
    from .services import lift_expired_ban

    due = UserBlock.objects.filter(
        unblocked_at__isnull=True, expires_at__lte=timezone.now(),
    ).select_related('user').order_by('pk')
    done = 0
    for block in due.iterator():
        try:
            done += lift_expired_ban(block.user)
        except Exception as exc:  # one account must not keep the others banned
            logger.error('lift_expired_bans: user=%s not restored: %s', block.user_id, type(exc).__name__)
    return done


@shared_task(
    base=ResilientTask,
    retry_backoff=EMAIL_RETRY_BACKOFF,
    retry_backoff_max=EMAIL_RETRY_BACKOFF_MAX,
    max_retries=EMAIL_MAX_RETRIES,
    name='users.tasks.send_password_reset_email_task',
)
def send_password_reset_email_task(email):
    """Reset email: the account lookup and sending happen in the worker, so the request does not reveal whether an
account exists."""
    from django.contrib.auth import get_user_model

    from .emails import send_password_reset_email
    from .services import lift_expired_ban_of

    if not email:  # `iexact=None` is IS NULL: it would find an account without an address
        return
    lift_expired_ban_of(email__iexact=email)
    user = get_user_model().objects.filter(email__iexact=email, is_active=True).first()
    if user is not None:
        # Direct delivery: the worker is already in the background, a second .delay would be lost on a broker failure;
        # the SMTP error is propagated, ResilientTask retries the task.
        send_password_reset_email(user, direct=True)


# Batch task: the global limit 120/180 s (CELERY_TASK_SOFT_TIME_LIMIT) is too small for a large volume, so it
# has its own limit.
@shared_task(bind=True, max_retries=3, soft_time_limit=900, time_limit=960)
def anonymize_due_accounts(self):
    """Once a day: accounts whose cancellation period has expired are anonymized (1.8, Q3).

    The period is the one in force at the request (deletion_due_at). One account's error does not stop
    the others; only the pk and the error type go to the log. A deadlock (anonymization changes a unique
    field, so it takes
    the full row lock) is retried: the accounts already done are not picked up again.
    """
    from django.contrib.auth import get_user_model
    from django.db import OperationalError
    from django.utils import timezone

    from .services import anonymize_user, deletion_due_at

    now = timezone.now()
    requested = get_user_model().objects.filter(
        deletion_scheduled_at__isnull=False, deleted_at__isnull=True,
    ).order_by('pk')
    done, conflict = 0, None
    for user in requested.iterator():
        if deletion_due_at(user) > now:
            continue
        try:
            done += anonymize_user(user, due_before=now)
        except Exception as exc:
            logger.error('anonymize_due_accounts: user=%s not anonymized: %s', user.pk, type(exc).__name__)
            if isinstance(exc, OperationalError):
                conflict = exc
    if conflict:
        raise self.retry(exc=conflict, countdown=60)
    return done
