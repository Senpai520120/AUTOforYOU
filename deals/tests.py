import threading
from unittest import skipUnless

from django.db import IntegrityError, connection, connections, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from local_listings.models import LocalListing
from messaging.models import Conversation
from notifications.models import Notification
from tests.factories import (
    auth_client,
    make_admin_role,
    make_broker,
    make_local_listing,
    make_moderator,
    make_staff,
    make_user,
)

from .models import CancelReason, Deal, Review
from .services import (
    ALLOWED_TRANSITIONS,
    cancel_deal,
    confirm_deal,
    create_review,
    propose_deal,
    seller_rating,
)


def _make_conversation(listing, initiator):
    conv, _ = Conversation.objects.get_or_create(
        local_listing=listing,
        initiator=initiator,
    )
    return conv


class ProposeDealServiceTest(TestCase):

    def setUp(self):
        self.seller = make_user('seller@example.com')
        self.buyer = make_user('buyer@example.com')
        self.listing = make_local_listing(self.seller)
        _make_conversation(self.listing, self.buyer)

    def test_propose_deal_success(self):
        deal = propose_deal(self.listing, self.seller, self.buyer.pk)
        self.assertEqual(deal.status, Deal.Status.PROPOSED)
        self.assertEqual(deal.seller, self.seller)
        self.assertEqual(deal.buyer_id, self.buyer.pk)
        self.assertEqual(deal.listing, self.listing)

    def test_propose_deal_only_owner_can_propose(self):
        other = make_user('other@example.com')
        with self.assertRaisesMessage(ValueError, 'Тільки власник оголошення може запропонувати угоду.'):
            propose_deal(self.listing, other, self.buyer.pk)

    def test_propose_deal_no_self_deal(self):
        with self.assertRaisesMessage(ValueError, 'Продавець і покупець не можуть бути однією особою.'):
            propose_deal(self.listing, self.seller, self.seller.pk)

    def test_propose_deal_buyer_must_have_conversation(self):
        stranger = make_user('stranger@example.com')
        with self.assertRaisesMessage(ValueError, 'Покупець не писав по цьому оголошенню.'):
            propose_deal(self.listing, self.seller, stranger.pk)

    def test_propose_deal_no_duplicates(self):
        propose_deal(self.listing, self.seller, self.buyer.pk)
        with self.assertRaisesMessage(ValueError, 'Угода з цим покупцем вже існує'):
            propose_deal(self.listing, self.seller, self.buyer.pk)


class ConfirmDealServiceTest(TestCase):

    def setUp(self):
        self.seller = make_user('seller@example.com')
        self.buyer = make_user('buyer@example.com')
        self.listing = make_local_listing(self.seller)
        _make_conversation(self.listing, self.buyer)
        self.deal = propose_deal(self.listing, self.seller, self.buyer.pk)

    def test_buyer_can_confirm(self):
        deal = confirm_deal(self.deal, self.buyer)
        self.assertEqual(deal.status, Deal.Status.CONFIRMED)
        self.assertIsNotNone(deal.confirmed_at)

    def test_confirm_marks_listing_sold(self):
        confirm_deal(self.deal, self.buyer)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.SOLD)

    def test_seller_cannot_confirm(self):
        with self.assertRaises(ValueError):
            confirm_deal(self.deal, self.seller)

    def test_cannot_confirm_already_confirmed(self):
        confirm_deal(self.deal, self.buyer)
        with self.assertRaises(ValueError):
            confirm_deal(self.deal, self.buyer)


class CancelDealServiceTest(TestCase):

    def setUp(self):
        self.seller = make_user('seller@example.com')
        self.buyer = make_user('buyer@example.com')
        self.listing = make_local_listing(self.seller)
        _make_conversation(self.listing, self.buyer)
        self.deal = propose_deal(self.listing, self.seller, self.buyer.pk)

    def test_seller_can_cancel(self):
        deal = cancel_deal(self.deal, self.seller)
        self.assertEqual(deal.status, Deal.Status.CANCELLED)

    def test_buyer_can_cancel(self):
        deal = cancel_deal(self.deal, self.buyer)
        self.assertEqual(deal.status, Deal.Status.CANCELLED)

    def test_outsider_cannot_cancel(self):
        outsider = make_user('outsider@example.com')
        with self.assertRaises(ValueError):
            cancel_deal(self.deal, outsider)

    def test_cannot_cancel_confirmed_deal(self):
        confirm_deal(self.deal, self.buyer)
        self.deal.refresh_from_db()
        with self.assertRaises(ValueError):
            cancel_deal(self.deal, self.seller)


class CreateReviewServiceTest(TestCase):

    def setUp(self):
        self.seller = make_user('seller@example.com')
        self.buyer = make_user('buyer@example.com')
        self.listing = make_local_listing(self.seller)
        _make_conversation(self.listing, self.buyer)
        self.deal = propose_deal(self.listing, self.seller, self.buyer.pk)
        self.deal = confirm_deal(self.deal, self.buyer)

    def test_buyer_can_review(self):
        review = create_review(self.deal, self.buyer, 5, 'Great seller!')
        self.assertEqual(review.rating, 5)
        self.assertEqual(review.author, self.buyer)
        self.assertEqual(review.target, self.seller)
        self.assertEqual(review.deal, self.deal)

    def test_seller_cannot_review(self):
        with self.assertRaises(ValueError):
            create_review(self.deal, self.seller, 4)

    def test_cannot_review_non_confirmed_deal(self):
        seller2 = make_user('seller2@example.com')
        buyer2 = make_user('buyer2@example.com')
        listing2 = make_local_listing(seller2)
        _make_conversation(listing2, buyer2)
        deal2 = propose_deal(listing2, seller2, buyer2.pk)
        # deal2 is still PROPOSED
        with self.assertRaises(ValueError):
            create_review(deal2, buyer2, 3)

    def test_contacts_in_text_are_refused_at_creation(self):  # 10.32
        client = auth_client(self.buyer)
        for mode in ('soft', 'off'):  # the text is public and not moderated, so the mode does not matter
            with self.subTest(mode), self.settings(ANTISPAM_MODE=mode):
                response = client.post(
                    f'/api/v1/deals/{self.deal.pk}/review/', {'rating': 5, 'text': 'Дзвоніть 067 123 45 67'}, format='json')
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()['detail'], 'Текст містить контактні дані (телефон). Видаліть їх.')
        self.assertFalse(Review.objects.filter(deal=self.deal).exists())

    def test_cannot_review_twice(self):
        create_review(self.deal, self.buyer, 5)
        # Reload deal with review prefetched
        from deals.models import Deal as DealModel
        deal_fresh = DealModel.objects.prefetch_related('review').get(pk=self.deal.pk)
        with self.assertRaises(ValueError):
            create_review(deal_fresh, self.buyer, 4)

    def test_parallel_second_review_is_refused_not_a_server_error(self):
        stale = Deal.objects.get(pk=self.deal.pk)
        self.assertFalse(hasattr(stale, 'review'))  # read before the other request commits
        create_review(self.deal, self.buyer, 5)
        with self.assertRaisesMessage(ValueError, 'Відгук на цю угоду вже залишено.'):
            create_review(stale, self.buyer, 4)
        self.assertEqual(Review.objects.get(deal=self.deal).rating, 5)


class SellerRatingServiceTest(TestCase):

    def setUp(self):
        self.seller = make_user('seller@example.com')

    def _make_confirmed_deal_with_review(self, buyer_email, rating):
        buyer = make_user(buyer_email)
        listing = make_local_listing(self.seller)
        _make_conversation(listing, buyer)
        deal = propose_deal(listing, self.seller, buyer.pk)
        deal = confirm_deal(deal, buyer)
        create_review(deal, buyer, rating)
        return deal

    def test_no_deals_no_badge(self):
        result = seller_rating(self.seller.pk)
        self.assertEqual(result['confirmed_deal_count'], 0)
        self.assertEqual(result['review_count'], 0)
        self.assertIsNone(result['avg_rating'])
        self.assertFalse(result['has_badge'])

    def test_badge_at_threshold(self):
        for i in range(3):
            self._make_confirmed_deal_with_review(f'buyer{i}@example.com', 5)
        result = seller_rating(self.seller.pk)
        self.assertEqual(result['confirmed_deal_count'], 3)
        self.assertTrue(result['has_badge'])

    def test_no_badge_below_threshold(self):
        for i in range(2):
            self._make_confirmed_deal_with_review(f'buyer{i}@example.com', 4)
        result = seller_rating(self.seller.pk)
        self.assertEqual(result['confirmed_deal_count'], 2)
        self.assertFalse(result['has_badge'])

    def test_avg_rating_calculation(self):
        self._make_confirmed_deal_with_review('b1@example.com', 4)
        self._make_confirmed_deal_with_review('b2@example.com', 2)
        result = seller_rating(self.seller.pk)
        self.assertEqual(result['avg_rating'], 3.0)
        self.assertEqual(result['review_count'], 2)


class DealsAPITest(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.seller = make_user('seller@example.com')
        self.buyer = make_user('buyer@example.com')
        self.listing = make_local_listing(self.seller)
        _make_conversation(self.listing, self.buyer)

    def _auth(self, user):
        self.client = auth_client(user)

    def test_get_my_deals_empty(self):
        self._auth(self.seller)
        resp = self.client.get('/api/v1/deals/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, [])

    def test_get_my_deals_unauthenticated(self):
        resp = self.client.get('/api/v1/deals/')
        self.assertEqual(resp.status_code, 401)

    def test_propose_deal_via_api(self):
        self._auth(self.seller)
        resp = self.client.post('/api/v1/deals/', {
            'listing_id': self.listing.pk,
            'buyer_id': self.buyer.pk,
        })
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data['status'], 'proposed')

    def test_propose_deal_no_conversation_fails(self):
        self._auth(self.seller)
        stranger = make_user('stranger@example.com')
        resp = self.client.post('/api/v1/deals/', {
            'listing_id': self.listing.pk,
            'buyer_id': stranger.pk,
        })
        self.assertEqual(resp.status_code, 400)

    def test_confirm_deal_via_api(self):
        deal = propose_deal(self.listing, self.seller, self.buyer.pk)
        self._auth(self.buyer)
        resp = self.client.post(f'/api/v1/deals/{deal.pk}/confirm/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['status'], 'confirmed')

    def test_cancel_deal_via_api(self):
        deal = propose_deal(self.listing, self.seller, self.buyer.pk)
        self._auth(self.buyer)
        resp = self.client.post(f'/api/v1/deals/{deal.pk}/cancel/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data['status'], 'cancelled')

    def test_review_via_api(self):
        deal = propose_deal(self.listing, self.seller, self.buyer.pk)
        deal = confirm_deal(deal, self.buyer)
        self._auth(self.buyer)
        resp = self.client.post(f'/api/v1/deals/{deal.pk}/review/', {
            'rating': 5,
            'text': 'Excellent!',
        })
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data['rating'], 5)

    def test_seller_rating_api_public(self):
        resp = self.client.get(f'/api/v1/deals/seller-rating/{self.seller.pk}/')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('has_badge', resp.data)
        self.assertIn('avg_rating', resp.data)

    def test_seller_deals_visible_in_my_deals(self):
        propose_deal(self.listing, self.seller, self.buyer.pk)
        self._auth(self.seller)
        resp = self.client.get('/api/v1/deals/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 1)

    def test_buyer_deals_visible_in_my_deals(self):
        propose_deal(self.listing, self.seller, self.buyer.pk)
        self._auth(self.buyer)
        resp = self.client.get('/api/v1/deals/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 1)


class DealsOutsiderAPITest(TestCase):
    """23-D10 (13-S3): an outsider does not change or see someone else's deal (the common matrix -
tests/test_authz_matrix.py)."""

    def setUp(self):
        self.seller = make_user('d_seller@example.com')
        self.buyer = make_user('d_buyer@example.com')
        self.outsider = make_user('d_outsider@example.com')
        self.listing = make_local_listing(self.seller)
        _make_conversation(self.listing, self.buyer)
        self.deal = propose_deal(self.listing, self.seller, self.buyer.pk)
        self.client = auth_client(self.outsider)

    def test_outsider_confirm_404_deal_and_listing_unchanged(self):
        self.assertEqual(self.client.post(f'/api/v1/deals/{self.deal.pk}/confirm/').status_code, 404)
        self.deal.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(self.deal.status, Deal.Status.PROPOSED)
        self.assertEqual(self.listing.status, LocalListing.Status.ACTIVE)

    def test_outsider_cancel_404_deal_unchanged(self):
        self.assertEqual(self.client.post(f'/api/v1/deals/{self.deal.pk}/cancel/').status_code, 404)
        self.deal.refresh_from_db()
        self.assertEqual(self.deal.status, Deal.Status.PROPOSED)

    def test_outsider_review_404_no_review_created(self):
        confirm_deal(self.deal, self.buyer)
        resp = self.client.post(f'/api/v1/deals/{self.deal.pk}/review/', {'rating': 1, 'text': 'x'})
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(Review.objects.filter(deal=self.deal).exists())

    def test_outsider_does_not_see_deal_in_list(self):
        resp = self.client.get('/api/v1/deals/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, [])

    def test_unknown_deal_404_same_as_foreign(self):
        # A stranger's and a non-existent deal are indistinguishable: the pk cannot be discovered by enumeration.
        self.assertEqual(self.client.post('/api/v1/deals/999999/confirm/').status_code, 404)


class ListingBuyersAPITest(TestCase):
    """Task 1.9 (13-S1): buyers of a listing without personal data."""

    def setUp(self):
        self.owner = make_user('owner@example.com')
        self.buyer = make_user('leaky.buyer@example.com', first_name='Іван', last_name='Петренко')
        self.nameless = make_user('nameless.person@example.com')
        self.listing = make_local_listing(self.owner)
        _make_conversation(self.listing, self.buyer)
        _make_conversation(self.listing, self.nameless)
        self.url = f'/api/v1/deals/listing-buyers/{self.listing.pk}/'

    def test_anonymous_401(self):
        self.assertEqual(APIClient().get(self.url).status_code, 401)

    def test_stranger_404(self):
        self.assertEqual(auth_client(make_user()).get(self.url).status_code, 404)

    def test_buyer_404(self):
        self.assertEqual(auth_client(self.buyer).get(self.url).status_code, 404)

    def test_staff_without_admin_role_404(self):
        self.assertEqual(auth_client(make_staff()).get(self.url).status_code, 404)

    def test_broker_404(self):
        self.assertEqual(auth_client(make_broker()).get(self.url).status_code, 404)

    def test_moderator_404(self):
        self.assertEqual(auth_client(make_moderator()).get(self.url).status_code, 404)

    def test_admin_role_200(self):
        self.assertEqual(auth_client(make_admin_role()).get(self.url).status_code, 200)

    def test_owner_gets_only_buyers_without_pii(self):
        resp = auth_client(self.owner).get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            sorted(resp.json(), key=lambda b: b['id']),
            sorted([
                {'id': self.buyer.pk, 'display_name': 'Іван П.'},
                {'id': self.nameless.pk, 'display_name': 'Користувач'},
            ], key=lambda b: b['id']),
        )
        body = resp.content.decode()
        for leak in ('leaky.buyer', 'nameless.person', 'example.com', 'Петренко', 'owner@'):
            self.assertNotIn(leak, body)

    def test_unknown_listing_404(self):
        self.assertEqual(auth_client(self.owner).get('/api/v1/deals/listing-buyers/999999/').status_code, 404)


class DealsNoEmailLeakTest(TestCase):
    """Task 1.9 (06-S5): the counterparty's email is not disclosed in deals, reviews, notifications."""

    def setUp(self):
        self.seller = make_user('seller.secret@example.com')
        self.buyer = make_user('buyer.secret@example.com', first_name='Марія', last_name='Шевчук')
        self.listing = make_local_listing(self.seller)
        _make_conversation(self.listing, self.buyer)

    def _assert_clean(self, text):
        for leak in ('secret', 'example.com', 'Шевчук'):
            self.assertNotIn(leak, text)

    def test_deals_list_has_no_email(self):
        propose_deal(self.listing, self.seller, self.buyer.pk)
        for user in (self.seller, self.buyer):
            resp = auth_client(user).get('/api/v1/deals/')
            self.assertEqual(resp.status_code, 200)
            self._assert_clean(resp.content.decode())
            deal = resp.json()[0]
            self.assertEqual(set(deal['seller']), {'id', 'display_name'})
            self.assertEqual(set(deal['buyer']), {'id', 'display_name'})
            self.assertEqual(deal['seller']['display_name'], 'Користувач')
            self.assertEqual(deal['buyer']['display_name'], 'Марія Ш.')

    def test_review_has_author_name_not_email(self):
        deal = confirm_deal(propose_deal(self.listing, self.seller, self.buyer.pk), self.buyer)
        resp = auth_client(self.buyer).post(f'/api/v1/deals/{deal.pk}/review/', {'rating': 5, 'text': 'ok'})
        self.assertEqual(resp.status_code, 201)
        self.assertNotIn('author_email', resp.json())
        self.assertEqual(resp.json()['author_name'], 'Марія Ш.')
        deals = auth_client(self.seller).get('/api/v1/deals/')
        self.assertNotIn('author_email', deals.json()[0]['review'])
        self._assert_clean(deals.content.decode())

    def test_proposal_notification_has_no_email(self):
        from unittest.mock import patch

        from notifications.models import Notification
        with patch('integrations.tasks.send_notification.delay') as tg,                 self.captureOnCommitCallbacks(execute=True):
            propose_deal(self.listing, self.seller, self.buyer.pk)
        note = Notification.objects.get(user=self.buyer, type=Notification.Type.DEAL_PROPOSED)
        self._assert_clean(note.title + note.text)
        self.assertIn('Користувач', note.text)
        tg.assert_called_once()
        self._assert_clean(tg.call_args.args[1])


class SellerRatingAccessTest(TestCase):
    """Task 1.9 (06-S12): rating only for sellers with public listings."""

    def test_seller_with_active_listing_200(self):
        seller = make_user()
        make_local_listing(seller)
        resp = APIClient().get(f'/api/v1/deals/seller-rating/{seller.pk}/')
        self.assertEqual(resp.status_code, 200)

    def test_user_without_public_listings_404(self):
        seller = make_user()
        make_local_listing(seller, status=LocalListing.Status.PENDING)
        resp = APIClient().get(f'/api/v1/deals/seller-rating/{seller.pk}/')
        self.assertEqual(resp.status_code, 404)

    def test_unknown_user_404(self):
        self.assertEqual(APIClient().get('/api/v1/deals/seller-rating/999999/').status_code, 404)


S = LocalListing.Status


class _RulesBase(TestCase):
    def setUp(self):
        self.seller = make_user()
        self.buyer_a = make_user()
        self.buyer_b = make_user()
        self.listing = make_local_listing(self.seller)
        _make_conversation(self.listing, self.buyer_a)
        _make_conversation(self.listing, self.buyer_b)

    def notes(self, user, ntype='deal_cancelled'):
        return Notification.objects.filter(user=user, type=ntype)


class ConfirmRulesTest(_RulesBase):
    """06-Q2 / F7: one confirmed deal per listing, the other proposals are cancelled."""

    def test_confirm_cancels_other_proposals_and_notifies(self):
        deal_a = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        deal_b = propose_deal(self.listing, self.seller, self.buyer_b.pk)
        confirm_deal(deal_a, self.buyer_a)
        deal_a.refresh_from_db()
        deal_b.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual(deal_a.status, Deal.Status.CONFIRMED)
        self.assertEqual(self.listing.status, S.SOLD)
        self.assertEqual(deal_b.status, Deal.Status.CANCELLED)
        self.assertEqual(deal_b.cancel_reason, CancelReason.SOLD_TO_OTHER)
        note = self.notes(self.buyer_b).get()
        self.assertIn('Продавець уклав угоду з іншим покупцем', note.text)
        self.assertFalse(self.notes(self.buyer_a).exists())

    def test_second_buyer_cannot_confirm_after_first(self):
        deal_a = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        deal_b = propose_deal(self.listing, self.seller, self.buyer_b.pk)
        confirm_deal(deal_a, self.buyer_a)
        with self.assertRaisesMessage(ValueError, 'Угода не в статусі'):
            confirm_deal(deal_b, self.buyer_b)
        self.assertEqual(Deal.objects.filter(listing=self.listing, status=Deal.Status.CONFIRMED).count(), 1)

    def test_second_confirm_via_api_400_with_detail(self):
        deal_a = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        deal_b = propose_deal(self.listing, self.seller, self.buyer_b.pk)
        self.assertEqual(auth_client(self.buyer_a).post(f'/api/v1/deals/{deal_a.pk}/confirm/').status_code, 200)
        resp = auth_client(self.buyer_b).post(f'/api/v1/deals/{deal_b.pk}/confirm/')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(Review.objects.count(), 0)

    def test_confirm_on_sold_listing_400_already_sold(self):
        deal = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        LocalListing.objects.filter(pk=self.listing.pk).update(status=S.SOLD)
        with self.assertRaisesMessage(ValueError, 'Оголошення вже продано'):
            confirm_deal(deal, self.buyer_a)
        deal.refresh_from_db()
        self.assertEqual(deal.status, Deal.Status.PROPOSED)

    def test_confirm_when_other_confirmed_exists_400_already_sold(self):
        deal = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        # A stray confirmed deal on a still-active listing (old data): the service refuses a second one.
        Deal.objects.filter(pk=deal.pk).update(status=Deal.Status.PROPOSED)
        Deal.objects.bulk_create([Deal(listing=self.listing, seller=self.seller, buyer=self.buyer_b,
                                       status=Deal.Status.CONFIRMED)])
        with self.assertRaisesMessage(ValueError, 'Оголошення вже продано'):
            confirm_deal(deal, self.buyer_a)

    def test_confirm_blocked_between_propose_and_confirm_400(self):
        deal = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        LocalListing.objects.filter(pk=self.listing.pk).update(status=S.BLOCKED)
        with self.assertRaisesMessage(ValueError, 'Оголошення недоступне для продажу.'):
            confirm_deal(deal, self.buyer_a)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.BLOCKED)

    def test_confirm_expired_and_moderated_hidden_allowed(self):
        for status in (S.EXPIRED, S.HIDDEN):
            with self.subTest(status=status):
                listing = make_local_listing(self.seller, status=status, moderated_at=timezone.now())
                deal = Deal.objects.create(listing=listing, seller=self.seller, buyer=self.buyer_a)
                confirm_deal(deal, self.buyer_a)
                listing.refresh_from_db()
                self.assertEqual(listing.status, S.SOLD)


class ConstraintsTest(_RulesBase):
    def test_second_confirmed_deal_for_listing_integrity_error(self):
        Deal.objects.create(listing=self.listing, seller=self.seller, buyer=self.buyer_a,
                            status=Deal.Status.CONFIRMED)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Deal.objects.create(listing=self.listing, seller=self.seller, buyer=self.buyer_b,
                                status=Deal.Status.CONFIRMED)

    def test_duplicate_live_deal_same_buyer_integrity_error(self):
        Deal.objects.create(listing=self.listing, seller=self.seller, buyer=self.buyer_a)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Deal.objects.create(listing=self.listing, seller=self.seller, buyer=self.buyer_a)

    def test_cancelled_deal_does_not_block_same_buyer_row(self):
        Deal.objects.create(listing=self.listing, seller=self.seller, buyer=self.buyer_a,
                            status=Deal.Status.CANCELLED)
        Deal.objects.create(listing=self.listing, seller=self.seller, buyer=self.buyer_a)
        self.assertEqual(Deal.objects.filter(buyer=self.buyer_a).count(), 2)


class ProposeRulesTest(_RulesBase):
    """06-Q3 / 06-Q4 / 06-Q8."""

    def test_propose_forbidden_statuses_400(self):
        for status in (S.SOLD, S.PENDING, S.EXPIRED, S.REJECTED, S.DELETED, S.BLOCKED, S.DRAFT):
            with self.subTest(status=status):
                listing = make_local_listing(self.seller, status=status)
                _make_conversation(listing, self.buyer_a)
                resp = auth_client(self.seller).post(
                    '/api/v1/deals/', {'listing_id': listing.pk, 'buyer_id': self.buyer_a.pk})
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(resp.data['detail'],
                                 'Угоду можна запропонувати лише за активним або прихованим оголошенням')
        self.assertFalse(Deal.objects.exists())

    def test_propose_hidden_moderated_201(self):
        listing = make_local_listing(self.seller, status=S.HIDDEN, moderated_at=timezone.now())
        _make_conversation(listing, self.buyer_a)
        resp = auth_client(self.seller).post('/api/v1/deals/', {'listing_id': listing.pk, 'buyer_id': self.buyer_a.pk})
        self.assertEqual(resp.status_code, 201)

    def test_propose_hidden_never_moderated_400(self):
        listing = make_local_listing(self.seller, status=S.HIDDEN)
        _make_conversation(listing, self.buyer_a)
        with self.assertRaisesMessage(ValueError, 'лише за активним або прихованим'):
            propose_deal(listing, self.seller, self.buyer_a.pk)

    def test_propose_cancel_propose_again_201(self):
        client = auth_client(self.seller)
        body = {'listing_id': self.listing.pk, 'buyer_id': self.buyer_a.pk}
        first = client.post('/api/v1/deals/', body)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(client.post(f'/api/v1/deals/{first.data["id"]}/cancel/').status_code, 200)
        self.assertEqual(client.post('/api/v1/deals/', body).status_code, 201)

    def test_propose_while_proposed_exists_400(self):
        client = auth_client(self.seller)
        body = {'listing_id': self.listing.pk, 'buyer_id': self.buyer_a.pk}
        self.assertEqual(client.post('/api/v1/deals/', body).status_code, 201)
        self.assertEqual(client.post('/api/v1/deals/', body).status_code, 400)

    def test_listing_id_garbage_400(self):
        resp = auth_client(self.seller).post('/api/v1/deals/', {'listing_id': 'abc', 'buyer_id': self.buyer_a.pk})
        self.assertEqual(resp.status_code, 400)

    def test_listing_id_missing_400(self):
        resp = auth_client(self.seller).post('/api/v1/deals/', {'buyer_id': self.buyer_a.pk})
        self.assertEqual(resp.status_code, 400)

    def test_foreign_listing_id_404_and_no_deal(self):
        foreign = make_local_listing(make_user())
        _make_conversation(foreign, self.buyer_a)
        resp = auth_client(self.seller).post('/api/v1/deals/', {'listing_id': foreign.pk, 'buyer_id': self.buyer_a.pk})
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(Deal.objects.exists())

    def test_listing_id_nonexistent_404(self):
        resp = auth_client(self.seller).post('/api/v1/deals/', {'listing_id': 999999, 'buyer_id': self.buyer_a.pk})
        self.assertEqual(resp.status_code, 404)


class CancelRulesTest(_RulesBase):
    """06-Q12: transitions are checked in one place."""

    def test_transitions_table_final_states(self):
        self.assertEqual(ALLOWED_TRANSITIONS[Deal.Status.CONFIRMED], set())
        self.assertEqual(ALLOWED_TRANSITIONS[Deal.Status.CANCELLED], set())

    def test_cancel_cancelled_400_no_second_notification(self):
        deal = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        client = auth_client(self.buyer_a)
        self.assertEqual(client.post(f'/api/v1/deals/{deal.pk}/cancel/').status_code, 200)
        self.assertEqual(self.notes(self.seller).count(), 1)
        resp = client.post(f'/api/v1/deals/{deal.pk}/cancel/')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(self.notes(self.seller).count(), 1)

    def test_cancel_confirmed_400(self):
        deal = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        confirm_deal(deal, self.buyer_a)
        resp = auth_client(self.seller).post(f'/api/v1/deals/{deal.pk}/cancel/')
        self.assertEqual(resp.status_code, 400)
        deal.refresh_from_db()
        self.assertEqual(deal.status, Deal.Status.CONFIRMED)

    def test_manual_cancel_has_empty_reason(self):
        deal = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        cancel_deal(deal, self.buyer_a)
        deal.refresh_from_db()
        self.assertEqual(deal.cancel_reason, '')


class SoldElsewhereTest(_RulesBase):
    """4.3 cabinet: «sold off-site» voids open proposals."""

    def test_off_site_sold_cancels_open_deals_and_notifies(self):
        deal_a = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        deal_b = propose_deal(self.listing, self.seller, self.buyer_b.pk)
        cancel_deal(deal_b, self.buyer_b)
        resp = auth_client(self.seller).patch(
            f'/api/v1/local/listings/{self.listing.pk}/', {'status': 'sold', 'sold_channel': 'off_site'}, format='json')
        self.assertEqual(resp.status_code, 200)
        deal_a.refresh_from_db()
        deal_b.refresh_from_db()
        self.assertEqual(deal_a.status, Deal.Status.CANCELLED)
        self.assertEqual(deal_a.cancel_reason, CancelReason.SOLD_ELSEWHERE)
        self.assertEqual(deal_b.cancel_reason, '')  # already cancelled by hand: untouched
        self.assertEqual(self.notes(self.buyer_a).count(), 1)
        self.assertEqual(self.notes(self.buyer_b).count(), 0)

    def test_patch_sold_on_already_sold_keeps_on_site_channel(self):
        deal = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        confirm_deal(deal, self.buyer_a)
        self.listing.refresh_from_db()
        sold_at = self.listing.sold_at
        resp = auth_client(self.seller).patch(
            f'/api/v1/local/listings/{self.listing.pk}/', {'status': 'sold', 'sold_channel': 'off_site'}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.sold_channel, 'on_site')
        self.assertEqual(self.listing.sold_at, sold_at)

    def test_other_status_change_keeps_open_deals(self):
        deal = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        resp = auth_client(self.seller).patch(
            f'/api/v1/local/listings/{self.listing.pk}/', {'status': 'hidden'}, format='json')
        self.assertEqual(resp.status_code, 200)
        deal.refresh_from_db()
        self.assertEqual(deal.status, Deal.Status.PROPOSED)


class AnonymizedUserTest(_RulesBase):
    def test_confirm_is_refused_when_seller_is_deactivated(self):
        deal = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        type(self.seller).objects.filter(pk=self.seller.pk).update(is_active=False)
        with self.assertRaisesMessage(ValueError, 'Продавець зараз недоступний'):
            confirm_deal(deal, self.buyer_a)
        deal.refresh_from_db()
        self.assertEqual(deal.status, Deal.Status.PROPOSED)
        self.assertFalse(self.notes(self.seller, 'deal_confirmed').exists())


class DealAdminTest(_RulesBase):
    def setUp(self):
        super().setUp()
        self.admin = make_staff(superuser=True)
        self.client = Client()
        self.client.force_login(self.admin)

    def test_change_form_cannot_change_status(self):
        deal = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        url = f'/admin/deals/deal/{deal.pk}/change/'
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {'status': 'confirmed', 'listing': self.listing.pk, 'seller': self.seller.pk,
                               'buyer': self.buyer_a.pk, 'review-TOTAL_FORMS': 0, 'review-INITIAL_FORMS': 0})
        deal.refresh_from_db()
        self.assertEqual(deal.status, Deal.Status.PROPOSED)

    def _run_action(self, deals):
        return self.client.post('/admin/deals/deal/', {
            'action': 'cancel_deals', '_selected_action': [d.pk for d in deals]}, follow=True)

    def test_action_needs_change_permission(self):
        from django.contrib.auth.models import Permission
        viewer = make_staff()
        viewer.user_permissions.add(Permission.objects.get(codename='view_deal'))
        client = Client()
        client.force_login(viewer)
        deal = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        client.post('/admin/deals/deal/', {'action': 'cancel_deals', '_selected_action': [deal.pk]}, follow=True)
        deal.refresh_from_db()
        self.assertEqual(deal.status, Deal.Status.PROPOSED)

    def test_action_cancels_proposed_and_skips_confirmed(self):
        proposed = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        listing2 = make_local_listing(self.seller)
        _make_conversation(listing2, self.buyer_b)
        confirmed = confirm_deal(propose_deal(listing2, self.seller, self.buyer_b.pk), self.buyer_b)
        self.assertEqual(self._run_action([proposed, confirmed]).status_code, 200)
        proposed.refresh_from_db()
        confirmed.refresh_from_db()
        self.assertEqual(proposed.status, Deal.Status.CANCELLED)
        self.assertEqual(proposed.cancel_reason, CancelReason.BY_ADMIN)
        self.assertEqual(confirmed.status, Deal.Status.CONFIRMED)
        self.assertEqual(self.notes(self.seller).count(), 1)
        self.assertEqual(self.notes(self.buyer_a).count(), 1)


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
class DealRaceTest(TransactionTestCase):
    """06-Q2 / F13: concurrent confirm/confirm and confirm/cancel never leave an inconsistent state."""

    def setUp(self):
        self.seller = make_user()
        self.buyer_a = make_user()
        self.buyer_b = make_user()
        self.listing = make_local_listing(self.seller)
        _make_conversation(self.listing, self.buyer_a)
        _make_conversation(self.listing, self.buyer_b)
        self.deal_a = propose_deal(self.listing, self.seller, self.buyer_a.pk)
        self.deal_b = propose_deal(self.listing, self.seller, self.buyer_b.pk)

    def _race(self, *jobs):
        barrier = threading.Barrier(len(jobs))
        results = [None] * len(jobs)

        def run(i, job):
            try:
                barrier.wait()
                results[i] = job()
            except ValueError as exc:
                results[i] = exc
            finally:
                connections.close_all()

        threads = [threading.Thread(target=run, args=(i, j)) for i, j in enumerate(jobs)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return results

    def test_two_confirms_exactly_one_wins(self):
        results = self._race(
            lambda: confirm_deal(self.deal_a, self.buyer_a),
            lambda: confirm_deal(self.deal_b, self.buyer_b),
        )
        self.assertEqual(sum(isinstance(r, ValueError) for r in results), 1)
        self.assertEqual(Deal.objects.filter(listing=self.listing, status=Deal.Status.CONFIRMED).count(), 1)
        self.assertEqual(Deal.objects.filter(listing=self.listing, status=Deal.Status.CANCELLED).count(), 1)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.SOLD)

    def test_confirm_and_cancel_same_deal_is_consistent(self):
        results = self._race(
            lambda: confirm_deal(self.deal_a, self.buyer_a),
            lambda: cancel_deal(self.deal_a, self.seller),
        )
        self.assertNotIn(None, results)  # a thread that died unexpectedly leaves None
        self.assertEqual(sum(isinstance(r, ValueError) for r in results), 1)
        self.deal_a.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertIn((self.deal_a.status, self.listing.status == S.SOLD),
                      {(Deal.Status.CONFIRMED, True), (Deal.Status.CANCELLED, False)})
