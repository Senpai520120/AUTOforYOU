"""Celery tasks of Instagram autoposting (task 5.6). Decisions live in `instagram/service.py`.

Network failures are handled by the service (it decides which steps may be repeated), so these tasks
only retry what `ResilientTask` retries by default before a request is made.
"""
from celery import shared_task

from core.tasks import ResilientTask
from instagram import service


@shared_task(base=ResilientTask, ignore_result=True)
def process_post(post_id: int) -> str:
    return service.process(post_id)


@shared_task(base=ResilientTask, ignore_result=True)
def sync_listing(listing_id: int) -> None:
    service.sync_listing(listing_id)


@shared_task(base=ResilientTask, ignore_result=True)
def reconcile() -> None:
    service.reconcile()


@shared_task(base=ResilientTask, ignore_result=True)
def remove_orphan(post_id: int) -> None:
    """The ad of the post is deleted."""
    service.remove_orphan(post_id)
