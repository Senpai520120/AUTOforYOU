"""Задача 4.3a: жизненный цикл объявления - срок от одобрения, бесплатное продление, мягкое удаление,
blocked, sold + опрос, ремодерация (B1, B2, B10, B11), промо по статусу, каталог по сроку."""

from datetime import timedelta
from unittest.mock import patch

from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import ProtectedError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditAction, AuditLog
from deals.models import Deal, Review
from deals.services import confirm_deal, create_review, propose_deal
from favorites.models import Favorite
from messaging.models import Conversation
from messaging.services import get_or_create_conversation
from payments.models import Payment
from reports.models import Report
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_local_listing,
    make_moderator,
    make_staff,
    make_user,
)
from tests.test_uploads import image_bytes, use_temp_media
from users.services import block_user, unblock_user

from .models import LocalListing as L
from .models import LocalListingImage, PromotionTariff, SoldWhereOption
from .services import (
    approve_listing,
    block_listing,
    mark_sold,
    renew_listing_free,
    soft_delete_listing,
    unblock_listing,
)

S = L.Status


def _url(pk, suffix=""):
    return f"/api/v1/local/listings/{pk}/{suffix}"


def _past(days=1):
    return timezone.now() - timedelta(days=days)


def _future(days=30):
    return timezone.now() + timedelta(days=days)


def _approved(owner, status=S.ACTIVE, **kw):
    """Объявление, прошедшее модерацию (approved_at задан), со сроком в будущем."""
    kw.setdefault("moderated_at", timezone.now())
    kw.setdefault("approved_at", timezone.now())
    kw.setdefault("expires_at", _future())
    return make_local_listing(owner, status=status, **kw)


class ExpiryFromApprovalTests(CleanCacheTestCase):
    """20-G2: срок ставит approve_listing, а не создание."""

    def test_pending_created_without_expiry(self):
        listing = make_local_listing(make_user(), status=S.PENDING)
        self.assertIsNone(listing.expires_at)

    def test_active_created_directly_gets_expiry(self):
        listing = make_local_listing(make_user(), status=S.ACTIVE)
        self.assertGreater(listing.expires_at, _future(29))

    @override_settings(LOCAL_LISTING_EXPIRY_DAYS=45)
    def test_approve_sets_expiry_and_resets_warnings(self):
        listing = make_local_listing(make_user(), status=S.PENDING, expiry_warned=True, expiry_final_warned=True)
        approve_listing(listing, make_moderator())
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)
        self.assertAlmostEqual(listing.expires_at, _future(45), delta=timedelta(minutes=1))
        self.assertFalse(listing.expiry_warned)
        self.assertFalse(listing.expiry_final_warned)

    def test_default_expiry_days_is_60(self):
        from django.conf import settings

        self.assertEqual(settings.LOCAL_LISTING_EXPIRY_DAYS, 60)


class MigrationDataTests(CleanCacheTestCase):
    def test_sold_where_options_seeded_in_order(self):
        options = list(SoldWhereOption.objects.order_by("sort_order").values_list("code", "title", "is_active"))
        self.assertEqual(
            options,
            [
                ("autoforyou", "На AUTOforYOU", True),
                ("other_site", "На іншому сайті", True),
                ("offline", "Знайомим / офлайн", True),
                ("changed_mind", "Передумав продавати", True),
                ("no_answer", "Не хочу відповідати", True),
            ],
        )

    def test_renew_tariff_inactive_and_not_listed(self):
        self.assertTrue(PromotionTariff.objects.filter(type="renew").exists())  # строки не удалены
        self.assertFalse(PromotionTariff.objects.filter(type="renew", active=True).exists())
        codes = {t["type"] for t in self.client.get("/api/v1/local/tariffs/").json()}
        self.assertNotIn("renew", codes)


class RenewFreeTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.other = make_user()

    def _renew(self, listing, user=None):
        client = auth_client(user or self.owner)
        return client.post(_url(listing.pk, "renew/"))

    def test_expired_renew_ok_and_counter(self):
        listing = _approved(self.owner, S.EXPIRED, expires_at=_past(), expiry_warned=True, expiry_final_warned=True)
        r = self._renew(listing)
        self.assertEqual(r.status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)
        self.assertEqual(listing.free_renewals_used, 1)
        self.assertGreater(listing.expires_at, _future(59))
        self.assertFalse(listing.expiry_warned)
        self.assertFalse(listing.expiry_final_warned)
        self.assertEqual(r.json()["status"], "active")

    def test_repeat_renew_after_new_term_unlimited_by_default(self):
        listing = _approved(self.owner, S.EXPIRED, expires_at=_past())
        self.assertEqual(self._renew(listing).status_code, 200)
        L.objects.filter(pk=listing.pk).update(expires_at=_future(1))  # снова близко к концу
        self.assertEqual(self._renew(listing).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.free_renewals_used, 2)

    def test_active_far_from_end_400(self):
        listing = _approved(self.owner, expires_at=_future(30))
        r = self._renew(listing)
        self.assertEqual(r.status_code, 400)
        listing.refresh_from_db()
        self.assertEqual(listing.free_renewals_used, 0)

    def test_active_within_threshold_extends_from_current_expiry(self):
        end = _future(2)
        listing = _approved(self.owner, expires_at=end)
        self.assertEqual(self._renew(listing).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)
        self.assertAlmostEqual(listing.expires_at, end + timedelta(days=60), delta=timedelta(seconds=5))

    @override_settings(LOCAL_LISTING_EXPIRY_WARN_DAYS=10)
    def test_threshold_from_settings(self):
        listing = _approved(self.owner, expires_at=_future(8))
        self.assertEqual(self._renew(listing).status_code, 200)

    @override_settings(LISTING_FREE_RENEWALS=2)
    def test_limit_exhausted_400(self):
        listing = _approved(self.owner, S.EXPIRED, expires_at=_past())
        for _ in range(2):
            self.assertEqual(self._renew(listing).status_code, 200)
            L.objects.filter(pk=listing.pk).update(status=S.EXPIRED, expires_at=_past())
        r = self._renew(listing)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["detail"], "Безкоштовні продовження вичерпано")

    def test_other_user_404(self):
        listing = _approved(self.owner, S.EXPIRED, expires_at=_past())
        self.assertEqual(self._renew(listing, self.other).status_code, 404)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.EXPIRED)

    def test_anonymous_401(self):
        listing = _approved(self.owner, S.EXPIRED, expires_at=_past())
        self.assertEqual(self.client.post(_url(listing.pk, "renew/")).status_code, 401)

    def test_blocked_403_and_not_revived(self):
        listing = _approved(
            self.owner, S.BLOCKED, expires_at=_past(), status_before_block="active", blocked_reason="спам"
        )
        r = self._renew(listing)
        self.assertEqual(r.status_code, 403)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.BLOCKED)
        self.assertEqual(listing.free_renewals_used, 0)

    def test_blocked_service_raises(self):
        listing = _approved(self.owner, S.BLOCKED)
        with self.assertRaisesMessage(PermissionDenied, "Оголошення заблоковано модератором"):
            renew_listing_free(listing, self.owner)

    def test_wrong_statuses_400(self):
        for status in (S.PENDING, S.REJECTED, S.SOLD, S.DRAFT):
            with self.subTest(status=status):
                listing = make_local_listing(self.owner, status=status, expires_at=_past())
                self.assertEqual(self._renew(listing).status_code, 400)

    def test_deleted_404(self):
        listing = _approved(self.owner, S.DELETED, expires_at=_past())
        self.assertEqual(self._renew(listing).status_code, 404)

    def test_hidden_near_end_renews_but_stays_hidden(self):
        listing = _approved(self.owner, S.HIDDEN, expires_at=_past())
        self.assertEqual(self._renew(listing).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.HIDDEN)
        self.assertGreater(listing.expires_at, _future(59))


class BlockedTests(CleanCacheTestCase):
    """G1.3: blocked != hidden, снятие только модератором, аудит, защита от обхода."""

    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.moderator = make_moderator()
        self.listing = _approved(self.owner)

    def test_block_sets_fields_and_audit(self):
        block_listing(self.listing, self.moderator, "Підозра на шахрайство", "moderator")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.BLOCKED)
        self.assertEqual(self.listing.status_before_block, "active")
        self.assertEqual(self.listing.blocked_source, "moderator")
        self.assertEqual(self.listing.blocked_reason, "Підозра на шахрайство")
        self.assertIsNotNone(self.listing.blocked_at)
        log = AuditLog.objects.get(action=AuditAction.LISTING_BLOCK)
        self.assertEqual(log.reason, "Підозра на шахрайство")
        self.assertEqual(log.before, {"status": "active"})
        self.assertEqual(log.after["status"], "blocked")
        self.assertEqual(log.actor_id, self.moderator.pk)

    def test_block_without_reason_error(self):
        with self.assertRaisesMessage(ValidationError, "Причину блокування"):
            block_listing(self.listing, self.moderator, "  ", "moderator")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)

    def test_block_by_user_without_permission_denied(self):
        for user in (self.owner, make_staff()):
            with self.subTest(user=user.email), self.assertRaises(PermissionDenied):
                block_listing(self.listing, user, "x", "moderator")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.LISTING_BLOCK).exists())

    def test_block_superuser_allowed(self):
        block_listing(self.listing, make_staff(superuser=True), "x", "moderator")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.BLOCKED)

    def test_block_already_blocked_is_noop(self):
        block_listing(self.listing, self.moderator, "первая", "moderator")
        block_listing(self.listing, self.moderator, "вторая", "report")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.blocked_reason, "первая")
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.LISTING_BLOCK).count(), 1)

    def test_unblock_restores_status_and_audits(self):
        hidden = _approved(self.owner, S.HIDDEN)
        block_listing(hidden, self.moderator, "x", "moderator")
        unblock_listing(hidden, self.moderator)
        hidden.refresh_from_db()
        self.assertEqual(hidden.status, S.HIDDEN)
        self.assertEqual(hidden.blocked_reason, "")
        self.assertIsNone(hidden.blocked_at)
        log = AuditLog.objects.get(action=AuditAction.LISTING_UNBLOCK)
        self.assertEqual(log.before, {"status": "blocked"})
        self.assertEqual(log.after, {"status": "hidden"})

    def test_unblock_expired_term_becomes_expired(self):
        block_listing(self.listing, self.moderator, "x", "moderator")
        L.objects.filter(pk=self.listing.pk).update(expires_at=_past())
        self.listing.refresh_from_db()
        unblock_listing(self.listing, self.moderator)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.EXPIRED)

    def test_unblock_without_permission_denied_status_unchanged(self):
        block_listing(self.listing, self.moderator, "x", "moderator")
        for user in (self.owner, make_staff()):
            with self.subTest(user=user.email), self.assertRaises(PermissionDenied):
                unblock_listing(self.listing, user)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.BLOCKED)
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.LISTING_UNBLOCK).exists())

    def test_owner_patch_status_active_on_blocked_403(self):
        block_listing(self.listing, self.moderator, "x", "moderator")
        r = auth_client(self.owner).patch(_url(self.listing.pk), {"status": "active"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["detail"], "Оголошення заблоковано модератором")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.BLOCKED)

    def test_owner_patch_description_on_blocked_403(self):
        block_listing(self.listing, self.moderator, "x", "moderator")
        r = auth_client(self.owner).patch(_url(self.listing.pk), {"description": "новий"}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_owner_patch_to_blocked_403(self):
        r = auth_client(self.owner).patch(_url(self.listing.pk), {"status": "blocked"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)

    def test_blocked_public_404_owner_and_moderator_see(self):
        block_listing(self.listing, self.moderator, "Причина X", "moderator")
        self.assertEqual(self.client.get(_url(self.listing.pk)).status_code, 404)
        self.assertEqual(auth_client(make_user()).get(_url(self.listing.pk)).status_code, 404)
        r_owner = auth_client(self.owner).get(_url(self.listing.pk))
        self.assertEqual(r_owner.status_code, 200)
        self.assertEqual(r_owner.json()["blocked_reason"], "Причина X")
        self.assertEqual(auth_client(self.moderator).get(_url(self.listing.pk)).status_code, 200)
        ids = [i["id"] for i in self.client.get("/api/v1/local/listings/").json()["results"]]
        self.assertNotIn(self.listing.pk, ids)

    def test_expire_task_does_not_touch_blocked(self):
        from .tasks import expire_listings

        block_listing(self.listing, self.moderator, "x", "moderator")
        L.objects.filter(pk=self.listing.pk).update(expires_at=_past())
        expire_listings()
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.BLOCKED)

    def test_user_ban_blocks_and_unban_restores_only_ban_blocks(self):
        admin = make_staff(superuser=True)
        pending = make_local_listing(self.owner, status=S.PENDING)
        manual = _approved(self.owner)
        block_listing(manual, self.moderator, "вручну", "moderator")
        block_user(self.owner, admin, "бан")
        self.listing.refresh_from_db()
        pending.refresh_from_db()
        self.assertEqual((self.listing.status, self.listing.blocked_source), (S.BLOCKED, "user_ban"))
        self.assertEqual((pending.status, pending.blocked_source), (S.BLOCKED, "user_ban"))
        unblock_user(self.owner, admin, "помилка")
        for obj in (self.listing, pending, manual):
            obj.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)
        self.assertEqual(pending.status, S.PENDING)
        self.assertEqual(manual.status, S.BLOCKED)  # блокировка модератора при разбане не снимается
        self.assertEqual(manual.blocked_source, "moderator")


class OwnerStatusTransitionTests(CleanCacheTestCase):
    """05-Q7, B11, G4.3: что владелец может ставить через PATCH."""

    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.client = auth_client(self.owner)

    def _patch(self, listing, data):
        return self.client.patch(_url(listing.pk), data, format="json")

    def test_active_to_hidden_and_back(self):
        listing = _approved(self.owner)
        self.assertEqual(self._patch(listing, {"status": "hidden"}).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.HIDDEN)
        self.assertEqual(self._patch(listing, {"status": "active"}).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)

    def test_hidden_with_expired_term_to_active_400(self):
        listing = _approved(self.owner, S.HIDDEN, expires_at=_past())
        r = self._patch(listing, {"status": "active"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["status"], ["Термін дії закінчився, продовжте оголошення"])
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.HIDDEN)

    def test_sold_to_active_400(self):
        listing = _approved(self.owner, S.SOLD)
        self.assertEqual(self._patch(listing, {"status": "active"}).status_code, 400)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.SOLD)

    def test_sold_to_hidden_400(self):
        listing = _approved(self.owner, S.SOLD)
        self.assertEqual(self._patch(listing, {"status": "hidden"}).status_code, 400)

    def test_b11_pending_to_sold_400(self):
        listing = make_local_listing(self.owner, status=S.PENDING)
        self.assertEqual(self._patch(listing, {"status": "sold"}).status_code, 400)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_b11_rejected_to_sold_400(self):
        listing = make_local_listing(self.owner, status=S.REJECTED, rejection_reason="нет")
        self.assertEqual(self._patch(listing, {"status": "sold"}).status_code, 400)

    def test_b11_pending_hidden_active_goes_back_to_pending(self):
        listing = make_local_listing(self.owner, status=S.PENDING)
        self.assertEqual(self._patch(listing, {"status": "hidden"}).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.HIDDEN)
        self.assertEqual(self._patch(listing, {"status": "active"}).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_b11_rejected_hidden_active_goes_back_to_pending(self):
        listing = make_local_listing(
            self.owner, status=S.REJECTED, rejection_reason="нет", moderated_at=timezone.now(), expires_at=_future()
        )
        self.assertEqual(self._patch(listing, {"status": "hidden"}).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.HIDDEN)
        self.assertEqual(self._patch(listing, {"status": "active"}).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_b11_edited_pending_hidden_active_not_published(self):
        """Правка active (-> pending), затем hidden -> active не обходит модерацию."""
        listing = _approved(self.owner)
        self.assertEqual(self._patch(listing, {"description": "Новий текст"}).status_code, 200)
        self.assertEqual(self._patch(listing, {"status": "hidden"}).status_code, 200)
        self.assertEqual(self._patch(listing, {"status": "active"}).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_unknown_status_400(self):
        listing = _approved(self.owner)
        for value in ("deleted", "pending", "rejected", "expired"):
            with self.subTest(value=value):
                self.assertEqual(self._patch(listing, {"status": value}).status_code, 400)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)

    def test_active_to_active_is_noop(self):
        listing = _approved(self.owner)
        self.assertEqual(self._patch(listing, {"status": "active"}).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)


class RemoderationTests(CleanCacheTestCase):
    """05-S4 / 23-D77 / B1: существенная правка -> pending."""

    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.client = auth_client(self.owner)

    def test_b1_expired_edit_goes_pending(self):
        listing = _approved(self.owner, S.EXPIRED, expires_at=_past())
        r = self.client.patch(_url(listing.pk), {"description": "Новий опис"}, format="json")
        self.assertEqual(r.status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_b1_expired_edit_then_renew_stays_pending(self):
        listing = _approved(self.owner, S.EXPIRED, expires_at=_past())
        self.client.patch(_url(listing.pk), {"description": "Спам"}, format="json")
        r = self.client.post(_url(listing.pk, "renew/"))
        self.assertEqual(r.status_code, 400)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_hidden_substantive_edit_goes_pending(self):
        listing = _approved(self.owner, S.HIDDEN)
        self.client.patch(_url(listing.pk), {"price": "123456"}, format="json")
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_hidden_minor_edit_stays_hidden(self):
        listing = _approved(self.owner, S.HIDDEN)
        self.client.patch(_url(listing.pk), {"mileage_km": 777}, format="json")
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.HIDDEN)

    def test_active_substantive_edit_goes_pending(self):
        listing = _approved(self.owner)
        self.client.patch(_url(listing.pk), {"description": "Інший текст"}, format="json")
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_rejected_any_edit_goes_pending(self):
        listing = make_local_listing(self.owner, status=S.REJECTED, rejection_reason="нет")
        self.client.patch(_url(listing.pk), {"mileage_km": 10}, format="json")
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)


class PhotoRemoderationTests(CleanCacheTestCase):
    """05-S9 / B2: изменение фото в active -> pending."""

    def setUp(self):
        super().setUp()
        use_temp_media(self)
        self.owner = make_user()
        self.client = auth_client(self.owner)
        self.listing = _approved(self.owner)
        self.img1 = LocalListingImage.objects.create(listing=self.listing, image="a1.jpg", is_primary=True)
        self.img2 = LocalListingImage.objects.create(listing=self.listing, image="a2.jpg")

    def _assert_status(self, status):
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, status)

    def test_upload_goes_pending(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        photo = SimpleUploadedFile("p.jpg", image_bytes(), content_type="image/jpeg")
        r = self.client.post(_url(self.listing.pk, "images/"), {"images": photo}, format="multipart")
        self.assertEqual(r.status_code, 201)
        self._assert_status(S.PENDING)
        ids = [i["id"] for i in self.client.get("/api/v1/local/listings/").json()["results"]]
        self.assertNotIn(self.listing.pk, ids)

    def test_delete_goes_pending(self):
        r = self.client.delete(_url(self.listing.pk, f"images/{self.img2.pk}/"))
        self.assertEqual(r.status_code, 204)
        self._assert_status(S.PENDING)

    def test_change_primary_goes_pending(self):
        r = self.client.patch(_url(self.listing.pk, f"images/{self.img2.pk}/"), {"is_primary": True}, format="json")
        self.assertEqual(r.status_code, 200)
        self._assert_status(S.PENDING)

    def test_pending_photo_change_stays_pending(self):
        L.objects.filter(pk=self.listing.pk).update(status=S.PENDING)
        r = self.client.delete(_url(self.listing.pk, f"images/{self.img2.pk}/"))
        self.assertEqual(r.status_code, 204)
        self._assert_status(S.PENDING)

    def test_deleted_listing_photos_404(self):
        L.objects.filter(pk=self.listing.pk).update(status=S.DELETED)
        r = self.client.delete(_url(self.listing.pk, f"images/{self.img2.pk}/"))
        self.assertEqual(r.status_code, 404)


class SoftDeleteTests(CleanCacheTestCase):
    """05-S5 / 23-D79."""

    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.buyer = make_user()
        self.listing = _approved(self.owner)
        self.conv = get_or_create_conversation(self.buyer, "local", self.listing.pk, "Привіт")[0]
        deal = propose_deal(self.listing, self.owner, self.buyer.pk)
        confirm_deal(deal, self.buyer)
        L.objects.filter(pk=self.listing.pk).update(status=S.ACTIVE)  # confirm_deal ставит sold; нужен active
        self.deal = deal
        self.review = create_review(deal, self.buyer, 5, "ok")
        self.report = Report.objects.create(reporter=self.buyer, listing=self.listing, reason="spam")
        self.fav = Favorite.objects.create(user=self.buyer, local_listing=self.listing)

    def test_owner_delete_soft_keeps_history(self):
        r = auth_client(self.owner).delete(_url(self.listing.pk))
        self.assertEqual(r.status_code, 204)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.DELETED)
        for model, pk in (
            (Deal, self.deal.pk),
            (Review, self.review.pk),
            (Report, self.report.pk),
            (Conversation, self.conv.pk),
            (Favorite, self.fav.pk),
        ):
            self.assertTrue(model.objects.filter(pk=pk).exists(), model.__name__)

    def test_deleted_detail_404_for_anon_and_owner_and_stranger(self):
        soft_delete_listing(self.listing)
        self.assertEqual(self.client.get(_url(self.listing.pk)).status_code, 404)
        self.assertEqual(auth_client(self.owner).get(_url(self.listing.pk)).status_code, 404)
        self.assertEqual(auth_client(self.buyer).get(_url(self.listing.pk)).status_code, 404)

    def test_deleted_visible_to_moderator_read_only(self):
        soft_delete_listing(self.listing)
        moderator = make_moderator()
        self.assertEqual(auth_client(moderator).get(_url(self.listing.pk)).status_code, 200)
        r = auth_client(moderator).patch(_url(self.listing.pk), {"description": "x"}, format="json")
        self.assertEqual(r.status_code, 404)

    def test_deleted_not_in_catalog_my_listings_favorites_contact(self):
        soft_delete_listing(self.listing)
        catalog = [i["id"] for i in self.client.get("/api/v1/local/listings/").json()["results"]]
        self.assertNotIn(self.listing.pk, catalog)
        mine = auth_client(self.owner).get("/api/v1/local/my-listings/").json()
        self.assertNotIn(self.listing.pk, [i["id"] for i in mine["results"]])
        self.assertEqual(auth_client(self.owner).get(f"/api/v1/local/my-listings/{self.listing.pk}/").status_code, 404)
        favs = auth_client(self.buyer).get("/api/v1/favorites/").json()
        self.assertEqual(favs, [])
        self.assertEqual(auth_client(self.buyer).get(_url(self.listing.pk, "contact/")).status_code, 404)

    def test_hard_delete_with_deal_protected(self):
        with self.assertRaises(ProtectedError):
            self.listing.delete()

    def test_hard_delete_with_report_only_protected(self):
        other = _approved(self.owner)
        Report.objects.create(reporter=self.buyer, listing=other, reason="spam")
        with self.assertRaises(ProtectedError):
            other.delete()

    def test_moderator_delete_is_soft(self):
        r = auth_client(make_moderator()).delete(_url(self.listing.pk))
        self.assertEqual(r.status_code, 204)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.DELETED)

    def test_other_user_delete_403(self):
        r = auth_client(self.buyer).delete(_url(self.listing.pk))
        self.assertEqual(r.status_code, 403)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)

    def test_delete_twice_second_404(self):
        client = auth_client(self.owner)
        self.assertEqual(client.delete(_url(self.listing.pk)).status_code, 204)
        self.assertEqual(client.delete(_url(self.listing.pk)).status_code, 404)


class SoldTests(CleanCacheTestCase):
    """F6 / G4.3."""

    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.client = auth_client(self.owner)
        self.listing = _approved(self.owner, contact_phone="+380509998877")
        self.other_site = SoldWhereOption.objects.get(code="other_site")

    def _sell(self, data):
        return self.client.patch(_url(self.listing.pk), data, format="json")

    def test_sold_off_site_with_survey_saved(self):
        r = self._sell({"status": "sold", "sold_channel": "off_site", "sold_where": self.other_site.pk})
        self.assertEqual(r.status_code, 200)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.SOLD)
        self.assertEqual(self.listing.sold_channel, "off_site")
        self.assertEqual(self.listing.sold_where_id, self.other_site.pk)
        self.assertAlmostEqual(self.listing.sold_at, timezone.now(), delta=timedelta(minutes=1))

    def test_sold_survey_skipped(self):
        self.assertEqual(self._sell({"status": "sold"}).status_code, 200)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.SOLD)
        self.assertIsNone(self.listing.sold_where)
        self.assertEqual(self.listing.sold_channel, "off_site")

    def test_sold_where_without_sold_400(self):
        r = self._sell({"sold_where": self.other_site.pk})
        self.assertEqual(r.status_code, 400)
        r = self._sell({"status": "hidden", "sold_channel": "on_site"})
        self.assertEqual(r.status_code, 400)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)

    def test_sold_where_nonexistent_400(self):
        self.assertEqual(self._sell({"status": "sold", "sold_where": 999999}).status_code, 400)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)

    def test_sold_where_inactive_400_but_saved_answer_kept(self):
        self.assertEqual(self._sell({"status": "sold", "sold_where": self.other_site.pk}).status_code, 200)
        SoldWhereOption.objects.filter(pk=self.other_site.pk).update(is_active=False)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.sold_where_id, self.other_site.pk)
        second = _approved(self.owner)
        r = self.client.patch(_url(second.pk), {"status": "sold", "sold_where": self.other_site.pk}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_sold_with_substantive_edit_400(self):
        r = self._sell({"status": "sold", "description": "Нова реклама"})
        self.assertEqual(r.status_code, 400)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)

    def test_sold_option_used_is_protected(self):
        mark_sold(self.listing, "off_site", self.other_site)
        with self.assertRaises(ProtectedError):
            self.other_site.delete()

    def test_options_endpoint_active_only_ordered_and_public(self):
        SoldWhereOption.objects.create(code="new_opt", title="Новий варіант", sort_order=99)
        SoldWhereOption.objects.create(code="off_opt", title="Вимкнений", sort_order=1, is_active=False)
        r = APIClient().get("/api/v1/local/sold-where-options/")
        self.assertEqual(r.status_code, 200)
        codes = [o["code"] for o in r.json()]
        self.assertEqual(codes, ["autoforyou", "other_site", "offline", "changed_mind", "no_answer", "new_opt"])

    def test_sold_public_detail_without_phone_and_contact_404(self):
        mark_sold(self.listing, "off_site", None)
        r = APIClient().get(_url(self.listing.pk))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "sold")
        self.assertIsNone(r.json()["contact_phone"])
        self.assertNotIn("380509998877", r.content.decode())
        self.assertFalse(r.json()["noindex"])
        self.assertEqual(auth_client(make_user()).get(_url(self.listing.pk, "contact/")).status_code, 404)

    def test_noindex_after_configured_days(self):
        mark_sold(self.listing, "off_site", None)
        anon = APIClient()
        L.objects.filter(pk=self.listing.pk).update(sold_at=_past(10))
        self.assertFalse(anon.get(_url(self.listing.pk)).json()["noindex"])
        with override_settings(LOCAL_LISTING_SOLD_NOINDEX_DAYS=5):
            self.assertTrue(anon.get(_url(self.listing.pk)).json()["noindex"])
        L.objects.filter(pk=self.listing.pk).update(sold_at=_past(91))
        self.assertTrue(anon.get(_url(self.listing.pk)).json()["noindex"])

    def test_noindex_false_for_active(self):
        self.assertFalse(APIClient().get(_url(self.listing.pk)).json()["noindex"])

    def test_blocked_reason_hidden_from_public(self):
        block_listing(self.listing, make_moderator(), "внутрішня причина", "moderator")
        # blocked недоступен публично вообще (404), поэтому проверяем active с чужим blocked_reason
        L.objects.filter(pk=self.listing.pk).update(status=S.ACTIVE)
        data = APIClient().get(_url(self.listing.pk)).json()
        self.assertIsNone(data["blocked_reason"])


def APIClient():
    from rest_framework.test import APIClient

    return APIClient()


class CatalogExpiryTests(CleanCacheTestCase):
    """05-Q13."""

    def test_active_with_past_expiry_not_in_catalog(self):
        owner = make_user()
        live = _approved(owner)
        stale = _approved(owner, expires_at=_past())
        ids = [i["id"] for i in self.client.get("/api/v1/local/listings/").json()["results"]]
        self.assertIn(live.pk, ids)
        self.assertNotIn(stale.pk, ids)


class PromoteStatusTests(CleanCacheTestCase):
    """05-Q5 / B10 / RENEW деактивирован."""

    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.client = auth_client(self.owner)
        self.listing = _approved(self.owner)
        self.top = PromotionTariff.objects.create(code="t_top", name="ТОП", type="top", price="99.00", duration_days=7)
        self.bump = PromotionTariff.objects.create(code="t_bump", name="Bump", type="bump", price="29.00")

    def _promote(self, code):
        return self.client.post(_url(self.listing.pk, "promote/"), {"tariff": code}, format="json")

    def test_b10_bad_statuses_400_no_payment(self):
        for status in (S.DRAFT, S.PENDING, S.REJECTED, S.HIDDEN, S.SOLD, S.EXPIRED, S.BLOCKED, S.DELETED):
            L.objects.filter(pk=self.listing.pk).update(status=status)
            for tariff in (self.top, self.bump):
                with self.subTest(status=status, tariff=tariff.type):
                    r = self._promote(tariff.code)
                    self.assertEqual(r.status_code, 400)
                    self.assertEqual(r.json()["detail"], "Просування доступне лише для активних оголошень")
        self.assertFalse(Payment.objects.exists())

    def test_renew_tariff_inactive_404_for_any_status(self):
        renew = PromotionTariff.objects.filter(type="renew").first()
        for status in (S.ACTIVE, S.EXPIRED):
            L.objects.filter(pk=self.listing.pk).update(status=status)
            with self.subTest(status=status):
                self.assertEqual(self._promote(renew.code).status_code, 404)
        self.assertFalse(Payment.objects.exists())

    def test_unknown_tariff_404(self):
        self.assertEqual(self._promote("nope").status_code, 404)

    @override_settings(PAYMENTS_ENABLED=False)
    def test_payments_off_404(self):
        self.assertEqual(self._promote(self.top.code).status_code, 404)
        self.assertFalse(Payment.objects.exists())

    @override_settings(LIQPAY_PUBLIC_KEY="test_pub", LIQPAY_PRIVATE_KEY="test_priv")
    def test_active_top_201(self):
        self.assertEqual(self._promote(self.top.code).status_code, 201)


@override_settings(LIQPAY_PUBLIC_KEY="test_pub", LIQPAY_PRIVATE_KEY="test_priv", LIQPAY_SANDBOX=True)
class PaymentEffectStatusTests(CleanCacheTestCase):
    """05-Q5: callback не оживляет и не продвигает объявление в неподходящем статусе."""

    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.listing = _approved(self.owner)

    def _effect(self, code, ttype, days=7):
        from payments.services import apply_payment_effect

        tariff = PromotionTariff.objects.create(code=code, name=code, type=ttype, price="10.00", duration_days=days)
        payment = Payment.objects.create(
            user=self.owner,
            local_listing=self.listing,
            tariff=tariff,
            order_id=f"ord-{code}",
            amount=tariff.price,
            currency="UAH",
            purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE,
            status=Payment.Status.COMPLETED,
        )
        return payment, apply_payment_effect(payment)

    def test_top_on_hidden_not_applied_and_warns(self):
        L.objects.filter(pk=self.listing.pk).update(status=S.HIDDEN)
        with self.assertLogs("payments.services", level="WARNING") as logs:
            payment, applied = self._effect("e_top", "top")
        self.assertFalse(applied)
        self.assertIn(f"объявление {self.listing.pk}", logs.output[0])
        self.listing.refresh_from_db()
        payment.refresh_from_db()
        self.assertIsNone(self.listing.promoted_until)
        self.assertIsNone(payment.applied_at)

    def test_bump_on_pending_not_applied(self):
        L.objects.filter(pk=self.listing.pk).update(status=S.PENDING)
        with self.assertLogs("payments.services", level="WARNING"):
            _, applied = self._effect("e_bump", "bump")
        self.assertFalse(applied)
        self.listing.refresh_from_db()
        self.assertIsNone(self.listing.bumped_at)

    def test_top_on_active_applied(self):
        _, applied = self._effect("e_top2", "top")
        self.assertTrue(applied)
        self.listing.refresh_from_db()
        self.assertGreater(self.listing.promoted_until, timezone.now())

    def test_renew_never_revives_blocked_deleted_sold(self):
        for status in (S.BLOCKED, S.DELETED, S.SOLD):
            L.objects.filter(pk=self.listing.pk).update(status=status, expires_at=_past())
            with self.subTest(status=status), self.assertLogs("payments.services", level="WARNING"):
                _, applied = self._effect(f"e_renew_{status}", "renew", 30)
            self.assertFalse(applied)
            self.listing.refresh_from_db()
            self.assertEqual(self.listing.status, status)

    def test_effect_uses_fresh_row_blocked_after_load_stays_blocked(self):
        from payments.services import apply_payment_effect

        tariff = PromotionTariff.objects.create(
            code="e_top_stale", name="t", type="top", price="10.00", duration_days=7
        )
        payment = Payment.objects.create(
            user=self.owner,
            local_listing=self.listing,
            tariff=tariff,
            order_id="ord-stale",
            amount=tariff.price,
            currency="UAH",
            purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE,
            status=Payment.Status.COMPLETED,
        )
        payment = Payment.objects.select_related("local_listing", "tariff").get(pk=payment.pk)
        self.assertEqual(payment.local_listing.status, S.ACTIVE)  # застарілий об'єкт у пам'яті
        block_listing(self.listing, make_moderator(), "спам")
        with self.assertLogs("payments.services", level="WARNING"):
            applied = apply_payment_effect(payment)
        self.assertFalse(applied)
        row = L.objects.get(pk=self.listing.pk)
        self.assertEqual((row.status, row.promoted_until), (S.BLOCKED, None))

    def test_effect_rereads_listing_blocked_after_payment_lock(self):
        """Блокування між читанням платежу (select_related без замка) і ефектом: ефект бачить blocked."""
        from payments.models import Payment as P
        from payments.services import apply_payment_effect

        tariff = PromotionTariff.objects.create(code="e_top_race", name="t", type="top", price="10.00", duration_days=7)
        payment = Payment.objects.create(
            user=self.owner,
            local_listing=self.listing,
            tariff=tariff,
            order_id="ord-race",
            amount=tariff.price,
            currency="UAH",
            purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE,
            status=Payment.Status.COMPLETED,
        )
        moderator = make_moderator()

        def block_meanwhile(_payment):
            block_listing(L.objects.get(pk=self.listing.pk), moderator, "спам")
            return False

        with (
            patch.object(P, "unlock_listing", autospec=True, side_effect=block_meanwhile),
            self.assertLogs("payments.services", level="WARNING"),
        ):
            applied = apply_payment_effect(payment)
        self.assertFalse(applied)
        row = L.objects.get(pk=self.listing.pk)
        self.assertEqual((row.status, row.promoted_until), (S.BLOCKED, None))

    def test_renew_pending_skipped_and_warns(self):
        past = _past()
        L.objects.filter(pk=self.listing.pk).update(status=S.PENDING, expires_at=past)
        with self.assertLogs("payments.services", level="WARNING") as logs:
            _, applied = self._effect("e_renew_p", "renew", 30)
        self.assertFalse(applied)
        self.assertIn(f"объявление {self.listing.pk}", logs.output[0])
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.expires_at, past)

    def test_renew_expired_without_approval_goes_pending(self):
        L.objects.filter(pk=self.listing.pk).update(status=S.EXPIRED, expires_at=_past(), approved_at=None)
        _, applied = self._effect("e_renew_na", "renew", 30)
        self.assertTrue(applied)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.PENDING)

    def test_renew_expired_revived_to_active(self):
        L.objects.filter(pk=self.listing.pk).update(status=S.EXPIRED, expires_at=_past())
        _, applied = self._effect("e_renew_e", "renew", 30)
        self.assertTrue(applied)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, S.ACTIVE)


class AdminStatusReadonlyTests(CleanCacheTestCase):
    """05-Q14: форма админки не меняет статус."""

    def test_status_not_editable_in_change_form(self):
        from tests.test_uploads import admin_form_data

        admin = make_staff(superuser=True)
        listing = make_local_listing(make_user(), status=S.PENDING)
        self.client.force_login(admin)
        url = reverse("admin:local_listings_locallisting_change", args=[listing.pk])
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        form = page.context["adminform"].form
        self.assertNotIn("status", form.fields)
        data = admin_form_data(form, page.context["inline_admin_formsets"])
        data["status"] = "active"
        r = self.client.post(url, data)
        self.assertEqual(r.status_code, 302)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)


class AdminCreateStatusChoicesTests(CleanCacheTestCase):
    """Ревью №3: у формі створення немає blocked/deleted (їх ставлять лише сервіси з журналом)."""

    def test_add_form_excludes_blocked_and_deleted(self):
        from django.contrib import admin
        from rest_framework.test import APIRequestFactory

        from .admin import LocalListingAdmin

        request = APIRequestFactory().get("/")
        request.user = make_staff(superuser=True)
        form = LocalListingAdmin(L, admin.site).get_form(request, obj=None)
        values = {value for value, _ in form.base_fields["status"].choices}
        self.assertEqual(values & {S.BLOCKED, S.DELETED}, set())
        self.assertIn(S.ACTIVE, values)


class AdminCreateActiveAuditTests(CleanCacheTestCase):
    """Ревью 4.3a: створення одразу активним в адмінці лишає слід у журналі."""

    def _save(self, status, change=False):
        from django.contrib import admin
        from rest_framework.test import APIRequestFactory

        from .admin import LocalListingAdmin

        staff = make_staff(superuser=True)
        request = APIRequestFactory().post("/")
        request.user = staff
        obj = make_local_listing(make_user(), status=status)
        LocalListingAdmin(L, admin.site).save_model(request, obj, None, change=change)
        return staff, obj

    def test_create_active_logs_approve(self):
        staff, obj = self._save(S.ACTIVE)
        row = AuditLog.objects.get(action=AuditAction.LISTING_APPROVE, target_id=str(obj.pk))
        self.assertEqual((row.actor, row.target_id), (staff, str(obj.pk)))
        self.assertEqual(row.reason, "створено одразу активним в адмінці")

    def test_create_pending_no_log(self):
        _, obj = self._save(S.PENDING)
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.LISTING_APPROVE, target_id=str(obj.pk)).exists())


class ServiceDirectTests(CleanCacheTestCase):
    def test_mark_sold_sets_fields(self):
        listing = _approved(make_user())
        mark_sold(listing, "on_site", None)
        listing.refresh_from_db()
        self.assertEqual((listing.status, listing.sold_channel), (S.SOLD, "on_site"))
        self.assertIsNotNone(listing.sold_at)

    def test_notify_not_called_for_block(self):
        listing = _approved(make_user())
        with patch("local_listings.services._notify_owner") as notify:
            block_listing(listing, make_moderator(), "x", "moderator")
        notify.assert_not_called()


class ApprovedMarkerTests(CleanCacheTestCase):
    """Ревью 4.3a: approved_at - ознака «контент пройшов модерацію»; ремодерація її скидає."""

    def setUp(self):
        super().setUp()
        use_temp_media(self)
        self.owner = make_user()
        self.client = auth_client(self.owner)

    def _photo_ops(self, listing):
        img1 = LocalListingImage.objects.create(listing=listing, image="a1.jpg", is_primary=True)
        img2 = LocalListingImage.objects.create(listing=listing, image="a2.jpg")
        return img1, img2

    def _upload(self, listing):
        from django.core.files.uploadedfile import SimpleUploadedFile

        photo = SimpleUploadedFile("p.jpg", image_bytes(), content_type="image/jpeg")
        return self.client.post(_url(listing.pk, "images/"), {"images": photo}, format="multipart")

    def test_approve_sets_approved_at(self):
        listing = make_local_listing(self.owner, status=S.PENDING)
        approve_listing(listing, make_moderator())
        listing.refresh_from_db()
        self.assertIsNotNone(listing.approved_at)

    def test_reject_clears_approved_at(self):
        from .services import reject_listing

        listing = _approved(self.owner, S.PENDING)
        reject_listing(listing, make_moderator(), "нет")
        listing.refresh_from_db()
        self.assertIsNone(listing.approved_at)

    def test_active_photo_upload_clears_approved_at(self):
        listing = _approved(self.owner)
        self.assertEqual(self._upload(listing).status_code, 201)
        listing.refresh_from_db()
        self.assertIsNone(listing.approved_at)

    def test_hidden_photo_upload_keeps_status_clears_approved_at(self):
        listing = _approved(self.owner, S.HIDDEN)
        self.assertEqual(self._upload(listing).status_code, 201)
        listing.refresh_from_db()
        self.assertEqual((listing.status, listing.approved_at), (S.HIDDEN, None))

    def test_show_again_racing_photo_upload_goes_pending(self):
        """Ревью №3: «Показати знову» між запитами сброса approved_at не публікує нове фото без модерації."""
        from django.db.models.query import QuerySet

        listing = _approved(self.owner, S.HIDDEN)
        real_update = QuerySet.update
        calls = []

        def update_then_reshow(qs, **kwargs):
            result = real_update(qs, **kwargs)
            if qs.model is L and "approved_at" in kwargs and not calls:
                calls.append(1)
                # конкурентний PATCH hidden -> active під замком: рішення за свіжим approved_at
                fresh = L.objects.get(pk=listing.pk)
                if fresh.status == S.HIDDEN:
                    new_status = S.ACTIVE if fresh.approved_at is not None else S.PENDING
                    real_update(L.objects.filter(pk=listing.pk), status=new_status)
            return result

        with patch.object(QuerySet, "update", autospec=True, side_effect=update_then_reshow):
            self.assertEqual(self._upload(listing).status_code, 201)
        row = L.objects.get(pk=listing.pk)
        self.assertEqual((row.status, row.approved_at), (S.PENDING, None))

    def test_hidden_photo_upload_then_show_again_goes_pending(self):
        listing = _approved(self.owner, S.HIDDEN)
        self._upload(listing)
        r = self.client.patch(_url(listing.pk), {"status": "active"}, format="json")
        self.assertEqual(r.status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_hidden_photo_delete_then_show_again_goes_pending(self):
        listing = _approved(self.owner, S.HIDDEN)
        _, img2 = self._photo_ops(listing)
        self.assertEqual(self.client.delete(_url(listing.pk, f"images/{img2.pk}/")).status_code, 204)
        self.client.patch(_url(listing.pk), {"status": "active"}, format="json")
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_hidden_primary_change_then_show_again_goes_pending(self):
        listing = _approved(self.owner, S.HIDDEN)
        _, img2 = self._photo_ops(listing)
        r = self.client.patch(_url(listing.pk, f"images/{img2.pk}/"), {"is_primary": True}, format="json")
        self.assertEqual(r.status_code, 200)
        self.client.patch(_url(listing.pk), {"status": "active"}, format="json")
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_hidden_without_photo_change_shows_again_active(self):
        listing = _approved(self.owner, S.HIDDEN)
        self.client.patch(_url(listing.pk), {"status": "active"}, format="json")
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.ACTIVE)

    def test_expired_photo_upload_then_renew_goes_pending(self):
        listing = _approved(self.owner, S.EXPIRED, expires_at=_past())
        self.assertEqual(self._upload(listing).status_code, 201)
        r = self.client.post(_url(listing.pk, "renew/"))
        self.assertEqual(r.status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_expired_photo_delete_then_renew_extends_but_pending(self):
        listing = _approved(self.owner, S.EXPIRED, expires_at=_past())
        _, img2 = self._photo_ops(listing)
        self.assertEqual(self.client.delete(_url(listing.pk, f"images/{img2.pk}/")).status_code, 204)
        self.client.post(_url(listing.pk, "renew/"))
        listing.refresh_from_db()
        self.assertGreater(listing.expires_at, _future(59))

    def test_expired_primary_change_then_renew_goes_pending(self):
        listing = _approved(self.owner, S.EXPIRED, expires_at=_past())
        _, img2 = self._photo_ops(listing)
        self.client.patch(_url(listing.pk, f"images/{img2.pk}/"), {"is_primary": True}, format="json")
        self.client.post(_url(listing.pk, "renew/"))
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_moderator_photo_change_keeps_approval(self):
        listing = _approved(self.owner, S.HIDDEN)
        _, img2 = self._photo_ops(listing)
        r = auth_client(make_moderator()).delete(_url(listing.pk, f"images/{img2.pk}/"))
        self.assertEqual(r.status_code, 204)
        listing.refresh_from_db()
        self.assertIsNotNone(listing.approved_at)

    def test_legacy_hidden_without_approved_at_goes_pending_on_show(self):
        listing = make_local_listing(self.owner, status=S.HIDDEN, moderated_at=timezone.now(), expires_at=_future())
        self.client.patch(_url(listing.pk), {"status": "active"}, format="json")
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.PENDING)

    def test_substantive_edit_clears_approved_at_but_keeps_moderated_at(self):
        listing = _approved(self.owner)
        self.client.patch(_url(listing.pk), {"description": "Новий текст"}, format="json")
        listing.refresh_from_db()
        self.assertIsNone(listing.approved_at)
        self.assertIsNotNone(listing.moderated_at)

    def test_sold_photo_endpoints_400(self):
        listing = _approved(self.owner, S.SOLD)
        img1, _ = self._photo_ops(listing)
        self.assertEqual(self._upload(listing).status_code, 400)
        self.assertEqual(self.client.delete(_url(listing.pk, f"images/{img1.pk}/")).status_code, 400)
        r = self.client.patch(_url(listing.pk, f"images/{img1.pk}/"), {"is_primary": True}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_sold_photo_upload_message(self):
        listing = _approved(self.owner, S.SOLD)
        self.assertEqual(self._upload(listing).json()["detail"], "Продане оголошення не можна змінювати")

    def test_blocked_photo_upload_403(self):
        listing = _approved(self.owner, S.BLOCKED)
        self.assertEqual(self._upload(listing).status_code, 403)


class SoftDeleteGuardTests(CleanCacheTestCase):
    """Ревью 4.3a: видалення заблокованого власником, аудит видалення не власником."""

    def setUp(self):
        super().setUp()
        self.owner = make_user()

    def test_owner_delete_blocked_403_and_status_kept(self):
        listing = _approved(self.owner, S.BLOCKED, status_before_block="active", blocked_reason="спам")
        r = auth_client(self.owner).delete(_url(listing.pk))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["detail"], "Оголошення заблоковано модератором")
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.BLOCKED)

    def test_owner_delete_writes_no_audit(self):
        listing = _approved(self.owner)
        auth_client(self.owner).delete(_url(listing.pk))
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.LISTING_DELETE).exists())

    def test_moderator_delete_writes_audit(self):
        listing = _approved(self.owner)
        moderator = make_moderator()
        self.assertEqual(auth_client(moderator).delete(_url(listing.pk)).status_code, 204)
        log = AuditLog.objects.get(action=AuditAction.LISTING_DELETE)
        self.assertEqual((log.actor_id_snapshot, log.target_id), (moderator.pk, str(listing.pk)))

    def test_moderator_delete_blocked_allowed(self):
        listing = _approved(self.owner, S.BLOCKED)
        self.assertEqual(auth_client(make_moderator()).delete(_url(listing.pk)).status_code, 204)
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.DELETED)

    def test_service_stale_instance_deleted_404(self):
        from django.http import Http404

        listing = _approved(self.owner)
        L.objects.filter(pk=listing.pk).update(status=S.DELETED)
        with self.assertRaises(Http404):
            soft_delete_listing(listing)

    def test_service_stale_instance_blocked_for_owner_denied(self):
        listing = _approved(self.owner)
        L.objects.filter(pk=listing.pk).update(status=S.BLOCKED)
        with self.assertRaisesMessage(PermissionDenied, "Оголошення заблоковано модератором"):
            soft_delete_listing(listing, by=self.owner)
        self.assertEqual(L.objects.get(pk=listing.pk).status, S.BLOCKED)


class StaleUpdateRaceTests(CleanCacheTestCase):
    """Ревью 4.3a: PATCH з простроченим instance не затирає blocked/deleted (гонка з модератором)."""

    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.listing = _approved(self.owner)

    def _serializer(self, stale, data):
        from rest_framework.test import APIRequestFactory

        from .serializers import LocalListingUpdateSerializer

        request = APIRequestFactory().patch("/")
        request.user = self.owner
        ser = LocalListingUpdateSerializer(stale, data=data, partial=True, context={"request": request})
        ser.is_valid(raise_exception=True)
        return ser

    def test_block_between_validation_and_save_gives_403(self):
        from rest_framework.exceptions import PermissionDenied as DrfDenied

        ser = self._serializer(L.objects.get(pk=self.listing.pk), {"status": "hidden"})
        block_listing(self.listing, make_moderator(), "спам")
        with self.assertRaises(DrfDenied):
            ser.save()

    def test_stale_approved_at_reset_gives_pending_on_reshow(self):
        L.objects.filter(pk=self.listing.pk).update(status=S.HIDDEN)
        ser = self._serializer(L.objects.get(pk=self.listing.pk), {"status": "active"})
        self.assertIsNotNone(ser.instance.approved_at)
        L.objects.filter(pk=self.listing.pk).update(approved_at=None)
        ser.save()
        self.assertEqual(L.objects.get(pk=self.listing.pk).status, S.PENDING)

    def test_stale_expiry_passed_gives_400_on_reshow(self):
        from rest_framework.exceptions import ValidationError as DrfValidation

        L.objects.filter(pk=self.listing.pk).update(status=S.HIDDEN)
        ser = self._serializer(L.objects.get(pk=self.listing.pk), {"status": "active"})
        L.objects.filter(pk=self.listing.pk).update(expires_at=_past())
        with self.assertRaisesMessage(DrfValidation, "Термін дії закінчився"):
            ser.save()
        self.assertEqual(L.objects.get(pk=self.listing.pk).status, S.HIDDEN)

    def test_block_race_keeps_blocked_in_db(self):
        from rest_framework.exceptions import PermissionDenied as DrfDenied

        ser = self._serializer(L.objects.get(pk=self.listing.pk), {"mileage_km": 5})
        block_listing(self.listing, make_moderator(), "спам")
        with self.assertRaises(DrfDenied):
            ser.save()
        row = L.objects.get(pk=self.listing.pk)
        self.assertEqual((row.status, row.mileage_km), (S.BLOCKED, 50000))

    def test_delete_race_gives_404(self):
        from django.http import Http404

        ser = self._serializer(L.objects.get(pk=self.listing.pk), {"mileage_km": 5})
        L.objects.filter(pk=self.listing.pk).update(status=S.DELETED)
        with self.assertRaises(Http404):
            ser.save()

    def test_status_changed_gives_409(self):
        from .services import ListingChanged

        ser = self._serializer(L.objects.get(pk=self.listing.pk), {"mileage_km": 5})
        L.objects.filter(pk=self.listing.pk).update(status=S.HIDDEN)
        with self.assertRaisesMessage(ListingChanged, "Оголошення змінилося, оновіть сторінку"):
            ser.save()
        self.assertEqual(L.objects.get(pk=self.listing.pk).status, S.HIDDEN)

    def test_status_changed_http_409(self):
        from rest_framework.exceptions import APIException

        from .services import ListingChanged

        self.assertTrue(issubclass(ListingChanged, APIException))
        self.assertEqual(ListingChanged.status_code, 409)

    def test_mark_sold_after_block_race_denied(self):
        stale = L.objects.get(pk=self.listing.pk)
        block_listing(self.listing, make_moderator(), "спам")
        with self.assertRaises(PermissionDenied):
            mark_sold(stale)
        self.assertEqual(L.objects.get(pk=self.listing.pk).status, S.BLOCKED)

    def test_renew_stale_approved_at_reset_gives_pending(self):
        stale = _approved(self.owner, S.EXPIRED, expires_at=_past())
        L.objects.filter(pk=stale.pk).update(approved_at=None)
        self.assertIsNotNone(stale.approved_at)
        renew_listing_free(stale, self.owner)
        self.assertEqual(L.objects.get(pk=stale.pk).status, S.PENDING)

    def test_renew_deleted_race_404(self):
        from django.http import Http404

        stale = _approved(self.owner, S.EXPIRED, expires_at=_past())
        L.objects.filter(pk=stale.pk).update(status=S.DELETED)
        with self.assertRaises(Http404):
            renew_listing_free(stale, self.owner)


class ExpiredListingAccessTests(CleanCacheTestCase):
    """Ревью 4.3a п.7: active з простроченим expires_at (задача експірації ще не відпрацювала) - не публічне."""

    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.buyer = make_user()
        self.listing = _approved(self.owner, S.ACTIVE, expires_at=_past())

    def test_contact_404(self):
        self.assertEqual(auth_client(self.buyer).get(_url(self.listing.pk, "contact/")).status_code, 404)

    def test_start_conversation_rejected(self):
        with self.assertRaisesMessage(ValueError, "Оголошення не знайдено або неактивне."):
            get_or_create_conversation(self.buyer, "local", self.listing.pk, "Привіт")

    def test_seller_rating_404(self):
        self.assertEqual(self.client.get(f"/api/v1/deals/seller-rating/{self.owner.pk}/").status_code, 404)

    def test_active_in_term_contact_200(self):
        L.objects.filter(pk=self.listing.pk).update(expires_at=_future())
        self.assertEqual(auth_client(self.buyer).get(_url(self.listing.pk, "contact/")).status_code, 200)


class FavoritesVisibilityTests(CleanCacheTestCase):
    """Ревью 4.3a п.8: в обраному чужі оголошення лише active/sold."""

    def test_only_active_and_sold_listed(self):
        owner, buyer = make_user(), make_user()
        visible = {}
        for status in (S.ACTIVE, S.SOLD, S.HIDDEN, S.BLOCKED, S.EXPIRED, S.PENDING, S.REJECTED, S.DELETED):
            listing = _approved(owner, status)
            Favorite.objects.create(user=buyer, local_listing=listing)
            visible[listing.pk] = status
        data = auth_client(buyer).get("/api/v1/favorites/").json()
        shown = {item["listing_id"] for item in data}
        expected = {pk for pk, st in visible.items() if st in (S.ACTIVE, S.SOLD)}
        self.assertEqual(shown, expected)


class UserBanHiddenExpiredTests(CleanCacheTestCase):
    """Ревью 4.3a п.9: бан блокує й hidden/expired; розбан повертає."""

    def test_ban_blocks_hidden_and_expired_and_unban_restores(self):
        owner = make_user()
        admin = make_staff(superuser=True)
        hidden = _approved(owner, S.HIDDEN)
        expired = _approved(owner, S.EXPIRED, expires_at=_past())
        block_user(owner, admin, "порушення")
        self.assertEqual(
            sorted(L.objects.filter(pk__in=[hidden.pk, expired.pk]).values_list("status", flat=True)),
            [S.BLOCKED, S.BLOCKED],
        )
        unblock_user(owner, admin, "помилка")
        hidden.refresh_from_db()
        expired.refresh_from_db()
        self.assertEqual((hidden.status, expired.status), (S.HIDDEN, S.EXPIRED))


class CreatedActiveIsApprovedTests(CleanCacheTestCase):
    """Створене одразу active (засів staff) вважається схваленим; pending - ні."""

    def test_created_active_gets_approved_at(self):
        listing = make_local_listing(make_user(), status=S.ACTIVE)
        self.assertIsNotNone(listing.approved_at)

    def test_created_pending_has_no_approved_at(self):
        listing = make_local_listing(make_user(), status=S.PENDING)
        self.assertIsNone(listing.approved_at)
