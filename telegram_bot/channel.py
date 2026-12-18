"""Publishing to the Telegram channel (task 5.2): the only place that decides what goes where.

Callers (admin actions, signals, 5.3 for C2C) use `request_publish`; it records a `ChannelPost`
and queues `tasks.publish_to_channel` after commit. Bot API calls go through `provider.py` (3.4).

Safety rules (07-S1, 07-S2):
- nothing is published by itself: autopost is an admin flag, off by default, and never for imports;
- wholesale / express buyout go only to `TELEGRAM_B2B_CHANNEL_ID`; without it they are skipped,
  never sent to the public channel.
"""
import contextlib
import contextvars
import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from telegram_bot.models import (
    ACTIVE_POST_STATUSES,
    ChannelPost,
    ChannelPostStatus,
    ChannelPublishingSettings,
)

logger = logging.getLogger(__name__)

# Skip reasons stored in ChannelPost.reason (stable codes, shown in the admin).
REASON_LOTS_DISABLED = 'lots_disabled'
REASON_PUBLISHING_DISABLED = 'publishing_disabled'
REASON_NOT_CONFIGURED = 'not_configured'
REASON_NO_CHANNEL = 'no_channel'
REASON_NO_B2B_CHANNEL = 'no_b2b_channel'
REASON_B2B_DISABLED = 'b2b_disabled'
REASON_WHOLESALE_NOT_PUBLISHED = 'wholesale_not_published'
REASON_SOLD = 'sold'
REASON_CHANNEL_CHANGED = 'channel_changed'
REASON_OBJECT_DELETED = 'object_deleted'

# A queued/sending row older than this lost its task (broker restart, worker crash): it may be queued again.
STALE_AFTER = timedelta(minutes=30)
# Telegram sendPhoto limit; a bigger file is not read into worker memory, the post goes as text.
MAX_PHOTO_BYTES = 10 * 1024 * 1024

_autopost_suppressed = contextvars.ContextVar('telegram_autopost_suppressed', default=False)


@contextlib.contextmanager
def suppress_autopost():
    """Listings created inside this block are never autoposted (bulk import, 07-Q14)."""
    token = _autopost_suppressed.set(True)
    try:
        yield
    finally:
        _autopost_suppressed.reset(token)


def autopost_suppressed() -> bool:
    return _autopost_suppressed.get()


def pick_channel(listing) -> tuple[str, str]:
    """(chat_id, '') or ('', reason). Wholesale and express buyout never reach the public channel."""
    from core.modules import module_enabled

    if listing.status == listing.ListingStatus.SOLD:
        return '', REASON_SOLD
    if listing.is_wholesale and not listing.is_express_buyout:
        return '', REASON_WHOLESALE_NOT_PUBLISHED
    if listing.is_wholesale or listing.is_express_buyout:
        if not module_enabled('b2b'):
            return '', REASON_B2B_DISABLED
        b2b = str(getattr(settings, 'TELEGRAM_B2B_CHANNEL_ID', '') or '').strip()
        return (b2b, '') if b2b else ('', REASON_NO_B2B_CHANNEL)
    public = str(getattr(settings, 'TELEGRAM_CHANNEL_ID', '') or '').strip()
    return (public, '') if public else ('', REASON_NO_CHANNEL)


def _record_skip(listing, reason: str) -> ChannelPost:
    # chat_id='' row: one per object, keeps the latest reason the object was not published.
    post, _ = ChannelPost.objects.update_or_create(
        listing=listing, chat_id='',
        defaults={'status': ChannelPostStatus.SKIPPED, 'reason': reason},
    )
    logger.info('channel.publish skipped listing=%s reason=%s', listing.pk, reason)
    return post


def _publish_blocker(listing) -> str:
    """Reason the listing cannot be published right now, or ''."""
    from core.modules import module_enabled
    from telegram_bot.provider import telegram_configured

    if not module_enabled('lots'):
        return REASON_LOTS_DISABLED
    if not ChannelPublishingSettings.load().enabled:
        return REASON_PUBLISHING_DISABLED
    if not telegram_configured():
        return REASON_NOT_CONFIGURED
    return ''


def request_publish(listing) -> ChannelPost:
    """Queue a post of the lot. An active (queued/posted) post in the same chat is left as is."""
    reason = _publish_blocker(listing)
    chat_id = ''
    if not reason:
        chat_id, reason = pick_channel(listing)
    if reason:
        return _record_skip(listing, reason)

    with transaction.atomic():
        post = ChannelPost.objects.select_for_update().filter(listing=listing, chat_id=chat_id).first()
        if post is not None and post.status in ACTIVE_POST_STATUSES and not _is_stale(post):
            return post  # duplicate guard (07-Q4)
        if post is None:
            try:
                with transaction.atomic():
                    post = ChannelPost.objects.create(listing=listing, chat_id=chat_id)
            except IntegrityError:  # a parallel request created it first
                return ChannelPost.objects.get(listing=listing, chat_id=chat_id)
        else:  # skipped/failed/deleted earlier, or a stale queued row: reuse it
            post.status, post.reason, post.message_id, post.posted_at = (
                ChannelPostStatus.QUEUED, '', None, None)
            post.save(update_fields=['status', 'reason', 'message_id', 'posted_at', 'updated_at'])

    from telegram_bot.tasks import publish_to_channel
    post_id = post.pk
    transaction.on_commit(lambda: publish_to_channel.delay(post_id))
    return post


def _is_stale(post) -> bool:
    return post.status != ChannelPostStatus.POSTED and post.updated_at < timezone.now() - STALE_AFTER


def listing_post_content(listing):
    """(html_text, buttons, photo_or_None). Values are escaped by `formatting.listing_card_html` (5.1).

    Photo: only an image uploaded to our storage (`VehicleImage.image`). Auction photos
    (`source_url`, Copart/IAAI) are never sent (Q8, PHOTO_MODE=off until 2.11 is unfrozen).
    """
    from telegram_bot.formatting import listing_card_html
    from telegram_bot.texts import get_text

    vehicle = listing.vehicle
    url = f'{str(settings.SITE_URL).rstrip("/")}/listings/{listing.pk}'
    prefix = get_text('channel_express_prefix') if listing.is_express_buyout else ''
    text = listing_card_html(
        (vehicle.make, vehicle.model, vehicle.year), listing.price, listing.currency,
        prefix=prefix, url=url,
    )
    buttons = [{'text': get_text('btn_view_listing'), 'url': url}]
    return text, buttons, _uploaded_photo(vehicle)


def _uploaded_photo(vehicle):
    images = [img for img in vehicle.images.all() if img.image]  # prefetched: no N+1 (07-Q8)
    if not images:
        return None
    img = next((i for i in images if i.is_primary), images[0])
    try:
        if img.image.size > MAX_PHOTO_BYTES:
            logger.warning('channel.photo too large image=%s', img.pk)
            return None
        with img.image.open('rb') as fh:
            data = fh.read()
    except OSError as exc:
        logger.warning('channel.photo unreadable image=%s error=%s', img.pk, type(exc).__name__)
        return None
    from aiogram.types import BufferedInputFile

    return BufferedInputFile(data, filename=img.image.name.rsplit('/', 1)[-1] or 'photo.jpg')
