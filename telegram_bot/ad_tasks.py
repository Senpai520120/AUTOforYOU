"""Submission of an ad filled in the bot: photos are downloaded, then the site's own service creates the ad."""
import asyncio
import logging

import aiohttp
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter, TelegramServerError
from celery import shared_task
from django.core.cache import cache
from django.core.files.base import ContentFile
from rest_framework.exceptions import APIException

from core.c2c import c2c_enabled
from core.tasks import ResilientTask
from core.uploads import ImageUploadError
from local_listings.moderation_notify import listing_title
from local_listings.submission import prepare_photo, submit_listing
from telegram_bot import ad_form
from telegram_bot.ad_dialog import claim_key, created_listing, error_text, linked_user, locked_state
from telegram_bot.provider import get_telegram_provider
from telegram_bot.texts import get_text

logger = logging.getLogger(__name__)

CLAIM_SECONDS = 86400


async def _download(file_ids: list[str]) -> list[bytes]:
    bot = get_telegram_provider().bot()
    try:
        return [(await bot.download(file_id)).read() for file_id in file_ids]
    finally:
        await bot.session.close()


def _photos(file_ids: list[str]) -> list[tuple]:
    try:
        files = asyncio.run(_download(file_ids)) if file_ids else []
    except (TelegramNetworkError, TelegramServerError, TelegramRetryAfter, TimeoutError,
            aiohttp.ClientError) as exc:
        # Retried. Only the class: the text of an aiohttp error holds the file URL with the bot token.
        raise ConnectionError(type(exc).__name__) from None
    return [prepare_photo(ContentFile(content, name='photo')) for content in files]


def _notify(user_id: int, text: str) -> None:
    from integrations.tasks import send_notification

    try:
        send_notification.delay(user_id, text)
    except Exception as exc:  # noqa: BLE001 - the ad is already saved, a lost message must not repeat the task
        logger.error('ad submission: notice was not queued: %s', type(exc).__name__)


def submission_failed(telegram_id: int, token: str, reason: str, field: str = '') -> None:
    """The draft is open again, at the question to correct when it is known."""
    with locked_state(telegram_id) as state:
        if state.draft is None or state.draft['sending'] != token:
            return
        state.draft['sending'] = ''
        if field in ad_form.STEP_BY_FIELD:
            state.draft['field'] = field
        user_id = state.user_id
    _notify(user_id, get_text('ad_send_failed', reason=reason))


def _account(telegram_id: int, user_id: int):
    """The account the draft belongs to, read anew; None when it may not post any more."""
    user = linked_user(telegram_id)
    return user if user is not None and user.pk == user_id and c2c_enabled() else None


def _close_draft(telegram_id: int, token: str) -> bool:
    """Only the draft of this submission: another one may have been started since. True: the next car waits."""
    with locked_state(telegram_id) as state:
        if state.draft is not None and state.draft['sending'] == token:
            state.draft = None
            return bool(state.queue)
    return False


def _finish(telegram_id: int, token: str, listing) -> str:
    more = _close_draft(telegram_id, token)
    sent = get_text('ad_sent', title=listing_title(listing))
    _notify(listing.owner_id, f"{sent}\n\n{get_text('ad_next')}" if more else sent)
    return 'sent'


@shared_task(base=ResilientTask, bind=True, name='telegram_bot.ad_tasks.submit_ad')
def submit_ad(self, telegram_id: int, token: str) -> str:
    with locked_state(telegram_id) as state:
        draft = state.draft
        if draft is None or draft['sending'] != token:
            return 'stale'
        user_id = state.user_id
        if _account(telegram_id, user_id) is None:
            state.clear()
            return 'no_access'

    listing = created_listing(token)
    if listing is not None:  # the previous run failed between creating the ad and closing the draft
        return _finish(telegram_id, token, listing)

    claim, claimed = claim_key(token), False
    try:
        photos = _photos(draft['photos'])
        user = _account(telegram_id, user_id)  # the download takes minutes: a ban or an unlink may have come
        if user is None:
            _close_draft(telegram_id, token)
            return 'no_access'
        claimed = cache.add(claim, 0, CLAIM_SECONDS)
        if not claimed:  # the broker delivered the task twice, the other run finishes the work
            return 'duplicate'
        body = {**ad_form.payload(draft['data']), **dict.fromkeys(draft['consents'], True)}
        listing = submit_listing(user, body, photos)
    except ImageUploadError as exc:
        submission_failed(telegram_id, token, str(exc), ad_form.PHOTOS)
        return 'refused'
    except APIException as exc:
        cache.delete(claim)
        field = next(iter(exc.detail), '') if isinstance(exc.detail, dict) else ''
        submission_failed(telegram_id, token, error_text(exc), field)
        return 'refused'
    except Exception as exc:
        if claimed:  # never the mark of another run, which may have created the ad
            cache.delete(claim)
        if not isinstance(exc, ConnectionError) or self.request.retries >= self.max_retries:
            submission_failed(telegram_id, token, get_text('ad_send_retry'))
        raise

    cache.set(claim, listing.pk, CLAIM_SECONDS)
    return _finish(telegram_id, token, listing)
