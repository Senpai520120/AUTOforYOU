"""What a user wants to be told about, over which channel, and when (9.20).

Only the switched-off channels are stored, so a user without a row gets everything, as before the settings.
Security and legal notices have no group and cannot be switched off.
"""

import datetime
import logging
from zoneinfo import ZoneInfo

from celery.exceptions import SoftTimeLimitExceeded
from django.db import transaction
from django.utils import timezone

from .models import DeliveryLog, EmailUnsubscribe, Notification, NotificationPreference

logger = logging.getLogger(__name__)

KYIV = ZoneInfo("Europe/Kyiv")

SITE, TELEGRAM, EMAIL = "site", "telegram", "email"

MESSAGES, MY_ADS, REQUESTS, SAVED_SEARCHES, FAVORITES = (
    "messages",
    "my_ads",
    "requests",
    "saved_searches",
    "favorites",
)

# E-mail is offered only where an optional letter exists; its switch is the one-click unsubscribe of 4.9.
GROUP_EMAIL_KINDS = {MY_ADS: ("listing_expiring",)}

GROUPS = {
    group: (SITE, TELEGRAM, EMAIL) if group in GROUP_EMAIL_KINDS else (SITE, TELEGRAM)
    for group in (MESSAGES, MY_ADS, REQUESTS, SAVED_SEARCHES, FAVORITES)
}

_T = Notification.Type
# A type missing here (moderation decisions, warnings, work notices of the staff) is always delivered.
_TYPES_OF_GROUP = {
    MESSAGES: (_T.NEW_MESSAGE,),
    MY_ADS: (
        _T.LISTING_APPROVED,
        _T.LISTING_EXPIRING,
        _T.LISTING_EXPIRES_TODAY,
        _T.LISTING_EXPIRES_TOMORROW,
        _T.LISTING_EXPIRED,
        _T.DEALER_PLAN_ENDING,
        _T.DEALER_PLAN_ENDED,
        _T.DEALER_FEED,
        _T.DEAL_PROPOSED,
        _T.DEAL_CONFIRMED,
        _T.DEAL_CANCELLED,
        _T.REVIEW_RECEIVED,
    ),
    REQUESTS: (
        _T.LEAD_STATUS,
        _T.LEAD_REMINDER,
        _T.SERVICE_REQUEST_NEW,
        _T.SERVICE_REQUEST_STATUS,
        _T.SERVICE_REVIEW_ASK,
        _T.SERVICE_REVIEW_NEW,
        _T.OPEN_REQUEST_NEW,
        _T.OPEN_REQUEST_OFFER,
        _T.OPEN_REQUEST_CLOSING,
        _T.OPEN_REQUEST_NO_OFFERS,
        _T.OPEN_REQUEST_CHOSEN,
        _T.OPEN_REQUEST_ENDED,
        _T.BOOKING_PROPOSED,
        _T.BOOKING_CONFIRMED,
        _T.BOOKING_DECLINED,
        _T.BOOKING_CANCELLED,
    ),
    SAVED_SEARCHES: (_T.SAVED_SEARCH_MATCH,),
    FAVORITES: (_T.FAVORITE_PRICE_DROP,),
}
_GROUP_OF_TYPE = {str(ntype): group for group, types in _TYPES_OF_GROUP.items() for ntype in types}


def group_of(ntype: str) -> str | None:
    return _GROUP_OF_TYPE.get(str(ntype))


def _muted_key(group: str, channel: str) -> str:
    return f"{group}:{channel}"


def _preference(user_id: int) -> NotificationPreference:
    """The stored row, or an unsaved one with the defaults."""
    return NotificationPreference.objects.filter(user_id=user_id).first() or NotificationPreference(user_id=user_id)


def is_enabled(user_id: int, group: str | None, channel: str) -> bool:
    """Site and Telegram only: e-mail is checked by `send_user_email`."""
    if group is None:
        return True
    return _muted_key(group, channel) not in _preference(user_id).muted


def muted_users(user_ids, group: str | None, channel: str) -> set[int]:
    """`is_enabled` for many accounts in one query: those who switched the group off for the channel."""
    if group is None:
        return set()
    key = _muted_key(group, channel)
    rows = NotificationPreference.objects.filter(user_id__in=user_ids).values_list("user_id", "muted")
    return {user_id for user_id, muted in rows if key in muted}


def quiet_until(user_id: int, now=None) -> datetime.datetime | None:
    """End of the quiet hours the user is in now, or None."""
    preference = _preference(user_id)
    start, end = preference.quiet_start, preference.quiet_end
    if not preference.quiet_enabled or start == end:
        return None
    local = (now or timezone.now()).astimezone(KYIV)
    clock = local.time()
    over_midnight = start > end
    quiet = (clock >= start or clock < end) if over_midnight else start <= clock < end
    if not quiet:
        return None
    day = local.date()
    if over_midnight and clock >= start:
        day += datetime.timedelta(days=1)
    return datetime.datetime.combine(day, end, tzinfo=KYIV)


def get_settings(user) -> dict:
    preference = _preference(user.pk)
    unsubscribed = set(EmailUnsubscribe.objects.filter(user=user).values_list("kind", flat=True))
    groups = {}
    for group, channels in GROUPS.items():
        state = {channel: _muted_key(group, channel) not in preference.muted for channel in channels}
        if EMAIL in state:
            state[EMAIL] = not unsubscribed.issuperset(GROUP_EMAIL_KINDS[group])
        groups[group] = state
    return {
        "groups": groups,
        "quiet_hours": {
            "enabled": preference.quiet_enabled,
            "start": f"{preference.quiet_start:%H:%M}",
            "end": f"{preference.quiet_end:%H:%M}",
        },
        "telegram_linked": bool(user.telegram_id),
    }


def update_settings(user, *, groups: dict | None = None, quiet_hours: dict | None = None) -> None:
    """Change only what is given: `groups` is {group: {channel: bool}}, `quiet_hours` - enabled/start/end."""
    preference, _ = NotificationPreference.objects.select_for_update().get_or_create(user=user)
    muted = set(preference.muted)
    for group, channels in (groups or {}).items():
        for channel, enabled in channels.items():
            if channel == EMAIL:
                _set_email(user, GROUP_EMAIL_KINDS[group], enabled)
            elif enabled:
                muted.discard(_muted_key(group, channel))
            else:
                muted.add(_muted_key(group, channel))
    preference.muted = sorted(muted)
    for name, value in (quiet_hours or {}).items():
        setattr(preference, f"quiet_{name}", value)
    preference.save()


def _set_email(user, kinds, enabled: bool) -> None:
    if enabled:
        EmailUnsubscribe.objects.filter(user=user, kind__in=kinds).delete()
        return
    for kind in kinds:
        EmailUnsubscribe.objects.get_or_create(user=user, kind=kind)


def log_delivery(user_id: int, channel: str, status: str, group: str = "") -> None:
    """The admin's journal: who, over what, with what result. Never the text or an address.

    Never raises: a message that has been sent must not be sent again because its note failed.
    """
    try:
        with transaction.atomic():
            DeliveryLog.objects.create(user_id=user_id, channel=channel, status=status, group=group)
    except SoftTimeLimitExceeded:
        raise
    except Exception:
        logger.exception("delivery log failed: user=%s channel=%s", user_id, channel)
