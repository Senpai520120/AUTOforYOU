from django.db.models.signals import post_save, pre_delete, pre_save
from django.dispatch import receiver

# Fields whose change re-renders a posted lot (5.2b). `QuerySet.update()` sends no signals: change lots
# one by one (admin form, `save()`) when the channel must follow.
_TRACKED = ('status', 'price', 'currency', 'channel', 'is_express_buyout')  # channel: wholesale/B2B rules


@receiver(pre_save, sender='listings.Listing')
def remember_listing_state(sender, instance, raw: bool = False, **kwargs) -> None:
    """Keep the values before the save for `on_listing_changed` (one read by primary key)."""
    if raw or instance._state.adding:
        return
    from core.modules import module_enabled
    if not module_enabled('lots'):
        return
    instance._channel_prev = sender.objects.filter(pk=instance.pk).values(*_TRACKED).first()


@receiver(post_save, sender='listings.Listing')
def on_listing_changed(sender, instance, created: bool, raw: bool = False, **kwargs) -> None:
    """Sold -> «ПРОДАНО» or delete, price -> edit (5.2b). Rules live in `channel.on_object_changed`."""
    prev = instance.__dict__.pop('_channel_prev', None)
    if created or raw or prev is None:
        return
    from core.modules import module_enabled
    if not module_enabled('lots'):
        return
    from telegram_bot.channel import on_object_changed
    on_object_changed(instance, prev)  # tasks are queued via transaction.on_commit


@receiver(pre_delete, sender='listings.Listing')
def on_listing_deleted(sender, instance, **kwargs) -> None:
    """A deleted lot leaves no post behind (07-Q4): ids are copied before the row is gone."""
    from core.modules import module_enabled
    if not module_enabled('lots'):
        return
    from telegram_bot.channel import request_delete
    request_delete(instance)


# 5.3b: C2C ads. Status moves and price edits follow the post; rules live in `channel.on_local_listing_*`.
_LOCAL_TRACKED = ('status', 'price', 'currency', 'make', 'model', 'has_contact_in_text')  # post text + antispam


@receiver(pre_save, sender='local_listings.LocalListing')
def remember_local_listing_state(sender, instance, raw: bool = False, update_fields=None, **kwargs) -> None:
    if raw or instance._state.adding:
        return
    if update_fields is not None and not set(update_fields) & set(_LOCAL_TRACKED):
        return  # counters, reminders: nothing the post shows
    from core.c2c import c2c_enabled
    if not c2c_enabled():
        return
    instance._channel_prev = sender.objects.filter(pk=instance.pk).values(*_LOCAL_TRACKED).first()


@receiver(post_save, sender='local_listings.LocalListing')
def on_local_listing_saved(sender, instance, created: bool, raw: bool = False, **kwargs) -> None:
    """A new ad is never posted (only approval publishes); a status move or price edit follows the post."""
    prev = instance.__dict__.pop('_channel_prev', None)
    if created or raw or prev is None:
        return
    from telegram_bot.channel import on_local_listing_changed
    on_local_listing_changed(instance, prev)


@receiver(pre_delete, sender='local_listings.LocalListing')
def on_local_listing_deleted(sender, instance, **kwargs) -> None:
    """A deleted ad leaves no post behind: ids are copied before the row is gone (C2C check inside)."""
    from telegram_bot.channel import request_delete
    request_delete(instance)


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
