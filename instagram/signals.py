"""Saves and deletions of private ads (task 5.6). Nothing here may break or roll back the save."""
import logging

from django.db import transaction
from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver

from instagram.content import CAPTION_FIELDS
from instagram.models import LIVE_STATUSES, InstagramPost, InstagramSettings

logger = logging.getLogger(__name__)

# Saves of other fields only (counters, reminders) change nothing a post shows.
_TRACKED = {'status', 'has_contact_in_text', 'expires_at', 'city', *CAPTION_FIELDS}


@receiver(post_save, sender='local_listings.LocalListing')
def on_local_listing_saved(sender, instance, raw: bool = False, update_fields=None, **kwargs) -> None:
    if raw or (update_fields is not None and not _TRACKED & set(update_fields)):
        return
    from instagram.tasks import sync_listing

    listing_id = instance.pk
    try:
        with transaction.atomic():  # a DB error here does not poison the caller's transaction
            opened = (instance.status == sender.Status.ACTIVE
                      and InstagramSettings.objects.filter(pk=1, enabled=True, consent_from__isnull=False).exists())
            if opened or InstagramPost.objects.filter(local_listing=listing_id, status__in=LIVE_STATUSES).exists():
                transaction.on_commit(lambda: sync_listing.delay(listing_id), robust=True)
    except Exception:  # noqa: BLE001 - logged; the beat reconciliation catches up
        logger.exception('instagram.signal failed local_listing=%s', listing_id)


@receiver(pre_delete, sender='local_listings.LocalListing')
def on_local_listing_deleted(sender, instance, **kwargs) -> None:
    """The row ids are read before the FK is nulled; the removal runs after the commit."""
    from instagram.tasks import remove_orphan

    try:
        with transaction.atomic():
            for post_id in InstagramPost.objects.filter(
                    local_listing=instance.pk, status__in=LIVE_STATUSES).values_list('pk', flat=True):
                transaction.on_commit(lambda post_id=post_id: remove_orphan.delay(post_id), robust=True)
    except Exception:  # noqa: BLE001
        logger.exception('instagram.signal failed local_listing=%s', instance.pk)
