"""9.17: orders whose LiqPay callback never came are settled by a status request."""
import base64
import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

import httpx
from django.test import override_settings
from django.utils import timezone

from local_listings.models import PromotionTariff
from tests.base import CleanCacheTestCase
from tests.factories import make_local_listing, make_user

from .models import Payment
from .providers import LiqPayProvider
from .serializers import PaymentHistorySerializer
from .services import NOT_PAID, apply_provider_answer
from .tasks import check_pending

KEYS = {'LIQPAY_PUBLIC_KEY': 'test-only-public-key', 'LIQPAY_PRIVATE_KEY': 'test-only-private-key',
        'LIQPAY_MODE': 'real'}
NOT_FOUND = {'result': 'error', 'status': 'error', 'err_code': 'payment_not_found'}


@override_settings(**KEYS)
class PendingPaymentTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.listing = make_local_listing(make_user())
        self.tariff = PromotionTariff.objects.create(
            code='pend-top', name='ТОП', type='top', price=Decimal('79.00'), currency='UAH', duration_days=7,
            is_confirmed=True)

    def order(self, order_id='pend-1', age=timedelta(hours=1), **kw):
        payment = Payment.objects.create(
            user=self.listing.owner, local_listing=self.listing, tariff=self.tariff, order_id=order_id,
            amount=Decimal('79.00'), currency='UAH', purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE, **kw)
        then = timezone.now() - age
        Payment.objects.filter(pk=payment.pk).update(created_at=then, updated_at=then)
        return payment

    def answer(self, payment, status, **kw):
        return {'result': 'ok', 'action': 'pay', 'order_id': payment.order_id, 'status': status,
                'amount': 79.0, 'currency': 'UAH', 'payment_id': 5, **kw}

    def run_check(self, *answers):
        with mock.patch.object(LiqPayProvider, 'fetch_status', side_effect=answers) as fetch:
            result = check_pending()
        return result, [call.args[0] for call in fetch.call_args_list]

    def test_paid_order_gets_its_effect(self):
        payment = self.order()
        result, _ = self.run_check(self.answer(payment, 'success'))
        payment.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(result, {'checked': 1, 'changed': 1})
        self.assertEqual(payment.status, Payment.Status.COMPLETED)
        self.assertIsNotNone(payment.applied_at)
        self.assertGreater(self.listing.promoted_until, timezone.now() + timedelta(days=6))

    def test_failed_order_is_closed(self):
        payment = self.order()
        self.run_check(self.answer(payment, 'failure'))
        payment.refresh_from_db()
        self.assertEqual((payment.status, payment.liqpay_status), (Payment.Status.FAILED, 'failure'))

    def test_order_still_processing_stays_and_moves_to_the_end_of_the_queue(self):
        payment = self.order()
        result, _ = self.run_check(self.answer(payment, 'processing'))
        payment.refresh_from_db()
        self.assertEqual(result, {'checked': 1, 'changed': 0})
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertGreater(payment.updated_at, timezone.now() - timedelta(minutes=1))

    def test_unknown_order_is_closed_only_after_a_day(self):
        young, old = self.order('pend-young', timedelta(hours=23)), self.order('pend-old', timedelta(hours=25))
        self.run_check(NOT_FOUND, NOT_FOUND)
        young.refresh_from_db()
        old.refresh_from_db()
        self.assertEqual(young.status, Payment.Status.PENDING)
        self.assertGreater(young.updated_at, timezone.now() - timedelta(minutes=1))  # asked, so last in the queue
        self.assertEqual((old.status, old.liqpay_status), (Payment.Status.FAILED, NOT_PAID))
        self.assertEqual(PaymentHistorySerializer(old).data['status_label'], 'Не оплачено')

    def test_late_payment_of_a_closed_order_is_not_lost(self):
        payment = self.order(age=timedelta(hours=25))
        self.run_check(NOT_FOUND)
        payment.refresh_from_db()
        apply_provider_answer(LiqPayProvider(), payment, self.answer(payment, 'success'))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.COMPLETED)
        self.assertIsNotNone(payment.applied_at)

    def test_refused_request_says_nothing_about_the_money(self):
        payment = self.order(age=timedelta(days=3))
        with self.assertLogs('payments.services', level='ERROR'):
            self.run_check({'result': 'error', 'status': 'error', 'err_code': 'invalid_signature'})
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_answer_about_another_order_is_not_applied(self):
        payment = self.order(age=timedelta(days=3))
        with self.assertLogs('payments.services', level='ERROR'):
            self.run_check(self.answer(payment, 'success', order_id='someone-else'))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_other_amount_is_not_a_payment(self):
        payment = self.order()
        with self.assertLogs('payments.services', level='WARNING'):
            self.run_check(self.answer(payment, 'success', amount=0.01))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertIsNone(payment.applied_at)

    def test_fresh_and_settled_orders_are_not_asked_about(self):
        self.order('pend-fresh', timedelta(minutes=5))
        self.order('pend-done', status=Payment.Status.COMPLETED)
        result, asked = self.run_check()
        self.assertEqual((result, asked), ({'checked': 0, 'changed': 0}, []))

    def test_callback_that_came_during_the_request_wins(self):
        payment = self.order(age=timedelta(days=2))

        def settled_meanwhile(order_id):
            Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.REVERSED)
            return NOT_FOUND

        with mock.patch.object(LiqPayProvider, 'fetch_status', side_effect=settled_meanwhile):
            self.assertEqual(check_pending(), {'checked': 1, 'changed': 0})
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REVERSED)

    def test_provider_down_stops_the_batch_and_changes_nothing(self):
        self.order('pend-1', timedelta(days=2))
        self.order('pend-2', timedelta(days=2))
        with self.assertLogs('payments.services', level='WARNING'):
            result, asked = self.run_check(httpx.ConnectTimeout('x'), NOT_FOUND)
        self.assertEqual((result, asked), ({'checked': 0, 'changed': 0}, ['pend-1']))
        self.assertEqual(Payment.objects.filter(status=Payment.Status.PENDING).count(), 2)
        self.assertEqual(self.run_check(NOT_FOUND)[1], ['pend-2'])  # the next run starts from another order

    def test_one_bad_order_does_not_stop_the_others(self):
        self.order('pend-bad', timedelta(hours=3))
        good = self.order('pend-good', timedelta(hours=2))
        with self.assertLogs('payments.services', level='ERROR') as logs:
            result, _ = self.run_check(ValueError('not json'), self.answer(good, 'failure'))
        self.assertEqual(result, {'checked': 1, 'changed': 1})
        self.assertIn('Status check of payment', logs.output[0])

    def test_failed_effect_does_not_stop_the_others(self):
        bad, good = self.order('pend-bad', timedelta(hours=3)), self.order('pend-good', timedelta(hours=2))
        with mock.patch('payments.services.apply_payment_effect', side_effect=RuntimeError('broken')):
            with self.assertLogs('payments.services', level='ERROR'):
                self.run_check(self.answer(bad, 'success'), self.answer(good, 'failure'))
        bad.refresh_from_db()
        good.refresh_from_db()
        self.assertEqual((bad.status, good.status), (Payment.Status.PENDING, Payment.Status.FAILED))

    def test_not_found_with_our_order_id_still_waits_a_day(self):
        payment = self.order()
        self.run_check({**NOT_FOUND, 'order_id': payment.order_id})
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_old_unfinished_order_is_asked_about_less_often(self):
        payment = self.order(age=timedelta(days=5))
        Payment.objects.filter(pk=payment.pk).update(updated_at=timezone.now() - timedelta(hours=5))
        self.assertEqual(self.run_check()[1], [])
        Payment.objects.filter(pk=payment.pk).update(updated_at=timezone.now() - timedelta(hours=7))
        self.assertEqual(self.run_check(self.answer(payment, 'prepared'))[1], [payment.order_id])

    def test_run_is_limited_in_time(self):
        first = self.order('pend-1', timedelta(hours=3))
        self.order('pend-2', timedelta(hours=2))
        with mock.patch('payments.services.time.monotonic', side_effect=[0, 1, 61]):
            _, asked = self.run_check(self.answer(first, 'processing'))
        self.assertEqual(asked, ['pend-1'])

    def test_sandbox_payment_does_not_count_in_live_mode(self):
        payment = self.order()
        with self.assertLogs('payments.providers', level='WARNING'):
            self.run_check(self.answer(payment, 'sandbox'))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertIsNone(payment.applied_at)

    def test_only_a_payment_that_took_no_money_can_be_repeated(self):
        for status, liqpay_status, expected in (
            ('failed', 'failure', True), ('failed', NOT_PAID, True), ('failed', '', False), ('failed', 'sandbox', False),
            ('pending', '', False), ('completed', 'success', False),
        ):
            with self.subTest(status=status, liqpay_status=liqpay_status):
                payment = Payment(local_listing=self.listing, amount=1, status=status, liqpay_status=liqpay_status)
                self.assertIs(PaymentHistorySerializer(payment).data['can_repeat'], expected)

    @override_settings(LIQPAY_PUBLIC_KEY='', LIQPAY_PRIVATE_KEY='', LIQPAY_MODE='auto')
    def test_nothing_is_asked_without_keys(self):
        self.order()
        self.assertEqual(self.run_check(), ({'skipped': 'not_configured'}, []))

    def test_request_is_signed_and_asks_for_one_order(self):
        reply = httpx.Response(200, json=NOT_FOUND, request=httpx.Request('POST', 'https://www.liqpay.ua/api/request'))
        with mock.patch('payments.liqpay_client.httpx.post', return_value=reply) as post:
            self.assertEqual(LiqPayProvider().fetch_status('pend-1'), NOT_FOUND)
        self.assertEqual(post.call_args.args, ('https://www.liqpay.ua/api/request',))
        sent = post.call_args.kwargs['data']
        self.assertEqual(json.loads(base64.b64decode(sent['data'])), {
            'version': 3, 'public_key': KEYS['LIQPAY_PUBLIC_KEY'], 'action': 'status', 'order_id': 'pend-1'})
        self.assertEqual(sent['signature'], LiqPayProvider()._client()._sign(sent['data']))
        self.assertNotIn(KEYS['LIQPAY_PRIVATE_KEY'], str(post.call_args))
