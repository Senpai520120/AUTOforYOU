from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from . import workflow
from .models import ProReview


@receiver(post_save, sender=ProReview)
@receiver(post_delete, sender=ProReview)
def keep_rating_current(sender, instance, **kwargs):
    # Also covers edits made in the admin, which do not go through a service call.
    workflow.recalculate_rating(instance.request.master_id)
