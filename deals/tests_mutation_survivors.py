"""deals/services.py: tests against cosmic-ray survivors (scripts/mutation.sh deals).

- transactions: an error after a write rolls back the deal/listing/review (without @transaction.atomic - there
  is none);
- participant checks - by id equality, not by order (a user with a smaller pk);
- the cancellation notification goes to the other party; rating rounding; the badge threshold is inclusive.
"""
from unittest.mock import patch

from django.contrib.messages import get_messages
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from local_listings.models import LocalListing
from messaging.models import Conversation
from tests.factories import auth_client, make_local_listing, make_staff, make_user

from .models import CancelReason, Deal, Review
from .services import (
    cancel_deal,
    cancel_deal_by_admin,
    cancel_open_deals,
    confirm_deal,
    create_review,
    propose_deal,
    seller_rating,
)


class _DealBase(TestCase):
    def setUp(self):
        # The creation order sets the pk: the "stranger" and the "buyer" are smaller than the seller.
        self.stranger = make_user()
        self.buyer = make_user()
        self.seller = make_user()
        self.listing = make_local_listing(self.seller)
        Conversation.objects.create(local_listing=self.listing, initiator=self.buyer)

    def _deal(self, status=Deal.Status.PROPOSED):
        return Deal.objects.create(listing=self.listing, seller=self.seller, buyer=self.buyer, status=status)


class ParticipantChecksTests(_DealBase):
    def test_non_owner_with_lower_pk_cannot_propose(self):
        with self.assertRaisesMessage(ValueError, 'Тільки власник оголошення'):
            propose_deal(self.listing, self.stranger, self.buyer.pk)

    def test_buyer_with_lower_pk_than_owner_can_get_deal(self):
        deal = propose_deal(self.listing, self.seller, self.buyer.pk)
        self.assertEqual(deal.buyer_id, self.buyer.pk)

    def test_lower_pk_stranger_cannot_confirm(self):
        buyer2 = make_user()  # buyer with a larger pk, stranger with a smaller one
        Conversation.objects.create(local_listing=self.listing, initiator=buyer2)
        deal = Deal.objects.create(listing=self.listing, seller=self.seller, buyer=buyer2)
        with self.assertRaisesMessage(ValueError, 'Тільки покупець може підтвердити'):
            confirm_deal(deal, self.stranger)

    def test_lower_pk_stranger_cannot_review(self):
        buyer2 = make_user()
        deal = Deal.objects.create(listing=self.listing, seller=self.seller, buyer=buyer2,
                                   status=Deal.Status.CONFIRMED)
        with self.assertRaisesMessage(ValueError, 'Залишити відгук може тільки покупець'):
            create_review(deal, self.stranger, 5)

    def test_higher_pk_stranger_cannot_confirm_or_review(self):
        late = make_user()  # pk larger than the buyer's
        with self.assertRaisesMessage(ValueError, 'Тільки покупець може підтвердити'):
            confirm_deal(self._deal(), late)
        deal = Deal.objects.create(listing=make_local_listing(self.seller), seller=self.seller, buyer=self.buyer,
                                   status=Deal.Status.CONFIRMED)
        with self.assertRaisesMessage(ValueError, 'Залишити відгук може тільки покупець'):
            create_review(deal, late, 5)

    @patch('deals.services._notify')
    def test_lower_pk_seller_cancels_buyer_notified(self, notify):
        # A seller with a pk smaller than the buyer's: "who cancelled" is decided by equality, not by id order.
        listing = make_local_listing(self.stranger)
        deal = Deal.objects.create(listing=listing, seller=self.stranger, buyer=self.buyer)
        cancel_deal(deal, self.stranger)
        self.assertEqual(notify.call_args.args[:2], (self.buyer.pk, 'deal_cancelled'))

    def test_no_review_for_cancelled_deal(self):
        deal = self._deal(Deal.Status.CANCELLED)
        with self.assertRaisesMessage(ValueError, 'тільки після підтвердженої угоди'):
            create_review(deal, self.buyer, 5)


@patch('deals.services._notify', side_effect=RuntimeError('notify down'))
class AtomicRollbackTests(_DealBase):
    """An error of the notification at the end of the service rolls back everything it had already written."""

    def test_propose_rolls_back(self, _notify):
        with self.assertRaisesMessage(RuntimeError, 'notify down'):
            propose_deal(self.listing, self.seller, self.buyer.pk)
        self.assertFalse(Deal.objects.exists())

    def test_confirm_rolls_back_deal_and_listing(self, _notify):
        deal = self._deal()
        with self.assertRaisesMessage(RuntimeError, 'notify down'):
            confirm_deal(deal, self.buyer)
        deal.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(deal.status, Deal.Status.PROPOSED)
        self.assertEqual(self.listing.status, LocalListing.Status.ACTIVE)

    def test_cancel_rolls_back(self, _notify):
        deal = self._deal()
        with self.assertRaisesMessage(RuntimeError, 'notify down'):
            cancel_deal(deal, self.buyer)
        deal.refresh_from_db()
        self.assertEqual(deal.status, Deal.Status.PROPOSED)

    def test_review_rolls_back(self, _notify):
        deal = self._deal(Deal.Status.CONFIRMED)
        with self.assertRaisesMessage(RuntimeError, 'notify down'):
            create_review(deal, self.buyer, 5)
        self.assertFalse(Review.objects.exists())


class CancelNotifiesOtherSideTests(_DealBase):
    @patch('deals.services._notify')
    def test_buyer_cancels_seller_notified(self, notify):
        cancel_deal(self._deal(), self.buyer)
        notify.assert_called_once()
        self.assertEqual(notify.call_args.args[:2], (self.seller.pk, 'deal_cancelled'))

    @patch('deals.services._notify')
    def test_seller_cancels_buyer_notified(self, notify):
        cancel_deal(self._deal(), self.seller)
        self.assertEqual(notify.call_args.args[:2], (self.buyer.pk, 'deal_cancelled'))


class SellerRatingTests(_DealBase):
    def _reviews(self, *ratings):
        for r in ratings:
            buyer = make_user()
            listing = make_local_listing(self.seller)
            deal = Deal.objects.create(listing=listing, seller=self.seller, buyer=buyer,
                                       status=Deal.Status.CONFIRMED)
            Review.objects.create(deal=deal, author=buyer, target=self.seller, rating=r)

    def test_avg_rating_rounded_to_one_decimal(self):
        self._reviews(5, 4, 4)  # 4.333...
        self.assertEqual(seller_rating(self.seller.pk)['avg_rating'], 4.3)

    @override_settings(SELLER_BADGE_THRESHOLD=2)
    def test_badge_from_threshold_inclusive_and_above(self):
        self._reviews(5, 5)
        self.assertIs(seller_rating(self.seller.pk)['has_badge'], True)
        self._reviews(5)  # 3 > 2: the badge stays
        info = seller_rating(self.seller.pk)
        self.assertEqual((info['confirmed_deal_count'], info['has_badge']), (3, True))

    def test_default_threshold_is_three(self):
        with self.settings():
            from django.conf import settings
            del settings.SELLER_BADGE_THRESHOLD
            self.assertEqual(seller_rating(self.seller.pk)['badge_threshold'], 3)


class ListingStatusRulesTests(_DealBase):
    Status = LocalListing.Status

    def _set(self, status, moderated=True):
        LocalListing.objects.filter(pk=self.listing.pk).update(
            status=status, moderated_at=timezone.now() if moderated else None)
        self.listing.refresh_from_db()

    def test_deal_only_for_an_available_listing(self):
        refused = [(s, True) for s in self.Status.values if s not in ('active', 'hidden', 'expired')]
        for status, moderated in [*refused, (self.Status.HIDDEN, False)]:
            with self.subTest(status=status, moderated=moderated):
                self._set(status, moderated)
                with self.assertRaisesMessage(ValueError, 'лише за активним або прихованим'):
                    propose_deal(self.listing, self.seller, self.buyer.pk)
                deal = self._deal()
                message = 'вже продано' if status == self.Status.SOLD else 'недоступне для продажу'
                with self.assertRaisesMessage(ValueError, message):
                    confirm_deal(deal, self.buyer)
                deal.delete()

    def test_hidden_after_moderation_can_be_sold(self):
        self._set(self.Status.HIDDEN)
        confirm_deal(propose_deal(self.listing, self.seller, self.buyer.pk), self.buyer)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, self.Status.SOLD)


class CancelRulesTests(_DealBase):
    def test_open_deals_cancelled_except_the_given_one(self):
        kept = self._deal()
        others = [Deal.objects.create(listing=self.listing, seller=self.seller, buyer=make_user()) for _ in range(2)]
        self.assertEqual(cancel_open_deals(self.listing, CancelReason.SOLD_TO_OTHER, exclude_deal_id=kept.pk), 2)
        self.assertEqual(set(Deal.objects.filter(status=Deal.Status.CANCELLED)), set(others))
        self.assertEqual(cancel_open_deals(self.listing, CancelReason.SOLD_ELSEWHERE), 1)
        self.assertEqual(cancel_open_deals(self.listing, CancelReason.SOLD_ELSEWHERE), 0)

    def test_final_deal_says_why_it_cannot_be_cancelled(self):
        for status, message in ((Deal.Status.CONFIRMED, 'Підтверджену угоду'), (Deal.Status.CANCELLED, 'вже скасовано')):
            with self.subTest(status=status):
                deal = self._deal(status)
                with self.assertRaisesMessage(ValueError, message):
                    cancel_deal(deal, self.buyer)
                deal.delete()

    def test_admin_cancel_reports_the_result(self):
        deal = self._deal()
        self.assertIs(cancel_deal_by_admin(deal), True)
        self.assertIs(cancel_deal_by_admin(deal), False)

    @patch('deals.services._notify', side_effect=RuntimeError('notify'))
    def test_admin_cancel_rolls_back(self, _notify):
        deal = self._deal()
        with self.assertRaisesMessage(RuntimeError, 'notify'):
            cancel_deal_by_admin(deal)
        deal.refresh_from_db()
        self.assertEqual(deal.status, Deal.Status.PROPOSED)

    def test_parallel_proposal_is_a_clear_refusal(self):
        with patch.object(Deal.objects, 'create', side_effect=IntegrityError), \
                self.assertRaisesMessage(ValueError, 'вже існує'):
            propose_deal(self.listing, self.seller, self.buyer.pk)


class AdminCancelReportTests(TestCase):
    def cancel(self, *deals):
        self.client.force_login(make_staff(superuser=True))
        response = self.client.post(reverse('admin:deals_deal_changelist'), {
            'action': 'cancel_deals', '_selected_action': [deal.pk for deal in deals]})
        return [str(message) for message in get_messages(response.wsgi_request)]

    def deal(self, status):
        seller = make_user()
        return Deal.objects.create(
            listing=make_local_listing(seller), seller=seller, buyer=make_user(), status=status)

    def test_cancelled_and_skipped_deals_are_counted_apart(self):
        report = self.cancel(
            self.deal(Deal.Status.PROPOSED), self.deal(Deal.Status.PROPOSED), self.deal(Deal.Status.CONFIRMED))
        self.assertEqual(report, ['Скасовано угод: 2.', 'Пропущено (підтверджені або вже скасовані): 1.'])

    def test_nothing_is_said_about_skipped_deals_when_there_are_none(self):
        self.assertEqual(self.cancel(self.deal(Deal.Status.PROPOSED)), ['Скасовано угод: 1.'])


class BuyerListTests(TestCase):
    def test_a_buyer_registered_before_the_owner_is_offered(self):
        buyer, owner = make_user(), make_user()
        listing = make_local_listing(owner)
        Conversation.objects.create(initiator=buyer, local_listing=listing)
        response = auth_client(owner).get(reverse('listing-buyers', args=[listing.pk]))
        self.assertEqual([row['id'] for row in response.data], [buyer.pk])
