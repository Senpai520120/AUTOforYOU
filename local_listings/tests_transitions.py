"""B8: the owner's status changes live in ``transitions.py``. API behaviour is covered by ``tests_lifecycle``."""

from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from tests.factories import auth_client, make_local_listing, make_user

from . import serializers, transitions
from .models import LocalListing, SoldChannel
from .services import EXPIRED_TEXT, ListingActionError

S = LocalListing.Status


def listing_in(owner, status, **kw):
    """An approved ad with a term, in the given status."""
    now = timezone.now()
    return make_local_listing(owner, status=status, **{
        "moderated_at": now - timedelta(days=1), "expires_at": now + timedelta(days=30), **kw,
    })


class OwnerTransitionTableTests(TestCase):
    ALLOWED = {
        (S.ACTIVE, S.HIDDEN), (S.PENDING, S.HIDDEN), (S.REJECTED, S.HIDDEN), (S.EXPIRED, S.HIDDEN),
        (S.ACTIVE, S.SOLD), (S.HIDDEN, S.SOLD), (S.EXPIRED, S.SOLD),
        (S.HIDDEN, S.ACTIVE),
    }

    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user()

    def refusal(self, listing, data, by_moderator=False):
        try:
            transitions.check_owner_edit(listing, data, by_moderator=by_moderator)
        except ListingActionError as err:
            return err.detail
        return None

    def test_every_pair_of_statuses(self):
        for source in S.values:
            listing = listing_in(self.owner, source)
            for target in (S.HIDDEN, S.SOLD, S.ACTIVE):
                if source == target:
                    continue
                with self.subTest(source=source, target=target):
                    refused = self.refusal(listing, {"status": target})
                    self.assertEqual(refused is None, (source, target) in self.ALLOWED, refused)

    def test_only_three_statuses_can_be_requested(self):
        listing = listing_in(self.owner, S.ACTIVE)
        for target in S.values:
            with self.subTest(target=target):
                if target in (S.HIDDEN, S.SOLD, S.ACTIVE):
                    transitions.check_requested_status(listing, target, by_moderator=False)
                    continue
                with self.assertRaises(ListingActionError) as ctx:
                    transitions.check_requested_status(listing, target, by_moderator=True)
                self.assertEqual(ctx.exception.status_code, 403 if target == S.BLOCKED else 400)

    def test_term_must_not_be_over_to_return_to_the_catalog(self):
        listing = listing_in(self.owner, S.HIDDEN, expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.refusal(listing, {"status": S.ACTIVE}), EXPIRED_TEXT)
        listing.expires_at = None
        self.assertIsNone(self.refusal(listing, {"status": S.ACTIVE}))

    def test_content_does_not_change_together_with_sold(self):
        listing = listing_in(self.owner, S.ACTIVE)
        data = {"status": S.SOLD, "mileage_km": listing.mileage_km + 1}
        self.assertEqual(self.refusal(listing, data), "Позначте проданим без зміни інших полів.")
        self.assertIsNone(self.refusal(listing, data, by_moderator=True))
        self.assertIsNone(self.refusal(listing, {"status": S.SOLD, "mileage_km": listing.mileage_km}))

    def test_sold_ad_is_edited_only_by_a_moderator(self):
        listing = listing_in(self.owner, S.SOLD)
        data = {"description": "other text"}
        self.assertEqual(self.refusal(listing, data), "Продане оголошення не можна редагувати.")
        self.assertIsNone(self.refusal(listing, data, by_moderator=True))

    def test_unapproved_hidden_ad_cannot_be_sold(self):
        listing = listing_in(self.owner, S.HIDDEN, moderated_at=None)
        self.assertEqual(self.refusal(listing, {"status": S.SOLD}), "Оголошення не пройшло модерацію.")


class ResolveOwnerEditTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user()

    def test_hiding_an_unapproved_ad_drops_the_approval_mark(self):
        for status in (S.PENDING, S.REJECTED):
            with self.subTest(status=status):
                data = transitions.resolve_owner_edit(
                    listing_in(self.owner, status), {"status": S.HIDDEN}, by_moderator=False,
                )
                self.assertEqual(data, {"status": S.HIDDEN, "moderated_at": None})

    @override_settings(LOCAL_LISTING_MIN_PHOTOS=1)
    def test_rejected_ad_without_photos_is_refused_under_images(self):
        with self.assertRaises(ListingActionError) as ctx:
            transitions.resolve_owner_edit(listing_in(self.owner, S.REJECTED), {"mileage_km": 1}, by_moderator=False)
        self.assertEqual((ctx.exception.field, ctx.exception.status_code), ("images", 400))


class ParallelStatusChangeTests(APITestCase):
    """The ad changes in the database after the request has read it and before it saves the edit."""

    def setUp(self):
        self.owner = make_user()
        self.listing = listing_in(self.owner, S.ACTIVE)

    def save_after(self, data, **parallel):
        """Saves an edit made on the ad as it was before ``parallel`` changed the row."""
        stale = LocalListing.objects.get(pk=self.listing.pk)
        resolved = transitions.resolve_owner_edit(stale, data, by_moderator=False)
        LocalListing.objects.filter(pk=stale.pk).update(**parallel)

        def save(listing, values):
            for name, value in values.items():
                setattr(listing, name, value)
            listing.save()
            return listing

        try:
            transitions.save_owner_edit(stale, resolved, save)
        finally:
            self.listing.refresh_from_db()

    def test_edit_does_not_undo_a_block(self):
        mileage = self.listing.mileage_km
        for data in ({"mileage_km": mileage + 1}, {"status": S.SOLD}, {"status": S.HIDDEN}):
            with self.subTest(data=data):
                LocalListing.objects.filter(pk=self.listing.pk).update(status=S.ACTIVE)
                with self.assertRaisesMessage(ListingActionError, transitions.STATUS_CHANGED_TEXT):
                    self.save_after(data, status=S.BLOCKED)
                self.assertEqual((self.listing.status, self.listing.mileage_km), (S.BLOCKED, mileage))

    def test_ad_sold_through_a_deal_meanwhile_keeps_its_channel_and_date(self):
        sold_at = timezone.now() - timedelta(minutes=1)
        with mock.patch("deals.services.cancel_open_deals") as cancel:
            self.save_after({"status": S.SOLD}, status=S.SOLD, sold_channel=SoldChannel.ON_SITE, sold_at=sold_at)
        cancel.assert_not_called()
        self.assertEqual(
            (self.listing.status, self.listing.sold_channel, self.listing.sold_at), (S.SOLD, SoldChannel.ON_SITE, sold_at),
        )

    def test_withdrawn_approval_is_not_published(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=S.HIDDEN)
        with self.assertRaisesMessage(ListingActionError, transitions.STATUS_CHANGED_TEXT):
            self.save_after({"status": S.ACTIVE}, moderated_at=None)
        self.assertEqual(self.listing.status, S.HIDDEN)

    def test_edit_keeps_a_parallel_renewal(self):
        expires_at = timezone.now() + timedelta(days=90)
        self.save_after({"mileage_km": 1}, expires_at=expires_at)
        self.assertEqual((self.listing.expires_at, self.listing.mileage_km), (expires_at, 1))

    def test_api_answers_400_under_the_status_field(self):
        def resolve(*args, **kwargs):
            resolved = transitions.resolve_owner_edit(*args, **kwargs)
            LocalListing.objects.filter(pk=self.listing.pk).update(status=S.BLOCKED)
            return resolved

        with mock.patch.object(serializers, "resolve_owner_edit", resolve):
            resp = auth_client(self.owner).patch(
                f"/api/v1/local/listings/{self.listing.pk}/", {"mileage_km": 1}, format="json",
            )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json(), {"status": [transitions.STATUS_CHANGED_TEXT]})
