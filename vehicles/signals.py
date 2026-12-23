"""A deleted photo row leaves no downloaded file behind in /media/."""
import logging

from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import VehicleImage

logger = logging.getLogger(__name__)


def _delete_file(storage, name) -> None:
    if VehicleImage.objects.filter(image=name).exists():  # another row still shows this file
        return
    try:
        storage.delete(name)
    except Exception:  # the row is gone already; a missing file or storage must not break the site
        logger.warning('vehicle photo file not deleted: %s', name)


@receiver(post_delete, sender=VehicleImage)
def delete_photo_file(sender, instance, **kwargs) -> None:
    if instance.image:
        storage, name = instance.image.storage, instance.image.name
        transaction.on_commit(lambda: _delete_file(storage, name))
