"""Celery tasks of the Telegram channel (task 5.2). Decisions live in `telegram_bot/channel.py`."""
import logging

import httpx
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter
from celery import shared_task
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

# Network failures: re-raised, `autoretry_for` repeats the task with backoff.
_NETWORK_ERRORS = (OSError, ConnectionError, TelegramNetworkError, httpx.TransportError)


def _finish(post, status, reason='', **fields) -> dict:
    post.status, post.reason = status, reason
    for name, value in fields.items():
        setattr(post, name, value)
    post.save(update_fields=['status', 'reason', 'updated_at', *fields])
    return {'status': status, 'reason': reason}


def _send(provider, chat_id, text, buttons, photo):
    """send_photo with a fallback to text. Network errors and RetryAfter propagate (retry, not fallback)."""
    if photo is not None:
        try:
            result = provider.send_photo(chat_id, photo, caption=text, buttons=buttons, parse_mode='HTML')
        except (TelegramRetryAfter, *_NETWORK_ERRORS):
            raise
        except Exception as exc:  # noqa: BLE001 - a bad photo must not lose the post (07-Q10)
            logger.warning('publish_to_channel: send_photo failed error=%s, falling back to text',
                           type(exc).__name__)
        else:
            if result.ok:
                return result
            logger.warning('publish_to_channel: send_photo rejected reason=%s, falling back to text',
                           result.reason)
    return provider.send_message(chat_id, text, buttons=buttons, parse_mode='HTML')


@shared_task(
    bind=True,
    name='telegram_bot.tasks.publish_to_channel',
    autoretry_for=_NETWORK_ERRORS,
    max_retries=settings.TELEGRAM_CHANNEL_MAX_RETRIES,
    retry_backoff=True,
    retry_backoff_max=600,
    rate_limit=settings.TELEGRAM_CHANNEL_RATE_LIMIT,  # replaces time.sleep between posts (07-C7, F11)
)
def publish_to_channel(self, post_id: int) -> dict:
    """Send a queued `ChannelPost`. Only `queued` rows are sent; the channel is re-checked at send time."""
    from integrations.base import MODE_DEMO, record_skip
    from telegram_bot import channel
    from telegram_bot.models import ChannelPost
    from telegram_bot.models import ChannelPostStatus as S
    from telegram_bot.provider import get_telegram_provider

    # Claim the row: a duplicate run of the same task (double delay, manual rerun) finds it taken.
    if not ChannelPost.objects.filter(pk=post_id, status=S.QUEUED).update(status=S.SENDING, updated_at=timezone.now()):
        return {'status': 'noop', 'reason': 'not_queued'}
    post = (ChannelPost.objects
            .select_related('listing__vehicle', 'local_listing__city')
            .prefetch_related('listing__vehicle__images', 'local_listing__images')
            .get(pk=post_id))
    listing = post.listing or post.local_listing  # a lot (5.2) or a C2C ad (5.3)
    if listing is None:  # deleted while queued
        return _finish(post, S.SKIPPED, channel.REASON_OBJECT_DELETED)

    blocker = channel._publish_blocker(listing)
    if blocker:
        if blocker == channel.REASON_NOT_CONFIGURED:
            record_skip('telegram')
        return _finish(post, S.SKIPPED, blocker)
    chat_id, reason = channel.pick_channel(listing)
    if chat_id != post.chat_id:
        # The object changed after queueing (lot became wholesale, C2C ad no longer active):
        # never send to the old chat.
        return _finish(post, S.SKIPPED, reason or channel.REASON_CHANNEL_CHANGED)

    provider = get_telegram_provider()
    text, buttons, photo = channel.post_content(listing)
    exhausted = self.request.retries >= self.max_retries
    try:
        result = _send(provider, post.chat_id, text, buttons, photo)
    except TelegramRetryAfter as exc:
        if exhausted:
            return _finish(post, S.FAILED, 'retry_after_exhausted')
        _finish(post, S.QUEUED)  # released for the retry
        # Outside any broad except: Retry must reach Celery (07-Q7, F11).
        raise self.retry(countdown=exc.retry_after + 1, exc=exc) from None
    except _NETWORK_ERRORS as exc:
        if exhausted:
            _finish(post, S.FAILED, f'network:{type(exc).__name__}'[:64])
        else:
            _finish(post, S.QUEUED)  # released for autoretry
        raise
    if not result.ok:
        return _finish(post, S.FAILED, (result.reason or 'telegram_error')[:64])
    logger.info('publish_to_channel: post=%s object=%s sent', post.pk, listing.pk)
    return _finish(post, S.POSTED, message_id=result.message_id, posted_at=timezone.now(),
                   is_demo=provider.resolution().mode == MODE_DEMO)
