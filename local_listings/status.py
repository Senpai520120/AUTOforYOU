"""The only writer of LocalListing.status (9.5).

``TRANSITIONS`` says which status may follow which one and why; every change is checked against it under a row
lock and journalled in ``ListingStatusChange`` in the same transaction. Who may ask for a change and what else it
needs (limits, VIN, texts of refusals) stays with the callers.
"""
from django.db import transaction

from .models import DealerFeedItem, ListingStatusChange, LocalListing, StatusTrigger

Status = LocalListing.Status
Trigger = StatusTrigger

NEW = ''  # the "from" of an ad that does not exist yet
_ANY = tuple(Status.values)
_PUBLISHABLE = (Status.ACTIVE, Status.EXPIRED, Status.HIDDEN)

# trigger -> (statuses it may start from, statuses it may lead to)
TRANSITIONS = {
    # DRAFT: an ad imported from a file waits for its photos (9.22), its owner submits it later
    Trigger.SUBMIT: ((NEW, Status.DRAFT), (Status.DRAFT, Status.PENDING)),
    Trigger.STAFF_CREATE: ((NEW,), _ANY),
    Trigger.OWNER_HIDE: ((Status.ACTIVE, Status.PENDING, Status.REJECTED, Status.EXPIRED), (Status.HIDDEN,)),
    Trigger.OWNER_SOLD: (_PUBLISHABLE, (Status.SOLD,)),
    Trigger.OWNER_SHOW: ((Status.HIDDEN,), (Status.ACTIVE,)),
    Trigger.OWNER_EDIT: ((*_PUBLISHABLE, Status.REJECTED), (Status.PENDING,)),
    Trigger.OWNER_RENEW: ((Status.EXPIRED,), (Status.ACTIVE, Status.PENDING)),
    Trigger.OWNER_DELETE: (tuple(s for s in _ANY if s != Status.DELETED), (Status.DELETED,)),
    Trigger.APPROVE: ((Status.PENDING,), (Status.ACTIVE,)),
    # ACTIVE: the admin actions take pending ads only, the service has always accepted a published one too
    Trigger.REJECT: ((Status.PENDING, Status.ACTIVE), (Status.REJECTED,)),
    Trigger.BLOCK: ((Status.ACTIVE, Status.PENDING, Status.HIDDEN, Status.EXPIRED), (Status.BLOCKED,)),
    Trigger.UNBLOCK: ((Status.BLOCKED,), (Status.ACTIVE, Status.PENDING, Status.HIDDEN, Status.EXPIRED)),
    Trigger.CONTENT_CHANGE: (_PUBLISHABLE, (Status.PENDING,)),
    Trigger.COMPLAINTS: ((Status.ACTIVE,), (Status.PENDING,)),
    Trigger.DEAL: (_PUBLISHABLE, (Status.SOLD,)),
    Trigger.EXPIRE: ((Status.ACTIVE,), (Status.EXPIRED,)),
    Trigger.PAYMENT_RENEW: ((Status.EXPIRED,), (Status.ACTIVE,)),
    Trigger.PAYMENT_REVERT: ((Status.ACTIVE,), (Status.EXPIRED,)),
    Trigger.ACCOUNT_DELETION: ((Status.ACTIVE, Status.PENDING), (Status.HIDDEN,)),
    Trigger.ANONYMIZE: (_ANY, (Status.HIDDEN,)),
    Trigger.DEMO_SEED: ((Status.EXPIRED,), (Status.ACTIVE,)),
}

STATUS_CHANGED_TEXT = 'Статус оголошення щойно змінився. Оновіть сторінку і спробуйте ще раз.'


class ListingActionError(Exception):
    """The action on the listing is not allowed: ``detail`` — text for the user, ``status_code`` — 400/403.

    ``field`` - the request field the text belongs to (used by the edit serializer).
    """

    def __init__(self, detail: str, status_code: int = 400, field: str = 'status'):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.field = field


class TransitionRefused(ListingActionError):
    """The table has no such move. The callers refuse with their own texts first; this is the last line."""

    def __init__(self, current: str, target: str, trigger: str):
        super().__init__(STATUS_CHANGED_TEXT)
        self.current, self.target, self.trigger = current, target, trigger


def sources(trigger: str) -> tuple:
    return TRANSITIONS[trigger][0]


def _check(current: str, target: str, trigger: str) -> None:
    allowed_from, allowed_to = TRANSITIONS[trigger]
    if current not in allowed_from or target not in allowed_to:
        raise TransitionRefused(current, target, trigger)


def _forget_feed_hiding(listing_ids) -> None:
    """9.22: an ad that has left HIDDEN and is hidden again later was not hidden by the feed, which must not show it."""
    if listing_ids:
        DealerFeedItem.objects.filter(listing_id__in=listing_ids, hidden_by_feed=True).update(hidden_by_feed=False)


def _row(listing_id, current, target, trigger, actor, reason) -> ListingStatusChange:
    return ListingStatusChange(
        listing_id=listing_id, from_status=current, to_status=target, trigger=trigger,
        actor=actor if getattr(actor, 'pk', None) else None, reason=reason or '',
    )


def change_status(listing: LocalListing, target: str, trigger: str, *, actor=None, reason: str = '',
                  update_fields=(), save=None):
    """Writes ``target`` together with ``update_fields``, or through ``save()`` when the caller writes the row.

    The status the move starts from is read from the locked row, not from ``listing``. When the ad already has
    ``target``, the other fields are written and nothing is journalled. Returns what ``save()`` returned.
    """
    with transaction.atomic():
        current = LocalListing.objects.select_for_update().values_list('status', flat=True).get(pk=listing.pk)
        if current != target:
            _check(current, target, trigger)
        listing.status = target
        if save is None:
            # updated_at tells when a rejected or sold ad was closed: its photos are deleted N days after that.
            result = listing.save(update_fields={'status', 'updated_at', *update_fields})
        else:
            result = save()
        if current != target:
            _row(listing.pk, current, target, trigger, actor, reason).save()
            _forget_feed_hiding([listing.pk] if current == Status.HIDDEN else [])
    return result


def change_status_bulk(queryset, target: str, trigger: str, *, actor=None, reason: str = '', **fields) -> list:
    """The same for every ad of ``queryset`` with one UPDATE (no signals). Returns the ids it wrote.

    ``fields`` are written to all of them, also to those that have ``target`` already.
    """
    with transaction.atomic():
        rows = list(queryset.select_for_update().order_by('pk').values_list('pk', 'status'))
        moved = [(pk, current) for pk, current in rows if current != target]
        for _, current in moved:
            _check(current, target, trigger)
        ids = [pk for pk, _ in rows]
        # The conditions of ``queryset`` stay on the UPDATE: SQLite has no row locks to rely on.
        if not ids or not queryset.filter(pk__in=ids).update(status=target, **fields):
            return []
        ListingStatusChange.objects.bulk_create(
            [_row(pk, current, target, trigger, actor, reason) for pk, current in moved])
        _forget_feed_hiding([pk for pk, current in moved if current == Status.HIDDEN])
    return ids


def journal_created(listing: LocalListing, trigger: str, *, actor=None) -> None:
    """The first journal row of a new ad. Call inside the transaction that creates it."""
    _check(NEW, listing.status, trigger)
    _row(listing.pk, NEW, listing.status, trigger, actor, '').save()
