"""9.26: stricter limits while an account is new, so a spam account cannot reach many people at once.

An account is new for NEW_ACCOUNT_DAYS, or until it earns trust earlier: an approved ad or a confirmed deal.
A limit of 0 switches that check off. Every check locks or expects the lock of the user's row, so two
simultaneous requests cannot both take the last free place.
"""
import unicodedata
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import Throttled

WINDOW = timedelta(hours=24)
LIMIT_CODE = 'new_account_limit'

DIALOGS_TEXT = (
    'Новий акаунт може почати не більше {limit} нових діалогів за добу. '
    'Написати новому продавцю можна буде після {when}.'
)
DIRECT_DIALOGS_TEXT = (
    'За добу можна написати першим не більше ніж {limit} новим людям. '
    'Написати ще комусь можна буде після {when}.'
)
SAME_TEXT_TEXT = (
    'Новий акаунт не може надсилати однаковий текст більш ніж {limit} людям за добу. '
    'Напишіть інший текст або повторіть після {when}.'
)
ADS_TEXT = (
    'Новий акаунт може подати не більше {limit} оголошень за добу. '
    'Подати наступне можна буде після {when}.'
)
OPEN_REQUESTS_TEXT = (
    'Новий акаунт може опублікувати не більше {limit} заявок за добу. '
    'Наступну можна буде опублікувати після {when}.'
)
OFFERS_TEXT = (
    'Новий акаунт може відгукнутися не більше ніж на {limit} заявок за добу. '
    'Відгукнутися знову можна буде після {when}.'
)


class NewAccountLimit(Throttled):
    """429 with a Ukrainian text and a code, so the site shows it instead of its general «too many requests»."""

    def __init__(self, text: str, available_at):
        super().__init__(detail={'detail': text, 'code': LIMIT_CODE})
        self.wait = max(1, int((available_at - timezone.now()).total_seconds()))


def is_restricted(user) -> bool:
    days = settings.NEW_ACCOUNT_DAYS
    if days <= 0 or user.is_staff or user.is_admin_role or user.is_broker or user.is_verified_dealer:
        return False
    if user.created_at <= timezone.now() - timedelta(days=days):
        return False
    return not _has_earned_trust(user)


def _has_earned_trust(user) -> bool:
    from deals.models import Deal
    from local_listings.models import LocalListing

    approved = (LocalListing.Status.ACTIVE, LocalListing.Status.SOLD, LocalListing.Status.EXPIRED)
    return (
        LocalListing.objects.filter(owner=user, status__in=approved).exists()
        or Deal.objects.filter(Q(seller=user) | Q(buyer=user), status=Deal.Status.CONFIRMED).exists()
    )


def lock_users(*user_ids) -> None:
    """Lock account rows until the transaction ends, in one order for everybody, so two writers never deadlock."""
    list(
        get_user_model().objects.select_for_update(no_key=True)
        .filter(pk__in=user_ids).order_by('pk').values_list('pk')
    )


def _refuse_if_full(times, limit: int, text: str) -> None:
    """`times`: when each place in the daily window was taken; the next is free when enough of them leave it."""
    if len(times) < limit:
        return
    available_at = sorted(times)[len(times) - limit] + WINDOW
    when = timezone.localtime(available_at + timedelta(minutes=1)).strftime('%H:%M %d.%m.%Y')
    raise NewAccountLimit(text.format(limit=limit, when=when), available_at)


def check_new_dialog(user) -> None:
    """Before a dialog with a private seller is created; the caller holds the lock on `user`."""
    from messaging.models import Conversation

    limit = settings.NEW_ACCOUNT_DIALOGS_PER_DAY
    if limit <= 0 or not is_restricted(user):
        return
    started = Conversation.objects.filter(
        initiator=user, is_private=True, direct_key__isnull=True, created_at__gt=timezone.now() - WINDOW,
    ).values_list('created_at', flat=True)
    _refuse_if_full(list(started), limit, DIALOGS_TEXT)


def check_new_direct_dialog(user) -> None:
    """9.71: the daily number of people a user writes to first without an ad; the caller locks `user`."""
    from messaging.models import Conversation

    limit = settings.DIRECT_DIALOGS_PER_DAY
    lower = settings.NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY
    if lower > 0 and is_restricted(user):
        limit = min(limit, lower) if limit > 0 else lower
    if limit <= 0:
        return
    started = Conversation.objects.filter(
        initiator=user, direct_key__isnull=False, created_at__gt=timezone.now() - WINDOW,
    ).values_list('created_at', flat=True)
    _refuse_if_full(list(started), limit, DIRECT_DIALOGS_TEXT)


# Letters by their Unicode category that show nothing on screen.
_INVISIBLE_LETTERS = frozenset('\u115f\u1160\u3164\uffa0')


def _normalized(text: str) -> str:
    """Letters and digits only, so spaces, punctuation, emoji and invisible characters do not make a text new."""
    composed = unicodedata.normalize('NFC', text).casefold()
    return ''.join(c for c in composed if c.isalnum() and c not in _INVISIBLE_LETTERS)


def check_same_text(user, conversation, text: str) -> None:
    """Before `user` sends `text` in a dialog they started; the caller holds the lock on `user`."""
    from messaging.models import Message

    limit = settings.NEW_ACCOUNT_SAME_TEXT_RECIPIENTS
    wanted = _normalized(text)
    if (
        limit <= 0 or not wanted or not conversation.is_private
        or conversation.initiator_id != user.pk or not is_restricted(user)
    ):
        return
    sent = Message.objects.filter(
        sender=user, conversation__initiator=user, conversation__is_private=True,
        created_at__gt=timezone.now() - WINDOW,
    ).values_list('conversation__participants', 'text', 'created_at')
    last_time = {}  # recipient -> the latest time they got this text
    for recipient_id, other_text, created_at in sent:
        if recipient_id != user.pk and _normalized(other_text) == wanted:
            last_time[recipient_id] = max(created_at, last_time.get(recipient_id, created_at))
    if any(p.pk in last_time for p in conversation.participants.all()):
        return  # this person already has the text: no new recipient
    _refuse_if_full(list(last_time.values()), limit, SAME_TEXT_TEXT)


def check_new_open_request(user) -> None:
    """9.70: a request in the feed is a publication, so it shares the daily limit of ads.

    The caller holds the lock on `user`.
    """
    from services.models import OpenRequest

    limit = settings.NEW_ACCOUNT_ADS_PER_DAY
    if limit <= 0 or not is_restricted(user):
        return
    published = OpenRequest.objects.filter(
        author=user, created_at__gt=timezone.now() - WINDOW,
    ).values_list('created_at', flat=True)
    _refuse_if_full(list(published), limit, OPEN_REQUESTS_TEXT)


def check_new_offer(user) -> None:
    """9.70: an offer starts contact with a new person, so it shares the daily limit of new dialogs."""
    from services.models import RequestOffer

    limit = settings.NEW_ACCOUNT_DIALOGS_PER_DAY
    if limit <= 0 or not is_restricted(user):
        return
    made = RequestOffer.objects.filter(
        master__user=user, created_at__gt=timezone.now() - WINDOW,
    ).values_list('created_at', flat=True)
    _refuse_if_full(list(made), limit, OFFERS_TEXT)


def check_new_ad(user) -> None:
    """Before a new ad is saved. Inside a transaction it also holds off a second submission of the same user."""
    from django.db import connection

    from local_listings.models import ListingStatusChange, LocalListing, StatusTrigger

    limit = settings.NEW_ACCOUNT_ADS_PER_DAY
    if limit <= 0 or not is_restricted(user):
        return
    if connection.in_atomic_block:
        lock_users(user.pk)
    since = timezone.now() - WINDOW
    # One place per ad: created today, or an older draft sent to moderation today (the journal knows when).
    posted = dict(LocalListing.objects.filter(owner=user, created_at__gt=since)
                  .exclude(status=LocalListing.Status.DRAFT).values_list('pk', 'created_at'))
    posted.update(ListingStatusChange.objects.filter(
        listing__owner=user, trigger=StatusTrigger.SUBMIT, from_status=LocalListing.Status.DRAFT,
        created_at__gt=since,
    ).values_list('listing_id', 'created_at'))
    _refuse_if_full(list(posted.values()), limit, ADS_TEXT)
