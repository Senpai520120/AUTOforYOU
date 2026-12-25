from celery import shared_task

from .services import check_pending_payments


@shared_task
def check_pending():
    """9.17: settles orders whose LiqPay callback was lost. No retries: the next tick asks again."""
    return check_pending_payments()
