"""Task 4.1a: effect rollback on `reversed`, status/config endpoints, tariff price confirmation, fiscal hook."""
import importlib
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.apps import apps
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from audit.models import AuditAction, AuditLog
from local_listings.models import LocalListing, PromotionTariff
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_admin_role,
    make_broker,
    make_listing,
    make_local_listing,
    make_moderator,
    make_staff,
    make_user,
    make_vehicle,
)

from .fiscal import FiscalizationProvider, NoopFiscalizationProvider, get_fiscal_provider
from .models import Payment
from .services import (
    PricesNotConfirmed,
    apply_payment_effect,
    ensure_tariff_payable,
    revert_payment_effect,
    unconfirmed_tariffs,
)
from .tests_liqpay_security import CALLBACK, KEYS, PRIV, make_payment, make_tariff, signed

PROMOTE = '/api/v1/local/listings/{}/promote/'


def _complete(payment):
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.COMPLETED)
    payment.refresh_from_db()


@override_settings(**KEYS)
class RevertEffectTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.listing = make_local_listing(self.owner)
        self.anon = APIClient()

    def _paid(self, tariff, order_id):
        payment = make_payment(self.owner, self.listing, tariff, order_id)
        _complete(payment)
        self.assertTrue(apply_payment_effect(payment))
        return payment

    def _reverse(self, payment):
        return self.anon.post(CALLBACK, signed(payment, 'reversed'), format='json')

    def test_top_reverted_once_not_before_now(self):
        tariff = make_tariff('rv-top', 'top', '10.00', 7)
        before = timezone.now()
        payment = self._paid(tariff, 'rv-1')
        self.assertEqual(self._reverse(payment).status_code, status.HTTP_200_OK)
        self.listing.refresh_from_db()
        # promoted_until was now+7d; minus 7d lands on ~now and never earlier than the moment of the revert
        self.assertGreaterEqual(self.listing.promoted_until, before)
        self.assertLess(self.listing.promoted_until, before + timedelta(minutes=1))
        payment.refresh_from_db()
        reverted_at = payment.reverted_at
        self.assertIsNotNone(reverted_at)
        self.assertEqual(payment.status, Payment.Status.REVERSED)
        self._reverse(payment)
        payment.refresh_from_db()
        self.assertEqual(payment.reverted_at, reverted_at)

    def test_bump_not_restored_if_bumped_again_later(self):
        tariff = make_tariff('rv-bump3', 'bump', '10.00', 0)
        payment = self._paid(tariff, 'rv-12')
        later = timezone.now() + timedelta(hours=1)
        LocalListing.objects.filter(pk=self.listing.pk).update(bumped_at=later)
        revert_payment_effect(payment)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.bumped_at, later)

    def test_partial_refund_still_reverts_but_is_flagged(self):
        tariff = make_tariff('rv-top7', 'top', '10.00', 7)
        payment = self._paid(tariff, 'rv-13')
        with self.assertLogs('payments.services', level='WARNING'):
            resp = self.anon.post(CALLBACK, signed(payment, 'reversed', refund_amount='3.00'), format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        payment.refresh_from_db()
        self.assertEqual(payment.liqpay_raw['afy_note'], 'partial_refund')
        self.assertIsNotNone(payment.reverted_at)

    def test_full_refund_has_no_partial_note(self):
        tariff = make_tariff('rv-top8', 'top', '10.00', 7)
        payment = self._paid(tariff, 'rv-14')
        self._reverse(payment)
        payment.refresh_from_db()
        self.assertNotIn('afy_note', payment.liqpay_raw)

    def test_top_never_rolled_back_before_now(self):
        tariff = make_tariff('rv-top6', 'top', '10.00', 30)
        payment = self._paid(tariff, 'rv-11')
        soon = timezone.now() + timedelta(days=2)  # promotion left shorter than the paid 30 days
        LocalListing.objects.filter(pk=self.listing.pk).update(promoted_until=soon)
        revert_payment_effect(payment)
        self.listing.refresh_from_db()
        self.assertGreater(self.listing.promoted_until, timezone.now() - timedelta(minutes=1))

    def test_top_stacked_payments_revert_only_own_days(self):
        tariff = make_tariff('rv-top2', 'top', '10.00', 7)
        first = self._paid(tariff, 'rv-s1')
        self._paid(tariff, 'rv-s2')
        self.listing.refresh_from_db()
        stacked = self.listing.promoted_until
        self._reverse(first)
        self.listing.refresh_from_db()
        self.assertAlmostEqual(stacked - self.listing.promoted_until, timedelta(days=7), delta=timedelta(minutes=1))

    def test_second_revert_call_changes_nothing(self):
        tariff = make_tariff('rv-top3', 'top', '10.00', 30)
        payment = self._paid(tariff, 'rv-2')
        self.assertTrue(revert_payment_effect(payment))
        self.listing.refresh_from_db()
        value = self.listing.promoted_until
        self.assertFalse(revert_payment_effect(payment))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.promoted_until, value)

    def test_not_applied_payment_is_not_reverted(self):
        tariff = make_tariff('rv-top4', 'top', '10.00', 7)
        payment = make_payment(self.owner, self.listing, tariff, 'rv-3')
        _complete(payment)
        self.assertFalse(revert_payment_effect(payment))
        payment.refresh_from_db()
        self.assertIsNone(payment.reverted_at)

    def test_renew_in_past_expires_active_listing(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(expires_at=timezone.now() + timedelta(days=1))
        tariff = make_tariff('rv-renew', 'renew', '10.00', 30)
        payment = self._paid(tariff, 'rv-4')
        self.listing.refresh_from_db()
        self.assertGreater(self.listing.expires_at, timezone.now() + timedelta(days=30))
        self.assertTrue(revert_payment_effect(payment))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.ACTIVE)  # 1 day left: still in the future
        # a second refund-like situation: expiry falls into the past
        LocalListing.objects.filter(pk=self.listing.pk).update(expires_at=timezone.now() + timedelta(days=10))
        other = self._paid(tariff, 'rv-5')
        LocalListing.objects.filter(pk=self.listing.pk).update(expires_at=timezone.now() + timedelta(days=5))
        self.assertTrue(revert_payment_effect(other))
        self.listing.refresh_from_db()
        self.assertLess(self.listing.expires_at, timezone.now())
        self.assertEqual(self.listing.status, LocalListing.Status.EXPIRED)

    def test_bump_restored_from_snapshot(self):
        old = timezone.now() - timedelta(days=3)
        LocalListing.objects.filter(pk=self.listing.pk).update(bumped_at=old)
        tariff = make_tariff('rv-bump', 'bump', '10.00', 0)
        payment = self._paid(tariff, 'rv-6')
        self.listing.refresh_from_db()
        self.assertGreater(self.listing.bumped_at, old)
        self.assertTrue(revert_payment_effect(payment))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.bumped_at, old)

    def test_bump_without_previous_value_restored_to_none(self):
        tariff = make_tariff('rv-bump2', 'bump', '10.00', 0)
        payment = self._paid(tariff, 'rv-7')
        revert_payment_effect(payment)
        self.listing.refresh_from_db()
        self.assertIsNone(self.listing.bumped_at)

    def test_legacy_unlock_restored_from_snapshot_via_callback(self):
        legacy = make_listing(make_vehicle(), self.owner, status='in_transit')
        payment = Payment.objects.create(
            user=self.owner, listing=legacy, order_id='rv-8', amount=Decimal('5.00'), currency='UAH',
            purpose=Payment.Purpose.LISTING_UNLOCK)
        self.anon.post(CALLBACK, signed(payment), format='json')
        legacy.refresh_from_db()
        self.assertEqual(legacy.status, 'in_stock')
        self._reverse(payment)
        legacy.refresh_from_db()
        self.assertEqual(legacy.status, 'in_transit')
        payment.refresh_from_db()
        self.assertIsNotNone(payment.reverted_at)

    def test_legacy_unlock_sold_after_payment_not_reopened(self):
        legacy = make_listing(make_vehicle(), self.owner, status='in_transit')
        payment = Payment.objects.create(
            user=self.owner, listing=legacy, order_id='rv-9', amount=Decimal('5.00'), currency='UAH',
            purpose=Payment.Purpose.LISTING_UNLOCK)
        self.anon.post(CALLBACK, signed(payment), format='json')
        legacy.status = 'sold'
        legacy.save(update_fields=['status'])
        self._reverse(payment)
        legacy.refresh_from_db()
        self.assertEqual(legacy.status, 'sold')

    def test_success_failure_success_applies_once(self):
        tariff = make_tariff('rv-top5', 'top', '10.00', 7)
        payment = make_payment(self.owner, self.listing, tariff, 'rv-10')
        for step in ('success', 'failure', 'success'):
            self.anon.post(CALLBACK, signed(payment, step), format='json')
        self.listing.refresh_from_db()
        self.assertLess(self.listing.promoted_until - timezone.now(), timedelta(days=7))
        payment.refresh_from_db()
        self.assertEqual(payment.effect_snapshot, {'promoted_until': None})


@override_settings(**KEYS)
class StatusAndConfigEndpointTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.tariff = make_tariff('st-top', 'top', '10.00', 7)
        self.listing = make_local_listing(self.owner)
        self.payment = make_payment(self.owner, self.listing, self.tariff, 'st-1')
        self.url = '/api/v1/payments/st-1/'

    def test_anonymous_401(self):
        self.assertEqual(APIClient().get(self.url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_foreign_404(self):
        self.assertEqual(auth_client(make_user()).get(self.url).status_code, status.HTTP_404_NOT_FOUND)

    def test_unknown_404(self):
        self.assertEqual(auth_client(self.owner).get('/api/v1/payments/nope/').status_code, status.HTTP_404_NOT_FOUND)

    def test_owner_200_with_fields(self):
        resp = auth_client(self.owner).get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json(), {
            'status': 'pending', 'purpose': 'local_listing_promote', 'amount': '10.00', 'currency': 'UAH',
            'tariff': 'st-top', 'local_listing_id': self.listing.pk, 'applied': False})

    def test_applied_true_after_effect(self):
        APIClient().post(CALLBACK, signed(self.payment), format='json')
        self.assertTrue(auth_client(self.owner).get(self.url).json()['applied'])

    @override_settings(PAYMENTS_ENABLED=False)
    def test_payments_disabled_404(self):
        self.assertEqual(auth_client(self.owner).get(self.url).status_code, status.HTTP_404_NOT_FOUND)

    def test_config_route_is_not_captured_by_order_id(self):
        self.assertEqual(reverse('payments-config'), '/api/v1/payments/config/')
        resp = APIClient().get('/api/v1/payments/config/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json(), {'enabled': True, 'configured': True, 'sandbox': False})

    @override_settings(LIQPAY_PUBLIC_KEY='', LIQPAY_PRIVATE_KEY='', LIQPAY_SANDBOX=True)
    def test_config_unconfigured_has_no_secrets(self):
        resp = APIClient().get('/api/v1/payments/config/')
        self.assertEqual(resp.json(), {'enabled': True, 'configured': False, 'sandbox': True})

    def test_config_never_contains_key_values(self):
        body = APIClient().get('/api/v1/payments/config/').content.decode()
        self.assertNotIn(PRIV, body)

    @override_settings(PAYMENTS_ENABLED=False)
    def test_config_disabled_by_flag(self):
        self.assertFalse(APIClient().get('/api/v1/payments/config/').json()['enabled'])


class PaymentsDefaultOffTests(TestCase):
    """Production default (PAYMENTS_ENABLED=false): creation and status closed with 404, config says disabled."""

    @override_settings(**{**KEYS, 'PAYMENTS_ENABLED': False})
    def test_promote_and_status_404_no_payment(self):
        owner = make_user()
        listing = make_local_listing(owner)
        tariff = make_tariff('off-top', 'top', '10.00', 7)
        client = auth_client(owner)
        resp = client.post(PROMOTE.format(listing.pk), {'tariff': tariff.code}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(Payment.objects.exists())
        self.assertEqual(client.get('/api/v1/payments/anything/').status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(client.get('/api/v1/payments/config/').json()['enabled'])


@override_settings(**KEYS)
class TariffConfirmationTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.listing = make_local_listing(self.owner)
        self.tariff = make_tariff('cf-top', 'top', '10.00', 5)  # not 7: the seeded top_7 owns that service
        PromotionTariff.objects.filter(pk=self.tariff.pk).update(is_confirmed=False)
        self.tariff.refresh_from_db()

    def promote(self):
        return auth_client(self.owner).post(PROMOTE.format(self.listing.pk), {'tariff': 'cf-top'}, format='json')

    def test_live_unconfirmed_503_no_payment(self):
        resp = self.promote()
        self.assertEqual(resp.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(resp.json(), {'detail': 'Ціни ще не підтверджено'})
        self.assertFalse(Payment.objects.exists())

    @override_settings(LIQPAY_SANDBOX=True, LIQPAY_PUBLIC_KEY='sandbox_test-only-public-key')
    def test_sandbox_unconfirmed_201(self):
        self.assertEqual(self.promote().status_code, status.HTTP_201_CREATED)

    @override_settings(LIQPAY_MODE='real', LIQPAY_SANDBOX=True)
    def test_real_mode_beats_sandbox_flag_503_no_payment(self):
        resp = self.promote()
        self.assertEqual(resp.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(resp.json(), {'detail': 'Ціни ще не підтверджено'})
        self.assertFalse(Payment.objects.exists())
        self.assertFalse(APIClient().get('/api/v1/payments/config/').json()['sandbox'])

    def test_live_confirmed_201(self):
        PromotionTariff.objects.filter(pk=self.tariff.pk).update(is_confirmed=True)
        self.assertEqual(self.promote().status_code, status.HTTP_201_CREATED)

    def test_ensure_tariff_payable(self):
        with self.assertRaises(PricesNotConfirmed):
            ensure_tariff_payable(self.tariff)
        with override_settings(LIQPAY_SANDBOX=True):
            ensure_tariff_payable(self.tariff)
        self.tariff.is_confirmed = True
        ensure_tariff_payable(self.tariff)

    def test_order_made_unconfirmed_effect_not_applied_and_not_reapplied(self):
        with override_settings(LIQPAY_SANDBOX=True, LIQPAY_PUBLIC_KEY='sandbox_test-only-public-key'):
            self.assertEqual(self.promote().status_code, status.HTTP_201_CREATED)
        payment = Payment.objects.get()
        # confirmed only after the order was made: the order stays as it was bought
        PromotionTariff.objects.filter(pk=self.tariff.pk).update(is_confirmed=True)
        anon = APIClient()
        with self.assertLogs('payments.services', level='WARNING') as logs:
            anon.post(CALLBACK, signed(payment), format='json')
        self.assertNotIn(self.owner.email, ' '.join(logs.output))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.COMPLETED)
        self.assertIsNone(payment.applied_at)
        self.assertEqual(payment.liqpay_raw['afy_note'], 'prices_not_confirmed')
        self.listing.refresh_from_db()
        self.assertIsNone(self.listing.promoted_until)
        anon.post(CALLBACK, signed(payment), format='json')  # repeat callback
        self.listing.refresh_from_db()
        self.assertIsNone(self.listing.promoted_until)

    def test_tariffs_endpoint_is_demo(self):
        confirmed = make_tariff('cf-ok', 'bump', '5.00', 0)
        self.assertTrue(confirmed.is_confirmed)
        rows = {row['code']: row['is_demo'] for row in APIClient().get('/api/v1/local/tariffs/').json()}
        self.assertTrue(rows['cf-top'])
        self.assertFalse(rows['cf-ok'])

    def test_unconfirmed_tariffs_lists_exactly_active_unconfirmed(self):
        make_tariff('cf-confirmed', 'bump', '5.00', 0)
        inactive = make_tariff('cf-inactive', 'bump', '6.00', 0)
        PromotionTariff.objects.filter(pk=inactive.pk).update(is_confirmed=False, active=False)
        before = PromotionTariff.objects.filter(active=True, is_confirmed=False).count()
        result = unconfirmed_tariffs()
        self.assertIn('cf-top', result)
        self.assertNotIn('cf-confirmed', result)
        self.assertNotIn('cf-inactive', result)
        self.assertEqual(len(result), before)
        self.assertEqual(AuditLog.objects.count(), 0)


@override_settings(**KEYS)
class TariffAdminTests(CleanCacheTestCase):
    URL = '/admin/local_listings/promotiontariff/'

    def setUp(self):
        super().setUp()
        self.tariff = make_tariff('ad-top', 'top', '10.00', 5)  # not 7: the seeded top_7 owns that service
        PromotionTariff.objects.filter(pk=self.tariff.pk).update(is_confirmed=False)

    def _login(self, user):
        client = APIClient()
        client.force_login(user)
        return client

    def test_action_confirms_and_writes_audit(self):
        admin = make_admin_role()
        resp = self._login(admin).post(
            self.URL, {'action': 'confirm_prices', '_selected_action': [self.tariff.pk]}, follow=True)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertContains(resp, 'Підтверджено цін: 1.')
        self.tariff.refresh_from_db()
        self.assertTrue(self.tariff.is_confirmed)
        entry = AuditLog.objects.get(action=AuditAction.SETTINGS_CHANGE)
        self.assertEqual(entry.actor_id_snapshot, admin.pk)
        self.assertEqual(entry.before['is_confirmed'], False)
        self.assertEqual(entry.after['is_confirmed'], True)
        self.assertEqual(entry.target_repr, f'promotiontariff#{self.tariff.pk}')

    def test_action_skips_already_confirmed(self):
        PromotionTariff.objects.filter(pk=self.tariff.pk).update(is_confirmed=True)
        self._login(make_staff(superuser=True)).post(
            self.URL, {'action': 'confirm_prices', '_selected_action': [self.tariff.pk]}, follow=True)
        self.assertFalse(AuditLog.objects.exists())

    def test_list_editable_change_is_audited(self):
        admin = make_staff(superuser=True)
        data = {
            'form-TOTAL_FORMS': '1', 'form-INITIAL_FORMS': '1', 'form-MIN_NUM_FORMS': '0', 'form-MAX_NUM_FORMS': '1000',
            'form-0-id': self.tariff.pk, 'form-0-price': '12.00', 'form-0-active': 'on', 'form-0-is_confirmed': 'on',
            '_save': 'Save',
        }
        self._login(admin).post(self.URL, data, follow=True)
        self.tariff.refresh_from_db()
        self.assertTrue(self.tariff.is_confirmed)
        self.assertEqual(self.tariff.price, Decimal('12.00'))
        entry = AuditLog.objects.get(action=AuditAction.SETTINGS_CHANGE)
        self.assertEqual(entry.before['price'], '10.00')
        self.assertEqual(entry.after['price'], '12.00')

    def test_list_refuses_to_enable_paid_renewal_or_empty_top(self):
        client = self._login(make_staff(superuser=True))
        PromotionTariff.objects.exclude(pk=self.tariff.pk).delete()
        for fields, message in (({'type': 'renew', 'active': False}, 'Продовження безкоштовне'),
                                ({'type': 'top', 'active': False, 'duration_days': 0}, 'хоча б один день')):
            with self.subTest(**fields):
                PromotionTariff.objects.filter(pk=self.tariff.pk).update(**fields)
                resp = client.post(self.URL, {
                    'form-TOTAL_FORMS': '1', 'form-INITIAL_FORMS': '1', 'form-0-id': self.tariff.pk,
                    'form-0-price': '10.00', 'form-0-active': 'on', '_save': 'Save'})
                self.assertContains(resp, message)
                self.tariff.refresh_from_db()
                self.assertFalse(self.tariff.active)

    def test_broker_and_moderator_403_on_change_form(self):
        for user in (make_broker(), make_moderator()):
            resp = self._login(user).get(f'{self.URL}{self.tariff.pk}/change/')
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_moderator_with_explicit_change_permission_still_403(self):
        from django.contrib.auth.models import Permission

        moderator = make_moderator()
        moderator.user_permissions.add(Permission.objects.get(codename='change_promotiontariff'))
        moderator = type(moderator).objects.get(pk=moderator.pk)  # drop the permission cache
        self.assertTrue(moderator.has_perm('local_listings.change_promotiontariff'))
        resp = self._login(moderator).get(f'{self.URL}{self.tariff.pk}/change/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_price_change_resets_confirmation(self):
        PromotionTariff.objects.filter(pk=self.tariff.pk).update(is_confirmed=True)
        data = {
            'form-TOTAL_FORMS': '1', 'form-INITIAL_FORMS': '1', 'form-MIN_NUM_FORMS': '0', 'form-MAX_NUM_FORMS': '1000',
            'form-0-id': self.tariff.pk, 'form-0-price': '15.00', 'form-0-active': 'on', 'form-0-is_confirmed': 'on',
            '_save': 'Save',
        }
        self._login(make_staff(superuser=True)).post(self.URL, data, follow=True)
        self.tariff.refresh_from_db()
        self.assertEqual(self.tariff.price, Decimal('15.00'))
        self.assertFalse(self.tariff.is_confirmed)
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.SETTINGS_CHANGE).exists())

    def test_every_change_of_the_terms_resets_confirmation_and_is_audited(self):
        client = self._login(make_staff(superuser=True))
        PromotionTariff.objects.exclude(pk=self.tariff.pk).delete()
        original = {'code': 'ad-top', 'name': 'ad-top', 'type': 'top', 'price': '10.00', 'currency': 'UAH',
                    'duration_days': '5', 'active': 'on', 'is_confirmed': 'on', 'valid_from': '2020-01-01'}
        PromotionTariff.objects.filter(pk=self.tariff.pk).update(valid_from='2020-01-01')
        for field, value in (('price', '11.00'), ('currency', 'USD'), ('type', 'bump'), ('duration_days', '6')):
            with self.subTest(field=field):
                PromotionTariff.objects.filter(pk=self.tariff.pk).update(
                    type='top', price=Decimal('10.00'), currency='UAH', duration_days=5, is_confirmed=True)
                logged = AuditLog.objects.count()
                resp = client.post(f'{self.URL}{self.tariff.pk}/change/', {**original, field: value})
                self.assertEqual(resp.status_code, status.HTTP_302_FOUND)
                self.tariff.refresh_from_db()
                self.assertFalse(self.tariff.is_confirmed)
                self.assertEqual(AuditLog.objects.count(), logged + 1)
                entry = AuditLog.objects.latest('pk')
                self.assertEqual((str(entry.before[field]), str(entry.after[field])), (original[field], value))

    def test_saving_without_a_change_of_the_terms_keeps_confirmation(self):
        PromotionTariff.objects.filter(pk=self.tariff.pk).update(is_confirmed=True, valid_from='2020-01-01')
        resp = self._login(make_staff(superuser=True)).post(f'{self.URL}{self.tariff.pk}/change/', {
            'code': 'ad-top', 'name': 'renamed', 'type': 'top', 'price': '10.00', 'currency': 'UAH',
            'duration_days': '5', 'active': 'on', 'is_confirmed': 'on', 'valid_from': '2020-01-01'})
        self.assertEqual(resp.status_code, status.HTTP_302_FOUND)
        self.tariff.refresh_from_db()
        self.assertEqual((self.tariff.name, self.tariff.is_confirmed), ('renamed', True))

    def test_delete_is_forbidden_even_for_superuser(self):
        admin = self._login(make_staff(superuser=True))
        resp = admin.post(f'{self.URL}{self.tariff.pk}/delete/', {'post': 'yes'})
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(PromotionTariff.objects.filter(pk=self.tariff.pk).exists())

    def test_broker_cannot_post_the_action(self):
        resp = self._login(make_broker()).post(
            self.URL, {'action': 'confirm_prices', '_selected_action': [self.tariff.pk]})
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.tariff.refresh_from_db()
        self.assertFalse(self.tariff.is_confirmed)


class TariffDefaultsMigrationTests(TestCase):
    def setUp(self):
        self.mod = importlib.import_module('local_listings.migrations.0023_tariff_defaults_business_plan')
        self.apps = apps
        PromotionTariff.objects.all().delete()

    def _set(self, code, price):
        return PromotionTariff.objects.create(code=code, name=code, type='top', price=Decimal(price), currency='UAH')

    def test_old_seed_prices_are_replaced_and_flag_untouched(self):
        for code, old in (('bump_once', '29.00'), ('top_7', '99.00'), ('top_30', '299.00')):
            self._set(code, old)
        self.mod.apply_defaults(self.apps, None)
        got = {t.code: (t.price, t.is_confirmed, t.active, t.duration_days) for t in PromotionTariff.objects.all()}
        self.assertEqual(got['bump_once'][0], Decimal('25.00'))
        self.assertEqual(got['top_7'][0], Decimal('79.00'))
        self.assertEqual(got['top_30'][0], Decimal('199.00'))
        self.assertTrue(all(row[1] is False and row[2] is True and row[3] == 30 for row in got.values()))

    def test_owner_edited_price_is_kept(self):
        self._set('top_7', '120.00')
        self.mod.apply_defaults(self.apps, None)
        self.assertEqual(PromotionTariff.objects.get(code='top_7').price, Decimal('120.00'))

    def test_reverse_restores_only_untouched_defaults(self):
        self._set('top_7', '79.00')
        self._set('top_30', '250.00')
        self.mod.restore_defaults(self.apps, None)
        self.assertEqual(PromotionTariff.objects.get(code='top_7').price, Decimal('99.00'))
        self.assertEqual(PromotionTariff.objects.get(code='top_30').price, Decimal('250.00'))

    def test_renew_price_not_touched(self):
        PromotionTariff.objects.create(code='renew_30', name='r', type='renew', price=Decimal('49.00'), currency='UAH')
        self.mod.apply_defaults(self.apps, None)
        self.assertEqual(PromotionTariff.objects.get(code='renew_30').price, Decimal('49.00'))


@override_settings(**KEYS)
class FiscalHookTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.listing = make_local_listing(self.owner)
        self.payment = make_payment(self.owner, self.listing, make_tariff('fi-top', 'top', '10.00', 7), 'fi-1')

    def test_default_mode_is_noop(self):
        self.assertIsInstance(get_fiscal_provider(), NoopFiscalizationProvider)
        self.assertIsNone(get_fiscal_provider().on_payment_applied(self.payment))

    def test_interface_is_abstract(self):
        with self.assertRaises(NotImplementedError):
            FiscalizationProvider().on_payment_applied(self.payment)

    def test_called_once_after_effect(self):
        provider = mock.Mock()
        with mock.patch('payments.services.get_fiscal_provider', return_value=provider):
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                for _ in range(3):
                    APIClient().post(CALLBACK, signed(self.payment), format='json')
        self.assertEqual(len(callbacks), 1)
        provider.on_payment_applied.assert_called_once()
        self.assertEqual(provider.on_payment_applied.call_args.args[0].pk, self.payment.pk)

    def test_not_called_when_effect_not_applied(self):
        provider = mock.Mock()
        PromotionTariff.objects.filter(code='fi-top').update(is_confirmed=False)
        with mock.patch('payments.services.get_fiscal_provider', return_value=provider):
            with self.captureOnCommitCallbacks(execute=True):
                APIClient().post(CALLBACK, signed(self.payment), format='json')
        provider.on_payment_applied.assert_not_called()

    def test_provider_failure_does_not_undo_effect(self):
        provider = mock.Mock()
        provider.on_payment_applied.side_effect = RuntimeError('boom')
        with mock.patch('payments.services.get_fiscal_provider', return_value=provider):
            with self.assertLogs('payments.services', level='ERROR'), self.captureOnCommitCallbacks(execute=True):
                APIClient().post(CALLBACK, signed(self.payment), format='json')
        self.payment.refresh_from_db()
        self.assertIsNotNone(self.payment.applied_at)
