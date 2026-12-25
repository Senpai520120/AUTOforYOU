"""Subscriptions for import lots (11.10): matching of new lots and the alerts about them.

A short periodic run, not a task per published lot: it sees every way a lot appears (import, admin, API,
bulk insert) and a bulk import costs one query per subscription, whatever the number of lots.

One run of one user is one transaction: `LotAlert` rows (unique per user and lot), the in-site notifications
and the cursor are committed together. The Telegram message is built when it is sent, so a lot that is gone
and a search that was switched off in between are left out.
"""
import logging
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from functools import partial
from urllib.parse import urlencode

from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Max, Q
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from core.modules import module_enabled
from listings.filters import apply_listing_filters
from listings.models import Listing
from notifications.models import Notification
from notifications.preferences import SAVED_SEARCHES
from notifications.services import create_notification

from .emails import email_matches
from .models import LotAlert, SavedSearch, SavedSearchFrequency
from .serializers import normalize_saved_filters

logger = logging.getLogger(__name__)

# Outcomes of `send_notification` with nothing to repeat: the person cannot or does not want to get it, or it waits
# for the end of the quiet hours.
SEND_SETTLED = {'not_configured', 'user not found', 'not linked', 'switched off', 'deferred', 'blocked'}


class AlertRefused(Exception):
    """Telegram answered with an error (a revoked token, a bad request): not repeated at once, `_resend_lost` will."""

# The cursor looks this far back: a lot committed after a run that started later than it is not lost.
LOOKBACK = timedelta(hours=1)
# LOT_ALERTS_MAX_PER_DAY counts the messages of the last 24 hours.
LIMIT_WINDOW = timedelta(hours=24)
# An unsent message older than the first value lost its task; older than the second it is stale news.
RESEND_AFTER = timedelta(minutes=30)
RESEND_UNTIL = timedelta(hours=24)
# Queued again at most this often (RESEND_AFTER apart): a lasting failure must not fill the failed task journal.
RESEND_MAX = 3


def alertable_lots():
    """Lots anyone sees in the catalog (no wholesale) and that are still on offer."""
    return Listing.objects.filter(
        is_hidden=False, is_demo=False, availability=Listing.Availability.ACTIVE, channel=Listing.Channel.RETAIL,
    ).exclude(status=Listing.ListingStatus.SOLD)


def _subscriptions():
    return SavedSearch.objects.filter(
        kind=SavedSearch.Kind.LOT, notify=True,
        user__is_active=True, user__is_banned=False, user__deleted_at__isnull=True,
        user__deletion_scheduled_at__isnull=True,
    )


def match_new_lots(frequency=SavedSearchFrequency.INSTANT) -> dict:
    if not module_enabled('lots'):
        return {'skipped': 'lots_disabled'}
    now = timezone.now()
    _resend_lost(now)
    latest = alertable_lots().aggregate(latest=Max('created_at'))['latest']
    if latest is None:
        return {'alerted': 0}
    user_ids = list(
        _subscriptions().of_frequency(frequency).annotate(cursor=Coalesce('checked_at', 'created_at'))
        .filter(cursor__lt=latest + LOOKBACK).order_by().values_list('user_id', flat=True).distinct())
    alerted = 0
    for user_id in user_ids:
        try:
            alerted += _match_user(user_id, now, frequency)
        except SoftTimeLimitExceeded:
            raise
        except Exception:  # one broken subscription does not stop the others
            logger.exception('lot alerts: matching failed user=%s', user_id)
    return {'alerted': alerted}


def _match_user(user_id: int, now, frequency=SavedSearchFrequency.INSTANT) -> bool:
    with transaction.atomic():
        # A parallel run waits here and then sees the committed rows and cursor. The user is locked first, the same
        # order as in users.services.anonymize_user: the new LotAlert rows reference the user, so it cannot be later.
        get_user_model().objects.select_for_update(no_key=True).filter(pk=user_id).first()
        searches = list(
            _subscriptions().of_frequency(frequency)
            .select_for_update(of=('self',)).filter(user_id=user_id).order_by('pk'))
        # A rolling window: with calendar days the held back lots would all be sent at midnight.
        recent = LotAlert.objects.filter(user_id=user_id, created_at__gt=now - LIMIT_WINDOW)
        if recent.values('batch').distinct().count() >= settings.LOT_ALERTS_MAX_PER_DAY:
            return False  # the cursor stays: these lots go into a later message

        found = {}  # listing id -> the first search that matched it
        for search in searches:
            for listing_id in _new_lot_ids(search):
                found.setdefault(listing_id, search)
        SavedSearch.objects.filter(pk__in=[s.pk for s in searches]).update(checked_at=now)
        if not found:
            return False

        batch = uuid.uuid4()
        LotAlert.objects.bulk_create(
            LotAlert(user_id=user_id, search=search, listing_id=listing_id, batch=batch)
            for listing_id, search in found.items())
        SavedSearch.objects.filter(pk__in={s.pk for s in found.values()}).update(last_notified_at=now)
        _notify_on_site(user_id, found)
        transaction.on_commit(partial(_queue_send, str(batch)), robust=True)
        transaction.on_commit(partial(_email_searches, user_id, found), robust=True)
    return True


def _new_lot_ids(search):
    try:
        params = normalize_saved_filters(search.filters or {}, search.kind)
    except ValidationError:
        logger.warning('lot alerts: search id=%s skipped, invalid filters', search.pk)
        return []
    start = search.notify_since or search.created_at
    since = max(start, (search.checked_at or start) - LOOKBACK)
    lots = alertable_lots().filter(created_at__gt=since).exclude(
        pk__in=LotAlert.objects.filter(user_id=search.user_id).values('listing_id'))
    return list(apply_listing_filters(lots, params).order_by('created_at', 'pk').values_list('pk', flat=True))


def _turnkey_total_usd(listing):
    """Total of the calculation stored with the lot, or None if it was not made for this car and price."""
    calculation = listing.calculation
    if calculation is None or listing.currency != Listing.Currency.USD:
        return None
    inputs, vehicle = calculation.inputs_snapshot, listing.vehicle
    try:
        price = Decimal(str(inputs.get('auction_price_usd')))
    except InvalidOperation:
        return None
    same_car = (inputs.get('engine_cc'), inputs.get('fuel_type'), inputs.get('vehicle_year')) == (
        vehicle.engine_cc, vehicle.fuel_type, vehicle.year)
    return calculation.breakdown.get('total_usd_full') if same_car and price == listing.price else None


def _describe(listing) -> str:
    """Public facts only: no VIN, seller, photo or source name (11.1)."""
    vehicle = listing.vehicle
    text = f'{vehicle.make} {vehicle.model} {vehicle.year}, {listing.price} {listing.currency}'
    if total := _turnkey_total_usd(listing):
        text += f', під ключ орієнтовно {total} USD'
    return text


def _catalog_path(search) -> str:
    query = urlencode(search.filters or {})
    path = f'/listings?{query}'
    # Cyrillic filters grow several times when encoded and may not fit into Notification.link.
    fits = len(path) <= Notification._meta.get_field('link').max_length
    return path if query and fits else '/listings'


def _notify_on_site(user_id: int, found: dict) -> None:
    ids = list(found)
    shown = ids[:settings.SAVED_SEARCH_MAX_ITEMS]
    lots = Listing.objects.select_related('vehicle', 'calculation').in_bulk(shown)
    for listing_id in shown:
        create_notification(
            user_id, Notification.Type.SAVED_SEARCH_MATCH,
            f'Новий лот за пошуком «{found[listing_id].name}»', _describe(lots[listing_id]), f'/listings/{listing_id}')
    if rest := len(ids) - len(shown):
        search = found[ids[len(shown)]]
        create_notification(
            user_id, Notification.Type.SAVED_SEARCH_MATCH,
            f'Нові лоти за пошуком «{search.name}»', f'і ще {rest} нових лотів', _catalog_path(search))


def _email_searches(user_id: int, found: dict) -> None:
    """One letter per search that asked for e-mail: each letter has the unsubscribe link of its search."""
    by_search = {}
    for listing_id, search in found.items():
        if search.email:
            by_search.setdefault(search, []).append(listing_id)
    if not by_search:
        return
    lots = Listing.objects.select_related('vehicle', 'calculation').in_bulk(
        [listing_id for ids in by_search.values() for listing_id in ids])
    for search, ids in by_search.items():
        items = [(_describe(lots[i]), f'/listings/{i}') for i in ids[:settings.SAVED_SEARCH_MAX_ITEMS]]
        email_matches(user_id, search, 'Нові лоти', items, len(ids), _catalog_path(search))


def _queue_send(batch: str) -> None:
    from .tasks import send_lot_alert

    send_lot_alert.delay(batch)


def _resend_lost(now) -> None:
    due = LotAlert.objects.filter(
        Q(resent_at__isnull=True) | Q(resent_at__lt=now - RESEND_AFTER), sent_at__isnull=True, resends__lt=RESEND_MAX,
        created_at__lt=now - RESEND_AFTER, created_at__gt=now - RESEND_UNTIL,
    )
    for batch in due.values_list('batch', flat=True).distinct():
        # The conditions are checked again in the update: a parallel run queues the batch only once.
        if due.filter(batch=batch).update(resends=F('resends') + 1, resent_at=now):
            _queue_send(str(batch))


def send_batch(batch: str) -> None:
    """Send the Telegram message of a batch once; a failed send is rolled back and retried."""
    from integrations.tasks import send_notification

    if not module_enabled('lots'):
        return
    refused = ''
    with transaction.atomic():
        # The row locks make a parallel copy of the task wait and then find nothing unsent.
        pending = list(LotAlert.objects.select_for_update().filter(batch=batch, sent_at__isnull=True))
        if not pending:
            return
        alerts = list(
            LotAlert.objects.filter(
                pk__in=[a.pk for a in pending], search__in=_subscriptions(), listing__in=alertable_lots())
            .select_related('search', 'listing__vehicle', 'listing__calculation')
            .order_by('listing__created_at', 'listing_id'))
        if alerts:
            # Called directly: its channel rules apply, and its retry becomes an error of this task.
            result = send_notification(pending[0].user_id, _message(alerts), group=SAVED_SEARCHES)
            if not result['sent'] and result['reason'] not in SEND_SETTLED:
                refused = result['reason']
        if not refused:
            LotAlert.objects.filter(pk__in=[a.pk for a in pending]).update(sent_at=timezone.now())
    if refused:  # outside the transaction: the delivery journal keeps its row about the failure
        raise AlertRefused(refused)


def _message(alerts) -> str:
    site = settings.SITE_URL.rstrip('/')
    shown = alerts[:settings.SAVED_SEARCH_MAX_ITEMS]
    lines = [f'🔔 Нові лоти за вашими пошуками: {len(alerts)}']
    lines += [f'• {_describe(a.listing)}\n{site}/listings/{a.listing_id}' for a in shown]
    if rest := len(alerts) - len(shown):
        lines.append(f'і ще {rest}: {site}{_catalog_path(alerts[len(shown)].search)}')
    lines.append(f'Вимкнути сповіщення: {site}/me/saved-searches')
    return '\n'.join(lines)
