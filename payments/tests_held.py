"""Money LiqPay has taken but not finished with, refunds made by hand, declined orders paid later."""
import base64
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from local_listings.models import LocalListing
from tests.factories import auth_client, make_staff

from . import services
from .liqpay_client import LiqPayClient
from .models import HELD_STATUSES, Payment
from .providers import LiqPayProvider
from .serializers import HELD_LABEL, PaymentHistorySerializer
from .tasks import remind_not_applied
from .tests_not_applied import CHANNEL, SEND, NotAppliedTestCase

KEYS = {'LIQPAY_PUBLIC_KEY': 'sandbox_i1', 'LIQPAY_PRIVATE_KEY': 'sandbox_test_private', 'LIQPAY_MODE': 'sandbox',
        'LIQPAY_SANDBOX': True, 'PAYMENTS_ENABLED': True, 'C2C_ENABLED': True}


def answer(status, amount=79.0, **kw):
    return {'action': 'pay', 'status': status, 'amount': amount, 'currency': 'UAH', 'payment_id': 5, **kw}


@override_settings(**KEYS)
class HeldTestCase(NotAppliedTestCase):
    def settle(self, payment, status, **kw):
        with mock.patch('payments.tasks.alert_not_applied.delay'), self.captureOnCommitCallbacks(execute=True):
            services.apply_provider_answer(LiqPayProvider(), payment, answer(status, **kw))
        payment.refresh_from_db()
        return payment


class HeldTests(HeldTestCase):
    def buy(self):
        return auth_client(self.listing.owner).post(f'/api/v1/local/listings/{self.listing.pk}/promote/', {'tariff': self.tariff.code},
                                                    format='json')

    def test_held_statuses_stay_pending(self):
        for status in HELD_STATUSES:
            with self.subTest(status=status):
                self.assertEqual(LiqPayClient.map_status(status), 'pending')

    def test_second_order_is_refused_while_the_money_is_held(self):
        payment = self.settle(self.order(tariff_type='top'), 'wait_accept')
        Payment.objects.filter(pk=payment.pk).update(created_at=timezone.now() - timedelta(days=2))
        response = self.buy()
        self.assertEqual((response.status_code, response.json()), (409, {'detail': services.PAYMENT_HELD_DETAIL}))
        self.assertEqual(Payment.objects.count(), 1)

    def test_an_order_nobody_paid_does_not_block(self):
        self.order(tariff_type='top')
        self.assertEqual(self.buy().status_code, 201)

    def test_a_late_word_about_the_payment_does_not_hide_the_held_money(self):
        payment = self.settle(self.settle(self.order(), 'wait_accept'), 'processing')
        self.assertTrue(payment.is_held)

    def test_another_sum_that_is_held_is_reported(self):
        payment = self.settle(self.order(), 'wait_accept', amount=7.9)
        self.assertTrue(payment.is_not_applied)

    def test_an_expired_ad_gets_no_order(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(expires_at=timezone.now() - timedelta(hours=1))
        with self.assertRaises(services.PromotionNotAvailable):
            services.start_promotion_checkout(self.listing.owner, self.listing, self.tariff)
        self.assertFalse(Payment.objects.exists())

    def test_client_sees_that_the_money_came(self):
        payment = self.settle(self.order(), 'wait_accept')
        self.assertEqual(PaymentHistorySerializer(payment).data['status_label'], HELD_LABEL)

    def test_owner_is_reminded_after_a_day(self):
        young, old = (self.settle(self.order(name), 'wait_accept') for name in ('held-young', 'held-old'))
        Payment.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=1))
        with override_settings(**CHANNEL), mock.patch(SEND, return_value=True) as send:
            remind_not_applied()
        text = send.call_args.args[0]
        self.assertIn('LiqPay тримає гроші', text)
        self.assertIn(old.order_id, text)
        self.assertNotIn(young.order_id, text)

    def test_held_money_that_arrives_switches_the_service_on(self):
        payment = self.settle(self.settle(self.order(), 'wait_accept'), 'success')
        self.assertIsNotNone(payment.applied_at)


@override_settings(**KEYS)
class ClosedOrderTests(HeldTestCase):
    def test_unfinished_attempt_does_not_reopen_a_declined_order(self):
        payment = self.settle(self.settle(self.order(), 'failure'), 'prepared')
        self.assertEqual((payment.status, payment.liqpay_status), (Payment.Status.FAILED, 'failure'))

    def test_held_money_of_a_new_attempt_reopens_it(self):
        payment = self.settle(self.settle(self.order(), 'failure'), 'wait_accept')
        self.assertTrue(payment.is_held)

    def test_wrong_sum_is_not_forgotten_and_cannot_be_paid_again(self):
        payment = self.settle(self.settle(self.order(), 'failure'), 'success', amount=7.9)
        self.assertFalse(PaymentHistorySerializer(payment).data['can_repeat'])
        payment = self.settle(payment, 'wait_accept')
        self.assertTrue(payment.is_not_applied)

    def test_failure_does_not_hide_money_taken_for_another_sum(self):
        payment = self.settle(self.settle(self.order(), 'success', amount=7.9), 'failure')
        self.assertTrue(payment.is_not_applied)

    def test_refund_that_overtakes_the_payment_is_final(self):
        payment = self.settle(self.order(), 'reversed', amount=50, refund_amount=50)
        self.assertEqual(payment.status, Payment.Status.REVERSED)
        self.assertIsNone(self.settle(payment, 'success').applied_at)

    def test_body_that_is_not_an_object_is_refused(self):
        for body in ('[1]', '"abc"', 'null'):
            with self.subTest(body=body):
                response = self.client.post(services.CALLBACK_PATH, body, content_type='application/json')
                self.assertEqual(response.status_code, 400)

    def test_checkout_form_is_good_for_a_day_by_utc(self):
        now = datetime(2026, 12, 25, 23, 30, tzinfo=UTC)
        with mock.patch('payments.liqpay_client.datetime', mock.Mock(now=lambda tz: now.astimezone(tz))):
            form = LiqPayClient('pub', 'priv').create_checkout('o', '79', 'UAH', 'd')['form_data']
        self.assertEqual(json.loads(base64.b64decode(form['data']))['expired_date'], '2026-12-26 23:30:00')

    def test_our_own_form_is_not_an_answer(self):
        payment = self.settle(self.order(), 'failure')
        client = LiqPayClient(public_key=KEYS['LIQPAY_PUBLIC_KEY'], private_key=KEYS['LIQPAY_PRIVATE_KEY'], sandbox=True)
        form = client._encode_params({'action': 'pay', 'order_id': payment.order_id, 'amount': 79, 'currency': 'UAH'})
        self.assertNotIn('status', json.loads(base64.b64decode(form)))
        response = self.client.post(services.CALLBACK_PATH, {'data': form, 'signature': client._sign(form)})
        self.assertEqual(response.status_code, 400)

    def poll(self, **answers):
        with mock.patch.object(LiqPayProvider, 'fetch_status', side_effect=lambda order_id: answers[order_id]) as fetch, \
                self.captureOnCommitCallbacks(execute=True):
            result = services.check_pending_payments()
        return result, fetch.call_count

    def declined(self, order_id='declined', created=timedelta(days=1), asked=timedelta(hours=7), status='failure'):
        payment = self.order(order_id, status=Payment.Status.FAILED, liqpay_status=status)
        now = timezone.now()
        Payment.objects.filter(pk=payment.pk).update(created_at=now - created, updated_at=now - asked)
        return payment

    def test_declined_order_paid_with_another_card_is_found(self):
        payment = self.declined()
        result, _ = self.poll(declined=answer('success', order_id='declined'))
        payment.refresh_from_db()
        self.assertEqual(result, {'checked': 1, 'changed': 1})
        self.assertIsNotNone(payment.applied_at)

    def test_declined_order_is_not_asked_about_for_ever(self):
        self.declined('old', created=timedelta(days=4))
        self.declined('asked', asked=timedelta(hours=5))
        self.declined('sum', status='success')
        self.assertEqual(self.poll()[1], 0)

    def test_still_declined_order_changes_nothing(self):
        self.declined()
        self.assertEqual(self.poll(declined=answer('failure', order_id='declined'))[0], {'checked': 1, 'changed': 0})


@override_settings(**KEYS)
class RefundByHandTests(HeldTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(make_staff(superuser=True))

    def refund(self, payment):
        response = self.client.post(reverse('admin:payments_payment_changelist'), {
            'action': 'money_returned', '_selected_action': [payment.pk], 'confirm': 'yes'}, follow=True)
        payment.refresh_from_db()
        return str(next(iter(response.context['messages'])))

    def test_service_ends_with_the_refund(self):
        payment = self.settle(self.order(), 'success')
        self.assertGreater(LocalListing.objects.get(pk=self.listing.pk).promoted_until, timezone.now())
        self.refund(payment)
        self.assertEqual(payment.status, Payment.Status.REVERSED)
        self.assertIsNotNone(payment.reverted_at)
        self.assertLessEqual(LocalListing.objects.get(pk=self.listing.pk).promoted_until, timezone.now())

    def test_wrong_sum_given_back_ends_the_reminders(self):
        payment = self.settle(self.order(), 'success', amount=7.9)
        self.refund(payment)
        self.assertFalse(Payment.objects.not_applied().exists())

    def test_refund_of_an_old_order_leaves_the_days_of_a_newer_one(self):
        old = self.settle(self.order('old'), 'success')
        now = timezone.now()
        Payment.objects.filter(pk=old.pk).update(applied_at=now - timedelta(days=10))
        until = now + timedelta(days=7)
        LocalListing.objects.filter(pk=self.listing.pk).update(promoted_until=until)
        old.refresh_from_db()
        self.refund(old)
        self.assertEqual(LocalListing.objects.get(pk=self.listing.pk).promoted_until, until)

    def test_refund_of_a_running_order_leaves_the_next_one_whole(self):
        first, second = (self.settle(self.order(name), 'success') for name in ('first', 'second'))
        self.refund(first)
        left = LocalListing.objects.get(pk=self.listing.pk).promoted_until - timezone.now()
        self.assertAlmostEqual(left.total_seconds(), timedelta(days=7).total_seconds(), delta=60)
        self.refund(second)
        self.assertLessEqual(LocalListing.objects.get(pk=self.listing.pk).promoted_until, timezone.now())

    def test_two_refunds_leave_the_third_order_whole(self):
        for tariff_type, field in (('top', 'promoted_until'), ('renew', 'expires_at')):
            with self.subTest(tariff_type):
                start = timezone.now() - timedelta(days=10)
                LocalListing.objects.filter(pk=self.listing.pk).update(
                    promoted_until=None, expires_at=start + timedelta(days=30))
                with mock.patch('django.utils.timezone.now', return_value=start):
                    before = start if tariff_type == 'top' else start + timedelta(days=30)
                    first, second, third = (
                        self.settle(self.order(f'{tariff_type}-{n}', tariff_type=tariff_type, tariff_duration_days=7),
                                    'success') for n in range(3))
                with mock.patch('django.utils.timezone.now', return_value=start + timedelta(days=1)):
                    services.mark_refunded(first)
                services.mark_refunded(second)
                left_of_first = timedelta(days=1) if tariff_type == 'top' else timedelta(0)
                used_of_second = timedelta(days=7) if tariff_type == 'top' else timedelta(0)
                end = getattr(LocalListing.objects.get(pk=self.listing.pk), field)
                self.assertAlmostEqual((end - before).total_seconds(),
                                       (left_of_first + used_of_second + timedelta(days=7)).total_seconds(), delta=60)
                self.assertIsNone(third.reverted_at)

    def test_refund_is_confirmed_first(self):
        payment = self.settle(self.order(), 'success')
        response = self.client.post(reverse('admin:payments_payment_changelist'), {
            'action': 'money_returned', '_selected_action': [payment.pk]})
        self.assertContains(response, 'name="confirm" value="yes"')
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.COMPLETED)

    def test_unpaid_order_cannot_be_refunded(self):
        payment = self.order()
        self.assertIn('оплати немає', self.refund(payment))
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_paid_state_and_sum_cannot_be_typed_in(self):
        payment = self.order()
        self.client.post(reverse('admin:payments_payment_change', args=[payment.pk]), {
            'status': 'completed', 'amount': '1.00', 'currency': 'USD'})
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.amount, payment.currency),
                         (Payment.Status.PENDING, Decimal('79.00'), 'UAH'))
        self.assertEqual(self.client.get(reverse('admin:payments_payment_add')).status_code, 403)
