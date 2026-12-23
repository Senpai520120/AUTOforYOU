"""9.16: validity period of promotion tariffs."""
import importlib
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from audit.models import AuditAction, AuditLog
from local_listings.admin import PromotionTariffAdmin
from local_listings.models import PromotionTariff, TariffPeriodClash
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_local_listing, make_staff, make_user

from .models import Payment
from .services import apply_payment_effect, revert_payment_effect, unconfirmed_tariffs
from .tests_liqpay_security import CALLBACK, KEYS, signed

PROMOTE = '/api/v1/local/listings/{}/promote/'
PRICE_LIST = '/api/v1/local/tariffs/'
ADMIN = '/admin/local_listings/promotiontariff/'
CLASH = 'Період перетинається'

DAY = date(2030, 6, 15)


def _tariff(code, valid_from=DAY, valid_to=None, **kw):
    defaults = dict(name=code, type='top', price=Decimal('10.00'), currency='UAH', duration_days=7)
    defaults.update(kw)
    return PromotionTariff.objects.create(code=code, valid_from=valid_from, valid_to=valid_to, **defaults)


def _clean_errors(tariff):
    """Messages of `clean()`, empty when the tariff is accepted."""
    try:
        tariff.clean()
    except ValidationError as exc:
        return exc.messages
    return []


class OnSaleDateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        PromotionTariff.objects.all().delete()

    def on_sale(self, day=DAY):
        return list(PromotionTariff.objects.on_sale(day).values_list('code', flat=True))

    def test_first_day_is_included(self):
        _tariff('starts-today', valid_from=DAY)
        self.assertEqual(self.on_sale(), ['starts-today'])

    def test_day_before_start_is_excluded(self):
        _tariff('starts-tomorrow', valid_from=DAY + timedelta(days=1))
        self.assertEqual(self.on_sale(), [])

    def test_last_day_is_included(self):
        _tariff('ends-today', valid_from=DAY - timedelta(days=5), valid_to=DAY)
        self.assertEqual(self.on_sale(), ['ends-today'])

    def test_day_after_end_is_excluded(self):
        _tariff('ended', valid_from=DAY - timedelta(days=5), valid_to=DAY - timedelta(days=1))
        self.assertEqual(self.on_sale(), [])

    def test_switched_off_tariff_is_excluded(self):
        _tariff('off', active=False)
        self.assertEqual(self.on_sale(), [])


class PeriodOverlapTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        PromotionTariff.objects.all().delete()
        cls.current = _tariff('current', valid_from=DAY, valid_to=DAY + timedelta(days=10))

    def new(self, valid_from, valid_to=None, **kw):
        defaults = dict(code='new', name='new', type='top', duration_days=7, price=Decimal('12.00'))
        defaults.update(kw)
        return PromotionTariff(valid_from=valid_from, valid_to=valid_to, **defaults)

    def assertClash(self, tariff):
        messages = _clean_errors(tariff)
        self.assertEqual(len(messages), 1)
        self.assertIn(CLASH, messages[0])

    def test_sharing_the_last_day_clashes(self):
        self.assertClash(self.new(DAY + timedelta(days=10)))

    def test_sharing_the_first_day_clashes(self):
        self.assertClash(self.new(DAY - timedelta(days=5), DAY))

    def test_next_day_after_the_end_is_free(self):
        self.assertEqual(_clean_errors(self.new(DAY + timedelta(days=11))), [])

    def test_period_ending_the_day_before_is_free(self):
        self.assertEqual(_clean_errors(self.new(DAY - timedelta(days=5), DAY - timedelta(days=1))), [])

    def test_top_of_another_length_is_another_service(self):
        self.assertEqual(_clean_errors(self.new(DAY, duration_days=30)), [])

    def test_bump_is_one_service_whatever_the_days(self):
        _tariff('bump-a', type='bump', duration_days=0)
        self.assertClash(self.new(DAY, type='bump', duration_days=30))

    def test_switched_off_new_tariff_does_not_clash(self):
        self.assertEqual(_clean_errors(self.new(DAY, active=False)), [])

    def test_switched_off_old_tariff_does_not_clash(self):
        PromotionTariff.objects.filter(pk=self.current.pk).update(active=False)
        self.assertEqual(_clean_errors(self.new(DAY)), [])

    def test_saved_tariff_does_not_clash_with_itself(self):
        self.assertEqual(_clean_errors(self.current), [])

    def test_end_before_start_is_refused(self):
        messages = _clean_errors(self.new(DAY, DAY - timedelta(days=1), duration_days=30))
        self.assertEqual(messages, ['Дата «по» не може бути раніше дати «з».'])

    def test_end_before_start_is_refused_by_the_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            _tariff('broken', valid_to=DAY - timedelta(days=1), duration_days=30)


@override_settings(**KEYS)
class CheckoutByDateTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        PromotionTariff.objects.all().delete()
        self.today = timezone.localdate()
        self.owner = make_user()
        self.listing = make_local_listing(self.owner)
        self.client = auth_client(self.owner)

    def buy(self, code='top-now'):
        return self.client.post(PROMOTE.format(self.listing.pk), {'tariff': code}, format='json')

    def test_price_list_shows_only_tariffs_valid_today(self):
        yesterday = self.today - timedelta(days=1)
        _tariff('old', valid_from=yesterday - timedelta(days=5), valid_to=yesterday)
        _tariff('top-now', valid_from=self.today)
        _tariff('future', valid_from=self.today + timedelta(days=1), duration_days=30)
        codes = [row['code'] for row in self.client.get(PRICE_LIST).json()]
        self.assertEqual(codes, ['top-now'])

    def test_expired_tariff_cannot_be_bought(self):
        _tariff('top-now', valid_from=self.today - timedelta(days=5), valid_to=self.today - timedelta(days=1))
        self.assertEqual(self.buy().status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(Payment.objects.count(), 0)

    def test_future_tariff_cannot_be_bought(self):
        _tariff('top-now', valid_from=self.today + timedelta(days=1))
        self.assertEqual(self.buy().status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(Payment.objects.count(), 0)

    def test_order_keeps_its_price_after_the_tariff_changes_and_expires(self):
        tariff = _tariff('top-now', valid_from=self.today, price=Decimal('10.00'), is_confirmed=True)
        self.assertEqual(self.buy().status_code, status.HTTP_201_CREATED)
        PromotionTariff.objects.filter(pk=tariff.pk).update(
            price=Decimal('99.00'), valid_from=self.today - timedelta(days=5), valid_to=self.today - timedelta(days=1))
        payment = Payment.objects.get()
        Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.COMPLETED)
        self.assertTrue(apply_payment_effect(payment))
        payment.refresh_from_db()
        self.assertEqual(payment.amount, Decimal('10.00'))

    def test_expired_unconfirmed_tariff_does_not_block_launch(self):
        _tariff('gone', valid_from=self.today - timedelta(days=5), valid_to=self.today - timedelta(days=1))
        _tariff('last-day', valid_from=self.today - timedelta(days=5), valid_to=self.today, duration_days=30)
        self.assertEqual(unconfirmed_tariffs(), ['last-day'])


@override_settings(**KEYS)
class FrozenTermsTests(CleanCacheTestCase):
    """The order keeps the type and the days it was paid for."""

    def setUp(self):
        super().setUp()
        PromotionTariff.objects.all().delete()
        self.tariff = _tariff('top-now', valid_from=timezone.localdate(), duration_days=30, is_confirmed=True)
        self.owner = make_user()
        self.listing = make_local_listing(self.owner)
        self.client = auth_client(self.owner)

    def buy(self):
        response = self.client.post(PROMOTE.format(self.listing.pk), {'tariff': 'top-now'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return Payment.objects.latest('pk')

    def edit_tariff(self, **changes):
        PromotionTariff.objects.filter(pk=self.tariff.pk).update(**changes)

    def pay(self, payment):
        Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.COMPLETED)
        self.assertTrue(apply_payment_effect(payment))
        self.listing.refresh_from_db()

    def days_on_top(self):
        return round((self.listing.promoted_until - timezone.now()) / timedelta(days=1))

    def test_buyer_gets_the_days_and_the_type_paid_for(self):
        payment = self.buy()
        self.edit_tariff(type='bump', duration_days=7)
        self.pay(payment)
        self.assertEqual((self.days_on_top(), self.listing.bumped_at), (30, None))

    def test_refund_takes_back_the_days_that_were_given(self):
        payment = self.buy()
        self.pay(payment)
        self.listing.promoted_until += timedelta(days=30)  # another paid month on top
        self.listing.save(update_fields=['promoted_until'])
        self.edit_tariff(type='bump', duration_days=7)
        self.assertTrue(revert_payment_effect(payment))
        self.listing.refresh_from_db()
        self.assertEqual(self.days_on_top(), 30)

    def test_older_order_without_the_terms_follows_the_tariff(self):
        payment = self.buy()
        Payment.objects.filter(pk=payment.pk).update(tariff_type='', tariff_duration_days=None)
        self.edit_tariff(duration_days=7)
        self.pay(payment)
        self.assertEqual(self.days_on_top(), 7)

    def test_repeated_click_after_an_edit_makes_an_order_with_the_new_terms(self):
        first = self.buy()
        self.edit_tariff(duration_days=7)
        second = self.buy()
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual((first.tariff_duration_days, second.tariff_duration_days), (30, 7))


class FrozenTermsBackfillTests(TestCase):
    """Migration 0011: older payments get the terms of their tariff, never a confirmation."""

    def setUp(self):
        self.migration = importlib.import_module('payments.migrations.0011_backfill_frozen_tariff_terms')
        PromotionTariff.objects.all().delete()
        self.top = _tariff('top-30', duration_days=30, is_confirmed=True)
        self.bump = _tariff('bump', type='bump', duration_days=0)

    def payment(self, order_id, tariff, **terms):
        return Payment.objects.create(order_id=order_id, tariff=tariff, amount=Decimal('10.00'), **terms)

    def terms(self):
        return {row[0]: row[1:] for row in Payment.objects.values_list(
            'order_id', 'tariff_type', 'tariff_duration_days', 'tariff_confirmed')}

    def test_empty_terms_are_filled_in_batches_and_filled_ones_are_kept(self):
        for number in range(3):
            self.payment(f'old-{number}', self.top)
        self.payment('old-bump', self.bump)
        self.payment('frozen', self.top, tariff_type='bump', tariff_duration_days=7)
        self.payment('no-tariff', None)
        with patch.object(self.migration, 'BATCH_SIZE', 2):
            self.migration.backfill(apps, None)
        self.assertEqual(self.terms(), {
            'old-0': ('top', 30, None), 'old-1': ('top', 30, None), 'old-2': ('top', 30, None),
            'old-bump': ('bump', 0, None), 'frozen': ('bump', 7, None), 'no-tariff': ('', None, None),
        })


@override_settings(**KEYS)
class FrozenConfirmationTests(CleanCacheTestCase):
    """Live mode: the callback judges the price confirmation as it was when the order was made."""

    def setUp(self):
        super().setUp()
        PromotionTariff.objects.all().delete()
        self.tariff = _tariff('top-now', valid_from=timezone.localdate(), price=Decimal('10.00'), is_confirmed=True)
        owner = make_user()
        self.listing = make_local_listing(owner)
        response = auth_client(owner).post(PROMOTE.format(self.listing.pk), {'tariff': 'top-now'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.payment = Payment.objects.get()
        self.client.force_login(make_staff(superuser=True))

    def change_price_in_admin(self):
        self.client.post(ADMIN, {
            'form-TOTAL_FORMS': '1', 'form-INITIAL_FORMS': '1', 'form-0-id': self.tariff.pk,
            'form-0-price': '15.00', 'form-0-active': 'on', 'form-0-is_confirmed': 'on', '_save': 'Save'})
        self.tariff.refresh_from_db()
        self.assertEqual((self.tariff.price, self.tariff.is_confirmed), (Decimal('15.00'), False))

    def callback(self):
        response = APIClient().post(CALLBACK, signed(self.payment), format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.payment.refresh_from_db()
        self.listing.refresh_from_db()

    def test_price_edited_after_checkout_the_paid_order_still_works(self):
        self.change_price_in_admin()
        self.callback()
        self.assertIsNotNone(self.payment.applied_at)
        self.assertIsNotNone(self.listing.promoted_until)

    def test_older_order_without_the_frozen_value_follows_the_live_flag(self):
        Payment.objects.filter(pk=self.payment.pk).update(tariff_confirmed=None)
        self.change_price_in_admin()
        self.callback()
        self.assertIsNone(self.payment.applied_at)
        self.assertIsNone(self.listing.promoted_until)
        self.assertEqual(self.payment.liqpay_raw['afy_note'], 'prices_not_confirmed')


class TariffPeriodAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        PromotionTariff.objects.all().delete()
        cls.current = _tariff('current')

    def setUp(self):
        self.client.force_login(make_staff(superuser=True))

    def add(self, **over):
        data = {'code': 'second', 'name': 'second', 'type': 'top', 'price': '12.00', 'currency': 'UAH',
                'duration_days': '7', 'active': 'on', 'valid_from': '2030-06-15', 'valid_to': '', **over}
        return self.client.post(f'{ADMIN}add/', data, follow=True)

    def test_form_refuses_an_overlapping_period(self):
        self.assertContains(self.add(), CLASH)
        self.assertEqual(PromotionTariff.objects.count(), 1)

    def test_form_accepts_a_free_period(self):
        self.add(valid_from='2030-01-01', valid_to='2030-06-14')
        self.assertEqual(PromotionTariff.objects.count(), 2)

    def test_save_repeats_the_check_when_another_admin_saved_after_validation(self):
        # clean() passing and the row already being there is what the loser of two parallel saves sees.
        with patch.object(PromotionTariff, 'clean', lambda self: None):
            response = self.add()
        self.assertContains(response, CLASH)
        self.assertEqual(PromotionTariff.objects.count(), 1)

    def test_list_save_repeats_the_check_too(self):
        off = _tariff('off', active=False)
        data = {'form-TOTAL_FORMS': '1', 'form-INITIAL_FORMS': '1', 'form-0-id': off.pk, 'form-0-price': '10.00',
                'form-0-active': 'on', '_save': 'Save'}
        with patch.object(PromotionTariff, 'clean', lambda self: None):
            response = self.client.post(ADMIN, data, follow=True)
        self.assertContains(response, CLASH)
        off.refresh_from_db()
        self.assertFalse(off.active)

    def test_list_save_with_a_late_clash_keeps_the_earlier_row_unchanged_too(self):
        off = _tariff('off', active=False)
        data = {'form-TOTAL_FORMS': '2', 'form-INITIAL_FORMS': '2', '_save': 'Save',
                'form-0-id': self.current.pk, 'form-0-price': '15.00', 'form-0-active': 'on',
                'form-1-id': off.pk, 'form-1-price': '11.00', 'form-1-active': 'on'}
        with patch.object(PromotionTariff, 'clean', lambda self: None):
            response = self.client.post(ADMIN, data, follow=True)
        self.assertContains(response, CLASH)
        self.current.refresh_from_db()
        off.refresh_from_db()
        self.assertEqual((self.current.price, off.price, off.active), (Decimal('10.00'), Decimal('10.00'), False))
        self.assertFalse(AuditLog.objects.exists())

    def test_creating_a_tariff_is_audited(self):
        self.add(valid_from='2030-01-01', valid_to='2030-06-14')
        entry = AuditLog.objects.get(action=AuditAction.SETTINGS_CHANGE)
        self.assertEqual(entry.target_id, str(PromotionTariff.objects.get(code='second').pk))
        self.assertEqual(
            (entry.reason, entry.before, entry.after['code'], entry.after['price'], entry.after['valid_to']),
            ('promotion tariff created', None, 'second', '12.00', '2030-06-14'))

    def test_validation_error_on_opening_a_page_is_not_turned_into_a_redirect(self):
        with patch.object(PromotionTariffAdmin, 'get_queryset', side_effect=TariffPeriodClash('broken')), \
                self.assertRaisesMessage(ValidationError, 'broken'):
            self.client.get(ADMIN)

    def test_other_validation_errors_of_a_save_are_not_swallowed(self):
        with patch.object(PromotionTariff, 'lock_and_check_period', side_effect=ValidationError('broken')), \
                self.assertRaisesMessage(ValidationError, 'broken'):
            self.add(valid_from='2030-01-01', valid_to='2030-06-14')

    def test_changing_the_period_is_audited(self):
        self.client.post(f'{ADMIN}{self.current.pk}/change/', {
            'code': 'current', 'name': 'current', 'type': 'top', 'price': '10.00', 'currency': 'UAH',
            'duration_days': '7', 'active': 'on', 'valid_from': '2030-06-15', 'valid_to': '2030-07-01',
            'initial-valid_from': '2030-06-15'})
        entry = AuditLog.objects.get(action=AuditAction.SETTINGS_CHANGE)
        self.assertEqual((entry.before['valid_to'], entry.after['valid_to']), (None, '2030-07-01'))
