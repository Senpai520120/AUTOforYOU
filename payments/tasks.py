import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from core.tasks import _send_failed_task_alert

from .models import Payment
from .services import check_pending_payments

logger = logging.getLogger(__name__)

NOT_APPLIED_SUBJECT = 'AUTOforYOU: оплату отримано, послугу не увімкнено'
ALERT_RETRY_SECONDS = 600
REMINDER_SUBJECT = 'AUTOforYOU: є оплати без увімкненої послуги'
# The first alert has just gone out, so a younger order is not repeated.
REMINDER_AFTER = timedelta(days=1)
REMINDER_MAX_ORDERS = 10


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


@shared_task(bind=True, max_retries=5)
def remind_not_applied(self):
    """Every day until the owner settles them: one missed alert must not leave a client without money and service."""
    orders = list(Payment.objects.not_applied().filter(updated_at__lte=timezone.now() - REMINDER_AFTER)
                  .order_by('updated_at').values_list('order_id', flat=True))
    if not orders:
        return
    if not (settings.FAILED_TASK_ALERT_CHAT_ID or settings.FAILED_TASK_ALERT_EMAIL):
        logger.error('%s payments are paid but not applied, and no alert channel is set', len(orders))
        return
    shown = '\n'.join(orders[:REMINDER_MAX_ORDERS])
    if len(orders) > REMINDER_MAX_ORDERS:
        shown += f'\n… і ще {len(orders) - REMINDER_MAX_ORDERS}'
    text = (f'⚠ AUTOforYOU: гроші отримано, але послугу досі не увімкнено. Замовлень: {len(orders)}\n{shown}\n'
            'Адмінка → «Платежі», фільтр «Послуга»: увімкніть послугу або поверніть гроші в кабінеті LiqPay. '
            'Якщо гроші вже повернено, а нагадування приходить, поставте платежу статус «Повернення».')
    if not _send_failed_task_alert(text, REMINDER_SUBJECT, sync=True):
        raise self.retry(countdown=ALERT_RETRY_SECONDS)
