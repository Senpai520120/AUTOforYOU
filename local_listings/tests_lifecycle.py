"""Task 4.3a: listing lifecycle (term from approval, free renewal, soft delete, blocked, sold survey, reminders)."""

from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core import mail
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError
from django.db.models import ProtectedError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from audit.models import AuditAction, AuditLog
from deals.models import Deal, Review
from favorites.models import Favorite
from messaging.models import Conversation
from notifications.models import EmailUnsubscribe, Notification, NotificationPreference
from reports.models import Report
from site_settings.models import SiteSettings
from tests.factories import auth_client, make_local_listing, make_moderator, make_staff, make_user
from tests.test_uploads import admin_form_data, image_bytes, use_temp_media

from .models import BlockedSource, LocalListing, LocalListingImage, PromotionTariff, SoldWhereOption
from .services import (
    ListingActionError,
    approve_listing,
    block_listing,
    expiry_days,
    renew_listing_free,
    soft_delete_listing,
    unblock_listing,
)
from .tasks import expire_listings, warn_expiring_listings

S = LocalListing.Status
URL = "/api/v1/local/listings/"


def detail(pk):
    return f"{URL}{pk}/"


def approved(owner, status=S.ACTIVE, **kw):
    """Listing as the moderator left it: moderated, with a term."""
    kw.setdefault("moderated_at", timezone.now() - timedelta(days=1))
    kw.setdefault("expires_at", timezone.now() + timedelta(days=30))
    return make_local_listing(owner, status=status, **kw)


class TermFromApprovalTests(APITestCase):
    def test_new_pending_listing_has_no_term(self):
        listing = make_local_listing(make_user(), status=S.PENDING)
        self.assertIsNone(listing.expires_at)

    def test_approve_sets_term_and_resets_reminder_flags(self):
        owner = make_user()
        listing = make_local_listing(owner, status=S.PENDING, expiry_warned=True, expiry_final_warned=True)
        before = timezone.now()
        approve_listing(listing, make_moderator())
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)
        self.assertAlmostEqual(listing.expires_at, before + timedelta(days=expiry_days()), delta=timedelta(minutes=1))
        self.assertFalse(listing.expiry_warned)
        self.assertFalse(listing.expiry_final_warned)

    @override_settings(LOCAL_LISTING_EXPIRY_DAYS=7)
    def test_term_length_is_a_setting(self):
        listing = make_local_listing(make_user(), status=S.PENDING)
        approve_listing(listing, make_moderator())
        listing.refresh_from_db()
        self.assertAlmostEqual(listing.expires_at, timezone.now() + timedelta(days=7), delta=timedelta(minutes=1))

    def test_catalog_hides_active_listing_past_its_term(self):
        owner = make_user()
        approved(owner, expires_at=timezone.now() - timedelta(hours=1))
        visible = approved(owner)
        ids = [r["id"] for r in APIClient().get(URL).json()["results"]]
        self.assertEqual(ids, [visible.pk])


class RenewTests(APITestCase):
    def setUp(self):
        self.owner = make_user()
        self.client = auth_client(self.owner)

    def renew(self, listing, client=None):
        return (client or self.client).post(f"{URL}{listing.pk}/renew/")

    def test_expired_listing_is_restored_for_free(self):
        listing = approved(self.owner, status=S.EXPIRED, expires_at=timezone.now() - timedelta(days=2))
        resp = self.renew(listing)
        self.assertEqual(resp.status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)
        self.assertEqual(listing.free_renewals_used, 1)
        self.assertAlmostEqual(
            listing.expires_at, timezone.now() + timedelta(days=expiry_days()), delta=timedelta(minutes=1)
        )

    def test_repeat_renewal_has_no_limit_by_default(self):
        listing = approved(self.owner, status=S.EXPIRED, expires_at=timezone.now() - timedelta(days=1))
        self.assertEqual(self.renew(listing).status_code, 200)
        LocalListing.objects.filter(pk=listing.pk).update(expires_at=timezone.now() + timedelta(days=1))
        self.assertEqual(self.renew(listing).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.free_renewals_used, 2)

    @override_settings(LISTING_FREE_RENEWALS=2)
    def test_limit_from_settings(self):
        listing = approved(
            self.owner, status=S.EXPIRED, expires_at=timezone.now() - timedelta(days=1), free_renewals_used=2
        )
        resp = self.renew(listing)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["detail"], "Безкоштовні продовження вичерпано")

    @override_settings(LISTING_FREE_RENEWALS=2)
    def test_limit_not_reached_allows_renewal(self):
        listing = approved(
            self.owner, status=S.EXPIRED, expires_at=timezone.now() - timedelta(days=1), free_renewals_used=1
        )
        self.assertEqual(self.renew(listing).status_code, 200)

    def test_active_far_from_the_end_cannot_be_renewed(self):
        listing = approved(self.owner, expires_at=timezone.now() + timedelta(days=20))
        self.assertEqual(self.renew(listing).status_code, 400)

    def test_active_near_the_end_adds_term_on_top_of_remaining(self):
        end = timezone.now() + timedelta(days=2)
        listing = approved(self.owner, expires_at=end)
        self.assertEqual(self.renew(listing).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)
        self.assertAlmostEqual(listing.expires_at, end + timedelta(days=expiry_days()), delta=timedelta(minutes=1))

    def test_renewal_resets_both_reminder_flags(self):
        listing = approved(
            self.owner,
            status=S.EXPIRED,
            expires_at=timezone.now() - timedelta(days=1),
            expiry_warned=True,
            expiry_final_warned=True,
        )
        self.renew(listing)
        listing.refresh_from_db()
        self.assertFalse(listing.expiry_warned)
        self.assertFalse(listing.expiry_final_warned)

    def test_blocked_listing_cannot_be_renewed(self):
        listing = approved(self.owner, status=S.EXPIRED, expires_at=timezone.now() - timedelta(days=1))
        block_listing(listing, make_moderator(), "spam", BlockedSource.MODERATOR)
        resp = self.renew(listing)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()["detail"], "Оголошення заблоковано модератором")
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.BLOCKED)

    def test_pending_and_sold_cannot_be_renewed(self):
        for status in (S.PENDING, S.SOLD, S.REJECTED):
            with self.subTest(status=status):
                listing = approved(self.owner, status=status, expires_at=timezone.now() - timedelta(days=1))
                self.assertEqual(self.renew(listing).status_code, 400)

    def test_other_user_gets_404(self):
        listing = approved(self.owner, status=S.EXPIRED, expires_at=timezone.now() - timedelta(days=1))
        self.assertEqual(self.renew(listing, auth_client(make_user())).status_code, 404)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.EXPIRED)

    def test_anonymous_gets_401(self):
        listing = approved(self.owner, status=S.EXPIRED)
        self.assertEqual(APIClient().post(f"{URL}{listing.pk}/renew/").status_code, 401)

    def test_expired_with_edit_goes_pending_and_renewal_does_not_publish(self):
        listing = approved(self.owner, status=S.EXPIRED, expires_at=timezone.now() - timedelta(days=1))
        resp = self.client.patch(detail(listing.pk), {"description": "new text"}, format="json")
        self.assertEqual(resp.status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)
        self.assertIsNone(listing.moderated_at)
        self.assertEqual(self.renew(listing).status_code, 400)  # pending is not renewable
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_service_rejects_renewal_after_listing_became_pending(self):
        listing = approved(self.owner, status=S.EXPIRED, expires_at=timezone.now() - timedelta(days=1))
        stale = LocalListing.objects.get(pk=listing.pk)
        LocalListing.objects.filter(pk=listing.pk).update(status=S.PENDING)
        with self.assertRaises(ListingActionError):
            renew_listing_free(stale)  # row is re-read under lock, stale status is not trusted


class SoftDeleteTests(APITestCase):
    def setUp(self):
        self.owner = make_user()
        self.client = auth_client(self.owner)

    def test_delete_keeps_deals_reviews_reports_conversations(self):
        listing = approved(self.owner)
        buyer = make_user()
        deal = Deal.objects.create(listing=listing, seller=self.owner, buyer=buyer, status=Deal.Status.CONFIRMED)
        review = Review.objects.create(deal=deal, author=buyer, target=self.owner, rating=5)
        report = Report.objects.create(reporter=buyer, listing=listing, reason="spam")
        conv = Conversation.objects.create(initiator=buyer, local_listing=listing)
        resp = self.client.delete(detail(listing.pk))
        self.assertEqual(resp.status_code, 204)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.DELETED)
        for obj in (deal, review, report, conv):
            self.assertTrue(type(obj).objects.filter(pk=obj.pk).exists())

    def test_deleted_listing_is_hidden_everywhere(self):
        listing = approved(self.owner)
        fan = make_user()
        Favorite.objects.create(user=fan, local_listing=listing)
        self.client.delete(detail(listing.pk))
        self.assertEqual(APIClient().get(detail(listing.pk)).status_code, 404)
        self.assertEqual(self.client.get(detail(listing.pk)).status_code, 404)
        self.assertEqual(APIClient().get(URL).json()["count"], 0)
        self.assertEqual(self.client.get("/api/v1/local/my-listings/").json()["count"], 0)
        self.assertEqual(self.client.get(f"/api/v1/local/my-listings/{listing.pk}/").status_code, 404)
        rows = auth_client(fan).get("/api/v1/favorites/").json()["results"]
        # 4.4 (05-S7): the deleted listing stays in the favorites list only as an "unavailable" stub
        self.assertEqual([(r["listing_id"], r["unavailable"]) for r in rows], [(listing.pk, True)])
        self.assertNotIn("title", rows[0])
        self.assertEqual(self.client.post(f"{URL}{listing.pk}/renew/").status_code, 404)

    def test_staff_can_still_open_deleted(self):
        listing = approved(self.owner)
        self.client.delete(detail(listing.pk))
        resp = auth_client(make_moderator()).get(detail(listing.pk))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "deleted")

    def test_hard_delete_with_deal_or_report_is_protected(self):
        for kind in ("deal", "report"):
            with self.subTest(kind=kind):
                listing = approved(self.owner)
                if kind == "deal":
                    Deal.objects.create(listing=listing, seller=self.owner, buyer=make_user())
                else:
                    Report.objects.create(reporter=make_user(), listing=listing, reason="spam")
                with self.assertRaises(ProtectedError):
                    listing.delete()

    def test_other_user_cannot_delete(self):
        listing = approved(self.owner, status=S.EXPIRED)
        self.assertEqual(auth_client(make_user()).delete(detail(listing.pk)).status_code, 404)  # not visible to them
        active = approved(make_user())
        self.assertEqual(auth_client(make_user()).delete(detail(active.pk)).status_code, 403)
        self.assertEqual(APIClient().delete(detail(listing.pk)).status_code, 401)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.EXPIRED)

    def test_blocked_listing_cannot_be_deleted_by_owner(self):
        listing = approved(self.owner)
        block_listing(listing, make_moderator(), "fraud", BlockedSource.MODERATOR)
        self.assertEqual(self.client.delete(detail(listing.pk)).status_code, 403)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.BLOCKED)

    def test_soft_delete_is_idempotent(self):
        listing = approved(self.owner)
        soft_delete_listing(listing)
        soft_delete_listing(listing)
        self.assertEqual(LocalListing.objects.get(pk=listing.pk).status, S.DELETED)


class RemoderationTests(APITestCase):
    def setUp(self):
        self.owner = make_user()
        self.client = auth_client(self.owner)

    def patch(self, listing, data):
        return self.client.patch(detail(listing.pk), data, format="json")

    def test_substantive_edit_sends_active_expired_hidden_to_pending(self):
        for status in (S.ACTIVE, S.EXPIRED, S.HIDDEN):
            with self.subTest(status=status):
                listing = approved(self.owner, status=status)
                self.assertEqual(self.patch(listing, {"description": "spam"}).status_code, 200)
                listing.refresh_from_db()
                self.assertEqual(listing.status, S.PENDING)
                self.assertIsNone(listing.moderated_at)

    def test_non_substantive_edit_keeps_status(self):
        listing = approved(self.owner, status=S.EXPIRED)
        self.patch(listing, {"mileage_km": 60000})
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.EXPIRED)

    def test_hidden_returns_to_active_when_unchanged(self):
        listing = approved(self.owner, status=S.HIDDEN)
        resp = self.patch(listing, {"status": "active"})
        self.assertEqual(resp.status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)

    def test_hidden_with_expired_term_cannot_return(self):
        listing = approved(self.owner, status=S.HIDDEN, expires_at=timezone.now() - timedelta(days=1))
        resp = self.patch(listing, {"status": "active"})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["status"], ["Термін дії закінчився, продовжте оголошення"])

    def test_hidden_with_edit_and_return_goes_pending(self):
        listing = approved(self.owner, status=S.HIDDEN)
        self.patch(listing, {"status": "active", "description": "something else"})
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_sold_is_final(self):
        listing = approved(self.owner, status=S.SOLD)
        self.assertEqual(self.patch(listing, {"status": "active"}).status_code, 400)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.SOLD)

    def test_expired_cannot_be_activated_by_patch(self):
        listing = approved(self.owner, status=S.EXPIRED)
        self.assertEqual(self.patch(listing, {"status": "active"}).status_code, 400)

    def test_pending_cannot_go_sold(self):  # B11
        listing = make_local_listing(self.owner, status=S.PENDING)
        self.assertEqual(self.patch(listing, {"status": "sold"}).status_code, 400)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_rejected_cannot_go_sold(self):  # B11
        listing = make_local_listing(self.owner, status=S.REJECTED, moderated_at=timezone.now())
        self.assertEqual(self.patch(listing, {"status": "sold"}).status_code, 400)

    def test_pending_hidden_then_active_goes_back_to_pending_not_active(self):  # B11
        listing = make_local_listing(self.owner, status=S.PENDING)
        self.assertEqual(self.patch(listing, {"status": "hidden"}).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.HIDDEN)
        self.assertEqual(self.patch(listing, {"status": "active"}).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_edited_pending_with_old_approval_cannot_skip_moderation_via_hidden(self):
        listing = approved(self.owner)
        self.patch(listing, {"description": "edited"})  # active -> pending, approval mark cleared
        self.patch(listing, {"status": "hidden"})
        self.patch(listing, {"status": "active"})
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_rejected_hidden_then_active_goes_pending(self):
        listing = make_local_listing(self.owner, status=S.REJECTED, moderated_at=timezone.now())
        self.patch(listing, {"status": "hidden"})
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.HIDDEN)
        self.patch(listing, {"status": "active"})
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_owner_cannot_set_blocked_or_deleted(self):
        listing = approved(self.owner)
        self.assertEqual(self.patch(listing, {"status": "blocked"}).status_code, 403)
        self.assertEqual(self.patch(listing, {"status": "deleted"}).status_code, 400)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)


class PhotoRemoderationTests(APITestCase):
    def setUp(self):
        use_temp_media(self)
        self.owner = make_user()
        self.client = auth_client(self.owner)
        self.listing = approved(self.owner)
        self.first = self._add_image(primary=True)
        self.second = self._add_image(primary=False)

    def _add_image(self, primary):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return LocalListingImage.objects.create(
            listing=self.listing,
            is_primary=primary,
            image=SimpleUploadedFile("a.jpg", image_bytes(), content_type="image/jpeg"),
        )

    def assert_pending_and_gone_from_catalog(self):
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.PENDING)
        self.assertEqual(APIClient().get(URL).json()["count"], 0)

    def test_upload_goes_pending(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        resp = self.client.post(
            f"{URL}{self.listing.pk}/images/",
            {"images": SimpleUploadedFile("n.jpg", image_bytes(), content_type="image/jpeg")},
            format="multipart",
        )
        self.assertEqual(resp.status_code, 201)
        self.assert_pending_and_gone_from_catalog()

    def test_delete_goes_pending(self):
        resp = self.client.delete(f"{URL}{self.listing.pk}/images/{self.second.pk}/")
        self.assertEqual(resp.status_code, 204)
        self.assert_pending_and_gone_from_catalog()

    def test_changing_primary_goes_pending(self):
        resp = self.client.patch(f"{URL}{self.listing.pk}/images/{self.second.pk}/", {"is_primary": True})
        self.assertEqual(resp.status_code, 200)
        self.assert_pending_and_gone_from_catalog()

    def test_setting_the_same_primary_changes_nothing(self):
        self.client.patch(f"{URL}{self.listing.pk}/images/{self.first.pk}/", {"is_primary": True})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)

    def test_expired_photo_change_goes_pending(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=S.EXPIRED)
        self.client.delete(f"{URL}{self.listing.pk}/images/{self.second.pk}/")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.PENDING)

    def test_deleted_listing_photos_are_not_reachable(self):
        soft_delete_listing(self.listing)
        self.assertEqual(self.client.delete(f"{URL}{self.listing.pk}/images/{self.second.pk}/").status_code, 404)


class PromoteStatusTests(APITestCase):
    def setUp(self):
        self.owner = make_user()
        self.client = auth_client(self.owner)
        self.top = PromotionTariff.objects.create(code="t-top", name="TOP", type="top", price="10", is_confirmed=True)

    def promote(self, listing, code="t-top"):
        return self.client.post(f"{URL}{listing.pk}/promote/", {"tariff": code}, format="json")

    def test_only_active_listing_can_be_promoted_and_no_payment_is_created(self):
        from payments.models import Payment

        for status in (S.PENDING, S.REJECTED, S.HIDDEN, S.SOLD, S.EXPIRED, S.BLOCKED, S.DELETED):
            with self.subTest(status=status):
                listing = approved(self.owner, status=status)
                resp = self.promote(listing)
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(resp.json()["detail"], "Просування доступне лише для активних оголошень")
        self.assertEqual(Payment.objects.count(), 0)

    def test_renew_tariff_is_deactivated_by_migration(self):
        tariff = PromotionTariff.objects.filter(type="renew")
        self.assertFalse(tariff.filter(active=True).exists())
        listing = approved(self.owner, status=S.EXPIRED)
        PromotionTariff.objects.create(code="old-renew", name="R", type="renew", price="5", active=False)
        self.assertEqual(self.promote(listing, "old-renew").status_code, 404)

    def test_tariff_list_has_no_renew(self):
        PromotionTariff.objects.create(code="r1", name="R", type="renew", price="5", active=False)
        codes = [t["code"] for t in APIClient().get("/api/v1/local/tariffs/").json()]
        self.assertNotIn("r1", codes)

    @override_settings(PAYMENTS_ENABLED=False)
    def test_promote_closed_when_payments_disabled(self):
        listing = approved(self.owner)
        self.assertEqual(self.promote(listing).status_code, 404)


class BlockedTests(APITestCase):
    def setUp(self):
        self.owner = make_user()
        self.client = auth_client(self.owner)
        self.moderator = make_moderator()
        self.listing = approved(self.owner)

    def block(self, source=BlockedSource.MODERATOR, listing=None):
        return block_listing(listing or self.listing, self.moderator, "Fake photos", source)

    def test_block_writes_state_and_audit(self):
        self.block()
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.BLOCKED)
        self.assertEqual(self.listing.status_before_block, S.ACTIVE)
        self.assertEqual(self.listing.blocked_reason, "Fake photos")
        self.assertEqual(self.listing.blocked_source, "moderator")
        self.assertIsNotNone(self.listing.blocked_at)
        row = AuditLog.objects.get(action=AuditAction.LISTING_BLOCK)
        self.assertEqual(row.reason, "Fake photos")
        self.assertEqual(row.before, {"status": "active"})
        self.assertEqual(row.after, {"status": "blocked", "source": "moderator"})
        self.assertEqual(row.actor_id, self.moderator.pk)

    def test_block_requires_reason(self):
        for reason in ("", "   "):
            with self.subTest(reason=reason), self.assertRaises(ValidationError):
                block_listing(self.listing, self.moderator, reason, BlockedSource.MODERATOR)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.LISTING_BLOCK).exists())

    def test_block_requires_moderation_right_in_the_service(self):
        for actor in (self.owner, make_staff(), make_user()):
            with self.subTest(actor=actor.pk), self.assertRaises(DjangoPermissionDenied):
                block_listing(self.listing, actor, "x", BlockedSource.REPORT)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)

    def test_block_is_idempotent_and_does_not_overwrite_status_before(self):
        self.block()
        self.block()
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status_before_block, S.ACTIVE)
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.LISTING_BLOCK).count(), 1)

    def test_blocked_is_404_publicly_and_owner_sees_it_with_reason(self):
        self.block()
        self.assertEqual(APIClient().get(detail(self.listing.pk)).status_code, 404)
        self.assertEqual(auth_client(make_user()).get(detail(self.listing.pk)).status_code, 404)
        self.assertEqual(APIClient().get(f"{detail(self.listing.pk)}contact/").status_code, 401)
        self.assertEqual(auth_client(make_user()).get(f"{detail(self.listing.pk)}contact/").status_code, 404)
        self.assertEqual(APIClient().get(URL).json()["count"], 0)
        resp = self.client.get(detail(self.listing.pk))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["blocked_reason"], "Fake photos")

    def test_reason_is_not_given_to_a_stranger_who_can_somehow_see_it(self):
        # moderator sees it, an ordinary user never gets the reason from the detail serializer
        self.block()
        self.assertEqual(
            auth_client(self.moderator).get(detail(self.listing.pk)).json()["blocked_reason"], "Fake photos"
        )

    def test_owner_cannot_unblock_edit_hide_or_photo(self):
        self.block()
        for data in ({"status": "active"}, {"status": "hidden"}, {"description": "x"}, {"mileage_km": 1}):
            with self.subTest(data=data):
                self.assertEqual(self.client.patch(detail(self.listing.pk), data, format="json").status_code, 403)
        self.assertEqual(self.client.delete(f"{detail(self.listing.pk)}images/1/").status_code, 403)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.BLOCKED)

    def test_hidden_listing_returns_to_active_but_blocked_does_not(self):
        hidden = approved(self.owner, status=S.HIDDEN)
        self.assertEqual(self.client.patch(detail(hidden.pk), {"status": "active"}, format="json").status_code, 200)

    def test_unblock_restores_previous_status_and_audits(self):
        hidden = approved(self.owner, status=S.HIDDEN)
        self.block(listing=hidden)
        unblock_listing(hidden, self.moderator)
        hidden.refresh_from_db()
        self.assertEqual(hidden.status, S.HIDDEN)
        self.assertEqual((hidden.blocked_reason, hidden.blocked_source, hidden.status_before_block), ("", "", ""))
        row = AuditLog.objects.get(action=AuditAction.LISTING_UNBLOCK)
        self.assertEqual((row.before["status"], row.after["status"]), ("blocked", "hidden"))

    def test_unblock_requires_right_in_the_service(self):
        self.block()
        for actor in (self.owner, make_staff(), make_user()):
            with self.subTest(actor=actor.pk), self.assertRaises(DjangoPermissionDenied):
                unblock_listing(self.listing, actor)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.BLOCKED)
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.LISTING_UNBLOCK).exists())

    def test_superuser_can_unblock(self):
        self.block()
        unblock_listing(self.listing, make_staff(superuser=True))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)

    def test_unblock_after_term_passed_goes_to_archive_not_catalog(self):
        self.block()
        LocalListing.objects.filter(pk=self.listing.pk).update(expires_at=timezone.now() - timedelta(days=1))
        self.listing.refresh_from_db()
        unblock_listing(self.listing, self.moderator)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.EXPIRED)

    def test_expire_task_does_not_touch_blocked_or_hidden(self):  # bypass "blocked -> expired -> restore"
        self.block()
        LocalListing.objects.filter(pk=self.listing.pk).update(expires_at=timezone.now() - timedelta(days=1))
        hidden = approved(self.owner, status=S.HIDDEN, expires_at=timezone.now() - timedelta(days=1))
        expire_listings()
        self.listing.refresh_from_db()
        hidden.refresh_from_db()
        self.assertEqual(self.listing.status, S.BLOCKED)
        self.assertEqual(hidden.status, S.HIDDEN)

    def test_cannot_block_sold_or_deleted(self):
        for status in (S.SOLD, S.DELETED, S.REJECTED):
            with self.subTest(status=status), self.assertRaises(ValidationError):
                self.block(listing=approved(self.owner, status=status))


class UserBanTests(APITestCase):
    def test_ban_blocks_listings_and_unban_restores_only_ban_blocks(self):
        from users.services import block_user, unblock_user

        admin = make_staff(superuser=True)
        owner = make_user()
        active = approved(owner)
        pending = make_local_listing(owner, status=S.PENDING)
        by_moderator = approved(owner)
        block_listing(by_moderator, make_moderator(), "fraud", BlockedSource.MODERATOR)
        by_report = approved(owner)
        block_listing(by_report, make_moderator(), "complaint", BlockedSource.REPORT)

        block_user(owner, admin, "abuse")
        for listing in (active, pending):
            listing.refresh_from_db()
            self.assertEqual(listing.status, S.BLOCKED)
            self.assertEqual(listing.blocked_source, "user_ban")
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.LISTING_BLOCK).count(), 4)

        unblock_user(owner, admin, "appeal accepted")
        for listing, expected in (
            (active, S.ACTIVE),
            (pending, S.PENDING),
            (by_moderator, S.BLOCKED),
            (by_report, S.BLOCKED),
        ):
            listing.refresh_from_db()
            self.assertEqual(listing.status, expected)

    def test_unban_with_passed_term_goes_to_archive(self):
        from users.services import block_user, unblock_user

        admin = make_staff(superuser=True)
        owner = make_user()
        listing = approved(owner)
        block_user(owner, admin, "abuse")
        LocalListing.objects.filter(pk=listing.pk).update(expires_at=timezone.now() - timedelta(hours=1))
        unblock_user(owner, admin, "ok")
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.EXPIRED)


class SoldTests(APITestCase):
    def setUp(self):
        self.owner = make_user()
        self.client = auth_client(self.owner)
        self.listing = approved(self.owner)

    def patch(self, data):
        return self.client.patch(detail(self.listing.pk), data, format="json")

    def test_survey_options_are_seeded_in_order(self):
        resp = APIClient().get("/api/v1/local/sold-where-options/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            [o["title"] for o in resp.json()],
            ["На AUTOforYOU", "На іншому сайті", "Знайомим / офлайн", "Передумав продавати", "Не хочу відповідати"],
        )

    def test_inactive_option_is_not_listed_and_new_one_appears(self):
        SoldWhereOption.objects.filter(code="offline").update(is_active=False)
        SoldWhereOption.objects.create(code="forum", title="На форумі", sort_order=99)
        titles = [o["title"] for o in APIClient().get("/api/v1/local/sold-where-options/").json()]
        self.assertNotIn("Знайомим / офлайн", titles)
        self.assertEqual(titles[-1], "На форумі")

    def test_sold_off_site_with_survey(self):
        option = SoldWhereOption.objects.get(code="other_site")
        resp = self.patch({"status": "sold", "sold_channel": "off_site", "sold_where": option.pk})
        self.assertEqual(resp.status_code, 200)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.SOLD)
        self.assertEqual(self.listing.sold_channel, "off_site")
        self.assertEqual(self.listing.sold_where, option)
        self.assertIsNotNone(self.listing.sold_at)

    def test_survey_can_be_skipped(self):
        self.assertEqual(self.patch({"status": "sold"}).status_code, 200)
        self.listing.refresh_from_db()
        self.assertIsNone(self.listing.sold_where)
        self.assertEqual(self.listing.sold_channel, "off_site")
        self.assertIsNotNone(self.listing.sold_at)

    def test_survey_without_sold_status_is_rejected(self):
        option = SoldWhereOption.objects.get(code="other_site")
        self.assertEqual(self.patch({"sold_where": option.pk}).status_code, 400)
        self.assertEqual(self.patch({"status": "hidden", "sold_where": option.pk}).status_code, 400)
        self.assertEqual(self.patch({"sold_channel": "off_site"}).status_code, 400)

    def test_unknown_or_inactive_option_is_rejected(self):
        self.assertEqual(self.patch({"status": "sold", "sold_where": 999999}).status_code, 400)
        option = SoldWhereOption.objects.get(code="offline")
        option.is_active = False
        option.save()
        self.assertEqual(self.patch({"status": "sold", "sold_where": option.pk}).status_code, 400)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)

    def test_saved_answer_survives_deactivation_and_used_option_cannot_be_deleted(self):
        option = SoldWhereOption.objects.get(code="offline")
        self.patch({"status": "sold", "sold_where": option.pk})
        option.is_active = False
        option.save()
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.sold_where_id, option.pk)
        with self.assertRaises(ProtectedError):
            option.delete()

    def test_sold_page_is_public_without_phone_and_contact_is_404(self):
        self.patch({"status": "sold"})
        resp = APIClient().get(detail(self.listing.pk))
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "sold")
        self.assertIsNone(body["contact_phone"])
        self.assertFalse(body["sold_noindex"])
        self.assertEqual(auth_client(make_user()).get(f"{detail(self.listing.pk)}contact/").status_code, 404)
        self.assertEqual(APIClient().get(URL).json()["count"], 0)  # sold is not in the catalog

    @override_settings(LOCAL_LISTING_SOLD_NOINDEX_DAYS=90)
    def test_noindex_after_configured_days(self):
        self.patch({"status": "sold"})
        LocalListing.objects.filter(pk=self.listing.pk).update(sold_at=timezone.now() - timedelta(days=89))
        self.assertFalse(APIClient().get(detail(self.listing.pk)).json()["sold_noindex"])
        LocalListing.objects.filter(pk=self.listing.pk).update(sold_at=timezone.now() - timedelta(days=91))
        self.assertTrue(APIClient().get(detail(self.listing.pk)).json()["sold_noindex"])

    def test_noindex_days_from_site_settings_override_env(self):
        from site_settings.models import SiteSettings

        self.patch({"status": "sold"})
        LocalListing.objects.filter(pk=self.listing.pk).update(sold_at=timezone.now() - timedelta(days=10))
        settings_row = SiteSettings.load()
        settings_row.listing_sold_noindex_days = 5
        settings_row.save()
        self.assertTrue(APIClient().get(detail(self.listing.pk)).json()["sold_noindex"])

    def test_other_non_active_listing_is_still_hidden_from_strangers(self):
        for status in (S.PENDING, S.HIDDEN, S.EXPIRED, S.REJECTED):
            with self.subTest(status=status):
                listing = approved(self.owner, status=status)
                self.assertEqual(APIClient().get(detail(listing.pk)).status_code, 404)


class AdminStatusTests(TestCase):
    def test_status_is_read_only_in_the_change_form(self):
        from django.contrib import admin as dj_admin
        from django.test import RequestFactory

        admin_user = make_staff(superuser=True)
        listing = approved(make_user())
        model_admin = dj_admin.site._registry[LocalListing]
        request = RequestFactory().get("/")
        request.user = admin_user
        self.assertIn("status", model_admin.get_readonly_fields(request, listing))
        self.assertNotIn("status", model_admin.get_readonly_fields(request, None))  # seeding keeps the choice

    def test_post_with_another_status_does_not_change_it(self):
        listing = make_local_listing(make_user(), status=S.PENDING)
        self.client.force_login(make_staff(superuser=True))
        url = f'/admin/local_listings/locallisting/{listing.pk}/change/'
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        data = admin_form_data(page.context['adminform'].form, page.context['inline_admin_formsets'])
        data['status'] = 'active'
        self.assertEqual(self.client.post(url, data).status_code, 302)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)


class RemindersTests(TestCase):
    def setUp(self):
        self.owner = make_user()

    def notifications(self, code):
        return Notification.objects.filter(user=self.owner, type=code)

    def test_expiring_reminder_once_with_setting_driven_threshold(self):
        listing = approved(self.owner, expires_at=timezone.now() + timedelta(days=2, hours=1))
        far = approved(self.owner, expires_at=timezone.now() + timedelta(days=10))
        with mock.patch("integrations.tasks.send_notification.delay") as tg, self.captureOnCommitCallbacks(execute=True):
            warn_expiring_listings()
            warn_expiring_listings()
        self.assertEqual(self.notifications("listing_expiring").count(), 1)
        self.assertEqual(tg.call_count, 1)
        listing.refresh_from_db()
        far.refresh_from_db()
        self.assertTrue(listing.expiry_warned)
        self.assertFalse(far.expiry_warned)

    @override_settings(LOCAL_LISTING_EXPIRY_WARN_DAYS=15)
    def test_threshold_comes_from_settings(self):
        approved(self.owner, expires_at=timezone.now() + timedelta(days=10))
        warn_expiring_listings()
        self.assertEqual(self.notifications("listing_expiring").count(), 1)

    def test_threshold_from_site_settings_beats_env(self):
        from site_settings.models import SiteSettings

        approved(self.owner, expires_at=timezone.now() + timedelta(days=2))
        row = SiteSettings.load()
        row.listing_expiry_warn_days = 1
        row.save()
        warn_expiring_listings()
        self.assertEqual(self.notifications("listing_expiring").count(), 0)

    def test_day_of_expiry_reminder_sent_once_and_replaces_the_early_one(self):
        # expires later today (local day): one "expires today" message, no second "expiring" message
        now = timezone.now()
        end_of_day = timezone.localtime(now).replace(hour=23, minute=59, second=0, microsecond=0)
        if end_of_day <= now + timedelta(minutes=1):
            self.skipTest("too close to midnight")
        listing = approved(self.owner, expires_at=end_of_day)
        with mock.patch("integrations.tasks.send_notification.delay") as tg, self.captureOnCommitCallbacks(execute=True):
            warn_expiring_listings()
            warn_expiring_listings()
        self.assertEqual(self.notifications("listing_expires_today").count(), 1)
        self.assertEqual(self.notifications("listing_expiring").count(), 0)
        self.assertEqual(tg.call_count, 1)
        listing.refresh_from_db()
        self.assertTrue(listing.expiry_final_warned)

    def test_day_of_expiry_reminder_can_be_switched_off(self):
        from site_settings.models import SiteSettings

        end_of_day = timezone.localtime(timezone.now()).replace(hour=23, minute=59, second=0, microsecond=0)
        if end_of_day <= timezone.now() + timedelta(minutes=1):
            self.skipTest("too close to midnight")
        approved(self.owner, expires_at=end_of_day)
        row = SiteSettings.load()
        row.listing_expiry_remind_on_day = False
        row.save()
        warn_expiring_listings()
        self.assertEqual(self.notifications("listing_expires_today").count(), 0)

    def test_hidden_and_blocked_get_no_reminders(self):
        soon = timezone.now() + timedelta(hours=1)
        approved(self.owner, status=S.HIDDEN, expires_at=soon)
        blocked = approved(self.owner, expires_at=soon)
        block_listing(blocked, make_moderator(), "x", BlockedSource.MODERATOR)
        warn_expiring_listings()
        self.assertEqual(Notification.objects.filter(user=self.owner).count(), 0)

    def test_failure_on_one_listing_is_logged_and_does_not_stop_the_rest(self):
        first = approved(self.owner, expires_at=timezone.now() + timedelta(days=1))
        second = approved(self.owner, expires_at=timezone.now() + timedelta(days=2))
        real = __import__("notifications.services", fromlist=["notify"]).notify
        calls = []

        def flaky(user_id, code, context, link="", **kw):
            calls.append(context["listing"])
            if len(calls) == 1:
                raise RuntimeError("smtp down")
            return real(user_id, code, context, link, **kw)

        with (
            mock.patch("notifications.services.notify", side_effect=flaky),
            self.assertLogs("local_listings.tasks", level="ERROR") as logs,
        ):
            result = warn_expiring_listings()
        self.assertIn("errors=1", result)
        self.assertNotIn(self.owner.email, "\n".join(logs.output))
        flags = sorted(
            LocalListing.objects.filter(pk__in=[first.pk, second.pk]).values_list("expiry_warned", flat=True)
        )
        self.assertEqual(flags, [False, True])

    def test_expiring_reminder_is_also_emailed_once_with_unsubscribe_link(self):
        approved(self.owner, expires_at=timezone.now() + timedelta(days=2, hours=1))
        with mock.patch("integrations.tasks.send_notification.delay"):
            warn_expiring_listings()
            warn_expiring_listings()
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [self.owner.email])
        title = self.notifications("listing_expiring").get().title
        self.assertEqual(message.subject, title)
        self.assertIn("/me/local-listings", message.body)
        self.assertIn("/unsubscribe/", message.body)
        self.assertIn("List-Unsubscribe", message.extra_headers)

    def test_day_of_expiry_reminder_is_emailed_with_its_own_template(self):
        end_of_day = timezone.localtime(timezone.now()).replace(hour=23, minute=59, second=0, microsecond=0)
        if end_of_day <= timezone.now() + timedelta(minutes=1):
            self.skipTest("too close to midnight")
        approved(self.owner, expires_at=end_of_day)
        with mock.patch("integrations.tasks.send_notification.delay"):
            warn_expiring_listings()
        self.assertEqual(mail.outbox[0].subject, self.notifications("listing_expires_today").get().title)

    def test_unsubscribed_owner_gets_in_app_but_no_email(self):
        approved(self.owner, expires_at=timezone.now() + timedelta(days=2, hours=1))
        EmailUnsubscribe.objects.create(user=self.owner, kind="listing_expiring")
        with mock.patch("integrations.tasks.send_notification.delay"):
            warn_expiring_listings()
        self.assertEqual(self.notifications("listing_expiring").count(), 1)
        self.assertEqual(mail.outbox, [])

    def test_no_email_for_unverified_banned_or_deleting_owner(self):
        soon = timezone.now() + timedelta(days=2, hours=1)
        unverified = make_user(verified=False)
        banned = make_user()
        banned.is_banned = True
        banned.save()
        deleting = make_user()
        deleting.deletion_scheduled_at = timezone.now()
        deleting.save()
        for owner in (unverified, banned, deleting):
            approved(owner, expires_at=soon)
        with mock.patch("integrations.tasks.send_notification.delay"):
            warn_expiring_listings()
        self.assertEqual(mail.outbox, [])

    def test_email_failure_keeps_the_flag_and_does_not_repeat_in_app(self):
        listing = approved(self.owner, expires_at=timezone.now() + timedelta(days=2, hours=1))
        with (
            mock.patch("integrations.tasks.send_notification.delay"),
            mock.patch("notifications.deferred.send_email", side_effect=RuntimeError("smtp down")),
            self.assertLogs("local_listings.tasks", level="ERROR") as logs,
        ):
            result = warn_expiring_listings()
            warn_expiring_listings()
        self.assertIn("warned=1", result)
        self.assertNotIn(self.owner.email, "\n".join(logs.output))
        listing.refresh_from_db()
        self.assertTrue(listing.expiry_warned)
        self.assertEqual(self.notifications("listing_expiring").count(), 1)

    def test_expire_task_notifies_with_free_restore_text(self):
        listing = approved(self.owner, expires_at=timezone.now() - timedelta(minutes=1))
        expire_listings()
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.EXPIRED)
        note = self.notifications("listing_expired").get()
        self.assertIn("Відновити", note.text)
        self.assertNotIn("платн", note.text.lower())

    def test_templates_exist_in_the_database(self):
        from notifications.models import NotificationTemplate

        codes = set(NotificationTemplate.objects.values_list("code", flat=True))
        self.assertLessEqual({"listing_expiring", "listing_expires_today", "listing_expired"}, codes)


class MigrationDataTests(TestCase):
    def test_renew_tariffs_are_inactive_after_migrations(self):
        # seed_promotion_tariffs (0004) creates RENEW rows; 0019 must have switched them off
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        executor = MigrationExecutor(connection)
        self.assertIn(("local_listings", "0019_deactivate_renew_tariff"), executor.loader.applied_migrations)
        self.assertFalse(PromotionTariff.objects.filter(type="renew", active=True).exists())


class AuthMatrixTests(APITestCase):
    def test_new_endpoints_401_anonymous_and_404_stranger(self):
        listing = approved(make_user(), status=S.EXPIRED)
        self.assertEqual(APIClient().post(f"{URL}{listing.pk}/renew/").status_code, 401)
        self.assertEqual(auth_client(make_user()).post(f"{URL}{listing.pk}/renew/").status_code, 404)
        self.assertEqual(APIClient().delete(detail(listing.pk)).status_code, 401)
        self.assertEqual(auth_client(make_user()).delete(detail(listing.pk)).status_code, 404)  # not visible to them
        active = approved(make_user())
        self.assertEqual(auth_client(make_user()).delete(detail(active.pk)).status_code, 403)


class AdminUnblockActionTests(TestCase):
    """L1: a moderator lifts a block made from a report in the admin."""

    URL = '/admin/local_listings/locallisting/'

    def setUp(self):
        self.owner = make_user()
        self.moderator = make_moderator()
        self.client.force_login(self.moderator)

    def blocked(self, source=BlockedSource.REPORT, owner=None):
        listing = approved(owner or self.owner)
        block_listing(listing, make_moderator(), 'x', source)
        return listing

    def unblock(self, *listings):
        data = {'action': 'unblock', '_selected_action': [listing.pk for listing in listings]}
        response = self.client.post(self.URL, data, follow=True)
        self.assertEqual(response.status_code, 200)
        for listing in listings:
            listing.refresh_from_db()

    def test_report_block_is_lifted_and_audited(self):
        listing = self.blocked()
        self.unblock(listing)
        self.assertEqual(listing.status, S.ACTIVE)
        entry = AuditLog.objects.get(action=AuditAction.LISTING_UNBLOCK)
        self.assertEqual(entry.actor, self.moderator)

    def test_block_by_the_owners_ban_stays(self):
        listing = self.blocked(BlockedSource.USER_BAN)
        self.unblock(listing)
        self.assertEqual(listing.status, S.BLOCKED)

    def test_report_block_of_a_banned_owner_stays(self):
        listing = self.blocked()
        self.owner.is_banned = True
        self.owner.save(update_fields=['is_banned'])
        self.unblock(listing)
        self.assertEqual(listing.status, S.BLOCKED)

    def test_own_listing_is_left_to_another_moderator(self):
        listing = self.blocked(owner=self.moderator)
        self.unblock(listing)
        self.assertEqual(listing.status, S.BLOCKED)

    def test_staff_without_the_moderation_permission_cannot(self):
        listing = self.blocked()
        clerk = make_staff()
        clerk.user_permissions.set(Permission.objects.filter(
            codename__in=['view_locallisting', 'change_locallisting']))
        self.client.force_login(clerk)
        self.unblock(listing)
        self.assertEqual(listing.status, S.BLOCKED)


class TermTimingTests(TestCase):
    """L6: the term is honoured within minutes, and terms of the early hours are still reminded about."""

    def setUp(self):
        self.owner = make_user()
        self.midnight = timezone.localtime(timezone.now()).replace(hour=0, minute=0, second=0, microsecond=0)

    def at(self, **delta):
        return mock.patch('django.utils.timezone.now', return_value=self.midnight + timedelta(**delta))

    def codes(self):
        return list(Notification.objects.filter(user=self.owner).values_list('type', flat=True))

    def test_evening_run_reminds_only_about_the_first_hours_of_tomorrow(self):
        tonight = approved(self.owner, expires_at=self.midnight + timedelta(hours=23))
        early = approved(self.owner, expires_at=self.midnight + timedelta(days=1, hours=3))
        later = approved(self.owner, expires_at=self.midnight + timedelta(days=1, hours=15))
        soon = approved(self.owner, expires_at=self.midnight + timedelta(days=2))
        with self.at(hours=19):
            warn_expiring_listings(evening=True)
        for listing in (tonight, early, later, soon):
            listing.refresh_from_db()
        self.assertEqual(
            [tonight.expiry_final_warned, early.expiry_final_warned, later.expiry_final_warned, soon.expiry_warned],
            [False, True, False, False])
        self.assertEqual(self.codes(), ['listing_expires_tomorrow'])
        note = Notification.objects.get(user=self.owner)
        self.assertIn('завтра зранку', note.title)
        self.assertEqual([letter.subject for letter in mail.outbox], [note.title])

    def test_morning_run_does_not_repeat_the_evening_reminder(self):
        approved(self.owner, expires_at=self.midnight + timedelta(days=1, hours=9, minutes=25))
        with self.at(hours=19):
            warn_expiring_listings(evening=True)
        with self.at(days=1, hours=9, minutes=15):
            warn_expiring_listings()
        self.assertEqual(self.codes(), ['listing_expires_tomorrow'])

    def test_term_prolonged_between_the_runs_gets_no_second_reminder(self):
        listing = approved(self.owner, expires_at=self.midnight + timedelta(days=1, hours=3))
        with self.at(hours=19):
            warn_expiring_listings(evening=True)
        with self.at(hours=20):
            renew_listing_free(listing, self.owner)
        with self.at(days=1, hours=9, minutes=15):
            warn_expiring_listings()
        self.assertEqual(self.codes(), ['listing_expires_tomorrow'])

    def test_overlapping_reminder_runs_send_once(self):
        for hours in (1, 2):
            approved(self.owner, expires_at=self.midnight + timedelta(days=1, hours=hours))
        real = __import__('notifications.services', fromlist=['notify']).notify
        overlaps = []

        def notify_while_the_next_run_starts(*args, **kwargs):
            if not overlaps:
                overlaps.append(True)
                warn_expiring_listings(evening=True)
            return real(*args, **kwargs)

        with self.at(hours=19), mock.patch('notifications.services.notify', notify_while_the_next_run_starts):
            warn_expiring_listings(evening=True)
        self.assertEqual(self.codes(), ['listing_expires_tomorrow'] * 2)
        self.assertEqual(len(mail.outbox), 2)

    def test_failed_reminder_releases_the_claim_for_the_next_run(self):
        listing = approved(self.owner, expires_at=self.midnight + timedelta(days=1, hours=3))
        with self.at(hours=19), mock.patch('notifications.services.notify', side_effect=RuntimeError):
            with self.assertLogs('local_listings.tasks', 'ERROR'):
                warn_expiring_listings(evening=True)
        listing.refresh_from_db()
        self.assertFalse(listing.expiry_final_warned)
        with self.at(hours=19, minutes=30):
            warn_expiring_listings(evening=True)
        self.assertEqual(self.codes(), ['listing_expires_tomorrow'])

    def test_renewed_term_gets_its_own_reminder_in_its_own_time(self):
        listing = approved(self.owner, expires_at=self.midnight + timedelta(days=1, hours=3))
        with self.at(hours=19):
            warn_expiring_listings(evening=True)
        with self.at(hours=20):
            renew_listing_free(listing, self.owner)
        listing.refresh_from_db()
        day_before = timezone.localtime(listing.expires_at) - timedelta(days=1)
        with mock.patch('django.utils.timezone.now', return_value=day_before.replace(hour=19, minute=0)):
            warn_expiring_listings(evening=True)
        self.assertEqual(self.codes(), ['listing_expires_tomorrow'] * 2)

    def test_evening_run_respects_the_expiry_day_switch(self):
        row = SiteSettings.load()
        row.listing_expiry_remind_on_day = False
        row.save()
        approved(self.owner, expires_at=self.midnight + timedelta(days=1, hours=3))
        with self.at(hours=19):
            warn_expiring_listings(evening=True)
        self.assertEqual(self.codes(), [])

    def test_evening_reminder_follows_the_notification_preferences(self):
        NotificationPreference.objects.create(user=self.owner, muted=['my_ads:site'])
        EmailUnsubscribe.objects.create(user=self.owner, kind='listing_expiring')
        approved(self.owner, expires_at=self.midnight + timedelta(days=1, hours=3))
        with self.at(hours=19):
            warn_expiring_listings(evening=True)
        self.assertEqual((self.codes(), len(mail.outbox)), ([], 0))

    def test_repeated_runs_expire_and_notify_once(self):
        approved(self.owner, expires_at=self.midnight + timedelta(hours=3))
        with self.at(hours=3, minutes=7):
            expire_listings()
            expire_listings()
        self.assertEqual(self.codes(), ['listing_expired'])

    def test_a_run_overlapping_the_previous_one_does_not_notify_twice(self):
        for hours in (1, 2):
            approved(self.owner, expires_at=self.midnight + timedelta(hours=hours))
        real = __import__('notifications.services', fromlist=['notify']).notify
        overlaps = []

        def notify_while_the_next_run_starts(*args, **kwargs):
            if not overlaps:
                overlaps.append(True)
                expire_listings()
            return real(*args, **kwargs)

        with self.at(hours=3), mock.patch('notifications.services.notify', notify_while_the_next_run_starts):
            expire_listings()
        self.assertEqual(self.codes(), ['listing_expired', 'listing_expired'])

    def test_beat_runs_both_often_enough(self):
        schedule = settings.CELERY_BEAT_SCHEDULE
        self.assertEqual(schedule['expire-listings-daily']['schedule'].minute, {7, 22, 37, 52})
        self.assertEqual(len(schedule['expire-listings-daily']['schedule'].hour), 24)
        evening = schedule['warn-early-expiring-listings-evening']
        self.assertEqual((evening['schedule'].hour, evening['kwargs']), ({19}, {'evening': True}))
