"""Фоновые задачи пользователей (задача 1.7)."""
import logging

from celery import shared_task
from django.core.management import call_command

from core.tasks import ResilientTask
from integrations.tasks import EMAIL_MAX_RETRIES, EMAIL_RETRY_BACKOFF, EMAIL_RETRY_BACKOFF_MAX

logger = logging.getLogger(__name__)


# Пакетная задача: глобальный лимит 120/180 с (CELERY_TASK_SOFT_TIME_LIMIT) мал для большого объёма, поэтому свой лимит.
@shared_task(soft_time_limit=900, time_limit=960)
def flush_expired_tokens():
    """Чистит просроченные JWT в blacklist и сессии Django (01-Q1). Раз в сутки."""
    from . import email_change, sessions

    email_change.purge_expired()
    sessions.purge_expired()
    call_command('flushexpiredtokens')
    call_command('clearsessions')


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
    """Письмо сброса: поиск аккаунта и отправка в воркере, чтобы запрос не выдавал, есть ли аккаунт."""
    from django.contrib.auth import get_user_model

    from .emails import send_password_reset_email
    from .services import lift_expired_ban_of

    lift_expired_ban_of(email__iexact=email)
    user = get_user_model().objects.filter(email__iexact=email, is_active=True).first()
    if user is not None:
        # Прямая доставка: воркер уже в фоне, второй .delay потерялся бы при сбое брокера;
        # ошибка SMTP пробрасывается, ResilientTask повторяет задачу.
        send_password_reset_email(user, direct=True)


# Пакетная задача: глобальный лимит 120/180 с (CELERY_TASK_SOFT_TIME_LIMIT) мал для большого объёма, поэтому свой лимит.
@shared_task(bind=True, max_retries=3, soft_time_limit=900, time_limit=960)
def anonymize_due_accounts(self):
    """Раз в сутки: аккаунты, у которых истёк период отмены, обезличиваются (1.8, Q3).

    Период - SiteSettings.account_deletion_grace_days. Ошибка одного аккаунта не останавливает
    остальные; в лог - только pk и тип ошибки. A deadlock (anonymization changes a unique field, so it takes
    the full row lock) is retried: the accounts done already are not picked up again.
    """
    from datetime import timedelta

    from django.contrib.auth import get_user_model
    from django.db import OperationalError
    from django.utils import timezone

    from .services import anonymize_user, deletion_grace_days

    cutoff = timezone.now() - timedelta(days=deletion_grace_days())
    due = get_user_model().objects.filter(
        deletion_scheduled_at__isnull=False, deletion_scheduled_at__lte=cutoff, deleted_at__isnull=True,
    ).order_by('pk')
    done, conflict = 0, None
    for user in due.iterator():
        try:
            done += anonymize_user(user, due_before=cutoff)
        except Exception as exc:
            logger.error('anonymize_due_accounts: user=%s не обезличен: %s', user.pk, type(exc).__name__)
            if isinstance(exc, OperationalError):
                conflict = exc
    if conflict:
        raise self.retry(exc=conflict, countdown=60)
    return done
