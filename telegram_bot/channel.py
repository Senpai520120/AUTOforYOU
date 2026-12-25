"""Publishing to the Telegram channel (task 5.2): the only place that decides what goes where.

Callers (admin actions, signals, `approve_listing` for C2C in 5.3) use `request_publish`; it records
a `ChannelPost` and queues `tasks.publish_to_channel` after commit. A published post follows the object (5.2b):
`sync_lot_post` / `on_object_changed` (sold -> «ПРОДАНО» or delete, gone at the source or hidden -> delete,
price -> edit; lots changed with `QuerySet.update()` are synced by `ListingQuerySet`, 11.9),
`request_delete` (object deleted, admin),
`request_publish(force=True)` (delete the old post, publish again). Bot API calls go through `provider.py` (3.4).
One service for both kinds of objects: lots (`listings.Listing`) and C2C ads (`local_listings.LocalListing`).

Safety rules (07-S1, 07-S2):
- nothing is published by itself: autopost is an admin flag, off by default, and never for imports;
- wholesale / express buyout go only to `TELEGRAM_B2B_CHANNEL_ID`; without it they are skipped,
  never sent to the public channel;
- a C2C post carries only public data (no phone, name, email or description: 05-Q11) and only
  while the ad is `active`; with `C2C_ENABLED=false` nothing is recorded or sent (6.7);
- a section paused in the admin (9.36) publishes nothing new, but its posts are still edited and taken down.
"""
import contextlib
import contextvars
import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from telegram_bot.models import (
    ACTIVE_POST_STATUSES,
    ChannelPost,
    ChannelPostStatus,
    ChannelPublishingSettings,
    OnSoldAction,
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
REASON_C2C_DISABLED = 'c2c_disabled'
REASON_NOT_ACTIVE = 'not_active'
REASON_CONTACT_IN_TEXT = 'contact_in_text'
REASON_REPUBLISH = 'republish'
REASON_REMOVED_BY_ADMIN = 'removed_by_admin'
REASON_SOURCE_REMOVED = 'source_removed'
REASON_DEMO = 'demo'
REASON_UNKNOWN = 'невідомо, чи опубліковано: перевірте канал'  # the answer to the publication was lost
REASON_STUCK = 'stuck'  # the worker died: look in the channel before publishing again

# Lot fields a posted message depends on: a change of any of them syncs the post.
LOT_POST_FIELDS = (
    'status', 'price', 'currency', 'channel', 'is_express_buyout',  # channel: wholesale/B2B rules
    'availability', 'is_hidden', 'is_demo',
)

# A queued/sending row older than this lost its task (broker restart, worker crash): it may be queued again.
STALE_AFTER = timedelta(minutes=30)
# A queued row may wait its turn (rate limit, flood control), a sending one takes seconds.
QUEUED_LOST_AFTER = timedelta(hours=6)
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


def _is_local(obj) -> bool:
    from local_listings.models import LocalListing

    return isinstance(obj, LocalListing)


def _target(obj) -> dict:
    """ChannelPost lookup for the object: one of the two FKs."""
    return {'local_listing': obj} if _is_local(obj) else {'listing': obj}


def _setting(name: str) -> str:
    return str(getattr(settings, name, '') or '').strip()


def pick_local_channel(listing, for_edit: bool = False) -> tuple[str, str]:
    """C2C ad: only an active ad, to `TELEGRAM_LOCAL_CHANNEL_ID` or else the main channel.

    `for_edit`: a sold ad keeps its post (with the «ПРОДАНО» mark); every other rule still applies.
    """
    from local_listings.antispam import detect_contacts

    if listing.status != listing.Status.ACTIVE and not (for_edit and listing.status == listing.Status.SOLD):
        return '', REASON_NOT_ACTIVE
    # make/model are free text that goes into the post; antispam checks only the description.
    if listing.has_contact_in_text or detect_contacts(f'{listing.make} {listing.model}'):
        return '', REASON_CONTACT_IN_TEXT
    chat_id = _setting('TELEGRAM_LOCAL_CHANNEL_ID') or _setting('TELEGRAM_CHANNEL_ID')
    return (chat_id, '') if chat_id else ('', REASON_NO_CHANNEL)


def _withdrawal_reason(lot) -> str:
    """Why the lot is no offer any more and its post has to go, or ''. A sold lot is not withdrawn."""
    if lot.is_hidden:
        return REASON_REMOVED_BY_ADMIN
    if lot.is_demo:
        return REASON_DEMO
    return REASON_SOURCE_REMOVED if lot.availability == lot.Availability.REMOVED else ''


def pick_channel(listing, for_edit: bool = False) -> tuple[str, str]:
    """(chat_id, '') or ('', reason). Wholesale and express buyout never reach the public channel.

    `for_edit` (5.2b): the chat a posted post may stay in. Sold is allowed (the post gets «ПРОДАНО»),
    every other rule is the same as for publishing: a sold wholesale lot is deleted, never edited.
    """
    from core.modules import module_enabled

    if _is_local(listing):
        return pick_local_channel(listing, for_edit)
    if reason := _withdrawal_reason(listing):
        return '', reason
    if is_sold(listing) and not for_edit:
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
        **_target(listing), chat_id='',
        defaults={'status': ChannelPostStatus.SKIPPED, 'reason': reason},
    )
    logger.info('channel.publish skipped %s=%s reason=%s', next(iter(_target(listing))), listing.pk, reason)
    return post


def _publish_blocker(listing) -> str:
    """Reason the listing cannot be published right now, or ''."""
    from core.c2c import c2c_enabled
    from core.modules import module_enabled
    from telegram_bot.provider import telegram_configured

    if _is_local(listing):
        if not c2c_enabled():
            return REASON_C2C_DISABLED
    elif not module_enabled('lots'):
        return REASON_LOTS_DISABLED
    if not ChannelPublishingSettings.load().enabled:
        return REASON_PUBLISHING_DISABLED
    if not telegram_configured():
        return REASON_NOT_CONFIGURED
    return ''


def request_publish(listing, force: bool = False) -> ChannelPost | None:
    """Queue a post of the lot or C2C ad. An active (queued/posted) post in the same chat is left as is.

    `force=True` (admin «publish again», 5.2b): posted posts of the object are deleted from the channel
    and the object is published anew; a queued/sending post is still not doubled.
    C2C with `C2C_ENABLED=false`: None, no `ChannelPost` row at all (6.7).
    """
    from core.c2c import c2c_enabled

    if _is_local(listing) and not c2c_enabled():
        return None
    reason = _publish_blocker(listing)
    chat_id = ''
    if not reason:
        chat_id, reason = pick_channel(listing)
    if reason:
        return _record_skip(listing, reason)

    with transaction.atomic():
        old = list(_posted(listing).select_for_update().values_list('pk', 'chat_id', 'message_id')) if force else []
        _queue_deletes(old, REASON_REPUBLISH)  # runs after commit; the task checks the row still has that message
        post = ChannelPost.objects.select_for_update().filter(**_target(listing), chat_id=chat_id).first()
        republish = force and post is not None and post.status == ChannelPostStatus.POSTED
        if post is not None and post.status in ACTIVE_POST_STATUSES and not _is_stale(post) and not republish:
            return post  # duplicate guard (07-Q4)
        if post is None:
            try:
                with transaction.atomic():
                    post = ChannelPost.objects.create(**_target(listing), chat_id=chat_id)
            except IntegrityError:  # a parallel request created it first
                return ChannelPost.objects.get(**_target(listing), chat_id=chat_id)
        else:  # skipped/failed/deleted earlier, a stale queued row, or a forced republish: reuse it
            post.status, post.reason, post.message_id, post.posted_at = (
                ChannelPostStatus.QUEUED, '', None, None)
            post.save(update_fields=['status', 'reason', 'message_id', 'posted_at', 'updated_at'])

    from telegram_bot.tasks import publish_to_channel
    post_id = post.pk
    transaction.on_commit(lambda: publish_to_channel.delay(post_id), robust=True)  # broker down: logged, other callbacks run
    return post


def follows_posts(obj) -> bool:
    """Published posts follow the object. A pause does not stop that: an ad blocked meanwhile must leave the channel."""
    from core.c2c import c2c_in_environment
    from core.switches import allowed_by_environment

    return c2c_in_environment() if _is_local(obj) else allowed_by_environment('LOTS_ENABLED')


def _posted(obj):
    """Posts of the object that are in a channel now (have a message to edit or delete)."""
    return ChannelPost.objects.filter(**_target(obj), status=ChannelPostStatus.POSTED, message_id__isnull=False)


def _queue_deletes(targets, reason: str) -> None:
    if not targets:
        return
    from telegram_bot.tasks import delete_channel_post

    transaction.on_commit(lambda: [delete_channel_post.delay(pk, chat_id, message_id, reason)
                                   for pk, chat_id, message_id in targets], robust=True)


def request_update(obj) -> list[int]:
    """Re-render the object's posted posts after commit (price changed, sold, back on sale). Returns post ids.

    The admin publishing switch stops new posts only: a sold car must not stay «for sale» in the channel.
    """
    if not follows_posts(obj):
        return []
    ids = list(_posted(obj).values_list('pk', flat=True))
    if ids:
        from telegram_bot.tasks import update_channel_post

        transaction.on_commit(lambda: [update_channel_post.delay(pk) for pk in ids], robust=True)
    return ids


def request_delete(obj, reason: str = REASON_OBJECT_DELETED) -> list[int]:
    """Remove the object's posts from the channel after commit. Returns ids of posts queued for deletion.

    `chat_id`/`message_id` are copied into the task arguments here: from `pre_delete` the object row is
    gone by the time the task runs. A queued (not yet sent) publication is cancelled.

    A takedown works with the lots section switched off too; C2C off stays silent (6.7).
    """
    if _is_local(obj) and not follows_posts(obj):
        return []
    # `sending` too: `publish_to_channel` then deletes the message it has just sent (`_finish` finds no claim).
    ChannelPost.objects.filter(**_target(obj), status__in=(ChannelPostStatus.QUEUED, ChannelPostStatus.SENDING)).update(
        status=ChannelPostStatus.SKIPPED, reason=reason, updated_at=timezone.now())
    targets = list(_posted(obj).values_list('pk', 'chat_id', 'message_id'))
    _queue_deletes(targets, reason)
    return [pk for pk, _, _ in targets]


def is_sold(obj) -> bool:
    """Sold by us, or (a lot) sold according to its source."""
    if _is_local(obj):
        return obj.status == obj.Status.SOLD
    return obj.status == obj.ListingStatus.SOLD or obj.availability == obj.Availability.SOLD


def _same(old, new) -> bool:
    from decimal import Decimal

    if isinstance(old, Decimal):  # DB Decimal('10000.00') vs a just assigned 10000: same price
        return old == Decimal(str(new))
    return old == new


def lots_with_posts(lots) -> list[int]:
    """Ids of the lots in the queryset that have a post in a channel or on its way there."""
    return list(set(lots.filter(channel_posts__status__in=ACTIVE_POST_STATUSES).values_list('pk', flat=True)))


def sync_lot_post(lot) -> None:
    """Make the lot's posts match the lot: delete them, mark them «ПРОДАНО» or re-render them (5.2b, 11.9)."""
    if reason := _withdrawal_reason(lot):
        request_delete(lot, reason)
    elif is_sold(lot) and ChannelPublishingSettings.load().on_sold == OnSoldAction.DELETE:
        request_delete(lot, REASON_SOLD)
    else:
        request_update(lot)


def on_object_changed(obj, prev: dict) -> None:
    """Sync posted posts after a save (5.2b). `prev`: values of `LOT_POST_FIELDS` before the save."""
    if any(not _same(old, getattr(obj, name)) for name, old in prev.items()):
        sync_lot_post(obj)


def autopost_local_listing(listing, force: bool = False) -> ChannelPost | None:
    """A C2C ad became active (5.3, 5.3b). Posts only if the admin enabled autopost.

    Never raises: a channel problem must not undo or break the approval or the save that triggered it.
    `force`: a post left from an earlier active period (its delete task not run yet) is replaced, not kept.
    """
    from core.c2c import c2c_enabled

    if not c2c_enabled():
        return None
    try:
        if not ChannelPublishingSettings.load().autopost_local_listings:
            return None
        return request_publish(listing, force=force)
    except Exception:  # noqa: BLE001 - logged with traceback; the ad stays approved
        logger.exception('channel.autopost failed local_listing=%s', listing.pk)
        return None


def on_local_listing_status_change(listing, old: str, new: str) -> None:
    """The one handler of a C2C ad status move (5.3b): called from `signals` (post_save) and by bulk updates.

    sold -> «ПРОДАНО» mark or delete (`on_sold`); back to active (re-approval, renewal, unhide, unblock)
    -> a new post if autopost is on; any other move (hidden, expired, rejected, pending, blocked, deleted)
    -> the post is deleted. Bot API calls are queued with `transaction.on_commit` by the request_* functions,
    so a rolled back save sends nothing.
    """
    if not follows_posts(listing):  # 6.7: no rows, no Bot API calls
        return
    if old == new:
        return
    try:  # a channel problem never breaks the save, ban, expiry or account deletion that moved the status
        with transaction.atomic():  # savepoint: a DB error here does not poison the caller's transaction
            _sync_local_status(listing, new)
    except Exception:  # noqa: BLE001 - logged with traceback
        logger.exception('channel.sync failed local_listing=%s %s->%s', listing.pk, old, new)


def _sync_local_status(listing, new: str) -> None:
    status = listing.Status
    if new == status.SOLD:
        if ChannelPublishingSettings.load().on_sold == OnSoldAction.DELETE:
            request_delete(listing, REASON_SOLD)
        else:
            request_update(listing)
    elif new == status.ACTIVE:
        if not listing.owner.is_banned:  # defense in depth: a ban blocks the ads, nothing to post
            autopost_local_listing(listing, force=True)
    else:
        request_delete(listing, f'status:{new}')


def on_local_listing_changed(listing, prev: dict) -> None:
    """post_save of a C2C ad: `prev` - tracked values before the save. A status move goes to the handler above;
    any other tracked change (price, make/model, antispam flag) re-renders the post or deletes it if it no longer fits."""
    if prev['status'] != listing.status:
        on_local_listing_status_change(listing, prev['status'], listing.status)
    elif any(not _same(old, getattr(listing, name)) for name, old in prev.items()):
        try:  # the update task deletes a post that no longer fits (contact flag, make/model with a contact)
            with transaction.atomic():
                request_update(listing)
        except Exception:  # noqa: BLE001
            logger.exception('channel.update failed local_listing=%s', listing.pk)


def on_local_listings_bulk_status(listings, new: str) -> None:
    """`QuerySet.update()` sends no signals: bulk status changes call this with the ads as they were
    before the update (account deletion hides them, the expiry task)."""
    for listing in listings:
        on_local_listing_status_change(listing, listing.status, new)


def release_stuck() -> int:
    """Rows whose worker died become `failed`. Not sent again by itself: the message may already be in the channel."""
    now = timezone.now()
    lost = Q(status=ChannelPostStatus.SENDING, updated_at__lt=now - STALE_AFTER) | Q(
        status=ChannelPostStatus.QUEUED, updated_at__lt=now - QUEUED_LOST_AFTER)
    count = ChannelPost.objects.filter(lost).update(
        status=ChannelPostStatus.FAILED, reason=REASON_STUCK, updated_at=now)
    if count:
        logger.warning('telegram channel: %s posts were stuck and are marked failed', count)
    return count


def _is_stale(post) -> bool:
    return post.status != ChannelPostStatus.POSTED and post.updated_at < timezone.now() - STALE_AFTER


def listing_post_content(listing):
    """(html_text, buttons, photo_or_None). Values are escaped by `formatting.listing_card_html` (5.1).

    Photo: only an image uploaded to our storage (`VehicleImage.image`). Auction photos
    (`source_url`, Copart/IAAI) are never sent (Q8, PHOTO_MODE=off until 2.11 is unfrozen).
    """
    text, buttons = _listing_card(listing)
    return text, buttons, _uploaded_photo(listing.vehicle)


def _listing_card(listing):
    from telegram_bot.formatting import listing_card_html
    from telegram_bot.texts import get_text

    vehicle = listing.vehicle
    url = f'{str(settings.SITE_URL).rstrip("/")}/listings/{listing.pk}'
    prefix = get_text('channel_express_prefix') if listing.is_express_buyout else ''
    text = listing_card_html(
        (vehicle.make, vehicle.model, vehicle.year), listing.price, listing.currency,
        prefix=prefix, url=url,
    )
    if listing.lot_source:
        text += '\n' + get_text('channel_lot_source', source=listing.lot_source.title)
    return text, [{'text': get_text('btn_view_listing'), 'url': url}]


def local_listing_post_content(listing):
    """(html_text, buttons, photo_or_None) of a C2C ad: public fields only (`formatting.local_listing_card_html`).

    Photo: the primary uploaded photo, already resized and stripped of EXIF on upload (1.10, 8.4);
    its thumbnail if only that exists. `source_url` is never sent (no outside URLs in the channel).
    """
    text, buttons = _local_card(listing)
    images = [img for img in listing.images.all() if img.image or img.thumbnail]  # prefetched
    if not images:
        return text, buttons, None
    img = next((i for i in images if i.is_primary), images[0])
    return text, buttons, _read_photo(img.image or img.thumbnail, img.pk)


def _local_card(listing):
    from telegram_bot.formatting import local_listing_card_html
    from telegram_bot.texts import get_text

    url = f'{str(settings.SITE_URL).rstrip("/")}/local/{listing.pk}'
    text = local_listing_card_html(listing, url=url)
    return text, [{'text': get_text('btn_view_listing'), 'url': url}]


def post_content(obj):
    return local_listing_post_content(obj) if _is_local(obj) else listing_post_content(obj)


def post_text(obj):
    """(html_text, buttons) to edit a posted post: the same card, with the «ПРОДАНО» mark when sold (5.2b)."""
    from telegram_bot.texts import get_text

    text, buttons = _local_card(obj) if _is_local(obj) else _listing_card(obj)
    if is_sold(obj):
        text = get_text('channel_sold_prefix') + text
    return text, buttons


def removed_text() -> str:
    """Text of a post Telegram refused to delete (older than 48 hours): no card, no button."""
    from telegram_bot.texts import get_text

    return get_text('channel_removed')


def _uploaded_photo(vehicle):
    # Photos of a lot source stay on the site: a sent message could not follow a withdrawn permission.
    images = [img for img in vehicle.images.all() if img.image and not img.lot_source_id]  # prefetched (07-Q8)
    if not images:
        return None
    img = next((i for i in images if i.is_primary), images[0])
    return _read_photo(img.image, img.pk)


def _read_photo(field, image_pk):
    try:
        if field.size > MAX_PHOTO_BYTES:
            logger.warning('channel.photo too large image=%s', image_pk)
            return None
        with field.open('rb') as fh:
            data = fh.read()
    except OSError as exc:
        logger.warning('channel.photo unreadable image=%s error=%s', image_pk, type(exc).__name__)
        return None
    from aiogram.types import BufferedInputFile

    return BufferedInputFile(data, filename=field.name.rsplit('/', 1)[-1] or 'photo.jpg')
