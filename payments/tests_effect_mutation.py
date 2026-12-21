"""payments/services.py, payments/views.py: tests against cosmic-ray survivors (`scripts/mutation.sh payments|callback`).

What a paid effect must not touch: an ad that is not eligible, someone else's lot, the other fields of the ad when the
effect is rolled back. Every refusal answers False, and a failed rollback leaves no half-done data.
"""
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework import status

from local_listings.models import LocalListing
from tests.factories import make_listing, make_local_listing, make_user, make_vehicle

from .models import Payment
from .services import apply_payment_effect, revert_payment_effect, unlock_listing_for_payment
from .tests_liqpay_security import KEYS, _Base, make_tariff, signed

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=dt_timezone.utc)
DAY = timedelta(days=1)
AdStatus = LocalListing.Status
Purpose = Payment.Purpose


class _EffectBase(TestCase):
    def setUp(self):
        clock = patch('payments.services.timezone.now', return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        self.owner = make_user()
        self.ad = make_local_listing(self.owner)

    def _ad(self, **fields):
        LocalListing.objects.filter(pk=self.ad.pk).update(**fields)

    def _ad_values(self, *fields):
        return LocalListing.objects.values_list(*fields).get(pk=self.ad.pk)

    def _payment(self, type_='top', purpose=Purpose.LOCAL_LISTING_PROMOTE, **fields):
        tariff = make_tariff(f'eff-{type_}', type_, '10.00', 7)
        defaults = dict(user=self.owner, local_listing=self.ad, tariff=tariff, order_id=f'eff-{Payment.objects.count()}',
                        amount=tariff.price, currency='UAH', purpose=purpose, status=Payment.Status.COMPLETED)
        return Payment.objects.create(**{**defaults, **fields})


class ApplyEligibilityTests(_EffectBase):
    def test_expired_by_date_is_not_promoted_even_while_active(self):
        for expires in (NOW - DAY, NOW):  # the boundary counts as expired
            with self.subTest(expires=expires):
                self._ad(expires_at=expires, promoted_until=None)
                payment = self._payment()
                self.assertIs(apply_payment_effect(payment), False)
                self.assertEqual(self._ad_values('promoted_until'), (None,))
                self.assertIsNone(Payment.objects.get(pk=payment.pk).applied_at)

    def test_ad_without_expiry_is_promoted(self):
        self._ad(expires_at=None, promoted_until=None)
        self.assertIs(apply_payment_effect(self._payment()), True)
        self.assertEqual(self._ad_values('promoted_until'), (NOW + 7 * DAY,))

    def test_renew_resets_both_warnings(self):
        self._ad(expires_at=NOW + DAY, expiry_warned=True, expiry_final_warned=True)
        apply_payment_effect(self._payment('renew'))
        self.assertEqual(self._ad_values('expiry_warned', 'expiry_final_warned'), (False, False))

    def test_renew_does_not_publish_an_unmoderated_ad(self):
        self._ad(status=AdStatus.EXPIRED, moderated_at=None, expires_at=NOW - DAY)
        self.assertIs(apply_payment_effect(self._payment('renew')), True)
        self.assertEqual(self._ad_values('status', 'expires_at'), (AdStatus.EXPIRED, NOW + 7 * DAY))

    @override_settings(**KEYS)
    def test_unconfirmed_price_blocks_only_promotion_and_keeps_the_callback(self):
        promote = self._payment(liqpay_raw={'status': 'success'})
        promote.tariff.is_confirmed = False
        promote.tariff.save(update_fields=['is_confirmed'])
        self.assertIs(apply_payment_effect(promote), False)
        self.assertEqual(Payment.objects.get(pk=promote.pk).liqpay_raw,
                         {'status': 'success', 'afy_note': 'prices_not_confirmed'})
        for purpose in (Purpose.LISTING_UNLOCK, Purpose.OTHER):
            with self.subTest(purpose=purpose):
                other = self._payment(purpose=purpose, tariff=promote.tariff)
                self.assertIs(apply_payment_effect(other), True)


class UnlockListingTests(TestCase):
    def setUp(self):
        self.low, self.seller, self.high = make_user(), make_user(), make_user()

    def _payment(self, user, lot_status='in_transit', **fields):
        self.lot = make_listing(make_vehicle(), self.seller, status=lot_status)
        defaults = dict(user=user, listing=self.lot, order_id=f'unl-{Payment.objects.count()}', amount=Decimal('1'),
                        currency='UAH', purpose=Purpose.LISTING_UNLOCK, status=Payment.Status.COMPLETED)
        return Payment.objects.create(**{**defaults, **fields})

    def _assert_refused(self, payment, lot_status='in_transit'):
        self.assertIs(unlock_listing_for_payment(payment), False)
        self.assertFalse(payment.effect_snapshot)
        self.lot.refresh_from_db()
        self.assertEqual(self.lot.status, lot_status)

    def test_only_the_seller_unlocks_whatever_the_id_order(self):
        for payer in (self.low, self.high):
            with self.subTest(payer=payer.pk):
                self._assert_refused(self._payment(payer))

    def test_only_a_completed_payment_unlocks(self):
        for payment_status in (Payment.Status.PENDING, Payment.Status.FAILED, Payment.Status.REVERSED):
            with self.subTest(status=payment_status):
                self._assert_refused(self._payment(self.seller, status=payment_status))

    def test_only_a_lot_in_transit_is_unlocked(self):
        for lot_status in ('in_stock', 'sold'):
            with self.subTest(lot_status=lot_status):
                self._assert_refused(self._payment(self.seller, lot_status), lot_status)


class RevertEffectTests(_EffectBase):
    def _applied(self, *args, **fields):
        return self._payment(*args, applied_at=NOW - DAY, **fields)

    def _reverted(self, payment):
        self.assertIs(revert_payment_effect(payment), True)
        self.assertEqual(Payment.objects.get(pk=payment.pk).reverted_at, NOW)

    def test_each_tariff_rolls_back_only_its_own_field(self):
        start = dict(promoted_until=NOW + 30 * DAY, expires_at=NOW + 30 * DAY, bumped_at=NOW)
        shorter = NOW + 23 * DAY
        cases = {'top': {'promoted_until': shorter}, 'renew': {'expires_at': shorter},
                 'bump': {'bumped_at': NOW - 5 * DAY}}
        snapshot = {'bumped_at': (NOW - 5 * DAY).isoformat(), 'bumped_at_applied': NOW.isoformat()}
        for type_, change in cases.items():
            with self.subTest(type=type_):
                self._ad(**start)
                self._reverted(self._applied(type_, effect_snapshot=snapshot if type_ == 'bump' else {}))
                self.assertEqual(LocalListing.objects.values(*start).get(pk=self.ad.pk), {**start, **change})

    def test_missing_data_is_skipped_without_error(self):
        start = dict(promoted_until=None, expires_at=NOW + 30 * DAY, bumped_at=NOW)
        cases = {
            'top without promoted_until': dict(type_='top'),
            'bump without snapshot': dict(type_='bump'),
            'ad deleted': dict(type_='top', local_listing=None),
            'tariff deleted': dict(type_='top', tariff=None),
        }
        for name, kwargs in cases.items():
            with self.subTest(name):
                self._ad(**start)
                self._reverted(self._applied(kwargs.pop('type_'), **kwargs))
                self.assertEqual(LocalListing.objects.values(*start).get(pk=self.ad.pk), start)

    def test_renew_without_expiry_is_skipped(self):
        self._ad(expires_at=None)
        self._reverted(self._applied('renew'))
        self.assertEqual(self._ad_values('expires_at'), (None,))

    def test_other_purposes_do_not_touch_the_ad(self):
        self._ad(promoted_until=NOW + 30 * DAY)
        for purpose in (Purpose.LISTING_UNLOCK, Purpose.OTHER):
            with self.subTest(purpose=purpose):
                self._reverted(self._applied(purpose=purpose))
                self.assertEqual(self._ad_values('promoted_until'), (NOW + 30 * DAY,))

    def test_renew_expires_only_an_active_ad(self):
        cases = [(AdStatus.ACTIVE, 6, AdStatus.EXPIRED), (AdStatus.ACTIVE, 7, AdStatus.EXPIRED),  # 7 days: exactly now
                 (AdStatus.ACTIVE, 8, AdStatus.ACTIVE), (AdStatus.SOLD, 6, AdStatus.SOLD),
                 (AdStatus.HIDDEN, 6, AdStatus.HIDDEN)]
        for before, days_left, after in cases:
            with self.subTest(before=before, days_left=days_left):
                self._ad(status=before, expires_at=NOW + days_left * DAY)
                self._reverted(self._applied('renew'))
                self.assertEqual(self._ad_values('status'), (after,))

    def test_bump_is_kept_if_the_ad_was_bumped_at_another_time(self):
        snapshot = {'bumped_at': None, 'bumped_at_applied': NOW.isoformat()}
        for bumped in (NOW - DAY, NOW + DAY):
            with self.subTest(bumped=bumped):
                self._ad(bumped_at=bumped)
                self._reverted(self._applied('bump', effect_snapshot=snapshot))
                self.assertEqual(self._ad_values('bumped_at'), (bumped,))

    def test_lot_without_a_saved_status_is_left_alone(self):
        lot = make_listing(make_vehicle(), self.owner, status='in_stock')
        self._reverted(self._applied(purpose=Purpose.LISTING_UNLOCK, listing=lot))
        lot.refresh_from_db()
        self.assertEqual(lot.status, 'in_stock')

    def test_error_leaves_nothing_half_reverted(self):
        self._ad(promoted_until=NOW + 30 * DAY)
        payment = self._applied()
        with patch.object(Payment, 'save', side_effect=RuntimeError('boom')), \
                self.assertRaisesMessage(RuntimeError, 'boom'):
            revert_payment_effect(payment)
        self.assertEqual(self._ad_values('promoted_until'), (NOW + 30 * DAY,))


@override_settings(**KEYS)
class RefundAmountTests(_Base):
    def test_only_a_smaller_refund_is_marked_partial(self):
        for extra, partial in (('-0.01', True), ('0', False), ('0.01', False)):
            with self.subTest(extra=extra):
                Payment.objects.filter(pk=self.payment.pk).update(status=Payment.Status.COMPLETED)
                refund = str(self.payment.amount + Decimal(extra))
                response = self.post(signed(self.payment, status_='reversed', refund_amount=refund))
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.payment.refresh_from_db()
                self.assertEqual(self.payment.liqpay_raw.get('afy_note'), 'partial_refund' if partial else None)
