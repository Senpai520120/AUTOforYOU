"""
Tests for C2C prompt 4: favorites, notifications, saved_searches.
"""

from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient, APITestCase

from favorites.models import Favorite
from local_listings.models import City, LocalListing, Region
from notifications.models import Notification
from notifications.services import create_notification, unread_count
from saved_searches.models import SavedSearch
from saved_searches.tasks import check_saved_searches
from tests.factories import make_local_listing, make_user

# ─── Helpers ─────────────────────────────────────────────────────────────────


def make_listing(owner, region, city, **kw):
    # A thin wrapper: region/city are passed positionally.
    return make_local_listing(owner, region=region, city=city, **kw)


class SetupMixin(TestCase):
    def setUp(self):
        self.buyer = make_user("buyer@test.com")
        self.seller = make_user("seller@test.com")
        self.region = Region.objects.create(name="Київська", slug="kyivska")
        self.city = City.objects.create(name="Київ", slug="kyiv", region=self.region)
        self.listing = make_listing(self.seller, self.region, self.city)
        self.client = APIClient()

    def auth(self, user):
        self.client.force_authenticate(user=user)


# ─── Notifications ────────────────────────────────────────────────────────────


class TestNotificationService(SetupMixin):
    def test_create_notification(self):
        n = create_notification(
            self.buyer.pk,
            Notification.Type.LISTING_APPROVED,
            "Заголовок",
            "Текст",
            "/local/1",
        )
        self.assertEqual(n.user_id, self.buyer.pk)
        self.assertEqual(n.type, Notification.Type.LISTING_APPROVED)
        self.assertFalse(n.is_read)

    def test_unread_count(self):
        create_notification(self.buyer.pk, Notification.Type.NEW_MESSAGE, "A", "")
        create_notification(self.buyer.pk, Notification.Type.NEW_MESSAGE, "B", "")
        self.assertEqual(unread_count(self.buyer.pk), 2)

    def test_unread_decreases_after_mark_read(self):
        n = create_notification(self.buyer.pk, Notification.Type.NEW_MESSAGE, "A", "")
        Notification.objects.filter(pk=n.pk).update(is_read=True)
        self.assertEqual(unread_count(self.buyer.pk), 0)


class TestNotificationAPI(SetupMixin):
    def test_anon_gets_401(self):
        r = self.client.get("/api/v1/notifications/")
        self.assertEqual(r.status_code, 401)

    def test_list_own_notifications(self):
        create_notification(self.buyer.pk, Notification.Type.NEW_MESSAGE, "Test", "")
        self.auth(self.buyer)
        r = self.client.get("/api/v1/notifications/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["count"], 1)

    def test_other_user_cannot_see(self):
        create_notification(self.buyer.pk, Notification.Type.NEW_MESSAGE, "Test", "")
        self.auth(self.seller)
        r = self.client.get("/api/v1/notifications/")
        self.assertEqual(r.data["count"], 0)

    def test_unread_count_api(self):
        create_notification(self.buyer.pk, Notification.Type.LISTING_APPROVED, "OK", "")
        self.auth(self.buyer)
        r = self.client.get("/api/v1/notifications/unread-count/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["unread_count"], 1)

    def test_mark_read_single(self):
        n = create_notification(self.buyer.pk, Notification.Type.NEW_MESSAGE, "A", "")
        self.auth(self.buyer)
        r = self.client.post("/api/v1/notifications/mark-read/", {"id": n.pk}, format="json")
        self.assertEqual(r.status_code, 200)
        n.refresh_from_db()
        self.assertTrue(n.is_read)

    def test_mark_read_all(self):
        create_notification(self.buyer.pk, Notification.Type.NEW_MESSAGE, "A", "")
        create_notification(self.buyer.pk, Notification.Type.NEW_MESSAGE, "B", "")
        self.auth(self.buyer)
        self.client.post("/api/v1/notifications/mark-read/", {"all": True}, format="json")
        self.assertEqual(unread_count(self.buyer.pk), 0)

    def test_moderation_creates_in_app_notification(self):
        """approve_listing must create an in-app Notification."""
        from local_listings.services import approve_listing

        admin = make_user("admin@test.com", role="admin", is_staff=True)
        self.listing.status = LocalListing.Status.PENDING
        self.listing.save()
        approve_listing(self.listing, admin)
        n = Notification.objects.filter(user=self.seller, type=Notification.Type.LISTING_APPROVED).first()
        self.assertIsNotNone(n)

    def test_reject_creates_in_app_notification(self):
        from local_listings.services import reject_listing

        admin = make_user("admin2@test.com", role="admin", is_staff=True)
        self.listing.status = LocalListing.Status.PENDING
        self.listing.save()
        reject_listing(self.listing, admin, "Погані фото")
        n = Notification.objects.filter(user=self.seller, type=Notification.Type.LISTING_REJECTED).first()
        self.assertIsNotNone(n)

    def test_new_message_creates_notification(self):
        """New message via messaging → in-app Notification for the recipient."""
        from messaging.services import get_or_create_conversation

        get_or_create_conversation(self.buyer, "local", self.listing.pk, "Привіт!")
        n = Notification.objects.filter(user=self.seller, type=Notification.Type.NEW_MESSAGE).first()
        self.assertIsNotNone(n)


# ─── Favorites ────────────────────────────────────────────────────────────────


class TestFavoritesAPI(SetupMixin):
    def test_anon_gets_401(self):
        r = self.client.get("/api/v1/favorites/")
        self.assertEqual(r.status_code, 401)

    def test_add_local_listing_to_favorites(self):
        self.auth(self.buyer)
        r = self.client.post(
            "/api/v1/favorites/",
            {"listing_type": "local", "listing_id": self.listing.pk},
            format="json",
        )
        self.assertEqual(r.status_code, 201)
        self.assertTrue(Favorite.objects.filter(user=self.buyer, local_listing=self.listing).exists())

    def test_duplicate_add_returns_200(self):
        self.auth(self.buyer)
        payload = {"listing_type": "local", "listing_id": self.listing.pk}
        self.client.post("/api/v1/favorites/", payload, format="json")
        r = self.client.post("/api/v1/favorites/", payload, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Favorite.objects.filter(user=self.buyer).count(), 1)

    def test_list_favorites(self):
        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        self.auth(self.buyer)
        r = self.client.get("/api/v1/favorites/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["count"], 1)
        self.assertEqual(r.data["results"][0]["listing_type"], "local")

    def test_other_user_sees_empty(self):
        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        self.auth(self.seller)
        r = self.client.get("/api/v1/favorites/")
        self.assertEqual(r.data["count"], 0)

    def test_remove_from_favorites(self):
        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        self.auth(self.buyer)
        r = self.client.delete(
            "/api/v1/favorites/",
            {"listing_type": "local", "listing_id": self.listing.pk},
            format="json",
        )
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Favorite.objects.filter(user=self.buyer).exists())

    def test_status_endpoint(self):
        self.auth(self.buyer)
        r = self.client.get(f"/api/v1/favorites/status/?listing_type=local&listing_id={self.listing.pk}")
        self.assertFalse(r.data["is_favorite"])
        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        r = self.client.get(f"/api/v1/favorites/status/?listing_type=local&listing_id={self.listing.pk}")
        self.assertTrue(r.data["is_favorite"])


# ─── SavedSearches ────────────────────────────────────────────────────────────


class TestSavedSearchAPI(SetupMixin):
    def test_anon_gets_401(self):
        r = self.client.get("/api/v1/saved-searches/")
        self.assertEqual(r.status_code, 401)

    def test_create_saved_search(self):
        self.auth(self.buyer)
        r = self.client.post(
            "/api/v1/saved-searches/",
            {"name": "Toyota 2020+", "filters": {"make": "Toyota", "year_min": "2020"}, "notify": True},
            format="json",
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(SavedSearch.objects.filter(user=self.buyer).count(), 1)

    def test_list_own_saved_searches(self):
        SavedSearch.objects.create(user=self.buyer, name="Test", filters={}, notify=True)
        self.auth(self.buyer)
        r = self.client.get("/api/v1/saved-searches/")
        self.assertEqual(r.data["count"], 1)

    def test_other_user_cannot_see(self):
        SavedSearch.objects.create(user=self.buyer, name="Test", filters={}, notify=True)
        self.auth(self.seller)
        r = self.client.get("/api/v1/saved-searches/")
        self.assertEqual(r.data["count"], 0)

    def test_delete_saved_search(self):
        ss = SavedSearch.objects.create(user=self.buyer, name="Test", filters={}, notify=True)
        self.auth(self.buyer)
        r = self.client.delete(f"/api/v1/saved-searches/{ss.pk}/")
        self.assertEqual(r.status_code, 204)
        self.assertFalse(SavedSearch.objects.filter(pk=ss.pk).exists())

    def test_other_user_cannot_delete(self):
        ss = SavedSearch.objects.create(user=self.buyer, name="Test", filters={}, notify=True)
        self.auth(self.seller)
        r = self.client.delete(f"/api/v1/saved-searches/{ss.pk}/")
        self.assertEqual(r.status_code, 404)


class TestSavedSearchTask(SetupMixin):
    def test_task_creates_notification_for_new_listing(self):
        """New matching listing — creates a Notification."""
        ss = SavedSearch.objects.create(
            user=self.buyer,
            name="Camry",
            filters={"make": "Toyota"},
            notify=True,
            last_notified_at=None,
        )
        # listing was created after saved_search.created_at — task should catch it
        # Force last_notified_at to be before listing creation
        import datetime

        from django.utils import timezone

        ss.last_notified_at = timezone.now() - datetime.timedelta(days=1)
        ss.save()

        # Ensure listing created_at is after last_notified_at
        self.listing.created_at = timezone.now()
        self.listing.save(update_fields=["created_at"] if hasattr(self.listing, "created_at") else [])

        check_saved_searches()
        n = Notification.objects.filter(user=self.buyer, type=Notification.Type.SAVED_SEARCH_MATCH).first()
        self.assertIsNotNone(n)

    def test_task_does_not_duplicate_on_rerun(self):
        """Re-running the task does not duplicate the notifications."""
        import datetime

        from django.utils import timezone

        SavedSearch.objects.create(
            user=self.buyer,
            name="Camry",
            filters={"make": "Toyota"},
            notify=True,
            last_notified_at=timezone.now() - datetime.timedelta(days=1),
        )
        check_saved_searches()
        count_first = Notification.objects.filter(user=self.buyer, type=Notification.Type.SAVED_SEARCH_MATCH).count()

        # Run again — last_notified_at is now updated, so no new listings
        check_saved_searches()
        count_second = Notification.objects.filter(user=self.buyer, type=Notification.Type.SAVED_SEARCH_MATCH).count()
        # Without this the test is green even when the task creates no notifications (0 == 0).
        self.assertGreater(count_first, 0)
        self.assertEqual(count_first, count_second)

    def test_failure_in_one_search_does_not_break_others_and_rolls_back(self):
        """A failure in one search: its notifications are rolled back, the others are processed."""
        import datetime
        from unittest.mock import patch

        from django.utils import timezone

        old = timezone.now() - datetime.timedelta(days=1)
        bad = SavedSearch.objects.create(
            user=self.buyer, name="Bad", filters={"make": "Toyota"}, notify=True, last_notified_at=old
        )
        other = make_user("other_ss@test.com")
        good = SavedSearch.objects.create(
            user=other, name="Good", filters={"make": "Toyota"}, notify=True, last_notified_at=old
        )

        from notifications.services import create_notification as real_create

        def flaky(user_id, *args, **kwargs):
            real_create(user_id, *args, **kwargs)
            if user_id == self.buyer.pk:
                raise RuntimeError("boom")

        with patch("notifications.services.create_notification", side_effect=flaky):
            result = check_saved_searches()

        self.assertEqual(result, {"processed": 1})
        self.assertEqual(Notification.objects.filter(user=self.buyer).count(), 0)
        self.assertGreater(Notification.objects.filter(user=other).count(), 0)
        bad.refresh_from_db()
        good.refresh_from_db()
        self.assertEqual(bad.last_notified_at, old)
        self.assertGreater(good.last_notified_at, old)

    def test_telegram_summary_sent_only_after_commit(self):
        import datetime
        from unittest.mock import patch

        from django.utils import timezone

        SavedSearch.objects.create(
            user=self.buyer,
            name="Camry",
            filters={"make": "Toyota"},
            notify=True,
            last_notified_at=timezone.now() - datetime.timedelta(days=1),
        )
        with patch("integrations.tasks.send_notification.delay") as send:
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                check_saved_searches()
                send.assert_not_called()  # inside the sending transaction there is no sending yet
            self.assertEqual(len(callbacks), 1)
            send.assert_called_once()  # after the commit - exactly one

    def test_task_skips_non_matching(self):
        """SavedSearch for Honda does not trigger on Toyota."""
        import datetime

        from django.utils import timezone

        SavedSearch.objects.create(
            user=self.buyer,
            name="Honda",
            filters={"make": "Honda"},
            notify=True,
            last_notified_at=timezone.now() - datetime.timedelta(days=1),
        )
        check_saved_searches()
        n = Notification.objects.filter(user=self.buyer, type=Notification.Type.SAVED_SEARCH_MATCH).first()
        self.assertIsNone(n)

    def test_soft_time_limit_is_not_swallowed(self):
        """SoftTimeLimitExceeded from search processing is propagated, not swallowed by the general except
Exception."""
        import datetime
        from unittest.mock import patch

        from celery.exceptions import SoftTimeLimitExceeded
        from django.utils import timezone

        SavedSearch.objects.create(
            user=self.buyer,
            name="Camry",
            filters={"make": "Toyota"},
            notify=True,
            last_notified_at=timezone.now() - datetime.timedelta(days=1),
        )
        with patch("saved_searches.tasks._process_search", side_effect=SoftTimeLimitExceeded()):
            with self.assertRaises(SoftTimeLimitExceeded):
                check_saved_searches()


# ── Task 4.7: pagination, mark-read, templates ────────────────────────────────


class TestNotifications47(APITestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.user = make_user()
        self.client.force_authenticate(self.user)

    def test_list_paginated(self):
        Notification.objects.bulk_create(
            Notification(user=self.user, type=Notification.Type.NEW_MESSAGE, title=f"n{i}") for i in range(60)
        )
        r = self.client.get("/api/v1/notifications/")
        self.assertEqual(r.data["count"], 60)
        self.assertIsNotNone(r.data["next"])

    def test_mark_read_validation_and_counts(self):
        mine = create_notification(self.user.pk, Notification.Type.NEW_MESSAGE, "mine")
        create_notification(self.user.pk, Notification.Type.NEW_MESSAGE, "mine2")
        other = create_notification(make_user().pk, Notification.Type.NEW_MESSAGE, "other")
        url = "/api/v1/notifications/mark-read/"
        self.assertEqual(self.client.post(url, {"id": "abc"}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url, {"id": other.pk}, format="json").data, {"marked": 0})
        other.refresh_from_db()
        self.assertFalse(other.is_read)
        self.assertEqual(self.client.post(url, {"id": mine.pk}, format="json").data, {"marked": 1})
        self.assertEqual(self.client.post(url, {"all": True}, format="json").data, {"marked": 1})

    def test_template_change_changes_text(self):
        from notifications.models import NotificationTemplate
        from notifications.services import notify

        NotificationTemplate.objects.update_or_create(
            code="deal_confirmed", defaults={"title": "Готово: {listing}", "text": "Т"}
        )
        with self.captureOnCommitCallbacks(execute=False):
            notify(self.user.pk, "deal_confirmed", {"listing": "BMW X5 2019"})
        self.assertEqual(Notification.objects.get(user=self.user).title, "Готово: BMW X5 2019")

    def test_broken_template_falls_back_and_logs(self):
        from notifications.models import NotificationTemplate
        from notifications.services import notify

        NotificationTemplate.objects.update_or_create(
            code="deal_confirmed", defaults={"title": "Біда {unknown} {listing.__class__}", "text": ""}
        )
        with self.assertLogs("notifications.services", level="ERROR"), self.captureOnCommitCallbacks(execute=False):
            notify(self.user.pk, "deal_confirmed", {"listing": "BMW X5 2019"})
        self.assertEqual(Notification.objects.get(user=self.user).title, "Угоду підтверджено")


# ── Task 4.4: favorites (B3, B4, B12, B14), saved searches (B5, B7, B12) ────────

FAV_URL = "/api/v1/favorites/"
SEARCH_URL = "/api/v1/saved-searches/"


class TestFavoritesVisibility44(SetupMixin):
    """05-S7 / B3: only visible (active, not expired) listings can be added; the rest answer 404 without a row."""

    def _post(self, listing_type, listing_id):
        return self.client.post(FAV_URL, {"listing_type": listing_type, "listing_id": listing_id}, format="json")

    def test_foreign_non_visible_local_listing_gives_404_and_no_row(self):
        from datetime import timedelta

        from django.utils import timezone

        S = LocalListing.Status
        self.auth(self.buyer)
        hidden_targets = [
            make_listing(self.seller, self.region, self.city, status=st)
            for st in (S.PENDING, S.HIDDEN, S.REJECTED, S.BLOCKED, S.DELETED, S.EXPIRED, S.SOLD, S.DRAFT)
        ]
        hidden_targets.append(
            make_listing(self.seller, self.region, self.city, expires_at=timezone.now() - timedelta(hours=1))
        )
        for target in hidden_targets:
            with self.subTest(status=target.status):
                self.assertEqual(self._post("local", target.pk).status_code, 404)
        self.assertFalse(Favorite.objects.exists())

    def test_adding_active_listing_counts_the_metric(self):
        from metrics.models import DailyMetric, MetricKey

        self.auth(self.buyer)
        with self.captureOnCommitCallbacks(execute=True):  # metrics are written after commit
            self.assertEqual(self._post("local", self.listing.pk).status_code, 201)
            self.assertEqual(self._post("local", self.listing.pk).status_code, 200)  # duplicate is not counted again
        self.assertEqual(DailyMetric.objects.get(key=MetricKey.FAVORITE_ADDED).value, 1)

    def test_listing_with_photo_serializes_image_url_as_string(self):
        """e2e regression: image_url used to be an ImageFieldFile, so POST and list answered 500."""
        from local_listings.models import LocalListingImage

        LocalListingImage.objects.create(listing=self.listing, image="local_photos/a.jpg", is_primary=True)
        self.auth(self.buyer)
        resp = self._post("local", self.listing.pk)
        self.assertEqual(resp.status_code, 201)
        self.assertIsInstance(resp.data["image_url"], str)
        self.assertTrue(resp.data["image_url"].endswith("/local_photos/a.jpg"))
        resp = self.client.get(FAV_URL)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["results"][0]["image_url"].endswith("/local_photos/a.jpg"))

    def test_list_marks_listing_that_became_hidden_as_unavailable_without_fields(self):
        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.HIDDEN)
        self.auth(self.buyer)
        row = self.client.get(FAV_URL).data["results"][0]
        self.assertTrue(row["unavailable"])
        self.assertEqual(row["unavailable_text"], "Оголошення більше недоступне")
        for field in ("title", "price", "currency", "image_url", "url"):
            self.assertNotIn(field, row)

    def test_blocked_listing_is_unavailable_in_list_and_cannot_be_added(self):
        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.BLOCKED)
        self.auth(self.buyer)
        row = self.client.get(FAV_URL).data["results"][0]
        self.assertTrue(row["unavailable"])
        self.assertNotIn("title", row)
        other = make_user("fan2@test.com")
        self.auth(other)
        self.assertEqual(self._post("local", self.listing.pk).status_code, 404)

    def test_active_listing_in_list_has_data(self):
        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        self.auth(self.buyer)
        row = self.client.get(FAV_URL).data["results"][0]
        self.assertFalse(row["unavailable"])
        self.assertEqual(row["title"], f"{self.listing.make} {self.listing.model} {self.listing.year}")

    def test_expired_by_date_listing_is_unavailable_in_list(self):
        from datetime import timedelta

        from django.utils import timezone

        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        LocalListing.objects.filter(pk=self.listing.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        self.auth(self.buyer)
        self.assertTrue(self.client.get(FAV_URL).data["results"][0]["unavailable"])

    def test_imported_lot_visibility_follows_catalog_rules(self):
        from django.test import override_settings

        from tests.factories import make_listing as make_lot
        from tests.factories import make_vehicle

        retail = make_lot(make_vehicle(), self.seller)
        wholesale = make_lot(make_vehicle(), self.seller, channel="wholesale")
        self.auth(self.buyer)
        with override_settings(LOTS_ENABLED=True, B2B_ENABLED=True):
            self.assertEqual(self._post("imported", retail.pk).status_code, 201)
            self.assertEqual(self._post("imported", wholesale.pk).status_code, 404)  # plain buyer: no wholesale
            self.assertTrue(self.client.get(FAV_URL).data["results"][0]["listing_type"] == "imported")
        with override_settings(LOTS_ENABLED=False):
            self.assertEqual(self._post("imported", retail.pk).status_code, 404)
        self.assertEqual(Favorite.objects.filter(imported_listing=wholesale).count(), 0)

    def test_wholesale_lot_already_favorited_is_unavailable_for_plain_buyer(self):
        from django.test import override_settings

        from tests.factories import make_listing as make_lot
        from tests.factories import make_vehicle

        wholesale = make_lot(make_vehicle(), self.seller, channel="wholesale")
        Favorite.objects.create(user=self.buyer, imported_listing=wholesale)
        self.auth(self.buyer)
        with override_settings(LOTS_ENABLED=True, B2B_ENABLED=True):
            row = self.client.get(FAV_URL).data["results"][0]
        self.assertTrue(row["unavailable"])
        self.assertNotIn("title", row)


class TestFavoritesInput44(SetupMixin):
    """05-Q8 / B4: garbage -> 400, nonexistent -> 404, missing listing_type -> 400 (POST, DELETE, status)."""

    def test_garbage_listing_id_is_400_everywhere(self):
        self.auth(self.buyer)
        for bad in ("abc", 0, -1, 10**12, "1; DROP", None, [1]):
            with self.subTest(listing_id=bad):
                body = {"listing_type": "local", "listing_id": bad}
                self.assertEqual(self.client.post(FAV_URL, body, format="json").status_code, 400)
                self.assertEqual(self.client.delete(FAV_URL, body, format="json").status_code, 400)
        self.assertEqual(self.client.delete(f"{FAV_URL}?listing_type=local&listing_id=abc").status_code, 400)
        self.assertEqual(self.client.get(f"{FAV_URL}status/?listing_type=local&listing_id=abc").status_code, 400)

    def test_unknown_listing_type_is_400(self):
        self.auth(self.buyer)
        body = {"listing_type": "weird", "listing_id": self.listing.pk}
        self.assertEqual(self.client.post(FAV_URL, body, format="json").status_code, 400)

    def test_nonexistent_listing_is_404_everywhere(self):
        self.auth(self.buyer)
        body = {"listing_type": "local", "listing_id": 999999}
        self.assertEqual(self.client.post(FAV_URL, body, format="json").status_code, 404)
        self.assertEqual(self.client.delete(f"{FAV_URL}?listing_type=local&listing_id=999999").status_code, 404)
        self.assertEqual(self.client.get(f"{FAV_URL}status/?listing_type=local&listing_id=999999").status_code, 404)

    def test_missing_listing_type_is_400_on_delete_and_status(self):
        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        self.auth(self.buyer)
        self.assertEqual(self.client.delete(f"{FAV_URL}?listing_id={self.listing.pk}").status_code, 400)
        self.assertEqual(self.client.get(f"{FAV_URL}status/?listing_id={self.listing.pk}").status_code, 400)
        self.assertEqual(self.client.get(f"{FAV_URL}status/").status_code, 400)
        self.assertTrue(Favorite.objects.filter(user=self.buyer).exists())  # nothing was deleted by mistake

    def test_delete_accepts_query_string_and_still_json_body(self):
        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        self.auth(self.buyer)
        r = self.client.delete(f"{FAV_URL}?listing_type=local&listing_id={self.listing.pk}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, {"deleted": True})
        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        body = {"listing_type": "local", "listing_id": self.listing.pk}
        self.assertEqual(self.client.delete(FAV_URL, body, format="json").data, {"deleted": True})

    def test_user_can_remove_favorite_of_listing_that_is_no_longer_visible(self):
        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.DELETED)
        self.auth(self.buyer)
        r = self.client.delete(f"{FAV_URL}?listing_type=local&listing_id={self.listing.pk}")
        self.assertEqual(r.data, {"deleted": True})

    def test_list_is_paginated_for_sixty_records(self):
        listings = [make_listing(self.seller, self.region, self.city) for _ in range(60)]
        Favorite.objects.bulk_create(Favorite(user=self.buyer, local_listing=ll) for ll in listings)
        self.auth(self.buyer)
        r = self.client.get(FAV_URL)
        self.assertEqual(r.data["count"], 60)
        self.assertEqual(len(r.data["results"]), 20)
        self.assertIsNotNone(r.data["next"])

    def test_database_rejects_row_without_target_or_with_two(self):
        from django.db import IntegrityError, transaction

        with self.assertRaisesMessage(IntegrityError, "fav_exactly_one_target"):
            with transaction.atomic():
                Favorite.objects.create(user=self.buyer)
        from tests.factories import make_listing as make_lot
        from tests.factories import make_vehicle

        lot = make_lot(make_vehicle(), self.seller)
        with self.assertRaisesMessage(IntegrityError, "fav_exactly_one_target"):
            with transaction.atomic():
                Favorite.objects.create(user=self.buyer, local_listing=self.listing, imported_listing=lot)


class TestFavoritesConstraintMigration44(TransactionTestCase):
    """The migration deletes rows that violate "exactly one target" before adding the CHECK; reverse works."""

    def test_invalid_rows_are_deleted_valid_kept_and_reverse_is_noop(self):
        from django.core.management import call_command
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        from django.utils import timezone

        user = make_user("mig_fav@test.com")
        owner = make_user("mig_fav_owner@test.com")
        region = Region.objects.create(name="Мігр", slug="migr")
        city = City.objects.create(name="Мігр", slug="migr-c", region=region)
        listing = make_listing(owner, region, city)
        try:
            call_command("migrate", "favorites", "0001", verbosity=0)
            apps = MigrationExecutor(connection).loader.project_state([("favorites", "0001_initial")]).apps
            OldFavorite = apps.get_model("favorites", "Favorite")
            valid = OldFavorite.objects.create(user_id=user.pk, local_listing_id=listing.pk, created_at=timezone.now())
            broken = OldFavorite.objects.create(user_id=user.pk, created_at=timezone.now())
            with self.assertLogs("favorites.migrations.0002_favorite_one_target_check", level="WARNING") as logs:
                call_command("migrate", "favorites", "0002", verbosity=0)
            self.assertIn("deleted 1 ", logs.output[0])
            self.assertEqual(list(Favorite.objects.values_list("pk", flat=True)), [valid.pk])
            self.assertFalse(Favorite.objects.filter(pk=broken.pk).exists())
            call_command("migrate", "favorites", "0001", verbosity=0)  # reverse does not fail
        finally:
            call_command("migrate", verbosity=0)


class TestSavedSearchLimits44(SetupMixin):
    """B5 / B12: filters validation, size and per-user limit, pagination, config endpoint."""

    def _post(self, filters, name="S"):
        return self.client.post(SEARCH_URL, {"name": name, "filters": filters, "notify": True}, format="json")

    def test_filters_list_and_invalid_value_are_400(self):
        self.auth(self.buyer)
        self.assertEqual(self._post([1, 2]).status_code, 400)
        resp = self._post({"year_min": "abc"})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("year_min", resp.data["filters"])
        self.assertEqual(self._post({"ordering": "hack"}).status_code, 400)
        self.assertFalse(SavedSearch.objects.exists())

    def test_unknown_keys_are_dropped(self):
        self.auth(self.buyer)
        resp = self._post({"make": "Audi", "evil": "x", "page": "3"})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["filters"], {"make": "Audi"})

    def test_oversized_filters_are_400(self):
        from django.test import override_settings

        self.auth(self.buyer)
        with override_settings(SAVED_SEARCH_MAX_FILTERS_BYTES=40):
            self.assertEqual(self._post({"make": "A" * 50}).status_code, 400)
            self.assertEqual(self._post({"make": "Audi"}).status_code, 201)

    def test_per_user_limit_blocks_extra_search_but_not_edit_or_other_users(self):
        from django.test import override_settings

        with override_settings(SAVED_SEARCH_MAX_PER_USER=2):
            self.auth(self.buyer)
            self.assertEqual(self._post({"make": "A"}).status_code, 201)
            self.assertEqual(self._post({"make": "B"}).status_code, 201)
            self.assertEqual(self._post({"make": "C"}).status_code, 400)
            self.assertEqual(SavedSearch.objects.filter(user=self.buyer).count(), 2)
            first = SavedSearch.objects.filter(user=self.buyer).first()
            patch = self.client.patch(f"{SEARCH_URL}{first.pk}/", {"name": "Нове"}, format="json")
            self.assertEqual(patch.status_code, 200)
            self.auth(self.seller)
            self.assertEqual(self._post({"make": "D"}).status_code, 201)

    def test_list_is_paginated_for_sixty_records(self):
        SavedSearch.objects.bulk_create(SavedSearch(user=self.buyer, name=f"s{i}", filters={}) for i in range(60))
        self.auth(self.buyer)
        r = self.client.get(SEARCH_URL)
        self.assertEqual(r.data["count"], 60)
        self.assertEqual(len(r.data["results"]), 20)
        self.assertIsNotNone(r.data["next"])

    def test_config_endpoint(self):
        from django.test import override_settings

        self.assertEqual(self.client.get(f"{SEARCH_URL}config/").status_code, 401)
        self.auth(self.buyer)
        with override_settings(SAVED_SEARCH_MAX_PER_USER=7, SAVED_SEARCH_SCHEDULE_TEXT="Щодня о 10:00",
                               LOT_ALERTS_INTERVAL_MINUTES=10, LOT_ALERTS_MAX_PER_DAY=3):
            r = self.client.get(f"{SEARCH_URL}config/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, {
            "schedule_text": "Щодня о 10:00", "max_per_user": 7,
            "lot_schedule_text": "Нові лоти перевіряються кожні 10 хв. Ліміт повідомлень на добу: 3.",
        })


class TestSavedSearchTask44(SetupMixin):
    """B7 / G1.3 / 05-Q15 / 05-C5: publication-date cursor, shared filter, blocked excluded, limits from settings."""

    def setUp(self):
        super().setUp()
        import datetime
        from unittest.mock import patch

        from django.utils import timezone

        self.t0 = timezone.now() - datetime.timedelta(days=2)
        for target in ("integrations.tasks.send_notification.delay",):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _notified(self, user=None):
        return Notification.objects.filter(user=user or self.buyer, type=Notification.Type.SAVED_SEARCH_MATCH)

    def test_listing_created_before_run_and_approved_after_is_sent_by_second_run(self):
        import datetime

        from django.utils import timezone

        SavedSearch.objects.create(
            user=self.buyer,
            name="A",
            filters={},
            notify=True,
            last_notified_at=timezone.now() - datetime.timedelta(hours=1),
        )
        LocalListing.objects.all().delete()
        pending = make_listing(self.seller, self.region, self.city, status=LocalListing.Status.PENDING)
        # submitted days ago (before the cursor), approved only now: the cursor must follow the approval date
        LocalListing.objects.filter(pk=pending.pk).update(created_at=timezone.now() - datetime.timedelta(days=5))
        check_saved_searches()
        self.assertEqual(self._notified().count(), 0)
        LocalListing.objects.filter(pk=pending.pk).update(
            status=LocalListing.Status.ACTIVE, moderated_at=timezone.now()
        )
        check_saved_searches()
        self.assertEqual(self._notified().count(), 1)

    def test_blocked_listing_is_not_sent(self):
        SavedSearch.objects.create(user=self.buyer, name="A", filters={}, notify=True, last_notified_at=self.t0)
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.BLOCKED)
        check_saved_searches()
        self.assertEqual(self._notified().count(), 0)

    def test_task_and_catalog_return_the_same_listings_for_search_region_and_price(self):
        from decimal import Decimal

        from pricing.models import ExchangeRate

        region2 = Region.objects.create(name="Одеська", slug="odeska")
        city2 = City.objects.create(name="Одеса", slug="odesa", region=region2)
        from django.utils import timezone

        ExchangeRate.objects.create(
            from_currency="USD", to_currency="UAH", rate=Decimal("40"), date=timezone.localdate()
        )
        LocalListing.objects.all().delete()
        match = make_listing(self.seller, self.region, self.city, make="Audi", model="A4", price="5000", currency="USD")
        make_listing(self.seller, region2, city2, make="Audi", model="A6", price="5000", currency="USD")  # region
        make_listing(
            self.seller, self.region, self.city, make="Audi", model="A8", price="9000", currency="USD"
        )  # price
        make_listing(self.seller, self.region, self.city, make="BMW", model="X5", price="5000", currency="USD")  # text
        params = {"search": "audi", "region": str(self.region.pk), "price_max": "6000", "price_currency": "USD"}
        SavedSearch.objects.create(user=self.buyer, name="A", filters=params, notify=True, last_notified_at=self.t0)
        from django.core.cache import cache

        cache.clear()
        catalog = APIClient().get("/api/v1/local/listings/", params)
        self.assertEqual([row["id"] for row in catalog.json()["results"]], [match.pk])
        check_saved_searches()
        self.assertEqual(list(self._notified().values_list("link", flat=True)), [f"/local/{match.pk}"])

    def test_max_items_comes_from_settings(self):
        import datetime

        from django.test import override_settings
        from django.utils import timezone

        SavedSearch.objects.create(user=self.buyer, name="A", filters={}, notify=True, last_notified_at=self.t0)
        LocalListing.objects.all().delete()
        for i in range(5):
            ll = make_listing(self.seller, self.region, self.city)
            LocalListing.objects.filter(pk=ll.pk).update(moderated_at=timezone.now() - datetime.timedelta(hours=i + 1))
        with override_settings(SAVED_SEARCH_MAX_ITEMS=2):
            check_saved_searches()
        self.assertEqual(self._notified().count(), 3)  # 2 separate + "і ще 3"
        self.assertTrue(self._notified().filter(text="і ще 3 нових оголошень").exists())

    def test_broken_stored_filters_are_logged_and_other_users_still_notified(self):
        import logging

        other = make_user("good_ss@test.com")
        SavedSearch.objects.create(
            user=self.buyer, name="Bad", filters={"year_min": "abc"}, notify=True, last_notified_at=self.t0
        )
        SavedSearch.objects.create(user=other, name="Bad2", filters=[1, 2], notify=True, last_notified_at=self.t0)
        third = make_user("good2_ss@test.com")
        SavedSearch.objects.create(
            user=third, name="Good", filters={"make": "Toyota"}, notify=True, last_notified_at=self.t0
        )
        with self.assertLogs("saved_searches.tasks", level=logging.WARNING) as logs:
            result = check_saved_searches()
        self.assertEqual(result, {"processed": 1})
        self.assertEqual(len(logs.records), 2)
        self.assertEqual(self._notified(third).count(), 1)

    def test_telegram_enqueue_error_is_logged_not_swallowed(self):
        import logging
        from unittest.mock import patch

        SavedSearch.objects.create(user=self.buyer, name="A", filters={}, notify=True, last_notified_at=self.t0)
        with patch("integrations.tasks.send_notification.delay", side_effect=RuntimeError("broker down")):
            with self.assertLogs("saved_searches.tasks", level=logging.ERROR):
                with self.captureOnCommitCallbacks(execute=True):
                    check_saved_searches()
        self.assertEqual(self._notified().count(), 1)  # in-app notification is kept


class TestC2CClosed44(SetupMixin):
    """B14: with C2C_ENABLED=false the catalog, local favorites and saved searches answer 404.

    Saved searches of lots (11.10) stay open while LOTS_ENABLED is on, so that catalog is closed here too.
    """

    def test_everything_is_404_when_section_is_off(self):
        from django.test import override_settings

        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        self.auth(self.buyer)
        with override_settings(C2C_ENABLED=False, LOTS_ENABLED=False):
            self.assertEqual(self.client.get("/api/v1/local/listings/").status_code, 404)
            self.assertEqual(self.client.get(SEARCH_URL).status_code, 404)
            self.assertEqual(self.client.get(f"{SEARCH_URL}config/").status_code, 404)
            body = {"listing_type": "local", "listing_id": self.listing.pk}
            self.assertEqual(self.client.post(FAV_URL, body, format="json").status_code, 404)
            self.assertEqual(
                self.client.delete(f"{FAV_URL}?listing_type=local&listing_id={self.listing.pk}").status_code, 404
            )
            self.assertEqual(
                self.client.get(f"{FAV_URL}status/?listing_type=local&listing_id={self.listing.pk}").status_code, 404
            )
        self.assertTrue(Favorite.objects.filter(user=self.buyer).exists())


class TestSecurityReview44(SetupMixin):
    def test_saved_search_skips_listing_with_past_expiry(self):
        import datetime

        from django.utils import timezone

        SavedSearch.objects.create(
            user=self.buyer,
            name="A",
            filters={},
            notify=True,
            last_notified_at=timezone.now() - datetime.timedelta(days=1),
        )
        LocalListing.objects.filter(pk=self.listing.pk).update(
            moderated_at=timezone.now(), expires_at=timezone.now() - datetime.timedelta(minutes=1)
        )
        check_saved_searches()
        self.assertEqual(Notification.objects.filter(user=self.buyer).count(), 0)

    def test_status_of_hidden_listing_is_404_unless_in_own_favorites(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.HIDDEN)
        url = f"{FAV_URL}status/?listing_type=local&listing_id={self.listing.pk}"
        self.auth(self.buyer)
        self.assertEqual(self.client.get(url).status_code, 404)
        Favorite.objects.create(user=self.buyer, local_listing=self.listing)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["is_favorite"])

    def test_unknown_key_with_list_value_is_dropped_not_rejected(self):
        self.auth(self.buyer)
        r = self.client.post(SEARCH_URL, {"name": "S", "filters": {"make": "Audi", "zzz": [1]}}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["filters"], {"make": "Audi"})
