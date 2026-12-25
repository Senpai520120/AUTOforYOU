"""Subscriptions for import lots (11.10): matching, alerts, limits and API access."""

from datetime import timedelta
from unittest.mock import patch

from aiogram.exceptions import TelegramRetryAfter
from aiogram.methods import SendMessage
from celery.exceptions import Retry
from django.conf import settings
from django.db.models import QuerySet
from django.test import override_settings
from django.utils import timezone

from listings.models import Listing
from notifications.models import Notification
from pricing.models import Calculation
from task_ledger.models import FailedTask
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_listing, make_user, make_vehicle
from users.export import build_user_export
from users.services import anonymize_user

from .lot_alerts import AlertRefused, _match_user, match_new_lots, send_batch
from .models import LotAlert, SavedSearch
from .tasks import purge_old_lot_alerts, send_lot_alert

URL = "/api/v1/saved-searches/"
SEND = "integrations.tasks.send_notification"
QUEUE = "saved_searches.tasks.send_lot_alert.delay"
LOTS_ONLY = {"LOTS_ENABLED": True, "C2C_ENABLED": False, "C2C_PUBLIC_POSTING_ENABLED": False}


@override_settings(**LOTS_ONLY, LOT_ALERTS_MAX_PER_DAY=3, SAVED_SEARCH_MAX_ITEMS=10, SITE_URL="https://site.test/")
class _LotCase(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user()
        cls.seller = make_user()

    def search(self, filters=None, user=None, **kw):
        kw.setdefault('name', 'Мій пошук')
        search = SavedSearch.objects.create(
            user=user or self.user, kind=SavedSearch.Kind.LOT, filters=filters or {}, **kw)
        # The Windows clock ticks every ~15 ms: without the shift a lot made next can get the same timestamp.
        SavedSearch.objects.filter(pk=search.pk).update(created_at=timezone.now() - timedelta(minutes=1))
        search.refresh_from_db()
        return search

    def publish(self, listing, *, seconds_from_now):
        Listing.objects.filter(pk=listing.pk).update(created_at=timezone.now() + timedelta(seconds=seconds_from_now))

    def lot(self, vehicle=None, **kw):
        vehicle_kw = dict(make="BMW", model="X5 M Sport", year=2019, fuel_type="diesel", damage_type="Front End")
        vehicle_kw.update(vehicle or {})
        return make_listing(make_vehicle(**vehicle_kw), self.seller, **kw)

    def run_matching(self):
        """Run the matching; returns the batches that were queued for sending."""
        with patch(QUEUE) as delay, self.captureOnCommitCallbacks(execute=True):
            match_new_lots()
        return [c.args[0] for c in delay.call_args_list]

    def alerted_ids(self, user=None):
        return sorted(LotAlert.objects.filter(user=user or self.user).values_list("listing_id", flat=True))


class LotMatchingTests(_LotCase):
    FILTERS = {
        "make": "bmw",
        "model": "x5",
        "year_min": "2018",
        "year_max": "2020",
        "min_price": "9000",
        "max_price": "11000",
        "currency": "USD",
        "fuel_type": "diesel",
        "source_auction": "copart",
        "damage": "front",
        "search": "bmw sport",
    }

    def test_lot_matching_every_filter_is_alerted(self):
        search = self.search(self.FILTERS)
        lot = self.lot(price=10000)

        batches = self.run_matching()

        self.assertEqual(self.alerted_ids(), [lot.pk])
        self.assertEqual(len(batches), 1)
        note = Notification.objects.get(user=self.user)
        self.assertEqual(note.link, f"/listings/{lot.pk}")
        self.assertEqual(note.title, f"Новий лот за пошуком «{search.name}»")
        self.assertEqual(note.text, "BMW X5 M Sport 2019, 10000.00 USD")

    def test_each_filter_excludes_a_lot_that_does_not_fit(self):
        self.search(self.FILTERS)
        misfits = {
            "make": {"vehicle": {"make": "Audi"}},
            "model": {"vehicle": {"model": "X3 M Sport"}},
            "year_min": {"vehicle": {"year": 2017}},
            "year_max": {"vehicle": {"year": 2021}},
            "min_price": {"price": 8999},
            "max_price": {"price": 11001},
            "currency": {"currency": "EUR"},
            "fuel_type": {"vehicle": {"fuel_type": "petrol"}},
            "source_auction": {"vehicle": {"source_auction": "iaai"}},
            "damage": {"vehicle": {"damage_type": "Rear"}},
            "search": {"vehicle": {"model": "X5"}},
        }
        for name, kw in misfits.items():
            with self.subTest(filter=name):
                self.lot(**{"price": 10000, **kw})
                self.run_matching()
                self.assertEqual(self.alerted_ids(), [])

    def test_lots_not_on_public_offer_are_not_alerted(self):
        self.search()
        for kw in (
            {"is_hidden": True},
            {"is_demo": True},
            {"availability": Listing.Availability.REMOVED},
            {"status": "sold"},
            {"channel": "wholesale"},
        ):
            with self.subTest(**kw):
                self.lot(**kw)
                self.run_matching()
                self.assertEqual(self.alerted_ids(), [])

    def test_lot_published_before_the_search_is_not_alerted(self):
        self.publish(self.lot(), seconds_from_now=-120)
        self.search()
        self.run_matching()
        self.assertEqual(self.alerted_ids(), [])

    def test_second_run_does_not_alert_again(self):
        self.search()
        self.lot()
        self.assertEqual(len(self.run_matching()), 1)

        self.assertEqual(self.run_matching(), [])
        self.assertEqual(Notification.objects.filter(user=self.user).count(), 1)

        fresh = self.lot()  # the next run reports only what is new
        self.assertEqual(len(self.run_matching()), 1)
        self.assertEqual(Notification.objects.filter(user=self.user, link=f'/listings/{fresh.pk}').count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.user).count(), 2)

    def test_lot_matching_two_searches_is_alerted_once(self):
        self.search()
        self.search({"make": "BMW"})
        lot = self.lot()
        self.run_matching()
        self.assertEqual(self.alerted_ids(), [lot.pk])
        self.assertEqual(Notification.objects.filter(user=self.user).count(), 1)

    def test_deleting_the_search_does_not_repeat_the_alert_from_another(self):
        other = self.search({"make": "Audi"})
        first = self.search({"make": "BMW"})
        lot = self.lot()
        self.run_matching()
        first.delete()
        SavedSearch.objects.filter(pk=other.pk).update(filters={})

        self.assertEqual(self.run_matching(), [])
        self.assertEqual(self.alerted_ids(), [lot.pk])

    def test_switched_off_search_is_not_matched(self):
        self.search(notify=False)
        self.lot()
        self.run_matching()
        self.assertEqual(self.alerted_ids(), [])

    def test_switching_on_again_skips_lots_published_meanwhile(self):
        search = self.search(notify=False)
        self.lot()
        response = auth_client(self.user).patch(f"{URL}{search.pk}/", {"notify": True}, format="json")
        self.assertEqual(response.status_code, 200)
        self.run_matching()
        self.assertEqual(self.alerted_ids(), [])

        fresh = self.lot()
        self.publish(fresh, seconds_from_now=1)
        self.run_matching()
        self.assertEqual(self.alerted_ids(), [fresh.pk])

    def test_new_filters_skip_lots_published_before_the_change(self):
        search = self.search({"make": "Audi"})
        self.lot()
        self.run_matching()
        response = auth_client(self.user).patch(f"{URL}{search.pk}/", {"filters": {"make": "BMW"}}, format="json")
        self.assertEqual(response.status_code, 200)
        self.run_matching()
        self.assertEqual(self.alerted_ids(), [])

    def test_banned_user_is_not_matched(self):
        banned = make_user(is_banned=True)
        self.search(user=banned)
        self.lot()
        self.run_matching()
        self.assertEqual(self.alerted_ids(banned), [])

    def test_user_waiting_for_deletion_is_not_matched(self):
        leaving = make_user(deletion_scheduled_at=timezone.now())
        self.search(user=leaving)
        self.lot()
        self.assertEqual(self.run_matching(), [])
        self.assertEqual(self.alerted_ids(leaving), [])

    def test_nothing_happens_while_lots_are_off(self):
        self.search()
        self.lot()
        with override_settings(LOTS_ENABLED=False):
            self.assertEqual(match_new_lots(), {"skipped": "lots_disabled"})
        self.assertEqual(self.alerted_ids(), [])

    def test_broken_stored_filters_do_not_stop_other_users(self):
        self.search({"year_min": "abc"}, user=make_user())
        self.search()
        lot = self.lot()
        with self.assertLogs("saved_searches.lot_alerts", "WARNING"):
            self.run_matching()
        self.assertEqual(self.alerted_ids(), [lot.pk])

    @override_settings(SAVED_SEARCH_MAX_ITEMS=2)
    def test_overflow_is_one_summary_with_the_catalog_link(self):
        self.search({"make": "BMW"})
        for _ in range(4):
            self.lot()
        self.run_matching()
        self.assertEqual(len(self.alerted_ids()), 4)
        notes = Notification.objects.filter(user=self.user)
        self.assertEqual(notes.count(), 3)
        self.assertEqual(notes.get(link="/listings?make=BMW").text, "і ще 2 нових лотів")

    @override_settings(SAVED_SEARCH_MAX_ITEMS=1)
    def test_catalog_link_too_long_for_a_notification_falls_back_to_the_catalog(self):
        self.search({"make": "BMW", "unused": "і" * 100})  # 600 characters once encoded
        self.lot()
        self.lot()
        self.run_matching()
        self.assertEqual(Notification.objects.get(user=self.user, text="і ще 1 нових лотів").link, "/listings")

    @override_settings(LOT_ALERTS_MAX_PER_DAY=1)
    def test_daily_limit_holds_lots_for_24_hours(self):
        other = make_user()
        self.search()
        first = self.lot()
        self.run_matching()
        self.publish(first, seconds_from_now=-120)  # out of reach of the next search
        self.search(user=other)
        second = self.lot()

        self.run_matching()

        self.assertEqual(self.alerted_ids(), [first.pk])
        self.assertEqual(self.alerted_ids(other), [second.pk])  # the limit is per user

        LotAlert.objects.filter(user=self.user).update(created_at=timezone.now() - timedelta(hours=25))
        self.run_matching()
        self.assertEqual(self.alerted_ids(), [first.pk, second.pk])

    @override_settings(LOT_ALERTS_MAX_PER_DAY=1)
    def test_daily_limit_is_not_reset_at_midnight(self):
        self.search()
        first = self.lot()
        self.run_matching()
        midnight = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        LotAlert.objects.update(created_at=midnight - timedelta(hours=1))
        self.lot()

        self.assertFalse(_match_user(self.user.pk, midnight + timedelta(minutes=5)))
        self.assertEqual(self.alerted_ids(), [first.pk])

    def test_user_is_locked_before_the_searches(self):
        # SQLite has no row locks, so the order of the locking queries is what can be checked.
        self.search()
        self.lot()
        with patch.object(QuerySet, "select_for_update", autospec=True,
                          side_effect=QuerySet.select_for_update) as lock:
            self.run_matching()
        self.assertEqual([c.args[0].model for c in lock.call_args_list], [type(self.user), SavedSearch])

    def test_lost_message_is_queued_again(self):
        self.search()
        self.lot()
        [batch] = self.run_matching()
        LotAlert.objects.update(created_at=timezone.now() - timedelta(minutes=31))
        self.assertEqual(self.run_matching(), [batch])

    def test_lost_message_is_queued_again_only_a_few_times_and_not_every_run(self):
        self.search()
        self.lot()
        [batch] = self.run_matching()
        LotAlert.objects.update(created_at=timezone.now() - timedelta(hours=2))
        for attempt in range(3):
            with self.subTest(attempt=attempt):
                self.assertEqual(self.run_matching(), [batch])
                self.assertEqual(self.run_matching(), [])  # the next run is too soon
                LotAlert.objects.update(resent_at=timezone.now() - timedelta(minutes=31))
        self.assertEqual(self.run_matching(), [])


class LotMessageTests(_LotCase):
    def setUp(self):
        super().setUp()
        self.saved = self.search({"make": "BMW"})
        self.listing = self.lot(price=10000)
        [self.batch] = self.run_matching()

    def send(self):
        with patch(SEND, return_value={"sent": True}) as send:
            send_batch(self.batch)
        return send

    def test_message_is_sent_once_with_public_facts_only(self):
        user_id, text = self.send().call_args.args

        self.assertEqual(user_id, self.user.pk)
        self.assertIn(f"https://site.test/listings/{self.listing.pk}", text)
        self.assertIn("Вимкнути сповіщення: https://site.test/me/saved-searches", text)
        self.assertNotIn(self.listing.vehicle.vin, text)
        self.assertNotIn(self.seller.email, text)
        self.assertIsNotNone(LotAlert.objects.get().sent_at)
        self.send().assert_not_called()

    def test_failed_send_stays_unsent(self):
        with patch(SEND, side_effect=ConnectionError), self.assertRaises(ConnectionError):
            send_batch(self.batch)
        self.assertIsNone(LotAlert.objects.get().sent_at)

    def test_message_refused_by_telegram_stays_unsent(self):
        answer = {"sent": False, "reason": "TelegramUnauthorizedError"}
        with patch(SEND, return_value=answer), self.assertRaisesMessage(AlertRefused, "TelegramUnauthorizedError"):
            send_batch(self.batch)
        self.assertIsNone(LotAlert.objects.get().sent_at)

    def test_message_nobody_can_get_is_not_repeated(self):
        with patch(SEND, return_value={"sent": False, "reason": "not linked"}):
            send_batch(self.batch)
        self.assertIsNotNone(LotAlert.objects.get().sent_at)

    def test_search_switched_off_after_matching_is_not_sent(self):
        SavedSearch.objects.filter(pk=self.saved.pk).update(notify=False)
        self.send().assert_not_called()

    def test_deleted_search_is_not_sent(self):
        self.saved.delete()
        self.send().assert_not_called()

    def test_user_banned_after_matching_is_not_sent(self):
        type(self.user).objects.filter(pk=self.user.pk).update(is_banned=True)
        self.send().assert_not_called()

    def test_user_who_asked_for_deletion_after_matching_is_not_sent(self):
        type(self.user).objects.filter(pk=self.user.pk).update(deletion_scheduled_at=timezone.now())
        self.send().assert_not_called()

    def test_lot_sold_after_matching_is_not_sent(self):
        Listing.objects.filter(pk=self.listing.pk).update(availability=Listing.Availability.SOLD)
        self.send().assert_not_called()

    def _attach_calculation(self, auction_price):
        vehicle = self.listing.vehicle
        calculation = Calculation.objects.create(
            inputs_snapshot={
                "auction_price_usd": auction_price,
                "engine_cc": vehicle.engine_cc,
                "fuel_type": vehicle.fuel_type,
                "vehicle_year": vehicle.year,
            },
            rates_snapshot={},
            breakdown={"total_usd_full": "17500.00"},
            total_usd=17500,
            total_uah=700000,
        )
        Listing.objects.filter(pk=self.listing.pk).update(calculation=calculation)

    def test_turnkey_total_of_this_lot_is_in_the_message(self):
        self._attach_calculation("10000.00")
        self.assertIn("під ключ орієнтовно 17500.00 USD", self.send().call_args.args[1])

    def test_turnkey_total_for_another_price_is_left_out(self):
        self._attach_calculation("9000.00")
        self.assertNotIn("під ключ", self.send().call_args.args[1])


@override_settings(TELEGRAM_MODE="real", TELEGRAM_BOT_TOKEN="123456789:test-token-for-a-mocked-network")
class LotMessageFloodControlTests(_LotCase):
    """429 through the real `send_notification` and provider; only the Bot API call is mocked."""

    def setUp(self):
        super().setUp()
        type(self.user).objects.filter(pk=self.user.pk).update(telegram_id=555000111)
        self.search()
        self.lot()
        [self.batch] = self.run_matching()

    def flood(self, retry_after):
        error = TelegramRetryAfter(
            method=SendMessage(chat_id=1, text="x"), message="flood", retry_after=retry_after)
        return patch("aiogram.Bot.send_message", side_effect=error)

    def test_task_waits_as_long_as_telegram_asks(self):
        for asked, countdown in ((42, 43), (86400, 600)):
            with self.subTest(retry_after=asked), self.flood(asked), \
                    patch.object(send_lot_alert, "retry", side_effect=Retry()) as retry:
                send_lot_alert.apply(args=[self.batch], throw=False)
                retry.assert_called_once()
                self.assertEqual(retry.call_args.kwargs["countdown"], countdown)
        self.assertIsNone(LotAlert.objects.get().sent_at)

    def test_network_error_is_retried_with_the_backoff(self):
        with patch("aiogram.Bot.send_message", side_effect=ConnectionError), \
                patch.object(send_lot_alert, "retry", side_effect=Retry()) as retry:
            send_lot_alert.apply(args=[self.batch], throw=False)
        self.assertLessEqual(retry.call_args.kwargs["countdown"], 60)  # first step of the backoff, with jitter
        self.assertEqual((send_lot_alert.retry_backoff, send_lot_alert.retry_backoff_max), (60, 900))
        self.assertEqual(send_lot_alert.rate_limit, settings.LOT_ALERTS_RATE_LIMIT)

    def test_exhausted_retries_leave_one_failed_task(self):
        with self.flood(5), patch("task_ledger.signals.capture_message"):
            result = send_lot_alert.apply(args=[self.batch], retries=send_lot_alert.max_retries, throw=False)
        self.assertTrue(result.failed())
        self.assertEqual(FailedTask.objects.get().task_name, "saved_searches.tasks.send_lot_alert")


class LotAlertDataTests(_LotCase):
    def test_journal_older_than_the_retention_period_is_deleted(self):
        self.search()
        old, fresh = self.lot(), self.lot()
        self.run_matching()
        LotAlert.objects.filter(listing=old).update(created_at=timezone.now() - timedelta(days=31))

        with override_settings(LOT_ALERT_RETENTION_DAYS=0):
            self.assertEqual(purge_old_lot_alerts(), 0)
        with override_settings(LOT_ALERT_RETENTION_DAYS=30):
            self.assertEqual(purge_old_lot_alerts(), 1)
        self.assertEqual(self.alerted_ids(), [fresh.pk])

    def test_journal_purge_is_scheduled(self):
        tasks = [entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()]
        self.assertIn(purge_old_lot_alerts.name, tasks)

    def test_export_has_only_the_own_journal(self):
        self.search(name="Мій BMW")
        self.search(user=make_user(), name="Чужий пошук")
        lot = self.lot()
        self.run_matching()

        [row] = build_user_export(self.user)["lot_alerts"]

        self.assertEqual((row["listing_id"], row["search__name"], row["sent_at"]), (lot.pk, "Мій BMW", None))


class LotSubscriptionApiTests(_LotCase):
    def create(self, client, **data):
        return client.post(URL, {"name": "BMW", "kind": "lot", "filters": {"make": "BMW"}, **data}, format="json")

    def test_create_keeps_only_subscription_filters(self):
        response = self.create(auth_client(self.user), filters={"make": "BMW", "status": "sold", "page": "2"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["kind"], "lot")
        self.assertEqual(response.data["filters"], {"make": "BMW"})

    def test_invalid_filter_value_400(self):
        response = self.create(auth_client(self.user), filters={"year_min": "abc"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("year_min", response.data["filters"])

    def test_guest_gets_401(self):
        pk = self.search().pk
        calls = {
            "list": lambda c: c.get(URL),
            "config": lambda c: c.get(f"{URL}config/"),
            "create": self.create,
            "patch": lambda c: c.patch(f"{URL}{pk}/", {"notify": False}, format="json"),
            "delete": lambda c: c.delete(f"{URL}{pk}/"),
        }
        for name, call in calls.items():
            with self.subTest(name):
                self.assertEqual(call(self.client_class()).status_code, 401)

    def test_someone_elses_subscription_cannot_be_changed(self):
        search = self.search()
        response = auth_client(make_user()).patch(f"{URL}{search.pk}/", {"notify": False}, format="json")
        self.assertEqual(response.status_code, 404)
        search.refresh_from_db()
        self.assertTrue(search.notify)

    def test_someone_elses_subscription_cannot_be_deleted(self):
        search = self.search()
        response = auth_client(make_user()).delete(f"{URL}{search.pk}/")
        self.assertEqual(response.status_code, 404)
        self.assertTrue(SavedSearch.objects.filter(pk=search.pk).exists())

    def test_list_shows_only_own_subscriptions(self):
        self.search()
        response = auth_client(make_user()).get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    @override_settings(SAVED_SEARCH_MAX_PER_USER=2)
    def test_limit_per_user(self):
        client = auth_client(self.user)
        for _ in range(2):
            self.assertEqual(self.create(client).status_code, 201)
        self.assertEqual(self.create(client).status_code, 400)
        self.assertEqual(self.create(auth_client(make_user())).status_code, 201)

    def test_local_kind_404_while_c2c_is_closed(self):
        response = self.create(auth_client(self.user), kind="local")
        self.assertEqual(response.status_code, 404)

    @override_settings(C2C_ENABLED=True, C2C_PUBLIC_POSTING_ENABLED=True, LOTS_ENABLED=False)
    def test_lot_kind_404_and_hidden_while_lots_are_off(self):
        search = self.search()
        client = auth_client(self.user)
        self.assertEqual(self.create(client).status_code, 404)
        self.assertEqual(client.get(URL).data["count"], 0)
        self.assertEqual(client.delete(f"{URL}{search.pk}/").status_code, 404)

    @override_settings(LOTS_ENABLED=False)
    def test_everything_404_when_both_catalogs_are_closed(self):
        self.assertEqual(self.client_class().get(URL).status_code, 404)

    def test_kind_cannot_be_changed(self):
        search = self.search()
        response = auth_client(self.user).patch(f"{URL}{search.pk}/", {"kind": "local"}, format="json")
        self.assertEqual(response.status_code, 200)
        search.refresh_from_db()
        self.assertEqual(search.kind, "lot")

    def test_account_deletion_removes_alert_history(self):
        self.search()
        self.lot()
        self.run_matching()
        SavedSearch.objects.all().delete()
        anonymize_user(self.user)
        self.assertEqual(self.alerted_ids(), [])
