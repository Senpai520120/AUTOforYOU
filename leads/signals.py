from django.db.models.signals import post_delete
from django.dispatch import receiver

from content.models import ImportCase

from .models import DealActual


@receiver(post_delete, sender=DealActual)
def drop_unpublished_case(sender, instance, **kwargs):
    """The draft repeats the figures of the deal, so it goes with them; a published case has the client's consent."""
    if instance.case_id:
        ImportCase.objects.filter(pk=instance.case_id, is_active=False).delete()
