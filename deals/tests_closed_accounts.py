"""A blocked or leaving account: no confirmation with such a seller, open proposals are cancelled."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from local_listings import services
from local_listings.models import LocalListing
from messaging.models import Conversation
from notifications.models import Notification
from tests.factories import auth_client, make_local_listing, make_staff, make_user
from users.services import anonymize_user, block_user

from .models import CancelReason, Deal
from .services import confirm_deal, propose_deal

UNAVAILABLE = 'Продавець зараз недоступний'


def _proposed(seller, buyer) -> Deal:
    listing = make_local_listing(seller)
    Conversation.objects.create(local_listing=listing, initiator=buyer)
    return propose_deal(listing, seller, buyer.pk)


class ConfirmNeedsAnActiveSellerTests(TestCase):
    def test_refused_for_every_way_of_being_inactive(self):
        for field, value in (('is_active', False), ('is_banned', True),
                             ('deletion_scheduled_at', timezone.now() - timedelta(days=1)),
                             ('deleted_at', timezone.now())):
            with self.subTest(field=field):
                seller, buyer = make_user(), make_user()
                deal = _proposed(seller, buyer)
                type(seller).objects.filter(pk=seller.pk).update(**{field: value})
                with self.assertRaisesMessage(ValueError, UNAVAILABLE):
                    confirm_deal(deal, buyer)
                deal.refresh_from_db()
                self.assertEqual(deal.status, Deal.Status.PROPOSED)


class ProposeNeedsAnActiveBuyerTests(TestCase):
    def test_refused_for_every_way_of_being_inactive(self):
        for field, value in (('is_active', False), ('is_banned', True),
                             ('deletion_scheduled_at', timezone.now()), ('deleted_at', timezone.now())):
            with self.subTest(field=field):
                seller, buyer = make_user(), make_user()
                type(buyer).objects.filter(pk=buyer.pk).update(**{field: value})
                with self.assertRaisesMessage(ValueError, 'Покупець зараз недоступний'):
                    _proposed(seller, buyer)
                self.assertFalse(Deal.objects.filter(buyer=buyer).exists())


class BanLocksAdsFirstTests(TestCase):
    def test_own_ads_and_ads_of_open_deals_are_locked_before_any_block(self):
        person, other = make_user(), make_user()
        buying = _proposed(other, person)
        selling = _proposed(person, other)
        pending = make_local_listing(person, status=LocalListing.Status.PENDING)
        make_local_listing(person, status=LocalListing.Status.HIDDEN)
        make_local_listing(other)
        calls = []
        lock = services._lock_listings_for_ban
        with mock.patch.object(services, '_lock_listings_for_ban',
                               side_effect=lambda pk, own: calls.append(lock(pk, own))), \
                mock.patch.object(services, 'block_listing', side_effect=lambda *a, **k: calls.append('block')):
            services.block_listings_of_user(person, make_staff(), 'порушення правил')
        self.assertEqual(calls, [sorted([buying.listing_id, selling.listing_id, pending.pk]), 'block', 'block'])


class CancelledWithTheAccountTests(TestCase):
    def setUp(self):
        self.person, self.other = make_user(), make_user()
        self.selling = _proposed(self.person, self.other)
        self.buying = _proposed(self.other, self.person)
        self.unrelated = _proposed(self.other, make_user())

    def _check(self):
        for deal in (self.selling, self.buying, self.unrelated):
            deal.refresh_from_db()
        cancelled = (Deal.Status.CANCELLED, CancelReason.ACCOUNT_CLOSED)
        self.assertEqual((self.selling.status, self.selling.cancel_reason), cancelled)
        self.assertEqual((self.buying.status, self.buying.cancel_reason), cancelled)
        self.assertEqual(self.unrelated.status, Deal.Status.PROPOSED)
        told = Notification.objects.filter(type='deal_cancelled')
        self.assertEqual(sorted(told.values_list('user_id', flat=True)), [self.other.pk, self.other.pk])

    def test_block_cancels_both_sides(self):
        with self.captureOnCommitCallbacks(execute=True):
            block_user(self.person, make_staff(), 'порушення правил')
        self._check()

    def test_anonymization_cancels_both_sides(self):
        with self.captureOnCommitCallbacks(execute=True):
            anonymize_user(self.person)
        self._check()

    def test_confirmed_deal_is_kept(self):
        confirm_deal(self.selling, self.other)
        block_user(self.person, make_staff(), 'порушення правил')
        self.selling.refresh_from_db()
        self.assertEqual(self.selling.status, Deal.Status.CONFIRMED)
        self.assertEqual(LocalListing.objects.get(pk=self.selling.listing_id).status, LocalListing.Status.SOLD)


class ReviewLengthTests(TestCase):
    def setUp(self):
        seller, self.buyer = make_user(), make_user()
        self.deal = confirm_deal(_proposed(seller, self.buyer), self.buyer)

    def _post(self, text):
        return auth_client(self.buyer).post(
            f'/api/v1/deals/{self.deal.pk}/review/', {'rating': 5, 'text': text}, format='json')

    def test_too_long_text_is_refused(self):
        self.assertEqual(self._post('а' * 2001).status_code, 400)

    def test_text_at_the_limit_is_accepted(self):
        self.assertEqual(self._post('а' * 2000).status_code, 201)
