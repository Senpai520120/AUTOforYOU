"""Money that came without the service being switched on: the owner is told, the admin shows the order."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from celery.exceptions import Retry
from django.conf import settings
from django.contrib.admin.sites import site
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from local_listings.models import LocalListing, PromotionTariff
from tests.base import CleanCacheTestCase
from tests.factories import make_local_listing, make_staff, make_user

from .models import Payment
from .providers import LiqPayProvider
from .services import apply_provider_answer
from .tasks import REMINDER_MAX_ORDERS, alert_not_applied, remind_not_applied

SEND = 'payments.tasks._send_failed_task_alert'
CHANNEL = {'FAILED_TASK_ALERT_CHAT_ID': '', 'FAILED_TASK_ALERT_EMAIL': 'owner@e2e.test'}


class NotAppliedTestCase(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.listing = make_local_listing(make_user('payer@e2e.test'))
        self.tariff = PromotionTariff.objects.create(
            code='na-top', name='ТОП', type='top', price=Decimal('79.00'), currency='UAH', duration_days=7,
            is_confirmed=True)

    def order(self, order_id='promo-1-na-top-5f1c', **kw):
        return Payment.objects.create(**{
            'user': self.listing.owner, 'local_listing': self.listing, 'tariff': self.tariff, 'order_id': order_id,
            'amount': Decimal('79.00'), 'currency': 'UAH', 'purpose': Payment.Purpose.LOCAL_LISTING_PROMOTE, **kw})


class AnswerTests(NotAppliedTestCase):
    def pay(self, payment, status='success', amount=79.0):
        answer = {'action': 'pay', 'status': status, 'amount': amount, 'currency': 'UAH', 'payment_id': 5}
        with mock.patch('payments.tasks.alert_not_applied.delay') as alert, \
                self.captureOnCommitCallbacks(execute=True):
            apply_provider_answer(LiqPayProvider(), payment, answer)
        return [call.args for call in alert.call_args_list]

    def test_paid_order_of_a_sold_car_is_reported(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.SOLD)
        payment = self.order()
        self.assertEqual(self.pay(payment), [(payment.pk,)])
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.applied_at), (Payment.Status.COMPLETED, None))

    def test_applied_order_is_not_reported(self):
        self.assertEqual(self.pay(self.order()), [])

    def test_another_sum_is_reported_once(self):
        payment = self.order()
        self.assertEqual(self.pay(payment, amount=7.9), [(payment.pk,)])
        self.assertEqual(self.pay(payment, amount=7.9), [])
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.is_not_applied), (Payment.Status.FAILED, True))
        self.assertEqual(list(Payment.objects.not_applied()), [payment])

    def test_another_sum_that_was_not_taken_is_not_reported(self):
        payment = self.order()
        self.assertEqual(self.pay(payment, status='failure', amount=7.9), [])
        self.assertFalse(payment.is_not_applied)

    def test_failed_order_is_not_reported(self):
        self.assertEqual(self.pay(self.order(), status='failure'), [])

    def test_queue_that_is_down_does_not_break_the_callback(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.SOLD)
        payment = self.order()
        with mock.patch('payments.tasks.alert_not_applied.delay', side_effect=ConnectionError), \
                self.assertLogs('django.test', 'ERROR'), self.captureOnCommitCallbacks(execute=True):
            apply_provider_answer(LiqPayProvider(), payment, {
                'action': 'pay', 'status': 'success', 'amount': 79.0, 'currency': 'UAH'})
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.COMPLETED)


@override_settings(**CHANNEL)
class AlertTests(NotAppliedTestCase):
    def test_names_the_order_and_nobody(self):
        payment = self.order(status=Payment.Status.COMPLETED)
        with mock.patch(SEND, return_value=True) as send:
            alert_not_applied(payment.pk)
        text = send.call_args.args[0]
        self.assertIn('promo-1-na-top-5f1c', text)
        for secret in ('payer@e2e.test', self.listing.make):
            self.assertNotIn(secret, text)

    def test_order_applied_meanwhile_is_not_announced(self):
        payment = self.order(status=Payment.Status.COMPLETED, applied_at=timezone.now())
        with mock.patch(SEND) as send:
            alert_not_applied(payment.pk)
        send.assert_not_called()

    def test_undelivered_alert_is_sent_again(self):
        payment = self.order(status=Payment.Status.COMPLETED)
        with mock.patch(SEND, return_value=False), \
                mock.patch.object(alert_not_applied, 'retry', side_effect=Retry) as retry, \
                self.assertRaises(Retry):
            alert_not_applied(payment.pk)
        retry.assert_called_once_with(countdown=600)

    @override_settings(FAILED_TASK_ALERT_EMAIL='')
    def test_without_a_channel_only_the_log_knows(self):
        payment = self.order(status=Payment.Status.COMPLETED)
        with mock.patch(SEND) as send, self.assertLogs('payments.tasks', 'ERROR'):
            alert_not_applied(payment.pk)
        send.assert_not_called()


@override_settings(**CHANNEL)
class ReminderTests(NotAppliedTestCase):
    def old_order(self, order_id='na-old', age=timedelta(days=1), **kw):
        payment = self.order(order_id, **{'status': Payment.Status.COMPLETED, **kw})
        Payment.objects.filter(pk=payment.pk).update(updated_at=timezone.now() - age)
        return payment

    def remind(self):
        with mock.patch(SEND, return_value=True) as send:
            remind_not_applied()
        return [call.args[0] for call in send.call_args_list]

    def test_unsettled_orders_come_in_one_message_without_people(self):
        self.old_order('na-one')
        self.old_order('na-two', status=Payment.Status.FAILED, liqpay_raw={'afy_note': 'paid_otherwise'})
        [text] = self.remind()
        for part in ('na-one', 'na-two', 'Замовлень: 2'):
            self.assertIn(part, text)
        for secret in ('payer@e2e.test', self.listing.make):
            self.assertNotIn(secret, text)

    def test_settled_and_fresh_orders_are_not_mentioned(self):
        self.old_order('na-done', applied_at=timezone.now())
        self.old_order('na-back', status=Payment.Status.REVERSED)
        self.old_order('na-fresh', age=timedelta(hours=23))
        self.assertEqual(self.remind(), [])

    def test_long_list_is_cut(self):
        for number in range(REMINDER_MAX_ORDERS + 2):
            self.old_order(f'na-{number:02}', age=timedelta(days=30 - number))
        [text] = self.remind()
        self.assertIn('na-09', text)
        self.assertNotIn('na-10', text)
        self.assertIn('… і ще 2', text)

    def test_undelivered_reminder_is_sent_again(self):
        self.old_order()
        with mock.patch(SEND, return_value=False), \
                mock.patch.object(remind_not_applied, 'retry', side_effect=Retry) as retry, \
                self.assertRaises(Retry):
            remind_not_applied()
        retry.assert_called_once_with(countdown=600)

    @override_settings(FAILED_TASK_ALERT_EMAIL='')
    def test_without_a_channel_only_the_log_knows(self):
        self.old_order()
        with mock.patch(SEND) as send, self.assertLogs('payments.tasks', 'ERROR'):
            remind_not_applied()
        send.assert_not_called()

    def test_runs_every_day(self):
        entry = settings.CELERY_BEAT_SCHEDULE['remind-not-applied-payments']
        self.assertEqual(entry['task'], remind_not_applied.name)
        self.assertEqual((entry['schedule'].hour, entry['schedule'].minute), ({9}, {5}))


class AdminTests(NotAppliedTestCase):
    def test_filter_shows_only_paid_and_not_applied(self):
        now = timezone.now()
        self.order('na-lost', status=Payment.Status.COMPLETED)
        self.order('na-done', status=Payment.Status.COMPLETED, applied_at=now)
        self.order('na-wait')
        self.order('na-back', status=Payment.Status.REVERSED)
        self.client.force_login(make_staff(superuser=True))
        response = self.client.get(reverse('admin:payments_payment_changelist'), {'service': 'not_applied'})
        self.assertEqual([p.order_id for p in response.context['cl'].result_list], ['na-lost'])

    def switch_on(self, *payments):
        self.client.force_login(make_staff(superuser=True))
        response = self.client.post(reverse('admin:payments_payment_changelist'), {
            'action': 'switch_on', '_selected_action': [p.pk for p in payments]}, follow=True)
        return [str(m) for m in response.context['messages']]

    def test_action_switches_the_paid_service_on(self):
        paid = self.order('na-lost', status=Payment.Status.COMPLETED)
        waiting = self.order('na-wait')
        self.assertEqual(self.switch_on(paid, waiting), ['na-lost: послугу увімкнено.'])
        for obj in (paid, waiting, self.listing):
            obj.refresh_from_db()
        self.assertIsNotNone(paid.applied_at)
        self.assertIsNone(waiting.applied_at)
        self.assertGreater(self.listing.promoted_until, timezone.now())

    def test_action_that_cannot_help_says_so(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.SOLD)
        paid = self.order('na-lost', status=Payment.Status.COMPLETED)
        self.assertIn('Поверніть гроші', self.switch_on(paid)[0])
        paid.refresh_from_db()
        self.assertIsNone(paid.applied_at)

    def test_column(self):
        admin, now = site.get_model_admin(Payment), timezone.now()
        for fields, text in (
            ({'status': Payment.Status.COMPLETED}, '⚠ не увімкнено'),
            ({'status': Payment.Status.COMPLETED, 'applied_at': now}, 'увімкнено'),
            ({'status': Payment.Status.REVERSED, 'applied_at': now, 'reverted_at': now}, 'скасовано'),
            ({'status': Payment.Status.PENDING}, '—'),
        ):
            with self.subTest(text=text):
                self.assertEqual(admin.service(Payment(**fields)), text)
