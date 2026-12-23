"""
Takedown of a source's data: stored photos, or every lot (a licence ended).

A lot somebody points to (favourite, conversation, lead, payment) is not deleted: it stays hidden, so the
favourite shows "no longer available" and the conversation and lead keep working. Deals refer only to
local listings and are not affected.
"""
from django.db import transaction
from django.db.models import Q

from listings.models import Listing
from vehicles.models import Vehicle, VehicleImage

from .models import LotSource

_REFERENCED = (
    Q(favorited_by__isnull=False) | Q(conversations__isnull=False)
    | Q(leads__isnull=False) | Q(payments__isnull=False)
)


def delete_source_photos(source) -> None:
    VehicleImage.objects.filter(lot_source=source).delete()


@transaction.atomic
def delete_source_lots(source) -> tuple[int, int]:
    """Returns (deleted, kept hidden). The source is switched off so the next run cannot bring lots back."""
    # The lock keeps a collection run of this source out until the deletion is done.
    LotSource.objects.select_for_update().get(pk=source.pk)
    LotSource.objects.filter(pk=source.pk).update(enabled=False, csv_data='', csv_uploaded_at=None, last_report='')
    delete_source_photos(source)

    lots = Listing.objects.filter(lot_source=source)
    vehicle_ids = list(lots.filter(owns_vehicle=True).values_list('vehicle_id', flat=True))
    kept_ids = list(lots.filter(_REFERENCED).values_list('pk', flat=True).distinct())
    Listing.objects.filter(pk__in=kept_ids).update(is_hidden=True, source_url='')  # also removes their posts
    doomed = lots.exclude(pk__in=kept_ids)
    deleted = doomed.count()
    doomed.delete()
    _delete_orphans(vehicle_ids)
    return deleted, len(kept_ids)


def _delete_orphans(vehicle_ids) -> None:
    """Delete vehicles nothing else refers to: a client's shipment (or any later relation) keeps its car."""
    orphans = Vehicle.objects.filter(pk__in=vehicle_ids)
    for relation in Vehicle._meta.related_objects:
        if relation.related_model is not VehicleImage:  # its own photos go with it
            orphans = orphans.filter(**{f'{relation.name}__isnull': True})
    orphans.delete()
