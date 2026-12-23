"""Daily per-listing event counters (8.8) without personal data: only collection, no reports yet."""
import hashlib
import logging

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.throttling import BaseThrottle

from core.throttles import cache_errors

from .models import ListingDailyStat

logger = logging.getLogger(__name__)

# event -> column of ListingDailyStat
EVENT_FIELDS = {
    'view': 'views', 'phone_reveal': 'phone_reveals', 'favorite_added': 'favorites_added',
    'dialog_started': 'dialogs',
}
_DAY_SECONDS = 24 * 60 * 60


def _increment(listing_id: int, field: str, day) -> None:
    try:
        for _ in range(3):
            try:
                with transaction.atomic():
                    ListingDailyStat.objects.get_or_create(listing_id=listing_id, date=day)
                    ListingDailyStat.objects.filter(listing_id=listing_id, date=day).update(**{field: F(field) + 1})
                return
            except IntegrityError:
                continue  # the row was created in parallel: it is there now
        logger.warning('listing_stats.record_failed listing=%s event=%s', listing_id, field)
    except Exception:
        logger.exception('listing_stats.record_failed listing=%s event=%s', listing_id, field)


def record_listing_event(listing_id: int, event: str) -> None:
    """Counted after the commit; a failure is logged and never breaks the request that caused the event."""
    field, day = EVENT_FIELDS[event], timezone.localdate()
    transaction.on_commit(lambda: _increment(listing_id, field, day))


def is_countable_view(request, listing) -> bool:
    """Not the owner, not a bot, the first time today for this visitor.

    The visitor is kept only as a salted hash in the cache for a day: no IP is stored or logged.
    """
    user = request.user if request.user.is_authenticated else None
    if user is not None and user.pk == listing.owner_id:
        return False
    agent = request.META.get('HTTP_USER_AGENT', '').lower()
    if not agent or any(pattern in agent for pattern in settings.LISTING_VIEW_BOT_UA_PATTERNS):
        return False
    # The user agent is not a part of the key: a new one in every request would count without a limit.
    visitor = f'u{user.pk}' if user else BaseThrottle().get_ident(request)
    return _first_today('listing_view', listing.pk, visitor)


def is_countable_favorite(user, listing) -> bool:
    """Not the owner, once a day: adding and removing in a loop must not raise the counter."""
    return user.pk != listing.owner_id and _first_today('listing_favorite', listing.pk, f'u{user.pk}')


def _first_today(event: str, listing_id: int, visitor: str) -> bool:
    raw = f'{settings.SECRET_KEY}|{timezone.localdate()}|{listing_id}|{visitor}'
    try:
        return cache.add(f'{event}:{hashlib.sha256(raw.encode()).hexdigest()}', 1, timeout=_DAY_SECONDS)
    except cache_errors():
        return False  # a counter must not break the user's action
