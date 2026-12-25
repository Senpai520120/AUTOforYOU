"""Daily «lot + turnkey estimate» post to the public channel (task 9.44). Off until the admin enables it.

One row of `DailyDigest` per local date is the lock: it is claimed (`queued` -> `sending`) right before the send.
The periodic run is also the retry: a send that surely did not reach Telegram goes back to `queued`, a send with
an unknown outcome becomes `unknown` and is never repeated by itself.
"""
import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from telegram_bot import channel
from telegram_bot.models import ChannelPublishingSettings, DailyDigest
from telegram_bot.models import DailyDigestStatus as S

logger = logging.getLogger(__name__)

REASON_NO_LOTS = 'no_lots'
REASON_NETWORK = 'network'
REASON_RETRY_AFTER = 'retry_after'
REASON_EXPIRED = 'expired'  # the day ended while waiting for a retry

# A lot of such a digest has been shown to subscribers, or may have been.
_SHOWN = (S.SENDING, S.POSTED, S.UNKNOWN)


def pick_lots(limit: int) -> list[tuple]:
    """[(lot, total_usd)]: newest lots of the public catalog with a ready calculation, not shown before."""
    from saved_searches.lot_alerts import _turnkey_total_usd, alertable_lots

    public = channel._setting('TELEGRAM_CHANNEL_ID')
    shown = DailyDigest.lots.through.objects.filter(dailydigest__status__in=_SHOWN).values('listing_id')
    lots = (alertable_lots().filter(calculation__isnull=False).exclude(pk__in=shown)
            .select_related('vehicle', 'calculation', 'lot_source').order_by('-created_at', '-pk'))
    picked = []
    for lot in lots.iterator(chunk_size=100):
        if len(picked) >= limit:
            break
        chat_id, _ = channel.pick_channel(lot)  # express buyout goes to the B2B channel, not here
        total = _turnkey_total_usd(lot)
        if chat_id and chat_id == public and total:
            picked.append((lot, Decimal(total)))
    return picked


def render(picked: list[tuple]) -> str:
    """Public facts only: no seller, phone or VIN. `get_text` escapes the values."""
    from telegram_bot.formatting import format_price
    from telegram_bot.texts import get_text

    site = str(settings.SITE_URL).rstrip('/')
    blocks = [get_text('channel_digest_header')]
    for lot, total in picked:
        vehicle = lot.vehicle
        block = get_text(
            'channel_digest_item', title=f'{vehicle.make} {vehicle.model} {vehicle.year}',
            price=format_price(lot.price), currency=lot.currency, total=format_price(total),
            url=f'{site}/listings/{lot.pk}')
        if lot.lot_source:
            block += '\n' + get_text('channel_lot_source', source=lot.lot_source.title)
        blocks.append(block)
    blocks.append(get_text('channel_digest_footer'))
    return '\n\n'.join(blocks)


def run_digest() -> dict:
    """Send today's digest if it is enabled, due and not sent yet. Safe to call any number of times."""
    config = ChannelPublishingSettings.load()
    local = timezone.localtime()
    if not config.digest_enabled or local.time() < config.digest_time:
        return {'status': 'noop', 'reason': 'not_due'}
    # None: these blockers are the same for every lot.
    if blocker := channel._publish_blocker(None):
        return {'status': 'noop', 'reason': blocker}
    chat_id = channel._setting('TELEGRAM_CHANNEL_ID')
    if not chat_id:
        return {'status': 'noop', 'reason': channel.REASON_NO_CHANNEL}

    digest, _ = DailyDigest.objects.get_or_create(date=local.date())
    if digest.status != S.QUEUED:
        return {'status': 'noop', 'reason': 'done'}
    picked = pick_lots(config.digest_size)  # before the claim: an error here leaves the row for the next run
    text = render(picked) if picked else ''
    if not _claim(digest, chat_id, [lot for lot, _ in picked]):
        return {'status': 'noop', 'reason': 'taken'}
    if not picked:
        return _finish(digest, S.SKIPPED, REASON_NO_LOTS)
    return _send(digest, chat_id, text)


def _claim(digest, chat_id: str, lots: list) -> bool:
    now = timezone.now()
    due = Q(retry_at__isnull=True) | Q(retry_at__lte=now)
    with transaction.atomic():
        claimed = DailyDigest.objects.filter(due, pk=digest.pk, status=S.QUEUED).update(
            status=S.SENDING, chat_id=chat_id, reason='', retry_at=None, attempts=F('attempts') + 1, updated_at=now)
        if claimed:
            digest.lots.set(lots)
    return bool(claimed)


def _finish(digest, status, reason='', **fields) -> dict:
    DailyDigest.objects.filter(pk=digest.pk).update(
        status=status, reason=reason[:64], updated_at=timezone.now(), **fields)
    logger.info('daily digest %s: status=%s reason=%s', digest.date, status, reason)
    return {'status': status, 'reason': reason}


def _retry_later(digest, reason: str, delay: int = 0) -> dict:
    attempts = DailyDigest.objects.values_list('attempts', flat=True).get(pk=digest.pk)
    if attempts > settings.TELEGRAM_CHANNEL_MAX_RETRIES:
        return _finish(digest, S.FAILED, f'{reason}_exhausted')
    return _finish(digest, S.QUEUED, reason, retry_at=timezone.now() + timedelta(seconds=delay))


def _send(digest, chat_id: str, text: str) -> dict:
    from aiogram.exceptions import TelegramRetryAfter

    from integrations.base import MODE_DEMO
    from telegram_bot.provider import NotSentError, get_telegram_provider

    try:
        provider = get_telegram_provider()
        result = provider.send_message(chat_id, text, parse_mode='HTML')
    except TelegramRetryAfter as exc:  # Telegram refused the request: nothing was posted
        return _retry_later(digest, REASON_RETRY_AFTER, exc.retry_after + 1)
    except NotSentError:
        return _retry_later(digest, REASON_NETWORK)
    except Exception as exc:  # noqa: BLE001 - a timeout or a 5xx may come after the message was posted
        return _finish(digest, S.UNKNOWN, f'unknown:{type(exc).__name__}')
    if not result.ok:
        return _finish(digest, S.FAILED, result.reason or 'telegram_error')
    return _finish(digest, S.POSTED, message_id=result.message_id, posted_at=timezone.now(),
                   is_demo=provider.resolution().mode == MODE_DEMO)


def release_stuck_digests() -> None:
    """A dead worker leaves `sending`: the post may be in the channel. A retry never crosses to the next day."""
    now = timezone.now()
    stuck = DailyDigest.objects.filter(status=S.SENDING, updated_at__lt=now - channel.STALE_AFTER).update(
        status=S.UNKNOWN, reason=channel.REASON_STUCK, updated_at=now)
    if stuck:
        logger.warning('daily digest: %s rows were stuck, their outcome is unknown', stuck)
    DailyDigest.objects.filter(status=S.QUEUED, date__lt=timezone.localdate()).update(
        status=S.FAILED, reason=REASON_EXPIRED, updated_at=now)
