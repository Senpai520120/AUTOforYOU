"""Task 4.9: GET /api/v1/payments/mine/ - own payment history."""
from decimal import Decimal

from django.test import override_settings
from rest_framework import status
from rest_framework.test import APIClient

from local_listings.models import LocalListing, PromotionTariff
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_local_listing, make_user

from .models import Payment

URL = '/api/v1/payments/mine/'
FORBIDDEN_FIELDS = {'liqpay_raw', 'liqpay_payment_id', 'liqpay_status', 'user', 'email'}


def pay(user, order_id, **kw):
    kw.setdefault('amount', Decimal('79.00'))
    kw.setdefault('currency', 'UAH')
    return Payment.objects.create(user=user, order_id=order_id, **kw)


@override_settings(PAYMENTS_ENABLED=True)
class PaymentHistoryTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user()
        self.other = make_user()
        self.client = auth_client(self.user)

    def test_anonymous_is_401(self):
        self.assertEqual(APIClient().get(URL).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_only_own_payments_newest_first(self):
        first = pay(self.user, 'own-1')
        second = pay(self.user, 'own-2')
        pay(self.other, 'foreign-1')
        resp = self.client.get(URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual([row['order_id'] for row in resp.json()['results']], [second.order_id, first.order_id])
        self.assertNotIn('foreign-1', resp.content.decode())

    def test_row_has_labels_and_whitelisted_fields_only(self):
        listing = make_local_listing(self.user, make='Mazda', model='CX-5', year=2019)
        tariff, _ = PromotionTariff.objects.update_or_create(
            code='top_7', defaults={'name': 'ТОП на 7 днів', 'type': 'top', 'price': '79.00'})
        pay(self.user, 'row-1', local_listing=listing, tariff=tariff, status=Payment.Status.COMPLETED,
            purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE, description='Просування',
            liqpay_payment_id='LP-SECRET', liqpay_status='success', liqpay_raw={'sender_card_mask2': 'RAW-SECRET'})
        resp = self.client.get(URL)
        row = resp.json()['results'][0]
        self.assertEqual(set(row), {
            'order_id', 'created_at', 'purpose', 'purpose_label', 'description', 'amount', 'currency',
            'status', 'status_label', 'can_repeat', 'tariff', 'local_listing_id', 'local_listing_title',
        })
        self.assertFalse(FORBIDDEN_FIELDS & set(row))
        self.assertEqual(row['status_label'], 'Оплачено')
        self.assertEqual(row['purpose_label'], 'Просування оголошення')
        self.assertEqual(row['tariff'], 'ТОП на 7 днів')
        self.assertEqual(row['local_listing_id'], listing.pk)
        self.assertEqual(row['local_listing_title'], 'Mazda CX-5 2019')
        body = resp.content.decode()
        for secret in ('LP-SECRET', 'RAW-SECRET', self.user.email):
            self.assertNotIn(secret, body)

    def test_status_labels(self):
        for index, (code, label) in enumerate((
            ('pending', 'Очікує оплати'), ('failed', 'Відхилено'), ('completed', 'Оплачено'), ('reversed', 'Повернено'),
        )):
            pay(self.user, f'st-{index}', status=code)
        labels = {row['status']: row['status_label'] for row in self.client.get(URL).json()['results']}
        self.assertEqual(labels, {
            'pending': 'Очікує оплати', 'failed': 'Відхилено', 'completed': 'Оплачено', 'reversed': 'Повернено',
        })

    def test_deleted_listing_gives_nulls_not_500(self):
        hard = make_local_listing(self.user)
        soft = make_local_listing(self.user)
        pay(self.user, 'hard-1', local_listing=hard)
        pay(self.user, 'soft-1', local_listing=soft)
        hard.delete()
        LocalListing.objects.filter(pk=soft.pk).update(status=LocalListing.Status.DELETED)
        resp = self.client.get(URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        rows = resp.json()['results']
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertIsNone(row['local_listing_id'], row['order_id'])
            self.assertIsNone(row['local_listing_title'], row['order_id'])

    def test_pagination(self):
        for index in range(25):
            pay(self.user, f'pg-{index}')
        data = self.client.get(URL).json()
        self.assertEqual((data['count'], len(data['results'])), (25, 20))
        self.assertEqual(len(self.client.get(URL, {'page': 2}).json()['results']), 5)

    def test_query_count_does_not_grow_with_rows(self):
        listing = make_local_listing(self.user)
        tariff = PromotionTariff.objects.create(code='t-history', name='T', type='top', price='1.00')
        pay(self.user, 'q-0', local_listing=listing, tariff=tariff)
        self.client.get(URL)  # warm up (session/auth caches)
        with self.assertNumQueries(3):  # user lookup, count, rows
            self.client.get(URL)
        for index in range(1, 20):
            pay(self.user, f'q-{index}', local_listing=make_local_listing(self.user), tariff=tariff)
        with self.assertNumQueries(3):
            self.client.get(URL)

    @override_settings(PAYMENTS_ENABLED=False)
    def test_disabled_flag_gives_404_not_status_route(self):
        pay(self.user, 'mine')
        self.assertEqual(self.client.get(URL).status_code, status.HTTP_404_NOT_FOUND)

    def test_route_is_not_taken_by_order_id(self):
        # a payment whose order_id is "mine" must not change what the list returns
        pay(self.user, 'mine')
        resp = self.client.get(URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('results', resp.json())
