import logging

from celery import shared_task
from django.conf import settings
from django.core.cache import cache

from core.tasks import ResilientTask
from core.throttles import cache_errors
from integrations.base import RETRYABLE_EXCEPTIONS

logger = logging.getLogger(__name__)

# ─── Emails (task 3.4a) ───────────────────────────────────────────────────────

# Pauses 60, 120, 240, 480, 900, 900 s (up to ~45 min): a one-minute SMTP failure must not lose the email.
# The values are in settings (EMAIL_RETRY_BACKOFF, EMAIL_RETRY_BACKOFF_MAX, EMAIL_MAX_RETRIES), read here at
# import.
EMAIL_RETRY_BACKOFF = settings.EMAIL_RETRY_BACKOFF
EMAIL_RETRY_BACKOFF_MAX = settings.EMAIL_RETRY_BACKOFF_MAX
EMAIL_MAX_RETRIES = settings.EMAIL_MAX_RETRIES
EMAIL_SENT_MARK_SECONDS = 24 * 3600


EMAIL_TASK_OPTIONS = dict(
    base=ResilientTask,
    retry_backoff=EMAIL_RETRY_BACKOFF,
    retry_backoff_max=EMAIL_RETRY_BACKOFF_MAX,
    max_retries=EMAIL_MAX_RETRIES,
    bind=True,
)


@shared_task(name='integrations.tasks.send_email_task', **EMAIL_TASK_OPTIONS)
def send_email_task(self, to, subject, body, headers=None):
    """Asynchronous sending of an email via the email adapter (N-28).

    A SMTP failure is retried by the ResilientTask base; the final failure gets into FailedTask (8.9).
    Arguments (address, text, headers with the unsubscribe link) in the failed-task accounting are reduced to
    length/size.
    `headers` is optional: messages queued before 4.9 arrive without it.
    """
    return _deliver_once(self.request.id, to, subject, body, headers)


@shared_task(name='integrations.tasks.send_lead_code_email_task', **EMAIL_TASK_OPTIONS)
def send_lead_code_email_task(self, to, subject, body, headers=None):
    """The letter with the request code: its own name, so that one failure alerts the owner (core.tasks)."""
    return _deliver_once(self.request.id, to, subject, body, headers)


def _deliver_once(request_id, to, subject, body, headers):
    from integrations.email import deliver_email

    # A redelivered message (acks_late: the worker died after sending) keeps its id: do not send it twice.
    sent_key = f'email:sent:{request_id}' if request_id else None
    # The mark only saves from a double: a broken cache must neither lose a letter nor fail a sent one.
    try:
        if sent_key and cache.get(sent_key):
            return 'skipped'
    except cache_errors():
        logger.warning('email.sent_mark_unavailable')
    mode = deliver_email(to, subject, body, headers) if headers else deliver_email(to, subject, body)
    try:
        if sent_key:
            cache.set(sent_key, True, EMAIL_SENT_MARK_SECONDS)
    except cache_errors():
        logger.warning('email.sent_mark_unavailable')
    return mode


# ─── Lot sources (11.4) ──────────────────────────────────────────────────────


@shared_task(ignore_result=True, name='integrations.tasks.schedule_lot_sync')
def schedule_lot_sync(kind):
    """Beat entry: one task per switched-on source, so a failing source does not stop the others."""
    from integrations.lot_collect import lots_collection_on
    from integrations.models import LotSource

    if not lots_collection_on():
        return
    for source_id in LotSource.objects.filter(enabled=True).values_list('pk', flat=True):
        try:
            sync_lot_source.delay(source_id, kind)
        except Exception:  # eager mode runs the task here; its failure is already logged and recorded
            logger.exception('schedule_lot_sync: source pk=%s failed', source_id)


@shared_task(base=ResilientTask, ignore_result=True, name='integrations.tasks.sync_lot_source')
def sync_lot_source(source_id, kind):
    from integrations.lot_collect import sync_source

    sync_source(source_id, kind)


# ─── Import of one lot ───────────────────────────────────────────────────────


@shared_task(
    bind=True,
    autoretry_for=(OSError, ConnectionError),
    retry_kwargs={'max_retries': 3, 'countdown': 120},
    name='integrations.tasks.import_lot_task',
)
def import_lot_task(self, lot_data: dict, seller_id: int):
    """
    Imports one normalised lot into Vehicle + Listing.

    Idempotent: a repeated call with the same VIN updates Vehicle and does not create duplicates.

    Args:
        lot_data: the normalised dict from AuctionLotProvider.
        seller_id: the PK of the user - the owner of the listing.
    """
    from django.contrib.auth import get_user_model

    from integrations.importer import import_lot

    User = get_user_model()
    try:
        seller = User.objects.get(pk=seller_id)
    except User.DoesNotExist:
        logger.error('import_lot_task: seller pk=%s not found', seller_id)
        return {'error': f'seller {seller_id} not found'}

    vehicle, listing, created = import_lot(lot_data, seller)
    logger.info(
        'import_lot_task: VIN=%s listing=%s %s',
        vehicle.vin, listing.pk, 'created' if created else 'updated',
    )
    return {'vehicle_id': vehicle.pk, 'listing_id': listing.pk, 'created': created}


# ─── Notifications (implementation of prompt 11) ─────────────────────────────

# Pauses of notification retries: 60, 120, 240 s (as for emails, 3.4a); the flood-control pause is limited to
# 10 minutes.
TELEGRAM_RETRY_BACKOFF = 60
TELEGRAM_RETRY_BACKOFF_MAX = 900
RETRY_AFTER_MAX_COUNTDOWN = 600


@shared_task(
    base=ResilientTask,
    bind=True,
    autoretry_for=RETRYABLE_EXCEPTIONS,
    retry_backoff=TELEGRAM_RETRY_BACKOFF,
    retry_backoff_max=TELEGRAM_RETRY_BACKOFF_MAX,
    name='integrations.tasks.send_notification',
)
def send_notification(self, user_id: int, text: str, buttons=None, group=None, listing_id=None, kind=''):
    """
    Sends a Telegram notification to the linked user via the adapter `telegram_bot.provider`.
    Telegram not configured -> {'sent': False, 'reason': 'not_configured'}; the skip is visible in the
    integration status.

    A network failure (the provider turns TelegramNetworkError into ConnectionError) is retried by the
    ResilientTask
    base with a growing pause; TelegramRetryAfter - `self.retry(countdown=retry_after)`. After the retries are
    exhausted the task fails, and the task_failure signal writes FailedTask (8.9). Arguments (text) are
    reduced to
    length in the accounting.

    Args:
        user_id: PK of CustomUser.
        text: message text.
        buttons: list of dicts {text, url} for inline buttons (optional).
        group: notification group (9.20): its switch and the quiet hours apply. None - sent at once.
        listing_id: the message is about this ad being in the catalog; a held one is dropped once it is not.
        kind: the notification type, when a held message has one more condition (notifications/deferred.py).
    """
    from django.contrib.auth import get_user_model

    from integrations.base import record_skip
    from notifications import preferences
    from notifications.models import DeferredMessage, DeliveryLog
    from telegram_bot.provider import NOT_CONFIGURED, get_telegram_provider

    provider = get_telegram_provider()
    if not provider.is_configured():
        # An explicit refusal instead of a "silent" skip: the skip counter will show it in the status (3.4b).
        record_skip('telegram')
        logger.info('send_notification: Telegram not configured, skipping')
        return {'sent': False, 'reason': NOT_CONFIGURED}

    User = get_user_model()
    try:
        user = User.objects.get(pk=user_id)
    except User.DoesNotExist:
        logger.error('send_notification: user pk=%s not found', user_id)
        return {'sent': False, 'reason': 'user not found'}

    telegram_id = getattr(user, 'telegram_id', None)
    if not telegram_id:
        logger.info('send_notification: user pk=%s not linked to Telegram, skipping', user_id)
        return {'sent': False, 'reason': 'not linked'}

    if group:
        if not preferences.is_enabled(user_id, group, preferences.TELEGRAM):
            return {'sent': False, 'reason': 'switched off'}
        if until := preferences.quiet_until(user_id):
            DeferredMessage.objects.create(
                user=user, channel=preferences.TELEGRAM, group=group, listing_id=listing_id, kind=kind, text=text,
                buttons=buttons, send_after=until)
            preferences.log_delivery(user_id, preferences.TELEGRAM, DeliveryLog.Status.DEFERRED, group)
            return {'sent': False, 'reason': 'deferred'}

    # Only the user's pk goes into the log; telegram_id is not written (03-S4 / 07-S9).
    from aiogram.exceptions import TelegramRetryAfter

    from integrations.base import record_error

    retry_after = None
    try:
        result = provider.send_message(telegram_id, text, buttons=buttons)
    except TelegramRetryAfter as exc:
        # Only the pause: the exception text may contain chat_id (telegram_id), and MaxRetriesExceededError has args
        # (the text).
        retry_after = exc.retry_after
    if retry_after is not None:
        # Outside the except block: a new exception has no __context__ with the original TelegramRetryAfter.
        record_error('telegram', RuntimeError('TelegramRetryAfter'))
        logger.warning('send_notification: user pk=%s flood control, retry in %ss', user_id, retry_after)
        flood = ConnectionError('TelegramRetryAfter')
        flood.retry_after = retry_after  # a direct caller (lot alerts) has to wait this long too
        if self.request.retries >= self.max_retries:
            raise flood from None
        raise self.retry(exc=flood, countdown=min(int(retry_after) + 1, RETRY_AFTER_MAX_COUNTDOWN))
    logger.info('send_notification: user pk=%s → sent=%s', user_id, result.ok)
    preferences.log_delivery(
        user_id, preferences.TELEGRAM,
        DeliveryLog.Status.SENT if result.ok else DeliveryLog.Status.FAILED, group or '')
    if not result.ok:
        if result.reason == 'TelegramForbiddenError':
            # The user blocked the bot: the binding is dead, there is nowhere to send further (5.4, 07-Q13).
            from telegram_bot.models import unlink_telegram
            from users.emails import send_telegram_unlinked_notice

            # True only for the run that removed the link: one letter however many messages were refused.
            if unlink_telegram(user.pk, only_telegram_id=telegram_id) and user.is_email_verified:
                send_telegram_unlinked_notice(user, bot_blocked=True, phone_hidden=bool(user.verified_phone))
            logger.info('send_notification: user pk=%s blocked the bot, Telegram unlinked', user_id)
            return {'sent': False, 'reason': 'blocked'}
        # Other API errors (including TelegramBadRequest) are not retried: the binding is not touched.
        return {'sent': False, 'reason': result.reason}
    return {'sent': True}


# ─── Open MVS register (9.62) ────────────────────────────────────────────────

MVS_IMPORT_TIME_LIMIT = 3 * 3600


# acks_late=False: a run longer than the broker's visibility timeout would be delivered a second time.
@shared_task(
    ignore_result=True, acks_late=False, name='integrations.tasks.import_mvs_registry_task',
    soft_time_limit=MVS_IMPORT_TIME_LIMIT - 300, time_limit=MVS_IMPORT_TIME_LIMIT,
)
def import_mvs_registry_task():
    """Weekly: downloads the register only when data.gov.ua published a new file."""
    from core.modules import module_enabled

    if not module_enabled('mvs_registry'):
        return
    from integrations.mvs import run_import

    run_import()


@shared_task
def fetch_safety_rating(make: str, model: str, year: int):
    """9.86: crash-test stars for a page that is open now. No retries: the next visitor asks again."""
    from integrations.services import load_safety_rating

    load_safety_rating(make, model, year)
