"""9.14: the files of a message photo leave with its row, also when the message, dialog or account is deleted."""
from django.db.models.signals import post_delete
from django.dispatch import receiver

from local_listings.signals import delete_files_after_commit

from .models import MessageImage


@receiver(post_delete, sender=MessageImage)
def delete_message_photo_files(sender, instance, **kwargs):
    delete_files_after_commit(instance.image, instance.thumbnail)
