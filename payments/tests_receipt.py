"""ROADMAP 9.14: confirmation of one's own completed payment."""
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_local_listing, make_user

from .models import Payment
from .tests_history import FORBIDDEN_FIELDS, pay


def _url(order_id):
    return f'/api/v1/payments/{order_id}/receipt/'


@override_settings(PAYMENTS_ENABLED=True)
class PaymentReceiptTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user()
        listing = make_local_listing(cls.user, make='Mazda', model='CX-5', year=2019)
        cls.payment = pay(cls.user, 'done-1', status=Payment.Status.COMPLETED, applied_at=timezone.now(),
                          local_listing=listing, purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE,
                          liqpay_raw={'sender_card_mask2': 'RAW-SECRET'})

    def test_owner_gets_number_dates_service_sum_and_ad_only(self):
        response = auth_client(self.user).get(_url('done-1'))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(
            (data['order_id'], data['amount'], data['currency'], data['status'], data['local_listing_title']),
            ('done-1', '79.00', 'UAH', 'completed', 'Mazda CX-5 2019'))
        self.assertEqual(data['purpose_label'], 'Просування оголошення')
        self.assertIsNotNone(data['created_at'])
        self.assertIsNotNone(data['paid_at'])
        self.assertEqual(FORBIDDEN_FIELDS & set(data), set())
        self.assertNotIn('RAW-SECRET', response.content.decode())

    def test_guest_gets_401(self):
        self.assertEqual(APIClient().get(_url('done-1')).status_code, 401)

    def test_stranger_gets_404(self):
        self.assertEqual(auth_client(make_user()).get(_url('done-1')).status_code, 404)

    def test_a_payment_that_is_not_completed_has_no_confirmation(self):
        client = auth_client(self.user)
        for status in (Payment.Status.PENDING, Payment.Status.FAILED, Payment.Status.REVERSED):
            with self.subTest(status=status):
                pay(self.user, f'other-{status}', status=status)
                self.assertEqual(client.get(_url(f'other-{status}')).status_code, 404)

    @override_settings(PAYMENTS_ENABLED=False)
    def test_payments_switched_off_is_404(self):
        self.assertEqual(auth_client(self.user).get(_url('done-1')).status_code, 404)
