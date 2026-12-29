from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from local_listings.signals import delete_files_after_commit
from messaging.models import ContactBlock

from . import booking, workflow
from .models import OpenRequestPhoto, ProPhoto, ProReview, WorkCard


# The files leave with their rows, however a row is removed: API, admin or a cascade.
@receiver(post_delete, sender=OpenRequestPhoto)
@receiver(post_delete, sender=ProPhoto)
def delete_photo_files(sender, instance, **kwargs):
    delete_files_after_commit(instance.image, instance.thumbnail)


@receiver(post_delete, sender=WorkCard)
def delete_work_card_files(sender, instance, **kwargs):
    delete_files_after_commit(*instance.files())


@receiver(post_save, sender=ContactBlock)
def end_jobs_of_blocked_pair(sender, instance, created, **kwargs):
    if created:
        booking.cancel_for(instance.blocker_id, other_id=instance.blocked_id)
        workflow.end_accepted_between(instance.blocker_id, instance.blocked_id)


@receiver(post_save, sender=ProReview)
@receiver(post_delete, sender=ProReview)
def keep_rating_current(sender, instance, **kwargs):
    # Also covers edits made in the admin, which do not go through a service call.
    workflow.recalculate_rating(instance.request.master_id)
