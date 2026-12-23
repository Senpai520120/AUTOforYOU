"""Task 4.3a security review fixes: sold bypasses, deal confirmation, report block, migration, promo expiry, favorites."""

import importlib
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from audit.models import AuditAction, AuditLog
from deals.models import Deal
from deals.services import confirm_deal
from favorites.models import Favorite
from payments.models import Payment
from payments.services import apply_payment_effect
from tests.factories import auth_client, catalog_ids, make_local_listing, make_moderator, make_staff, make_user
from tests.test_uploads import image_bytes, use_temp_media

from .models import BlockedSource, LocalListing, LocalListingImage, PromotionTariff
from .services import block_listing, unblock_listing

S = LocalListing.Status
URL = "/api/v1/local/listings/"


def approved(owner, status=S.ACTIVE, **kw):
    kw.setdefault("moderated_at", timezone.now() - timedelta(days=1))
    kw.setdefault("expires_at", timezone.now() + timedelta(days=30))
    return make_local_listing(owner, status=status, **kw)


class SoldBypassTests(APITestCase):
    def setUp(self):
        self.owner = make_user()
        self.client = auth_client(self.owner)

    def patch(self, listing, data):
        return self.client.patch(f"{URL}{listing.pk}/", data, format="json")

    def test_sold_together_with_new_text_is_rejected_and_nothing_changes(self):
        listing = approved(self.owner, description="approved text")
        resp = self.patch(listing, {"status": "sold", "description": "spam text"})
        self.assertEqual(resp.status_code, 400)
        listing.refresh_from_db()
        self.assertEqual((listing.status, listing.description), (S.ACTIVE, "approved text"))

    def test_sold_together_with_price_or_make_is_rejected(self):
        for data in ({"price": "1"}, catalog_ids("Fake", "One"), {"year": 2001}, {"currency": "USD"}):
            with self.subTest(data=data):
                listing = approved(self.owner)
                self.assertEqual(self.patch(listing, {"status": "sold", **data}).status_code, 400)

    def test_sold_with_survey_fields_and_same_values_is_fine(self):
        listing = approved(self.owner, description="same")
        resp = self.patch(listing, {"status": "sold", "description": "same", "sold_channel": "off_site"})
        self.assertEqual(resp.status_code, 200)

    def test_sold_listing_text_cannot_be_edited(self):
        listing = approved(self.owner, status=S.SOLD, sold_at=timezone.now())
        self.assertEqual(self.patch(listing, {"description": "spam"}).status_code, 400)
        listing.refresh_from_db()
        self.assertNotEqual(listing.description, "spam")

    def test_hidden_unapproved_cannot_become_sold(self):
        for status, moderated in ((S.PENDING, None), (S.REJECTED, timezone.now())):
            listing = make_local_listing(self.owner, status=status, moderated_at=moderated)
            self.assertEqual(self.patch(listing, {"status": "hidden"}).status_code, 200)
            self.assertEqual(self.patch(listing, {"status": "sold"}).status_code, 400)
            listing.refresh_from_db()
            self.assertEqual(listing.status, S.HIDDEN)

    def test_hidden_approved_can_become_sold(self):
        listing = approved(self.owner, status=S.HIDDEN)
        self.assertEqual(self.patch(listing, {"status": "sold"}).status_code, 200)


class SoldPhotosTests(APITestCase):
    def setUp(self):
        use_temp_media(self)
        self.owner = make_user()
        self.client = auth_client(self.owner)
        self.listing = approved(self.owner, status=S.SOLD, sold_at=timezone.now())
        self.img = LocalListingImage.objects.create(
            listing=self.listing,
            is_primary=False,
            image=SimpleUploadedFile("a.jpg", image_bytes(), content_type="image/jpeg"),
        )

    def test_photo_operations_on_sold_listing_are_refused(self):
        base = f"{URL}{self.listing.pk}/images/"
        upload = self.client.post(
            base, {"images": SimpleUploadedFile("n.jpg", image_bytes(), content_type="image/jpeg")}, format="multipart"
        )
        self.assertEqual(upload.status_code, 400)
        self.assertEqual(self.client.delete(f"{base}{self.img.pk}/").status_code, 400)
        self.assertEqual(self.client.patch(f"{base}{self.img.pk}/", {"is_primary": True}).status_code, 400)
        self.assertEqual(self.listing.images.count(), 1)
        self.img.refresh_from_db()
        self.assertFalse(self.img.is_primary)


class ConfirmDealStatusTests(TestCase):
    def setUp(self):
        self.seller = make_user()
        self.buyer = make_user()

    def deal_for(self, listing):
        return Deal.objects.create(listing=listing, seller=self.seller, buyer=self.buyer)

    def test_active_listing_becomes_sold_on_site(self):
        listing = approved(self.seller)
        confirm_deal(self.deal_for(listing), self.buyer)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.SOLD)
        self.assertEqual(listing.sold_channel, "on_site")
        self.assertIsNotNone(listing.sold_at)

    def test_hidden_approved_and_expired_can_be_sold(self):
        for status in (S.HIDDEN, S.EXPIRED):
            listing = approved(self.seller, status=status)
            confirm_deal(self.deal_for(listing), self.buyer)
            listing.refresh_from_db()
            self.assertEqual(listing.status, S.SOLD)
            Deal.objects.all().delete()

    def test_unavailable_statuses_are_not_published_by_confirmation(self):
        for status, moderated in (
            (S.BLOCKED, timezone.now()),
            (S.DELETED, timezone.now()),
            (S.PENDING, None),
            (S.REJECTED, timezone.now()),
            (S.HIDDEN, None),
        ):
            with self.subTest(status=status, moderated=moderated):
                listing = make_local_listing(self.seller, status=status, moderated_at=moderated)
                deal = self.deal_for(listing)
                with self.assertRaises(ValueError):
                    confirm_deal(deal, self.buyer)
                listing.refresh_from_db()
                deal.refresh_from_db()
                self.assertEqual(listing.status, status)
                self.assertEqual(deal.status, Deal.Status.PROPOSED)
                deal.delete()


class ReportHideBlocksTests(TestCase):
    def test_hide_action_blocks_with_report_source_and_audit(self):
        from reports.models import Report

        admin = make_staff(superuser=True)
        listing = approved(make_user())
        report = Report.objects.create(reporter=make_user(), listing=listing, reason="fraud")
        self.client.force_login(admin)
        self.client.post("/admin/reports/report/", {"action": "hide_listing", "_selected_action": [report.pk], "apply": "1", "reason": "Шахрайство"})
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.BLOCKED)
        self.assertEqual(listing.blocked_source, BlockedSource.REPORT)
        self.assertIn(f"report#{report.pk}", listing.blocked_reason)
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.LISTING_BLOCK).exists())


class MigrationBackfillTests(TestCase):
    def run_migration(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        name = "0020_backfill_moderation_marks"
        module = importlib.import_module(f"local_listings.migrations.{name}")
        historical = MigrationExecutor(connection).loader.project_state(("local_listings", name)).apps
        module.backfill(historical, None)

    def hidden(self, owner, **kw):
        listing = approved(owner, status=S.HIDDEN)
        LocalListing.objects.filter(pk=listing.pk).update(
            updated_at=listing.moderated_at - timedelta(days=1), **kw)  # not edited after moderation
        return listing

    def test_backfill(self):
        owner = make_user()
        old = timezone.now() - timedelta(days=3)
        pending = make_local_listing(owner, status=S.PENDING, moderated_at=old)
        rejected = make_local_listing(owner, status=S.REJECTED, moderated_at=old)
        edited_hidden = approved(owner, status=S.HIDDEN, moderated_at=old)  # updated_at is "now" > moderated_at
        clean_hidden = self.hidden(owner)
        by_moderator = self.hidden(owner)
        AuditLog.objects.create(
            action=AuditAction.LISTING_HIDE, target_type="local_listings.locallisting",
            target_id=str(by_moderator.pk), reason="report#1")
        by_ban = self.hidden(make_user(is_banned=True))

        self.run_migration()

        for obj in (pending, rejected, edited_hidden, clean_hidden, by_moderator, by_ban):
            obj.refresh_from_db()
        self.assertIsNone(pending.moderated_at)
        self.assertIsNone(rejected.moderated_at)
        self.assertIsNone(edited_hidden.moderated_at)
        self.assertEqual(edited_hidden.status, S.HIDDEN)
        self.assertIsNotNone(clean_hidden.moderated_at)
        self.assertEqual(clean_hidden.status, S.HIDDEN)
        self.assertEqual((by_moderator.status, by_moderator.blocked_source), (S.BLOCKED, "report"))
        self.assertEqual(by_moderator.status_before_block, S.ACTIVE)
        self.assertTrue(by_moderator.blocked_reason)
        self.assertIsNotNone(by_moderator.moderated_at)
        self.assertEqual((by_ban.status, by_ban.blocked_source, by_ban.status_before_block), (S.BLOCKED, "user_ban", S.HIDDEN))

    def test_edited_hidden_blocked_listings_never_come_back_as_active(self):
        old = timezone.now() - timedelta(days=3)
        moderator = make_moderator()
        banned_edited = approved(make_user(is_banned=True), status=S.HIDDEN, moderated_at=old)  # updated_at now > old
        report_edited = approved(make_user(), status=S.HIDDEN, moderated_at=old)
        AuditLog.objects.create(
            action=AuditAction.LISTING_HIDE, target_type="local_listings.locallisting",
            target_id=str(report_edited.pk), reason="report#2")

        self.run_migration()

        banned_edited.refresh_from_db()
        report_edited.refresh_from_db()
        self.assertEqual(banned_edited.status_before_block, S.HIDDEN)
        self.assertEqual(report_edited.status_before_block, S.PENDING)
        self.assertIsNone(report_edited.moderated_at)
        for listing in (banned_edited, report_edited):
            unblock_listing(listing, moderator)
            listing.refresh_from_db()
            self.assertNotEqual(listing.status, S.ACTIVE)
        self.assertEqual(report_edited.status, S.PENDING)

    def test_unblock_without_moderation_mark_goes_pending_not_active(self):
        listing = approved(make_user(), moderated_at=None)
        block_listing(listing, make_moderator(), "x", BlockedSource.MODERATOR)
        LocalListing.objects.filter(pk=listing.pk).update(moderated_at=None, status_before_block=S.ACTIVE)
        listing.refresh_from_db()
        unblock_listing(listing, make_moderator())
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_backfill_is_idempotent_and_leaves_active_alone(self):
        active = approved(make_user())
        self.run_migration()
        self.run_migration()
        active.refresh_from_db()
        self.assertEqual(active.status, S.ACTIVE)
        self.assertIsNotNone(active.moderated_at)


class PromotionExpiryTests(APITestCase):
    def setUp(self):
        self.owner = make_user()
        self.top = PromotionTariff.objects.create(code="top-x", name="TOP", type="top", price="10", duration_days=7, is_confirmed=True)

    def test_promote_endpoint_refuses_expired_active_listing(self):
        listing = approved(self.owner, expires_at=timezone.now() - timedelta(hours=1))
        resp = auth_client(self.owner).post(f"{URL}{listing.pk}/promote/", {"tariff": "top-x"}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(Payment.objects.exists())

    def payment(self, listing, tariff):
        return Payment.objects.create(
            user=self.owner,
            local_listing=listing,
            tariff=tariff,
            order_id=f"o-{tariff.code}-{listing.pk}",
            amount=tariff.price,
            currency=tariff.currency,
            purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE,
            status=Payment.Status.COMPLETED,
        )

    def test_effect_not_applied_to_expired_active_listing(self):
        listing = approved(self.owner, expires_at=timezone.now() - timedelta(hours=1))
        with self.assertLogs("payments.services", level="WARNING"):
            self.assertFalse(apply_payment_effect(self.payment(listing, self.top)))
        listing.refresh_from_db()
        self.assertIsNone(listing.promoted_until)

    def test_old_renew_payment_does_not_touch_pending_listing(self):
        renew = PromotionTariff.objects.create(code="rn", name="R", type="renew", price="5", active=False)
        listing = make_local_listing(self.owner, status=S.PENDING)
        with self.assertLogs("payments.services", level="WARNING"):
            self.assertFalse(apply_payment_effect(self.payment(listing, renew)))
        listing.refresh_from_db()
        self.assertIsNone(listing.expires_at)


class FavoritesVisibilityTests(APITestCase):
    def test_foreign_non_public_listings_are_unavailable(self):
        fan = make_user()
        other = make_user()
        shown = {}
        for status in (S.ACTIVE, S.SOLD, S.HIDDEN, S.PENDING, S.EXPIRED, S.BLOCKED, S.DELETED, S.REJECTED):
            listing = approved(other, status=status)
            Favorite.objects.create(user=fan, local_listing=listing)
            shown[status] = listing.pk
        rows = auth_client(fan).get("/api/v1/favorites/").json()["results"]
        # 4.4: only active (and not expired) listings are shown with data; the rest are stubs without fields
        self.assertEqual({r["listing_id"] for r in rows if not r["unavailable"]}, {shown[S.ACTIVE]})
        self.assertEqual({r["listing_id"] for r in rows if r["unavailable"]}, set(shown.values()) - {shown[S.ACTIVE]})
        for row in rows:
            if row["unavailable"]:
                self.assertFalse({"title", "price", "currency", "image_url", "url"} & set(row))

    def test_own_hidden_and_deleted_listings_are_unavailable_stubs(self):
        owner = make_user()
        hidden = approved(owner, status=S.HIDDEN)
        deleted = approved(owner, status=S.DELETED)
        Favorite.objects.create(user=owner, local_listing=hidden)
        Favorite.objects.create(user=owner, local_listing=deleted)
        rows = auth_client(owner).get("/api/v1/favorites/").json()["results"]
        self.assertEqual({(r["listing_id"], r["unavailable"]) for r in rows}, {(hidden.pk, True), (deleted.pk, True)})


class DealLockTests(TestCase):
    def test_stale_deal_object_cannot_confirm_a_cancelled_deal(self):
        seller, buyer = make_user(), make_user()
        listing = approved(seller)
        deal = Deal.objects.create(listing=listing, seller=seller, buyer=buyer)
        stale = Deal.objects.get(pk=deal.pk)
        Deal.objects.filter(pk=deal.pk).update(status=Deal.Status.CANCELLED)
        with self.assertRaises(ValueError):
            confirm_deal(stale, buyer)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)

    def test_stale_deal_object_cannot_cancel_a_confirmed_deal(self):
        from deals.services import cancel_deal
        seller, buyer = make_user(), make_user()
        deal = Deal.objects.create(listing=approved(seller), seller=seller, buyer=buyer)
        stale = Deal.objects.get(pk=deal.pk)
        Deal.objects.filter(pk=deal.pk).update(status=Deal.Status.CONFIRMED)
        with self.assertRaises(ValueError):
            cancel_deal(stale, seller)
