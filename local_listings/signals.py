"""8.4: the listing's photo files are deleted together with the record (and on cascade deletion of the
listing).

A missing file is not an error (anonymization per Q3 and manual cleanup could have removed it earlier).
"""
import logging

from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import DealerPage, LocalListingImage

logger = logging.getLogger(__name__)


def _delete_files(names_and_storages):
    for storage, name in names_and_storages:
        try:
            storage.delete(name)
        except Exception:  # the file is already deleted or the storage is unavailable: the record is deleted, the site does not fail
            logger.warning('listing photo file not deleted: %s', name)


@receiver(post_delete, sender=DealerPage)
def delete_dealer_logo(sender, instance, **kwargs):
    delete_files_after_commit(instance.logo)


@receiver(post_delete, sender=LocalListingImage)
def delete_photo_files(sender, instance, **kwargs):
    delete_files_after_commit(instance.image, instance.thumbnail)


def delete_files_after_commit(*fieldfiles) -> None:
    # after the commit: if the transaction is rolled back the record comes back — the files must stay
    files = [(f.storage, f.name) for f in fieldfiles if f and f.name]  # names now: the fields may be reassigned
    if files:
        transaction.on_commit(lambda: _delete_files(files))
