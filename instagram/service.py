"""Instagram autoposting of private ads (task 5.6): the only place that decides what is posted and removed.

A post is a row that moves through statuses; every move is a conditional `UPDATE`, so two workers or a
repeated task cannot do the same step twice. `media_publish` is sent once: if its answer is lost the row
becomes `unknown` and is never published again (a missed post is better than a double one).
Ads changed with `QuerySet.update()` send no signals: `reconcile` (beat, every 10 minutes) is the truth.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Exists, F, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from core.c2c import c2c_enabled
from instagram import content
from instagram.models import LIVE_STATUSES, InstagramPost, InstagramSettings
from instagram.models import InstagramPostStatus as S
from instagram.provider import (
    DEMO_PREFIX,
    NO_CONTAINER,
    NOT_FOUND_OR_NO_ACCESS,
    NOT_READY,
    PAUSING,
    PAUSING_CODES,
    TOKEN_REJECTED,
    ApiError,
    DemoInstagramProvider,
    InstagramProvider,
    NetworkError,
    get_instagram_provider,
)
from integrations.base import MODE_REAL
from local_listings.models import LocalListing

logger = logging.getLogger(__name__)

# Reasons stored in InstagramPost.reason (stable codes, shown in the admin).
REASON_C2C_DISABLED = 'c2c_disabled'
REASON_DISABLED = 'publishing_disabled'
REASON_BEFORE_CONSENT = 'before_consent'
REASON_NOT_CONFIGURED = 'not_configured'
REASON_TOKEN_REJECTED = 'token_rejected'
REASON_PAUSED = 'paused'
REASON_DAILY_LIMIT = 'daily_limit'
REASON_COOLDOWN = 'cooldown'
REASON_OBJECT_DELETED = 'object_deleted'
REASON_NOT_ACTIVE = 'not_active'
REASON_OWNER_BANNED = 'owner_banned'
REASON_CONTACT = 'contact_in_text'
REASON_NO_PHOTO = 'no_photo'
REASON_CHANGED = 'ad_changed'
REASON_ADMIN = 'removed_by_admin'
REASON_DELETE_FAILED = 'delete_failed'
REASON_CHECK_BY_HAND = 'check_by_hand'
REASON_NOT_FOUND = 'not_found_or_no_access'
REASON_NOT_CONFIRMED = 'publish_not_confirmed'
REASON_CONTAINER_TIMEOUT = 'container_timeout'
REASON_CONTAINER_ERROR = 'container_error'
REASON_NETWORK = 'network'

MAX_ATTEMPTS = 5
MAX_POLLS = 5  # once a minute, up to 5 minutes (Meta's advice)
POLL_DELAY = timedelta(seconds=60)
BLOCKED_DELAY = timedelta(hours=1)
PAUSE = timedelta(hours=24)
DELETE_LEASE = timedelta(minutes=10)
STALE_AFTER = timedelta(minutes=15)  # a worker is gone: the task time limit is 3 minutes
UNKNOWN_GRACE = timedelta(minutes=5)
NOT_CONFIRMED_AFTER = timedelta(hours=1)  # Meta may still be finishing a request whose answer was lost
UNKNOWN_LIMIT = timedelta(hours=24)  # the container is gone by then: only a person can tell
NEW_ADS_PER_RUN = 100
# Blockers that pass by themselves or after the owner's action: a queued post waits instead of being dropped.
_WAITING = (REASON_NOT_CONFIGURED, REASON_TOKEN_REJECTED, REASON_PAUSED)


# ─── Rules ───────────────────────────────────────────────────────────────────

def withdrawal_reason(listing) -> str:
    """Why the ad may not be on Instagram at all, or ''. A post of such an ad is removed."""
    if listing is None:
        return REASON_OBJECT_DELETED
    if listing.status != listing.Status.ACTIVE or (
            listing.expires_at is not None and listing.expires_at <= timezone.now()):
        return REASON_NOT_ACTIVE
    if listing.owner.is_banned:
        return REASON_OWNER_BANNED
    return REASON_CONTACT if content.has_private_text(listing) else ''


def _ad_problem(listing) -> str:
    return withdrawal_reason(listing) or ('' if content.photo_of(listing) else REASON_NO_PHOTO)


def _global_blocker(listing) -> str:
    """Why nothing may be published for this ad whatever it looks like, or ''."""
    if not c2c_enabled():
        return REASON_C2C_DISABLED
    cfg = InstagramSettings.objects.filter(pk=1).first()
    if cfg is None or not cfg.enabled:
        return REASON_DISABLED
    if cfg.consent_from is None or listing.created_at < cfg.consent_from:
        return REASON_BEFORE_CONSENT
    provider = InstagramProvider()
    if not provider.can_publish():
        return REASON_NOT_CONFIGURED
    if cfg.rejected_token_hash == provider.token_hash():
        return REASON_TOKEN_REJECTED
    if cfg.paused_until and cfg.paused_until > timezone.now():
        return REASON_PAUSED
    return ''


def _in_cooldown(listing) -> bool:
    since = timezone.now() - timedelta(hours=settings.INSTAGRAM_REPOST_COOLDOWN_HOURS)
    return InstagramPost.objects.filter(local_listing=listing, publish_started_at__gt=since).exists()


def _limit_reached() -> bool:
    since = timezone.now() - timedelta(hours=24)
    return InstagramPost.objects.filter(publish_started_at__gt=since).count() >= settings.INSTAGRAM_DAILY_LIMIT


# ─── Queueing ────────────────────────────────────────────────────────────────

def request_publish(listing, manual: bool = False) -> InstagramPost | None:
    """Queue a post of the ad. A live post is returned as it is.

    Automatic calls record nothing while publishing is closed, and do not come back after a failure or
    after an administrator removed the post; `manual` (admin action) records why it was skipped.
    """
    live = InstagramPost.objects.filter(local_listing=listing, status__in=LIVE_STATUSES).first()
    if live:
        return live
    last = InstagramPost.objects.filter(local_listing=listing).order_by('-pk').first()
    if not manual and last and (last.held or last.status == S.FAILED):
        return None
    blocker = _global_blocker(listing)
    if blocker and not manual:
        return None
    reason = blocker or _ad_problem(listing) or (REASON_COOLDOWN if _in_cooldown(listing) else '')
    if reason == REASON_COOLDOWN and not manual:
        return None
    fields = dict(status=S.SKIPPED if reason else S.QUEUED, reason=reason, held=False, container_id='',
                  attempts=0, polls=0, next_step_at=None)
    try:
        with transaction.atomic():
            if last and last.status == S.SKIPPED:  # never sent to Instagram: reuse the row
                InstagramPost.objects.filter(pk=last.pk, status=S.SKIPPED).update(updated_at=timezone.now(), **fields)
                post = InstagramPost.objects.get(pk=last.pk)
            else:
                post = InstagramPost.objects.create(local_listing=listing, **fields)
    except IntegrityError:  # a parallel task queued it first
        return InstagramPost.objects.filter(local_listing=listing, status__in=LIVE_STATUSES).first()
    if post.status == S.QUEUED:
        _schedule(post.pk)
    return post


def request_removal(post: InstagramPost, reason: str, hold: bool = False) -> None:
    """Cancel a post that was not sent, delete a posted one. `hold`: never repost automatically."""
    extra = {'held': True} if hold else {}
    if InstagramPost.objects.filter(pk=post.pk, status__in=(S.QUEUED, S.PROCESSING)).update(
            status=S.SKIPPED, reason=reason, next_step_at=None, updated_at=timezone.now(), **extra):
        return
    if InstagramPost.objects.filter(pk=post.pk, status__in=(S.POSTED, S.MANUAL_DELETE)).update(
            status=S.DELETING, reason=reason, attempts=0, next_step_at=None, updated_at=timezone.now(), **extra):
        _schedule(post.pk)
    elif hold:  # publishing or unknown: the hold is kept, the removal happens once the outcome is known
        InstagramPost.objects.filter(pk=post.pk).update(updated_at=timezone.now(), **extra)


def check_post(post: InstagramPost) -> None:
    """Remove the post if its ad may not be shown any more or the price or model changed."""
    listing = post.local_listing
    if post.held and post.status == S.POSTED:
        request_removal(post, REASON_ADMIN)
    elif reason := withdrawal_reason(listing):
        request_removal(post, reason)
    elif post.fingerprint and post.fingerprint != content.fingerprint(listing):
        request_removal(post, REASON_CHANGED)


def sync_listing(listing_id: int) -> None:
    """After a save of the ad: take down or queue."""
    listing = LocalListing.objects.select_related('owner', 'city').filter(pk=listing_id).first()
    if listing is None:
        return
    post = InstagramPost.objects.filter(local_listing=listing, status__in=LIVE_STATUSES).first()
    if post:
        check_post(post)
    elif listing.status == listing.Status.ACTIVE:
        request_publish(listing)


def remove_orphan(post_id: int) -> None:
    post = InstagramPost.objects.filter(pk=post_id, local_listing__isnull=True).first()
    if post:
        request_removal(post, REASON_OBJECT_DELETED)


# ─── Steps ───────────────────────────────────────────────────────────────────

def _schedule(post_id: int, delay: timedelta | None = None) -> None:
    from instagram.tasks import process_post

    countdown = delay.total_seconds() if delay else None
    transaction.on_commit(lambda: process_post.apply_async(args=[post_id], countdown=countdown), robust=True)


def _move(post_id: int, expected: str, **fields) -> bool:
    """Write only while the row is still in `expected`: a removal in between must not be overwritten."""
    return bool(InstagramPost.objects.filter(pk=post_id, status=expected).update(updated_at=timezone.now(), **fields))


def _wait(post_id: int, delay: timedelta, reason: str = '', **fields) -> str:
    if _move(post_id, S.PROCESSING, status=S.QUEUED, reason=reason, next_step_at=timezone.now() + delay, **fields):
        _schedule(post_id, delay)
    return S.QUEUED


def _fail(post_id: int, reason: str, expected: str = S.PROCESSING) -> str:
    _move(post_id, expected, status=S.FAILED, reason=reason, next_step_at=None)
    logger.warning('instagram.publish post=%s failed reason=%s', post_id, reason)
    return S.FAILED


def _retry(post: InstagramPost, reason: str, **fields) -> str:
    """A step that is safe to repeat failed: wait longer each time, then give up."""
    attempts = post.attempts + 1
    if attempts >= MAX_ATTEMPTS:
        return _fail(post.pk, reason)
    return _wait(post.pk, POLL_DELAY * 2 ** attempts, reason, attempts=attempts, **fields)


def _note_refusal(error: ApiError) -> str:
    """Remember a refusal that concerns the whole account. Returns the reason to wait with, or ''."""
    if error.code == TOKEN_REJECTED:
        InstagramSettings.load()
        InstagramSettings.objects.filter(pk=1).update(
            rejected_token_hash=InstagramProvider().token_hash(), token_rejected_at=timezone.now())
        logger.error('instagram: the access token was rejected, replace INSTAGRAM_ACCESS_TOKEN')
        return REASON_TOKEN_REJECTED
    if error.code in PAUSING_CODES or (error.code, error.subcode) in PAUSING:
        reason = f'api:{error.code}/{error.subcode}'
        InstagramSettings.load()
        InstagramSettings.objects.filter(pk=1).update(paused_until=timezone.now() + PAUSE, pause_reason=reason)
        logger.warning('instagram: publishing paused reason=%s', reason)
        return REASON_PAUSED
    return ''


def _refused(post: InstagramPost, error: ApiError) -> str:
    """Meta refused a step before publication."""
    if waiting := _note_refusal(error):
        return _wait(post.pk, BLOCKED_DELAY, waiting)
    if (error.code, error.subcode) == NOT_READY:
        return _retry(post, f'api:{error.code}/{error.subcode}')
    if (error.code, error.subcode) == NO_CONTAINER:
        return _retry(post, f'api:{error.code}/{error.subcode}', container_id='', polls=0)
    return _fail(post.pk, f'api:{error.code}/{error.subcode}')


def publish_step(post_id: int) -> str:
    """One step of a queued post: create the container, check it, or publish."""
    now = timezone.now()
    due = Q(next_step_at__isnull=True) | Q(next_step_at__lte=now)
    if not InstagramPost.objects.filter(due, pk=post_id, status=S.QUEUED).update(status=S.PROCESSING, updated_at=now):
        return 'noop'
    post = InstagramPost.objects.select_related('local_listing__owner', 'local_listing__city').get(pk=post_id)
    listing = post.local_listing
    blocker = _ad_problem(listing)
    if not blocker:
        blocker = _global_blocker(listing)
    if blocker in _WAITING:
        return _wait(post_id, BLOCKED_DELAY, blocker)
    if blocker:
        _move(post_id, S.PROCESSING, status=S.SKIPPED, reason=blocker, next_step_at=None)
        return S.SKIPPED
    if _limit_reached():
        return _wait(post_id, BLOCKED_DELAY, REASON_DAILY_LIMIT)
    provider = get_instagram_provider()
    # A container made in the other mode (demo or real) means nothing to this provider: start again.
    foreign = post.container_id.startswith(DEMO_PREFIX) != isinstance(provider, DemoInstagramProvider)
    try:
        if not post.container_id or foreign:
            return _create_container(provider, post, listing)
        return _check_container(provider, post, listing)
    except NetworkError:
        return _retry(post, REASON_NETWORK)
    except ApiError as error:
        return _refused(post, error)


def _create_container(provider, post, listing) -> str:
    text = content.caption(listing)
    container_id = provider.create_container(content.photo_url(post.pk), text, content.title(listing))
    return _wait(post.pk, POLL_DELAY, container_id=container_id, polls=0, caption=text,
                 fingerprint=content.fingerprint(listing))


def _check_container(provider, post, listing) -> str:
    if post.fingerprint != content.fingerprint(listing):  # the caption in the container is out of date
        return _wait(post.pk, timedelta(0), container_id='', polls=0)
    state = provider.container_status(post.container_id)
    if state == 'FINISHED':
        return _publish(provider, post)
    if state == 'IN_PROGRESS':
        if post.polls + 1 >= MAX_POLLS:
            return _fail(post.pk, REASON_CONTAINER_TIMEOUT)
        return _wait(post.pk, POLL_DELAY, polls=post.polls + 1)
    if state == 'EXPIRED':
        return _retry(post, REASON_CONTAINER_ERROR, container_id='', polls=0)
    if state == 'PUBLISHED':  # published by an earlier request whose answer was lost
        _move(post.pk, S.PROCESSING, status=S.UNKNOWN, publish_started_at=timezone.now(), next_step_at=None)
        return S.UNKNOWN
    return _fail(post.pk, REASON_CONTAINER_ERROR)


def _publish(provider, post) -> str:
    # The ad is read again: it may have been hidden while Meta was processing the photo.
    listing = LocalListing.objects.select_related('owner', 'city').filter(pk=post.local_listing_id).first()
    if blocker := _ad_problem(listing) or _global_blocker(listing):
        _move(post.pk, S.PROCESSING, status=S.SKIPPED, reason=blocker, next_step_at=None)
        return S.SKIPPED
    if post.fingerprint != content.fingerprint(listing):
        return _wait(post.pk, timedelta(0), container_id='', polls=0)
    with transaction.atomic():  # the settings row serialises the daily limit between workers
        InstagramSettings.objects.select_for_update().get(pk=1)
        if _limit_reached():
            return _wait(post.pk, BLOCKED_DELAY, REASON_DAILY_LIMIT)
        if not _move(post.pk, S.PROCESSING, status=S.PUBLISHING, reason='', publish_started_at=timezone.now(),
                     is_demo=isinstance(provider, DemoInstagramProvider)):
            return 'noop'
    try:
        media_id = provider.publish(post.container_id)
    except NetworkError:  # never sent again: Instagram may have published it
        _move(post.pk, S.PUBLISHING, status=S.UNKNOWN, reason=REASON_NETWORK, next_step_at=None)
        logger.warning('instagram.publish post=%s outcome unknown', post.pk)
        return S.UNKNOWN
    except ApiError as error:  # refused: nothing was published
        _move(post.pk, S.PUBLISHING, status=S.PROCESSING, publish_started_at=None)
        return _refused(post, error)
    return _mark_posted(post.pk, S.PUBLISHING, media_id)


def _mark_posted(post_id: int, expected: str, media_id: str) -> str:
    _move(post_id, expected, status=S.POSTED, reason='', media_id=media_id, posted_at=timezone.now(),
          next_step_at=None)
    logger.info('instagram.publish post=%s posted', post_id)
    post = InstagramPost.objects.select_related('local_listing__owner').get(pk=post_id)
    check_post(post)  # hidden or re-priced while the request was in flight
    return S.POSTED


def resolve_unknown(post_id: int) -> str:
    """The answer to `media_publish` was lost: look at the container, then for the post itself."""
    post = InstagramPost.objects.filter(pk=post_id, status=S.UNKNOWN).first()
    if post is None:
        return 'noop'
    provider = get_instagram_provider()
    # A row of the real account means nothing to the demo provider, and the reverse.
    if provider and post.is_demo != isinstance(provider, DemoInstagramProvider):
        return 'noop'
    age = timezone.now() - post.publish_started_at
    if age > UNKNOWN_LIMIT:
        _move(post_id, S.UNKNOWN, status=S.MANUAL_DELETE, reason=REASON_CHECK_BY_HAND)
        return S.MANUAL_DELETE
    if provider is None or InstagramSettings.load().rejected_token_hash == provider.token_hash():
        return 'noop'
    try:
        state = provider.container_status(post.container_id)
        if state in ('PUBLISHED', 'FINISHED'):
            url = content.listing_url(post.local_listing_id) if post.local_listing_id else post.caption.rsplit('\n', 1)[-1]
            used = set(InstagramPost.objects.exclude(media_id='').values_list('media_id', flat=True))
            for media_id, text in provider.recent_media():
                # The whole last line: `/local/1` must not match `/local/12`.
                if media_id not in used and url in text.split():
                    return _mark_posted(post_id, S.UNKNOWN, media_id)
    except NetworkError:
        return S.UNKNOWN
    except ApiError as error:
        _note_refusal(error)
        return S.UNKNOWN
    if state == 'PUBLISHED':
        _move(post_id, S.UNKNOWN, status=S.MANUAL_DELETE, reason=REASON_CHECK_BY_HAND)
        return S.MANUAL_DELETE
    if state in ('FINISHED', 'ERROR', 'EXPIRED') and age > NOT_CONFIRMED_AFTER:
        return _fail(post_id, REASON_NOT_CONFIRMED, expected=S.UNKNOWN)
    return S.UNKNOWN


def set_media_id(post: InstagramPost, media_id: str) -> None:
    """An administrator found the post by hand. An unknown row is thereby published; its ad is checked."""
    if post.status == S.UNKNOWN:
        _mark_posted(post.pk, S.UNKNOWN, media_id)
    else:
        _move(post.pk, S.MANUAL_DELETE, media_id=media_id)


def delete_step(post_id: int) -> str:
    """Delete the post. Deleting twice is harmless, so network failures are repeated."""
    now = timezone.now()
    due = Q(next_step_at__isnull=True) | Q(next_step_at__lte=now)
    if not InstagramPost.objects.filter(due, pk=post_id, status=S.DELETING).update(
            next_step_at=now + DELETE_LEASE, updated_at=now):
        return 'noop'
    post = InstagramPost.objects.get(pk=post_id)

    def finish(status, **fields):
        _move(post_id, S.DELETING, status=status, next_step_at=None, **fields)
        return status

    if post.is_demo:
        return finish(S.DELETED)
    if not post.media_id:
        return finish(S.MANUAL_DELETE, reason=REASON_CHECK_BY_HAND)
    provider = get_instagram_provider()
    if provider is None or isinstance(provider, DemoInstagramProvider):
        return finish(S.MANUAL_DELETE, reason=REASON_NOT_CONFIGURED)
    if InstagramSettings.load().rejected_token_hash == provider.token_hash():
        return finish(S.MANUAL_DELETE, reason=REASON_TOKEN_REJECTED)
    try:
        provider.delete_media(post.media_id)
    except ApiError as error:
        if (error.code, error.subcode) == NOT_FOUND_OR_NO_ACCESS:
            return finish(S.MANUAL_DELETE, reason=REASON_NOT_FOUND)
        if _note_refusal(error) == REASON_TOKEN_REJECTED:
            return finish(S.MANUAL_DELETE, reason=REASON_TOKEN_REJECTED)
    except NetworkError:
        pass
    else:
        logger.info('instagram.delete post=%s deleted', post_id)
        return finish(S.DELETED)
    attempts = post.attempts + 1
    if attempts >= MAX_ATTEMPTS:
        logger.warning('instagram.delete post=%s needs manual removal', post_id)
        return finish(S.MANUAL_DELETE, reason=REASON_DELETE_FAILED, attempts=attempts)
    delay = POLL_DELAY * 2 ** attempts
    _move(post_id, S.DELETING, attempts=attempts, next_step_at=timezone.now() + delay)
    _schedule(post_id, delay)
    return S.DELETING


def process(post_id: int) -> str:
    status = InstagramPost.objects.filter(pk=post_id).values_list('status', flat=True).first()
    if status == S.QUEUED:
        return publish_step(post_id)
    if status == S.DELETING:
        return delete_step(post_id)
    return 'noop'


# ─── Reconciliation ──────────────────────────────────────────────────────────

def _release_stale() -> None:
    now = timezone.now()
    stale = InstagramPost.objects.filter(updated_at__lt=now - STALE_AFTER)
    stale.filter(status=S.PROCESSING).update(status=S.QUEUED, next_step_at=None, updated_at=now)
    # The request may have reached Instagram: never published again.
    stale.filter(status=S.PUBLISHING).update(status=S.UNKNOWN, reason=REASON_NETWORK, updated_at=now)


def _recover_manual() -> None:
    """Posts that could not be deleted without a working token: delete them now, or keep if the ad is back."""
    provider = InstagramProvider()
    cfg = InstagramSettings.objects.filter(pk=1).first()
    if provider.mode != MODE_REAL or not provider.is_configured() or (cfg and cfg.rejected_token_hash == provider.token_hash()):
        return
    waiting = InstagramPost.objects.filter(
        status=S.MANUAL_DELETE, reason__in=(REASON_NOT_CONFIGURED, REASON_TOKEN_REJECTED))
    for post in waiting.select_related('local_listing__owner'):
        listing = post.local_listing
        if not post.held and not withdrawal_reason(listing) and post.fingerprint == content.fingerprint(listing):
            _move(post.pk, S.MANUAL_DELETE, status=S.POSTED, reason='')
        else:
            request_removal(post, REASON_ADMIN if post.held else REASON_NOT_ACTIVE)


def _new_candidates():
    cfg = InstagramSettings.objects.filter(pk=1).first()
    if not c2c_enabled() or cfg is None or not cfg.enabled or cfg.consent_from is None:
        return []
    posts = InstagramPost.objects.filter(local_listing=OuterRef('pk'))
    since = timezone.now() - timedelta(hours=settings.INSTAGRAM_REPOST_COOLDOWN_HOURS)
    return (LocalListing.objects
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()),
                    status=LocalListing.Status.ACTIVE, created_at__gte=cfg.consent_from, owner__is_banned=False)
            .exclude(Exists(posts.filter(Q(status__in=LIVE_STATUSES) | Q(publish_started_at__gt=since))))
            # Same rule as `request_publish`: a failure or an admin removal in the latest row is final.
            .annotate(last_status=Coalesce(Subquery(posts.order_by('-pk').values('status')[:1]), Value('')),
                      last_held=Coalesce(Subquery(posts.order_by('-pk').values('held')[:1]), Value(False)))
            .exclude(Q(last_status=S.FAILED) | Q(last_held=True))
            # Ads never tried first: skipped ones (no photo) must not crowd them out of the batch.
            .annotate(tried=Exists(posts)).order_by(F('tried').asc(), 'created_at')
            .select_related('owner', 'city')[:NEW_ADS_PER_RUN])


def reconcile() -> None:
    _release_stale()
    live = InstagramPost.objects.filter(status__in=(S.QUEUED, S.PROCESSING, S.POSTED))
    live = live.select_related('local_listing__owner').prefetch_related('local_listing__images')
    for post in live.iterator(chunk_size=200):
        check_post(post)
    _recover_manual()
    unknown = InstagramPost.objects.filter(status=S.UNKNOWN, updated_at__lt=timezone.now() - UNKNOWN_GRACE)
    for post_id in list(unknown.values_list('pk', flat=True)):
        resolve_unknown(post_id)
    for listing in _new_candidates():
        request_publish(listing)
    now = timezone.now()
    due = InstagramPost.objects.filter(
        Q(next_step_at__isnull=True) | Q(next_step_at__lte=now), status__in=(S.QUEUED, S.DELETING))
    for post_id in list(due.values_list('pk', flat=True)):
        _schedule(post_id)
