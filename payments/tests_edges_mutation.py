"""Payments: limits of the status check, the callback without its parts, the reminder to the owner.
Found untested by the mutation run."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import httpx
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from payments import services, tasks
from payments.fiscal import NoopFiscalizationProvider, get_fiscal_provider
from payments.models import Payment
from tests.factories import make_user


class StatusCheckTests(TestCase):
    def setUp(self):
        user = make_user()
        self.now = timezone.now()
        self.orders = [Payment.objects.create(user=user, order_id=f'o-{n}', amount=Decimal(1), currency='UAH') for n in range(2)]
        Payment.objects.update(updated_at=self.now - services.STATUS_CHECK_AFTER - timedelta(minutes=1))
        self.provider = MagicMock()
        self.enterContext(patch('payments.services.get_payment_provider', return_value=self.provider))

    def test_no_more_orders_after_the_time_is_up(self):
        limit = services.STATUS_CHECK_SECONDS
        self.provider.fetch_status.return_value = {}
        for clock, asked in (([0, limit, limit], 2), ([0, limit, limit + 1], 1), ([0, limit + 1, 0], 0)):
            Payment.objects.update(updated_at=self.now - services.STATUS_CHECK_AFTER - timedelta(minutes=1))
            with self.subTest(clock=clock), patch('payments.services.time.monotonic', side_effect=clock), \
                    patch('payments.services._settle', return_value=False):
                self.assertEqual(services.check_pending_payments()['checked'], asked)

    def test_a_refusal_or_no_connection_stops_the_run_and_a_bad_order_does_not(self):
        for error, asked in ((services.StatusRequestRefused('x'), 1), (httpx.ConnectError('x'), 1), (ValueError('x'), 2)):
            Payment.objects.update(updated_at=self.now - services.STATUS_CHECK_AFTER - timedelta(minutes=1))
            self.provider.fetch_status.reset_mock()
            self.provider.fetch_status.side_effect = error
            with self.subTest(error=type(error).__name__), self.assertLogs('payments', 'WARNING'):
                services.check_pending_payments()
                self.assertEqual(self.provider.fetch_status.call_count, asked)

    def test_an_unknown_order_is_closed_after_its_term(self):
        order = self.orders[0]
        edge = order.created_at + services.UNPAID_AFTER
        for shift, closed in ((0, False), (1, True)):
            with self.subTest(shift=shift), patch('payments.services.timezone.now', return_value=edge + timedelta(microseconds=shift)):
                self.assertIs(services._settle(self.provider, order.pk, {'err_code': 'payment_not_found'}), closed)


class CallbackTests(TestCase):
    @override_settings(PAYMENTS_ENABLED=True)
    def test_both_parts_are_needed_and_no_csrf_token(self):
        provider = MagicMock()
        provider.is_configured.return_value = True
        client = APIClient(enforce_csrf_checks=True)
        with patch('payments.views.get_payment_provider', return_value=provider):
            for body in ({'data': 'x'}, {'signature': 'x'}, {}):
                with self.subTest(body=body):
                    self.assertEqual(client.post('/api/v1/payments/liqpay/callback/', body).status_code, 400)
        provider.verify_callback.assert_not_called()


class OwnerListTests(SimpleTestCase):
    def test_long_list_is_cut(self):
        limit = tasks.REMINDER_MAX_ORDERS
        for extra, tail in ((-1, ''), (0, ''), (3, '… і ще 3')):
            with self.subTest(extra=extra):
                text = tasks._order_list([f'o{n}' for n in range(limit + extra)])
                self.assertEqual(text.count('\no'), min(limit, limit + extra))
                self.assertEqual(text.rpartition('\n')[2] if '…' in text else '', tail)

    def test_receipts_are_off_or_unknown(self):
        for mode in ('off', '', None, 'other'):
            with self.subTest(mode=mode), override_settings(FISCAL_MODE=mode):
                self.assertIsInstance(get_fiscal_provider(), NoopFiscalizationProvider)
