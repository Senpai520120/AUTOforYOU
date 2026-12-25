import logging

from celery import shared_task
from django.conf import settings

from core.tasks import _send_failed_task_alert

from .models import Payment
from .services import check_pending_payments

logger = logging.getLogger(__name__)

NOT_APPLIED_SUBJECT = 'AUTOforYOU: оплату отримано, послугу не увімкнено'
ALERT_RETRY_SECONDS = 600


@shared_task
def check_pending():
    """9.17: settles orders whose LiqPay callback was lost. No retries: the next tick asks again."""
    return check_pending_payments()


@shared_task(bind=True, max_retries=5)
def alert_not_applied(self, payment_id: int):
    """Tells the owner that money came and the service was not switched on. The text names only the order."""
    order_id = Payment.objects.not_applied().filter(pk=payment_id).values_list('order_id', flat=True).first()
    if order_id is None:
        return
    if not (settings.FAILED_TASK_ALERT_CHAT_ID or settings.FAILED_TASK_ALERT_EMAIL):
        logger.error('Payment %s is paid but not applied, and no alert channel is set', payment_id)
        return
    text = (f'⚠ AUTOforYOU: гроші за замовлення {order_id} отримано, але послугу не увімкнено.\n'
            'Адмінка → «Платежі», фільтр «Послуга»: спробуйте дію «Увімкнути оплачену послугу», '
            'а якщо вона не спрацює, поверніть гроші в кабінеті LiqPay.')
    if not _send_failed_task_alert(text, NOT_APPLIED_SUBJECT, sync=True):
        raise self.retry(countdown=ALERT_RETRY_SECONDS)
