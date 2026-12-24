from celery import shared_task

from core.tasks import ResilientTask


@shared_task(base=ResilientTask, ignore_result=True, name='favorites.tasks.notify_price_drop')
def notify_price_drop(listing_id: int):
    from .services import notify_price_drop as notify

    notify(listing_id)


@shared_task(base=ResilientTask, ignore_result=True, name='favorites.tasks.send_price_drop_batch')
def send_price_drop_batch(listing_id: int, user_ids: list[int], context: dict):
    from .services import send_price_drop

    send_price_drop(listing_id, user_ids, context)
