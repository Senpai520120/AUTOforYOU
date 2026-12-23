"""9.26: daily limits of a new account and when they stop applying."""
from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone

from deals.models import Deal
from local_listings.models import LocalListing
from local_listings.submission import check_can_submit
from messaging.models import Conversation, Message
from tests.base import CleanCacheTestCase
from tests.factories import (
    REQUIRED_SPECS,
    auth_client,
    catalog_ids,
    make_dealer,
    make_local_listing,
    make_region_city,
    make_staff,
    make_user,
)
from users.models import CustomUser
from users.new_account import LIMIT_CODE, NewAccountLimit, check_new_ad, is_restricted

START = '/api/v1/messages/start/'


def aged(user, **delta):
    CustomUser.objects.filter(pk=user.pk).update(created_at=timezone.now() - timedelta(**delta))
    user.refresh_from_db()
    return user


class RestrictionTests(CleanCacheTestCase):
    def test_new_until_the_last_hour_of_the_period(self):
        user = make_user()
        self.assertTrue(is_restricted(aged(user, days=6, hours=23)))
        self.assertFalse(is_restricted(aged(user, days=7)))

    def test_an_approved_ad_lifts_the_limits_and_a_pending_one_does_not(self):
        user = make_user()
        listing = make_local_listing(user, status=LocalListing.Status.PENDING)
        self.assertTrue(is_restricted(user))
        for status in (LocalListing.Status.ACTIVE, LocalListing.Status.SOLD, LocalListing.Status.EXPIRED):
            LocalListing.objects.filter(pk=listing.pk).update(status=status)
            self.assertFalse(is_restricted(user), status)

    def test_a_confirmed_deal_lifts_the_limits_for_both_sides(self):
        seller, buyer = make_user(), make_user()
        deal = Deal.objects.create(listing=make_local_listing(seller, status='pending'), seller=seller, buyer=buyer)
        self.assertTrue(is_restricted(buyer))
        Deal.objects.filter(pk=deal.pk).update(status=Deal.Status.CONFIRMED)
        self.assertFalse(is_restricted(buyer))
        self.assertFalse(is_restricted(seller))

    def test_trusted_accounts_and_a_zero_period_are_not_limited(self):
        self.assertFalse(is_restricted(make_staff()))
        self.assertFalse(is_restricted(make_dealer()))
        with override_settings(NEW_ACCOUNT_DAYS=0):
            self.assertFalse(is_restricted(make_user()))


@override_settings(NEW_ACCOUNT_DIALOGS_PER_DAY=3, NEW_ACCOUNT_SAME_TEXT_RECIPIENTS=2)
class DialogLimitTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.buyer = make_user()
        self.client_ = auth_client(self.buyer)
        self.listings = [make_local_listing(make_user()) for _ in range(5)]

    def start(self, index, text):
        return self.client_.post(
            START, {'listing_type': 'local', 'listing_id': self.listings[index].pk, 'text': text}, format='json')

    def test_dialog_over_the_limit_is_refused_with_the_time_and_leaves_nothing(self):
        for i in range(3):
            self.assertEqual(self.start(i, f'Питання {i}').status_code, 201)
        refused = self.start(3, 'Питання 3')
        self.assertEqual(refused.status_code, 429)
        self.assertEqual(refused.data['code'], LIMIT_CODE)
        self.assertIn('не більше 3 нових діалогів за добу', refused.data['detail'])
        oldest = Conversation.objects.order_by('created_at').first().created_at
        available = timezone.localtime(oldest + timedelta(hours=24, minutes=1))
        self.assertIn(available.strftime('%H:%M %d.%m.%Y'), refused.data['detail'])
        self.assertAlmostEqual(int(refused['Retry-After']), 24 * 3600, delta=60)
        self.assertEqual(Conversation.objects.count(), 3)
        self.assertEqual(Message.objects.count(), 3)
        # An open dialog goes on.
        self.assertEqual(self.start(0, 'Ще питання').status_code, 200)

    def test_a_place_frees_after_a_day(self):
        for i in range(3):
            self.start(i, f'Питання {i}')
        first = Conversation.objects.order_by('pk').first()
        Conversation.objects.filter(pk=first.pk).update(created_at=timezone.now() - timedelta(hours=24, seconds=1))
        self.assertEqual(self.start(3, 'Питання 3').status_code, 201)

    def test_same_text_goes_to_two_people_and_not_to_a_third(self):
        self.assertEqual(self.start(0, 'Авто ще є?').status_code, 201)
        self.assertEqual(self.start(1, '  авто ще   Є? ').status_code, 201)
        refused = self.start(2, 'АВТО ЩЕ Є?')
        self.assertEqual(refused.status_code, 429)
        self.assertIn('однаковий текст більш ніж 2 людям', refused.data['detail'])
        self.assertEqual(Conversation.objects.count(), 2)  # the empty dialog rolled back
        self.assertEqual(self.start(2, 'Інше питання').status_code, 201)
        # Those who have the text already may get it again; a reply in another dialog may not spread it.
        self.assertEqual(self.start(0, 'Авто ще є?').status_code, 200)
        conv = Conversation.objects.get(local_listing=self.listings[2])
        reply = self.client_.post(f'/api/v1/messages/conversations/{conv.pk}/', {'text': 'Авто ще є?'}, format='json')
        self.assertEqual(reply.status_code, 429)

    def test_invisible_characters_and_punctuation_do_not_make_a_text_new(self):
        self.start(0, 'Авто ще є?')
        self.start(1, 'авто ще є')
        for disguised in ('Ав\u200bто ще\u00a0є!!!', 'авто-ще... є \U0001F697', 'ав\u3164то ще є', 'АВТОЩЕЄ'):
            self.assertEqual(self.start(2, disguised).status_code, 429, repr(disguised))

    def test_texts_without_letters_or_digits_are_not_compared(self):
        for i in range(3):
            self.assertEqual(self.start(i, '???').status_code, 201)

    def test_a_seller_answering_many_buyers_alike_is_not_limited(self):
        seller = make_user()
        listing = make_local_listing(seller, status='pending')
        client = auth_client(seller)
        # The seller has already written this as a buyer: their own limit is full, answers still go through.
        for other in self.listings[:2]:
            client.post(START, {'listing_type': 'local', 'listing_id': other.pk, 'text': 'Так'}, format='json')
        for _ in range(3):
            conv = Conversation.objects.create(initiator=make_user(), local_listing=listing)
            conv.participants.set([conv.initiator, seller])
            response = client.post(f'/api/v1/messages/conversations/{conv.pk}/', {'text': 'Так'}, format='json')
            self.assertEqual(response.status_code, 201)

    def test_an_old_account_is_not_limited(self):
        aged(self.buyer, days=30)
        for i in range(5):
            self.assertEqual(self.start(i, 'Авто ще є?').status_code, 201)

    def test_counting_happens_under_the_lock_of_the_sender(self):
        with patch('messaging.services.lock_users') as lock:
            self.start(0, 'Питання')
        lock.assert_called_once_with(self.buyer.pk, self.listings[0].owner_id)


@override_settings(NEW_ACCOUNT_ADS_PER_DAY=2, PHONE_VERIFICATION_REQUIRED=False)
class AdLimitTests(CleanCacheTestCase):
    URL = '/api/v1/local/listings/'

    def setUp(self):
        super().setUp()
        self.user = make_user()
        self.client_ = auth_client(self.user)

    def post(self):
        region, city = make_region_city()
        return self.client_.post(self.URL, {
            **REQUIRED_SPECS, **catalog_ids(), 'year': 2020, 'mileage_km': 1000, 'fuel_type': 'petrol',
            'transmission': 'auto', 'body_type': 'sedan', 'price': '10000', 'currency': 'USD',
            'price_type': 'fixed', 'region': region.pk, 'city': city.pk, 'engine_cc': 2000,
            'agreed_to_rules': True, 'legal_confirmed': True, 'contact_phone': '+380501234567',
        }, format='json')

    def test_third_ad_of_the_day_is_refused(self):
        self.assertEqual(self.post().status_code, 201)
        self.assertEqual(self.post().status_code, 201)
        refused = self.post()
        self.assertEqual(refused.status_code, 429)
        self.assertIn('не більше 2 оголошень за добу', refused.data['detail'])
        self.assertEqual(LocalListing.objects.count(), 2)
        LocalListing.objects.filter(owner=self.user).update(created_at=timezone.now() - timedelta(hours=25))
        self.assertEqual(self.post().status_code, 201)

    def test_the_bot_is_refused_before_the_form_is_filled_in(self):
        make_local_listing(self.user, status=LocalListing.Status.PENDING)
        check_can_submit(self.user)
        make_local_listing(self.user, status=LocalListing.Status.PENDING)
        with self.assertRaises(NewAccountLimit):
            check_can_submit(self.user)

    def test_counting_locks_the_owner(self):
        with patch('users.new_account.lock_users') as lock:
            check_new_ad(self.user)  # tests run inside a transaction
        lock.assert_called_once_with(self.user.pk)
