"""
Daily work on lot sources (11.4), free of Celery so another scheduler can call it.

One call handles one source under a row lock, so overlapping runs cannot exceed the daily limit.
"""
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.modules import module_enabled
from core.tasks import _send_failed_task_alert
from listings.lifecycle import mark_unavailable
from listings.models import Listing
from vehicles.models import Vehicle

from .base import MODE_OFF, record_error, record_success, resolve_mode
from .importer import import_lot
from .lot_sources import STATE_ACTIVE, SourceUnavailable, get_adapter
from .models import LotSource, LotSyncKind, LotSyncRun
from .providers import normalize_lot

logger = logging.getLogger(__name__)

ALERT_SUBJECT = 'AUTOforYOU: джерело лотів не відповідає'
ALERT_PAUSE_SECONDS = 23 * 60 * 60  # shorter than the daily run, so the next day's alert is not swallowed


def lots_collection_on() -> bool:
    return module_enabled('lots') and resolve_mode('lots', False, needs_credentials=False).mode != MODE_OFF


def sync_source(source_id: int, kind: str) -> LotSyncRun | None:
    """
    Run one operation for one source; None when the section or the source is off.

    Raises SourceUnavailable after logging the run and alerting the owner; nothing is changed then.
    """
    if not lots_collection_on():
        return None
    try:
        with transaction.atomic():
            source = LotSource.objects.select_for_update().filter(pk=source_id, enabled=True).first()
            if source is None:
                return None
            run = _OPERATIONS[kind](source, get_adapter(source))
            run.save()
    except SourceUnavailable as exc:
        LotSyncRun.objects.create(source_id=source_id, kind=kind, errors=1, message=str(exc))
        record_error('lots', exc)
        _alert(source_id, exc)
        raise
    record_success('lots')
    return run


def _alert(source_id, exc) -> None:
    """One message a day per source: retries and the next run must not flood the owner."""
    key = f'integrations:lot_source_alert:{source_id}'
    if not cache.add(key, 1, timeout=ALERT_PAUSE_SECONDS):
        return
    code = LotSource.objects.values_list('code', flat=True).get(pk=source_id)
    text = f'⚠ AUTOforYOU: джерело лотів «{code}»: {exc}. Лоти не змінено.'
    if not _send_failed_task_alert(text, ALERT_SUBJECT, sync=True):
        cache.delete(key)  # nobody was told: the next run tries again


def _seller(source):
    users = get_user_model().objects.filter(is_active=True)
    if source.seller_id:
        return users.filter(pk=source.seller_id).first()
    email = settings.LOTS_IMPORT_SELLER_EMAIL
    return users.filter(email=email).first() if email else None


def _collect(source, adapter) -> LotSyncRun:
    """Take new lots up to the source's daily limit."""
    run = LotSyncRun(source=source, kind=LotSyncKind.COLLECT)
    seller = _seller(source)
    if seller is None:
        run.errors, run.message = 1, 'Немає продавця: вкажіть його в джерелі або LOTS_IMPORT_SELLER_EMAIL.'
        return run

    today = LotSyncRun.objects.filter(source=source, kind=run.kind, started_at__date=timezone.localdate())
    budget = source.daily_limit - sum(today.values_list('created', flat=True))
    known = set(Listing.objects.filter(lot_source=source).values_list('external_id', flat=True))
    problems = []
    for lot in adapter.fetch_new(known):
        if run.created >= budget:
            break
        run.found += 1
        data = normalize_lot(lot.data)
        if data.get('error'):
            run.errors += 1
            problems.append(f'{lot.external_id}: {data["error"]}')
        elif Vehicle.objects.filter(vin=data['vin']).exists():
            # Entered by hand, by another source or in a client's shipment: never overwritten or published.
            problems.append(f'{lot.external_id}: авто з таким VIN вже є в базі')
        else:
            try:
                _create_lot(source, adapter, lot, data, seller)
            except IntegrityError:
                run.errors += 1
                problems.append(f'{lot.external_id}: не вдалося зберегти')
            else:
                run.created += 1
    run.message = '\n'.join(problems[:20])
    return run


@transaction.atomic
def _create_lot(source, adapter, lot, data, seller) -> None:
    _, listing, _ = import_lot(data, seller, photo_source=source if source.photos_allowed else None, new_vehicle=True)
    Listing.objects.filter(pk=listing.pk).update(
        lot_source=source, owns_vehicle=True, external_id=lot.external_id, source_url=lot.source_url,
        last_seen_at=adapter.seen_at() or timezone.now(), is_demo=adapter.is_demo,
    )


def _check(source, adapter) -> LotSyncRun:
    """
    Mark lots the source no longer offers, and follow price changes of the others.

    An answer that lost most of the active lots is treated as broken, not as a day of great sales: a removed lot
    does not come back by itself, its channel post is deleted and its followers are told.
    """
    run = LotSyncRun(source=source, kind=LotSyncKind.CHECK)
    lots = {
        lot.external_id: lot
        for lot in Listing.objects.filter(lot_source=source, availability=Listing.Availability.ACTIVE)
    }
    if not lots:
        return run
    listed = {lot.external_id: lot for lot in adapter.inventory()}
    if len(lots) > 1 and not lots.keys() & listed.keys():
        raise SourceUnavailable(f'не знайдено жодного з {len(lots)} активних лотів')

    states = adapter.check_alive(list(lots))
    gone = sum(state == Listing.Availability.REMOVED and key not in listed for key, state in states.items())
    if len(lots) > 1 and gone * 2 > len(lots):
        raise SourceUnavailable(f'зникло {gone} з {len(lots)} активних лотів; якщо це не помилка, зніміть їх в адмінці')

    seen_at = adapter.seen_at() or timezone.now()
    for external_id, state in states.items():
        listing = lots[external_id]
        run.found += 1
        if state in (Listing.Availability.REMOVED, Listing.Availability.SOLD):
            if mark_unavailable(listing.pk, state):
                setattr(run, state, getattr(run, state) + 1)
        elif state == STATE_ACTIVE:
            _refresh(listing, listed[external_id], seen_at)
    if not adapter.complete:
        run.errors = len(adapter.rejected)
        run.message = 'Файл неповний: відсутні в ньому лоти не знято.\n' + '\n'.join(adapter.rejected[:20])
    return run


def _refresh(listing, lot, seen_at) -> None:
    changes = {'last_seen_at': seen_at}
    price = normalize_lot(lot.data).get('price')
    # A sold listing keeps the price it was sold at; an unreadable row changes nothing.
    if price and listing.status != Listing.ListingStatus.SOLD and price != listing.price:
        changes.update(price=price, updated_at=timezone.now())
    Listing.objects.filter(pk=listing.pk).update(**changes)


_OPERATIONS = {LotSyncKind.COLLECT: _collect, LotSyncKind.CHECK: _check}
