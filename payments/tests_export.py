"""9.33: CSV export of payments from the admin."""
import csv
import io
from datetime import datetime
from decimal import Decimal

from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from audit.models import AuditAction, AuditLog
from tests.factories import make_staff, make_user

from .models import Payment

URL = '/admin/payments/payment/export/'
LIST_URL = '/admin/payments/payment/'
PERIOD = {'start': '2030-06-01', 'end': '2030-06-30'}


def _exporter():
    user = make_staff()
    user.user_permissions.add(*Permission.objects.filter(codename__in=['export_payment', 'view_payment']))
    return user


def _payment(order_id, created_at, user=None, **kw):
    defaults = dict(amount=Decimal('10.50'), currency='UAH')
    defaults.update(kw)
    payment = Payment.objects.create(order_id=order_id, user=user, **defaults)
    Payment.objects.filter(pk=payment.pk).update(created_at=timezone.make_aware(datetime.fromisoformat(created_at)))
    return payment


class PaymentExportTests(TestCase):
    def setUp(self):
        self.staff = _exporter()
        self.client.force_login(self.staff)

    def download(self, **period):
        response = self.client.post(URL, period or PERIOD)
        return b''.join(response.streaming_content)

    def rows(self, **period):
        return list(csv.reader(io.StringIO(self.download(**period).decode('utf-8-sig'))))

    def order_ids(self):
        return [row[0] for row in self.rows()[1:]]

    def test_row_holds_only_order_user_id_and_money(self):
        buyer = make_user()
        _payment('o-1', '2030-06-15 12:30:00', user=buyer, description='Toyota Camry', liqpay_raw={'phone': '1'},
                 purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE)
        self.assertEqual(self.rows(), [
            ['order_id', 'created_at', 'user_id', 'purpose', 'tariff_code', 'status', 'amount', 'currency'],
            ['o-1', '2030-06-15 12:30:00+03:00', str(buyer.pk), 'local_listing_promote', '', 'pending', '10.50', 'UAH'],
        ])

    def test_file_starts_with_utf8_bom_and_is_streamed(self):
        response = self.client.post(URL, PERIOD)
        self.assertTrue(response.streaming)
        self.assertEqual(b''.join(response.streaming_content)[:3], b'\xef\xbb\xbf')

    def test_both_days_of_the_period_are_included(self):
        _payment('before', '2030-05-31 23:59:59')
        _payment('first', '2030-06-01 00:00:00')
        _payment('last', '2030-06-30 23:59:59')
        _payment('after', '2030-07-01 00:00:00')
        self.assertEqual(self.order_ids(), ['first', 'last'])

    def test_formula_in_a_cell_is_neutralised(self):
        _payment('=HYPERLINK("x")', '2030-06-15 12:00:00')
        self.assertEqual(self.order_ids(), ['\'=HYPERLINK("x")'])

    def test_download_is_audited(self):
        _payment('o-1', '2030-06-15 12:00:00')
        self.download()
        entry = AuditLog.objects.get(action=AuditAction.PAYMENTS_EXPORT)
        self.assertEqual(entry.actor_id_snapshot, self.staff.pk)
        self.assertEqual(entry.after, {'start': '2030-06-01', 'end': '2030-06-30', 'rows': 1})

    def test_reversed_period_is_refused_without_a_file(self):
        response = self.client.post(URL, {'start': '2030-06-30', 'end': '2030-06-01'})
        self.assertContains(response, 'Початок періоду пізніше за кінець.')
        self.assertEqual(AuditLog.objects.count(), 0)

    def assertRefused(self, start, end, text):
        response = self.client.post(URL, {'start': start, 'end': end})
        self.assertContains(response, text)
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_period_of_366_days_is_accepted(self):
        response = self.client.post(URL, {'start': '2032-01-01', 'end': '2032-12-31'})  # a leap year
        self.assertTrue(response.streaming)

    def test_period_of_367_days_is_refused(self):
        self.assertRefused('2032-01-01', '2033-01-01', 'Період не довший за 366 днів.')

    def test_far_years_are_refused_instead_of_failing(self):
        for start, end in (('9999-12-01', '9999-12-31'), ('0001-01-01', '0001-01-31')):
            with self.subTest(start=start):
                self.assertRefused(start, end, 'Роки періоду: від 2000 до 2100.')

    def test_opening_the_form_exports_nothing(self):
        response = self.client.get(URL)
        self.assertContains(response, 'Завантажити CSV')
        self.assertNotContains(response, 'errorlist')
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_list_links_to_the_export(self):
        self.assertContains(self.client.get(LIST_URL), reverse('admin:payments_payment_export'))


class PaymentExportAccessTests(TestCase):
    def test_guest_is_sent_to_the_admin_login(self):
        response = self.client.post(URL, PERIOD)
        self.assertRedirects(response, f'/admin/login/?next={URL}', fetch_redirect_response=False)
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_staff_who_only_views_payments_gets_403_and_no_link(self):
        user = make_staff()
        user.user_permissions.add(Permission.objects.get(codename='view_payment'))
        self.client.force_login(user)
        self.assertEqual(self.client.post(URL, PERIOD).status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotContains(self.client.get(LIST_URL), reverse('admin:payments_payment_export'))
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_user_with_the_permission_but_not_staff_is_sent_to_login(self):
        user = make_user()
        user.user_permissions.add(Permission.objects.get(codename='export_payment'))
        self.client.force_login(user)
        self.assertEqual(self.client.post(URL, PERIOD).status_code, status.HTTP_302_FOUND)
        self.assertEqual(AuditLog.objects.count(), 0)
