"""Shipment business logic."""
from django.utils import timezone

from .models import Shipment, TrackingEvent


def apply_event_status(event: TrackingEvent) -> None:
    """A new tracking event moves its shipment forward to the event's status, never back."""
    order = Shipment.Status.values
    earlier = order[:order.index(event.status)]
    moved = Shipment.objects.filter(pk=event.shipment_id, status__in=earlier) \
        .update(status=event.status, updated_at=timezone.now())
    if moved:
        event.shipment.status = event.status
