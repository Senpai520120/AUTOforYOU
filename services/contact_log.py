"""Log of phone reveals: the trace of somebody collecting the masters' numbers."""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from local_listings.models import ContactView
from local_listings.services import alert_contact_anomaly

from .models import ProContactView


def record_contact_view(profile, user):
    """Store the reveal (a repeat within an hour is not stored) and warn moderators above the daily threshold."""
    now = timezone.now()
    views = ProContactView.objects.filter(user=user)
    if views.filter(profile=profile, created_at__gte=now - timedelta(hours=1)).exists():
        return
    ProContactView.objects.create(user=user, profile=profile, created_at=now)

    # Sellers' phones count too: a scraper must not get the allowance twice.
    since = now - timedelta(days=1)
    distinct = (
        views.filter(created_at__gte=since).values('profile_id').distinct().count()
        + ContactView.objects.filter(user=user, created_at__gte=since).values('listing_id').distinct().count()
    )
    if 0 < settings.CONTACT_VIEW_ALERT_THRESHOLD <= distinct:
        alert_contact_anomaly(
            user=user, ip_hash='', count=distinct,
            link=f'/admin/services/procontactview/?user__id__exact={user.pk}',
        )
