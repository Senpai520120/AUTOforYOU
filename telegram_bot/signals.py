from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender='listings.Listing')
def on_listing_created(sender, instance, created: bool, raw: bool = False, **kwargs) -> None:
    """Autopost a new lot only if the admin enabled it (5.2, 07-S1). Rules live in `channel.py`."""
    if not created or raw:
        return
    # Task 2.8: nothing is published while the lots catalog is frozen.
    from core.modules import module_enabled
    if not module_enabled('lots'):
        return
    from telegram_bot.channel import autopost_suppressed, request_publish
    from telegram_bot.models import ChannelPublishingSettings
    if autopost_suppressed() or not ChannelPublishingSettings.load().autopost_listings:
        return
    # request_publish queues the task via transaction.on_commit (07-Q5).
    request_publish(instance)
