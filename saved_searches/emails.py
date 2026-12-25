"""E-mail about the matches of one saved search and its one-click unsubscribe (11.10)."""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from core.links import site_url
from notifications.email import send_user_email
from notifications.models import DeliveryLog
from notifications.preferences import EMAIL, SAVED_SEARCHES
from notifications.tokens import make_search_token, parse_search_token

from .models import SavedSearch

KIND = 'saved_search'


def email_matches(user_id: int, search: SavedSearch, headline: str, items: list, total: int, more_path: str) -> None:
    """`items` are (description, site path) of the first matches, `total` counts all of them.

    At most SAVED_SEARCH_EMAILS_MAX_PER_DAY letters a day for all searches of the user; the notification on the
    site is made by the caller and is not limited by this.
    """
    site = site_url()
    name = ' '.join(search.name.split())  # a line break would be refused in the subject
    lines = [f'{headline} за пошуком «{name}»: {total}', '']
    lines += [f'• {description}\n{site}{path}' for description, path in items]
    if rest := total - len(items):
        lines.append(f'і ще {rest}: {site}{more_path}')
    lines += ['', f'Керувати збереженими пошуками: {site}/me/saved-searches']
    with transaction.atomic():
        # The lock makes parallel matching runs count one after another.
        user = get_user_model().objects.select_for_update(no_key=True).filter(pk=user_id).first()
        if user is None or _letters_today(user_id) >= settings.SAVED_SEARCH_EMAILS_MAX_PER_DAY:
            return
        send_user_email(
            user, KIND, f'{headline} за пошуком «{name}»', '\n'.join(lines),
            token=make_search_token(search.pk, user_id))


def _letters_today(user_id: int) -> int:
    """Letters accepted during the last 24 hours, the ones held by the quiet hours included."""
    return DeliveryLog.objects.filter(
        user_id=user_id, channel=EMAIL, group=SAVED_SEARCHES,
        status__in=(DeliveryLog.Status.QUEUED, DeliveryLog.Status.DEFERRED),
        created_at__gt=timezone.now() - timedelta(days=1),
    ).count()


def is_still_asked_for(user_id: int, headers: dict | None) -> bool:
    """For a held letter: its search still exists, is not paused and still asks for e-mail."""
    link = (headers or {}).get('List-Unsubscribe', '')
    parsed = parse_search_token(link.strip('<>').rstrip('/').rsplit('/', 1)[-1])
    return parsed is not None and SavedSearch.objects.filter(
        pk=parsed[0], user_id=user_id, email=True, notify=True).exists()


def email_new_ads(search: SavedSearch, listings: list, total: int, params: dict) -> None:
    from urllib.parse import urlencode

    items = [(f'{ad.make} {ad.model} {ad.year}, {ad.price} {ad.currency}', f'/local/{ad.pk}') for ad in listings]
    email_matches(search.user_id, search, 'Нові авто', items, total, f'/ua?{urlencode(params)}' if params else '/ua')


class _SearchEmail:
    """The e-mail switch of one search, for the unsubscribe endpoint."""

    kind, topic = KIND, 'нові авто за цим пошуком'
    # A link that lives forever in a mailbox only switches off; the cabinet switches on.
    can_resubscribe = False

    def __init__(self, search_id: int, user_id: int):
        self._rows = SavedSearch.objects.filter(pk=search_id, user_id=user_id)

    def exists(self) -> bool:
        return self._rows.exists()

    def is_unsubscribed(self) -> bool:
        return not self._rows.filter(email=True).exists()

    def set_unsubscribed(self, value: bool) -> None:
        self._rows.update(email=not value)


def mailing_subscription(search_id: int, user_id: int):
    """None when the search is gone or belongs to someone else."""
    subscription = _SearchEmail(search_id, user_id)
    return subscription if subscription.exists() else None
