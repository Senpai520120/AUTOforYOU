"""9.4: a small price change of a published ad stays public; everything is measured from the approved price."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from local_listings.models import LocalListing, ModerationThresholds
from local_listings.services import approve_listing, is_price_reduced, public_price_rows, record_price_change
from telegram_bot.my_ads import _value_question
from telegram_bot.texts import get_text
from tests.factories import auth_client, make_local_listing, make_moderator, make_user

Status = LocalListing.Status


class PriceRemoderationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ModerationThresholds.objects.create(price_free_change_percent=5)
        cls.moderator = make_moderator()

    def setUp(self):
        self.owner = make_user(phone='+380501234567', phone_verified_at=timezone.now())
        self.listing = self._approved(price='1000.00', currency='USD')

    def _approved(self, **kw):
        listing = make_local_listing(self.owner, status=Status.PENDING, **kw)
        record_price_change(listing)
        with self.settings(LOCAL_LISTING_MIN_PHOTOS=0):
            approve_listing(listing, self.moderator)
        return LocalListing.objects.get(pk=listing.pk)

    def _patch(self, user=None, **data):
        response = auth_client(user or self.owner).patch(
            reverse('local-listing-detail', args=[self.listing.pk]), data, format='json')
        self.listing.refresh_from_db()
        return response

    def _status_after(self, **data):
        self.assertEqual(self._patch(**data).status_code, 200)
        return self.listing.status

    def test_approval_stores_the_price(self):
        self.assertEqual((self.listing.approved_price, self.listing.approved_currency), (Decimal('1000.00'), 'USD'))

    def test_change_up_to_the_threshold_stays_published(self):
        self.assertEqual(self._status_after(price='950'), Status.ACTIVE)
        self.assertEqual(self._status_after(price='1050'), Status.ACTIVE)
        self.assertIsNotNone(self.listing.moderated_at)

    def test_bigger_change_goes_to_moderation(self):
        self.assertEqual(self._status_after(price='949.99'), Status.PENDING)

    def test_bigger_rise_goes_to_moderation(self):
        self.assertEqual(self._status_after(price='1050.01'), Status.PENDING)

    def test_small_steps_do_not_add_up(self):
        self.assertEqual(self._status_after(price='960'), Status.ACTIVE)
        self.assertEqual(self._status_after(price='930'), Status.PENDING)
        self.assertEqual(self.listing.approved_price, Decimal('1000.00'))

    def test_off_by_default(self):
        ModerationThresholds.objects.all().delete()
        self.assertEqual(self._status_after(price='999'), Status.PENDING)

    def test_currency_change_goes_to_moderation(self):
        self.assertEqual(self._status_after(currency='EUR'), Status.PENDING)

    def test_other_change_with_the_price_goes_to_moderation(self):
        self.assertEqual(self._status_after(price='990', description='Новий опис'), Status.PENDING)

    def test_hiding_together_with_the_price_does_not_skip_the_check(self):
        self.assertEqual(self._status_after(price='990', status='hidden'), Status.PENDING)

    def test_hidden_ad_has_no_free_change(self):
        self.assertEqual(self._status_after(status='hidden'), Status.HIDDEN)
        self.assertEqual(self._status_after(price='990'), Status.PENDING)

    def test_ad_without_an_approved_price_has_no_free_change(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(approved_price=None)
        self.assertEqual(self._status_after(price='990'), Status.PENDING)

    def test_unapproved_ad_has_no_free_change(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(moderated_at=None)
        self.assertEqual(self._status_after(price='990'), Status.PENDING)

    def test_approved_currency_must_match(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(approved_currency='UAH')
        self.assertEqual(self._status_after(price='990'), Status.PENDING)

    def test_next_approval_moves_the_base(self):
        self.assertEqual(self._status_after(price='800'), Status.PENDING)
        with self.settings(LOCAL_LISTING_MIN_PHOTOS=0):
            approve_listing(self.listing, self.moderator)
        self.assertEqual(self._status_after(price='790'), Status.ACTIVE)

    def test_anonymous_and_stranger_cannot_change_the_price(self):
        url = reverse('local-listing-detail', args=[self.listing.pk])
        self.assertEqual(self.client.patch(url, {'price': '990'}, content_type='application/json').status_code, 401)
        self.assertEqual(self._patch(user=make_user(), price='990').status_code, 403)
        self.assertEqual(self.listing.price, Decimal('1000.00'))

    def test_published_small_cut_is_in_history_and_badge(self):
        ModerationThresholds.objects.update(price_free_change_percent=10)
        with self.settings(LOCAL_LISTING_PRICE_DROP_MIN_PERCENT=5, LOCAL_LISTING_PRICE_DROP_DAYS=7):
            self._patch(price='900')
            history = public_price_rows(self.listing)
            self.assertEqual([row.price for row in history], [Decimal('900.00'), Decimal('1000.00')])
            self.assertTrue(is_price_reduced(self.listing, history, timezone.now() + timedelta(minutes=1)))

    def test_price_set_by_staff_in_the_admin_becomes_the_base(self):
        from django.contrib.admin.sites import site

        class Form:
            changed_data = ['price']

        self.listing.price = Decimal('2000')
        site._registry[LocalListing].save_model(SimpleNamespace(session={}), self.listing, Form(), change=True)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.approved_price, Decimal('2000.00'))

    def test_bot_warns_according_to_the_rule(self):
        price = _value_question(self.listing, 'price').text
        self.assertIn(get_text('my_moderation_price'), price)
        self.assertNotIn(get_text('my_moderation'), price)
        self.assertIn(get_text('my_moderation'), _value_question(self.listing, 'description').text)
