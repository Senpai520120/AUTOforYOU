"""Celery tasks of the Telegram channel (tasks 5.2, 5.2b). Decisions live in `telegram_bot/channel.py`."""
import logging

import httpx
from celery import shared_task
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

# Network failures: re-raised, `autoretry_for` repeats the task with backoff. The provider turns aiogram's network
# error into ConnectionError. aiogram itself is imported only where a message is sent: the web process imports this
# module to queue a task, and aiogram takes about 130 MB there.
_NETWORK_ERRORS = (OSError, ConnectionError, httpx.TransportError)

# Same limits for publish, edit and delete: they share the bot's flood budget (07-C7, F11).
_CHANNEL_TASK = dict(
    bind=True,
    autoretry_for=_NETWORK_ERRORS,
    max_retries=settings.TELEGRAM_CHANNEL_MAX_RETRIES,
    retry_backoff=True,
    retry_backoff_max=600,
    rate_limit=settings.TELEGRAM_CHANNEL_RATE_LIMIT,  # replaces time.sleep between posts
)


def _finish(post, status, reason='', **fields) -> dict:
    """Write the outcome only while the row is still claimed (`sending`): `request_delete` may have
    cancelled it meanwhile (lot deleted, admin removed it) and that decision must not be overwritten (5.2b)."""
    from telegram_bot.models import ChannelPost
    from telegram_bot.models import ChannelPostStatus as S

    claimed = ChannelPost.objects.filter(pk=post.pk, status=S.SENDING).update(
        status=status, reason=reason, updated_at=timezone.now(), **fields)
    if not claimed:
        return {'status': 'noop', 'reason': 'cancelled'}
    return {'status': status, 'reason': reason}


def _send(provider, chat_id, text, buttons, photo):
    """send_photo with a fallback to text. Network errors and RetryAfter propagate (no fallback)."""
    from aiogram.exceptions import TelegramRetryAfter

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


@shared_task(name='telegram_bot.tasks.publish_to_channel', **_CHANNEL_TASK)
def publish_to_channel(self, post_id: int) -> dict:
    """Send a queued `ChannelPost`. Only `queued` rows are sent; the channel is re-checked at send time."""
    from aiogram.exceptions import TelegramRetryAfter

    from integrations.base import MODE_DEMO, record_skip
    from telegram_bot import channel
    from telegram_bot.models import ChannelPost
    from telegram_bot.models import ChannelPostStatus as S
    from telegram_bot.provider import NotSentError, get_telegram_provider

    # Claim the row: a duplicate run of the same task (double delay, manual rerun) finds it taken.
    if not ChannelPost.objects.filter(pk=post_id, status=S.QUEUED).update(status=S.SENDING, updated_at=timezone.now()):
        return {'status': 'noop', 'reason': 'not_queued'}
    post = (ChannelPost.objects
            .select_related('listing__vehicle', 'listing__lot_source', 'local_listing__city')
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
    except NotSentError as exc:
        if exhausted:
            _finish(post, S.FAILED, f'network:{type(exc).__name__}')
        else:
            _finish(post, S.QUEUED)  # released for autoretry
        raise
    except _NETWORK_ERRORS as exc:  # a timeout or a 5xx may come after the message was posted: never sent again
        logger.warning('publish_to_channel: post=%s outcome is unknown error=%s', post.pk, type(exc).__name__)
        return _finish(post, S.FAILED, channel.REASON_UNKNOWN)
    if not result.ok:
        return _finish(post, S.FAILED, (result.reason or 'telegram_error')[:64])
    logger.info('publish_to_channel: post=%s object=%s sent', post.pk, listing.pk)
    outcome = _finish(post, S.POSTED, message_id=result.message_id, posted_at=timezone.now(),
                      is_demo=provider.resolution().mode == MODE_DEMO)
    if outcome['status'] == 'noop':  # cancelled while sending: the fresh message must not stay in the channel
        try:
            provider.delete_message(post.chat_id, result.message_id)
        except Exception as exc:  # noqa: BLE001 - logged; the row already says why it was cancelled
            logger.warning('publish_to_channel: post=%s cancelled, delete failed error=%s',
                           post.pk, type(exc).__name__)
    return outcome


# --- Edit / delete a posted post (task 5.2b) -----------------------------------------------------------

def _edit(provider, chat_id, message_id, text, buttons):
    """Edit the post text; a photo post has no text, its caption is edited instead."""
    from telegram_bot.provider import NO_TEXT

    result = provider.edit_message_text(chat_id, message_id, text, buttons=buttons, parse_mode='HTML')
    if not result.ok and result.reason == NO_TEXT:
        result = provider.edit_message_caption(chat_id, message_id, text, buttons=buttons, parse_mode='HTML')
    return result


def _remove(provider, chat_id, message_id):
    """deleteMessage. A post older than 48 hours cannot be deleted: its text is replaced, the button dropped."""
    from telegram_bot import channel
    from telegram_bot.provider import CANT_DELETE, SendResult

    result = provider.delete_message(chat_id, message_id)
    if result.ok or result.reason != CANT_DELETE:
        return result
    edited = _edit(provider, chat_id, message_id, channel.removed_text(), None)
    return SendResult(ok=True, reason=CANT_DELETE) if edited.ok else edited


def _mark_gone(post_id, message_id, reason) -> dict:
    """The message is no longer in the channel. Only while the row still points to it:
    a forced republish resets the row before the old message is deleted."""
    from telegram_bot.models import ChannelPost
    from telegram_bot.models import ChannelPostStatus as S

    ChannelPost.objects.filter(pk=post_id, message_id=message_id).update(
        status=S.DELETED, reason=reason[:64], updated_at=timezone.now())
    return {'status': S.DELETED, 'reason': reason}


def _note(post_id, message_id, reason) -> dict:
    """The post stays as it is in the channel; the failure is shown in the admin."""
    from telegram_bot.models import ChannelPost

    ChannelPost.objects.filter(pk=post_id, message_id=message_id).update(
        reason=reason[:64], updated_at=timezone.now())
    logger.warning('channel post=%s change failed reason=%s', post_id, reason)
    return {'status': 'failed', 'reason': reason}


def _run_change(task, post_id, message_id, prefix, call):
    """Run a provider call with the publish task's retry rules: RetryAfter -> real retry, network -> autoretry."""
    from aiogram.exceptions import TelegramRetryAfter

    exhausted = task.request.retries >= task.max_retries
    try:
        return call()
    except TelegramRetryAfter as exc:
        if exhausted:
            return _note(post_id, message_id, f'{prefix}:retry_after_exhausted')
        raise task.retry(countdown=exc.retry_after + 1, exc=exc) from None  # outside any broad except (07-Q7)
    except _NETWORK_ERRORS as exc:
        if exhausted:
            _note(post_id, message_id, f'{prefix}:network:{type(exc).__name__}')
        raise


def _after_delete(post_id, message_id, reason, result) -> dict:
    from telegram_bot.provider import CANT_DELETE, MESSAGE_NOT_FOUND

    if isinstance(result, dict):  # _note from _run_change
        return result
    if result.ok:
        return _mark_gone(post_id, message_id, f'{reason}:edited' if result.reason == CANT_DELETE else reason)
    if result.reason == MESSAGE_NOT_FOUND:  # deleted in Telegram by hand: nothing to retry
        return _mark_gone(post_id, message_id, MESSAGE_NOT_FOUND)
    return _note(post_id, message_id, f'delete:{result.reason or "telegram_error"}')


@shared_task(name='telegram_bot.tasks.delete_channel_post', **_CHANNEL_TASK)
def delete_channel_post(self, post_id: int, chat_id: str, message_id: int, reason: str) -> dict:
    """Delete a posted message. `chat_id`/`message_id` come from the caller: the object may be gone already."""
    from telegram_bot.provider import get_telegram_provider

    provider = get_telegram_provider()
    result = _run_change(self, post_id, message_id, 'delete',
                         lambda: _remove(provider, chat_id, message_id))
    return _after_delete(post_id, message_id, reason, result)


@shared_task(name='telegram_bot.tasks.update_channel_post', **_CHANNEL_TASK)
def update_channel_post(self, post_id: int) -> dict:
    """Re-render a posted post from the current object: price, «ПРОДАНО» mark, back on sale.

    An object that no longer fits that chat (lot became wholesale, C2C ad not active) is deleted, never
    edited.
    """
    from telegram_bot import channel
    from telegram_bot.models import ChannelPost
    from telegram_bot.models import ChannelPostStatus as S
    from telegram_bot.provider import MESSAGE_NOT_FOUND, get_telegram_provider

    post = (ChannelPost.objects.select_related('listing__vehicle', 'listing__lot_source', 'local_listing__city')
            .filter(pk=post_id, status=S.POSTED, message_id__isnull=False).first())
    obj = post and (post.listing or post.local_listing)
    if obj is None:  # not posted any more, or the object is deleted (its delete task handles the message)
        return {'status': 'noop', 'reason': 'not_posted'}
    provider = get_telegram_provider()
    chat_id, message_id = post.chat_id, post.message_id
    if channel.pick_channel(obj, for_edit=True)[0] != chat_id:  # sold wholesale lot: delete, not edit
        result = _run_change(self, post_id, message_id, 'delete', lambda: _remove(provider, chat_id, message_id))
        return _after_delete(post_id, message_id, channel.REASON_CHANNEL_CHANGED, result)

    text, buttons = channel.post_text(obj)
    result = _run_change(self, post_id, message_id, 'update',
                         lambda: _edit(provider, chat_id, message_id, text, buttons))
    if isinstance(result, dict):
        return result
    if result.ok:
        ChannelPost.objects.filter(pk=post_id, message_id=message_id).update(reason='', updated_at=timezone.now())
        logger.info('update_channel_post: post=%s updated', post_id)
        return {'status': 'updated', 'reason': ''}
    if result.reason == MESSAGE_NOT_FOUND:
        return _mark_gone(post_id, message_id, MESSAGE_NOT_FOUND)
    return _note(post_id, message_id, f'update:{result.reason or "telegram_error"}')


@shared_task(name='telegram_bot.tasks.release_stuck_channel_posts', ignore_result=True)
def release_stuck_channel_posts():
    from telegram_bot.channel import release_stuck
    from telegram_bot.digest import release_stuck_digests

    release_stuck()
    release_stuck_digests()


@shared_task(name='telegram_bot.tasks.send_daily_digest', ignore_result=True)
def send_daily_digest():
    """Runs every few minutes; `digest.run_digest` decides whether today's post is due (9.44)."""
    from telegram_bot.digest import run_digest

    run_digest()
