"""Log of phone reveals: the trace of somebody collecting the masters' numbers."""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from local_listings.models import ContactView, DealerContactView
from local_listings.services import alert_contact_anomaly

from .models import ProContactView


def record_contact_view(profile, user):
    """Store the reveal (a repeat within an hour is not stored) and warn moderators above the daily threshold."""
    now = timezone.now()
    views = ProContactView.objects.filter(user=user)
    if views.filter(profile=profile, created_at__gte=now - timedelta(hours=1)).exists():
        return
    ProContactView.objects.create(user=user, profile=profile, created_at=now)
    _warn_if_many(user, now, f'/admin/services/procontactview/?user__id__exact={user.pk}')


def record_dealer_contact_view(page, user):
    """The same for the phone of a car salon."""
    now = timezone.now()
    if DealerContactView.objects.filter(user=user, page=page, created_at__gte=now - timedelta(hours=1)).exists():
        return
    DealerContactView.objects.create(user=user, page=page, created_at=now)
    _warn_if_many(user, now, f'/admin/local_listings/dealercontactview/?user__id__exact={user.pk}')


def _warn_if_many(user, now, link):
    # Every kind of phone counts: a scraper must not get the allowance once per kind.
    since = now - timedelta(days=1)
    distinct = sum(
        model.objects.filter(user=user, created_at__gte=since).values(field).distinct().count()
        for model, field in ((ProContactView, 'profile_id'), (ContactView, 'listing_id'),
                             (DealerContactView, 'page_id'))
    )
    if 0 < settings.CONTACT_VIEW_ALERT_THRESHOLD <= distinct:
        alert_contact_anomaly(user=user, ip_hash='', count=distinct, link=link)
