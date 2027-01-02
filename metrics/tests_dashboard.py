"""The owner's dashboard (9.32): access, numbers, their links and the number of queries."""

from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditAction, AuditLog
from core.modules import MODULE_FLAGS
from feedback.models import ContactMessage, MessageStatus, MessageTopic
from leads.models import Lead, LeadPartnerStatusChange, LeadStatus, PartnerStatus
from local_listings.models import LocalListing
from messaging.models import Conversation
from metrics import dashboard
from metrics.models import DailyMetric, MetricKey
from payments.models import Payment
from reports.models import Report
from services.models import ProStatus
from task_ledger.models import FailedTask
from tests.factories import (
    make_admin_role,
    make_broker,
    make_lead,
    make_local_listing,
    make_moderator,
    make_pro,
    make_staff,
    make_user,
)
from users.models import DealerApplication

KYIV = ZoneInfo("Europe/Kyiv")
TODAY = date(2026, 4, 2)  # the 7 days before it include the spring clock change (29.03)
URL = "/admin/dashboard/"


def kyiv(day: int, hour: int = 12, minute: int = 0, month: int = 3) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=KYIV)


@contextmanager
def at(moment: datetime):
    """auto_now_add fields take the given moment."""
    with mock.patch("django.utils.timezone.now", return_value=moment):
        yield


def lead(moment: datetime, **kw) -> Lead:
    with at(moment):
        return make_lead(public_id=f"AFY-D-{Lead.objects.count()}", **kw)


def payment(moment: datetime, amount: str, currency="UAH", status=Payment.Status.COMPLETED) -> Payment:
    with at(moment):
        return Payment.objects.create(
            order_id=f"dash-{Payment.objects.count()}", amount=Decimal(amount), currency=currency, status=status
        )


def waiting_rows(moment: datetime) -> None:
    """One waiting item of every kind, and next to it one that no longer waits."""
    number = Lead.objects.count()
    with at(moment):
        make_lead(public_id=f"AFY-W-{number}", name="Секретне Імʼя", phone="+380671112233", email="secret@client.test")
        make_lead(public_id=f"AFY-W-{number + 1}", status=LeadStatus.IN_PROGRESS)
        seller = make_user()
        pending = make_local_listing(seller, status=LocalListing.Status.PENDING)
        active = make_local_listing(seller)
        make_pro(status=ProStatus.MODERATION, submitted_at=moment)
        make_pro()
        DealerApplication.objects.create(user=make_user(), company_name="A", full_name="B", contact_phone="1")
        DealerApplication.objects.create(
            user=make_user(),
            company_name="A",
            full_name="B",
            contact_phone="1",
            status=DealerApplication.Status.REJECTED,
        )
        Report.objects.create(reporter=make_user(), listing=active, reason=Report.Reason.SPAM)
        Report.objects.create(
            reporter=make_user(), listing=pending, reason=Report.Reason.SPAM, status=Report.Status.DISMISSED
        )
        for status in (MessageStatus.NEW, MessageStatus.ANSWERED):
            ContactMessage.objects.create(
                reply_to="secret@client.test",
                topic=MessageTopic.OTHER,
                text="Секретний текст",
                status=status,
                consent_at=moment,
            )
        FailedTask.objects.create(task_name="a")
        FailedTask.objects.create(task_name="b", retried_at=moment)


class DashboardAccessTests(TestCase):
    def _get(self, user=None):
        if user:
            self.client.force_login(user)
        return self.client.get(URL)

    def test_anonymous_is_sent_to_the_admin_login(self):
        response = self._get()
        self.assertRedirects(response, f"/admin/login/?next={URL}", fetch_redirect_response=False)

    def test_ordinary_user_is_sent_to_the_admin_login(self):
        self.assertEqual(self._get(make_user()).status_code, 302)

    def test_staff_without_the_admin_role_is_refused(self):
        self.assertEqual(self._get(make_staff()).status_code, 403)

    def test_moderator_does_not_see_money(self):
        self.assertEqual(self._get(make_moderator()).status_code, 403)

    def test_broker_is_refused(self):
        self.assertEqual(self._get(make_broker()).status_code, 403)

    def test_admin_role_sees_the_page(self):
        self.assertEqual(self._get(make_admin_role()).status_code, 200)

    def test_superuser_sees_the_page(self):
        self.assertEqual(self._get(make_staff(superuser=True)).status_code, 200)

    def test_index_links_to_the_page_for_an_admin_only(self):
        self.client.force_login(make_admin_role())
        self.assertContains(self.client.get(reverse("admin:index")), f'href="{URL}"')
        self.client.force_login(make_moderator())
        self.assertNotContains(self.client.get(reverse("admin:index")), f'href="{URL}"')


class DashboardActionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_staff(superuser=True)
        waiting_rows(timezone.now() - timedelta(hours=50))

    def setUp(self):
        self.client.force_login(self.owner)

    def test_each_number_opens_a_list_with_the_same_rows(self):
        items = self.client.get(URL).context["items"]
        self.assertEqual([item["count"] for item in items], [1] * 8)
        for item in items:
            with self.subTest(item["label"]):
                changelist = self.client.get(item["url"])
                self.assertEqual(changelist.status_code, 200)
                self.assertEqual(changelist.context["cl"].result_count, item["count"])

    def test_waiting_age_of_the_oldest_item(self):
        items = self.client.get(URL).context["items"]
        # The overdue row is a part of the first one and has no age of its own.
        self.assertEqual([item["waiting"] for item in items], ["2 дн. 2 год", ""] + ["2 дн. 2 год"] * 6)

    def test_queue_age_counts_from_the_moment_of_queueing(self):
        now = timezone.now()
        LocalListing.objects.filter(status=LocalListing.Status.PENDING).update(pending_since=now - timedelta(hours=3))
        queue = dashboard.action_items(now)[2]
        self.assertEqual(queue["oldest"], now - timedelta(hours=3))

    @override_settings(LEAD_UNANSWERED_WARN_HOURS=60)
    def test_fresh_lead_waits_but_is_not_overdue(self):
        first, overdue = self.client.get(URL).context["items"][:2]
        self.assertEqual((first["count"], overdue["count"]), (1, 0))
        self.assertEqual(self.client.get(overdue["url"]).context["cl"].result_count, 0)

    def test_page_has_no_personal_data(self):
        content = self.client.get(URL).content.decode()
        for secret in ("Секретне", "+380671112233", "secret@client.test", "Секретний текст"):
            self.assertNotIn(secret, content)

    def test_admin_without_rights_on_a_list_gets_a_number_without_a_link(self):
        self.client.force_login(make_admin_role())  # role only, no groups
        items = self.client.get(URL).context["items"]
        self.assertEqual({item["url"] for item in items if item["label"].startswith("Заявки дилерів")}, {""})
        self.assertEqual(items[5]["count"], 1)


class DashboardPeriodTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Period: 26.03 - 01.04, previous one: 19.03 - 25.03.
        lead(kyiv(26, 0, 30))  # 25.03 in UTC, but 26.03 in Kyiv
        lead(kyiv(1, 23, 30, month=4))
        lead(kyiv(25, 23, 30))  # previous period
        lead(kyiv(18, 23, 30))  # before both
        lead(kyiv(2, 0, 10, month=4))  # today
        first = Lead.objects.order_by("pk").first()
        lead(kyiv(27), duplicate_of=first)
        lead(kyiv(27), status=LeadStatus.SPAM)
        for day, value in ((18, 100), (19, 2), (26, 3), (31, 5)):
            DailyMetric.objects.create(date=date(2026, 3, day), key=MetricKey.CALCULATION, value=value)
        payment(kyiv(26, 0, 30), "100.10")
        payment(kyiv(26, 13), "0.20")
        payment(kyiv(27), "10.00", "USD")
        payment(kyiv(20), "50.00")
        payment(kyiv(27), "999.00", status=Payment.Status.REVERSED)
        payment(kyiv(27), "999.00", status=Payment.Status.PENDING)
        for day, action in ((27, AuditAction.LISTING_APPROVE), (27, AuditAction.LISTING_REJECT)):
            with at(kyiv(day)):
                AuditLog.objects.create(action=action)
        with at(kyiv(28)):
            Conversation.objects.create(initiator=make_user())
        cls.data = dashboard.collect(7, TODAY)
        cls.rows = {row["label"]: row for row in cls.data["series"] + cls.data["money"]}

    def _row(self, label):
        row = self.rows[label]
        return row["current"], row["previous"], row["today"]

    def test_period_is_the_last_full_days_in_kyiv(self):
        self.assertEqual((self.data["start"], self.data["end"]), (date(2026, 3, 26), date(2026, 4, 1)))
        self.assertEqual(
            (self.data["previous_start"], self.data["previous_end"]), (date(2026, 3, 19), date(2026, 3, 25))
        )

    def test_leads_by_kyiv_day_without_duplicates_and_spam(self):
        label = "Заявки на пригін (без повторів і спаму)"
        self.assertEqual(self._row(label), (2, 1, 1))
        self.assertEqual(self.rows[label]["daily"], [1, 0, 0, 0, 0, 0, 1])

    def test_counters_with_zero_days_and_change(self):
        row = self.rows["Розрахунки"]
        self.assertEqual(self._row("Розрахунки"), (8, 2, 0))
        self.assertEqual(row["daily"], [3, 0, 0, 0, 0, 5, 0])
        self.assertEqual((row["delta"], row["delta_percent"]), (6, 300))
        self.assertEqual([bar["height"] for bar in row["bars"]], [60, 0, 0, 0, 0, 100, 0])

    def test_change_from_nothing_has_no_percent(self):
        self.assertIsNone(self.rows["Нові діалоги"]["delta_percent"])
        self.assertEqual(self._row("Нові діалоги"), (1, 0, 0))

    def test_only_approvals_are_counted_as_approvals(self):
        self.assertEqual(self._row("Схвалення оголошень"), (1, 0, 0))

    def test_money_is_exact_and_never_mixed_between_currencies(self):
        self.assertEqual(self._row("Успішні оплати (кількість)"), (3, 1, 0))
        self.assertEqual(self._row("Сума оплат, UAH"), (Decimal("100.30"), Decimal("50.00"), Decimal("0.00")))
        self.assertEqual(self._row("Сума оплат, USD"), (Decimal("10.00"), Decimal("0.00"), Decimal("0.00")))
        self.assertIsInstance(self.rows["Сума оплат, UAH"]["current"], Decimal)


class DashboardFunnelTests(TestCase):
    def test_leads_with_a_calculation_and_how_far_they_got(self):
        snapshot = {"total_usd": "1"}
        stages = ((), (PartnerStatus.DEPOSIT,), (PartnerStatus.DEPOSIT, PartnerStatus.BOUGHT), (PartnerStatus.BOUGHT,))
        for statuses in stages:
            row = lead(kyiv(27), calculation_snapshot=snapshot)
            for status in statuses:
                LeadPartnerStatusChange.objects.create(lead=row, to_status=status)
        lead(kyiv(27))  # no calculation: outside the funnel even with a deal
        LeadPartnerStatusChange.objects.create(lead=lead(kyiv(27)), to_status=PartnerStatus.BOUGHT)
        lead(kyiv(20), calculation_snapshot=snapshot)  # previous period
        DailyMetric.objects.create(date=date(2026, 3, 27), key=MetricKey.CALCULATION, value=16)

        funnel = dashboard.collect(7, TODAY)["funnel"]

        self.assertEqual([step["value"] for step in funnel], [16, 4, 3, 2])
        self.assertEqual([step["conversion"] for step in funnel], ["—", "25.0%", "75.0%", "66.7%"])


class DashboardPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_staff(superuser=True)

    def setUp(self):
        self.client.force_login(self.owner)

    def test_period_choice(self):
        for query, days in (("", 7), ("?days=30", 30), ("?days=90", 90), ("?days=10000", 7), ("?days=x", 7)):
            with self.subTest(query):
                context = self.client.get(URL + query).context
                self.assertEqual((context["days_selected"], len(context["table"])), (days, days))

    def test_money_and_charts_are_rendered(self):
        payment(timezone.now() - timedelta(days=1), "1234.50")
        response = self.client.get(URL)
        self.assertContains(response, "Сума оплат, UAH")
        self.assertContains(response, "1234,50")
        self.assertContains(response, '<rect x="61" y="0" width="8" height="100"')

    def test_number_of_queries_does_not_grow_with_the_rows(self):
        def add_rows():
            moment = timezone.now() - timedelta(days=1)
            waiting_rows(moment)
            payment(moment, "1.00")
            payment(moment, "1.00", "USD")

        def run():
            dashboard.action_items()
            dashboard.collect(90)

        for _ in range(2):
            add_rows()
            with self.assertNumQueries(14):
                run()


class IndexQueuesTests(TestCase):
    """The admin home names what waits, each person sees only the lists they may open."""

    @classmethod
    def setUpTestData(cls):
        waiting_rows(timezone.now() - timedelta(hours=50))

    def _labels(self, user) -> list[str]:
        self.client.force_login(user)
        return [item["label"] for item in self.client.get(reverse("admin:index")).context["waiting_items"]]

    def test_superuser_sees_every_queue_with_a_working_link(self):
        self.client.force_login(make_staff(superuser=True))
        response = self.client.get(reverse("admin:index"))
        items = response.context["waiting_items"]
        self.assertEqual(len(items), 8)
        for item in items:
            self.assertContains(response, f'href="{item["url"]}"')

    def test_moderator_sees_the_ads_but_not_the_failed_tasks(self):
        labels = self._labels(make_moderator())
        self.assertIn("Оголошення на модерації", labels)
        self.assertNotIn("Невдалі завдання без повтору", labels)

    def test_staff_without_rights_sees_no_queue(self):
        self.assertEqual(self._labels(make_staff()), [])

    def test_empty_queue_is_shown_as_zero(self):
        LocalListing.objects.filter(status=LocalListing.Status.PENDING).update(status=LocalListing.Status.ACTIVE)
        self.client.force_login(make_staff(superuser=True))
        items = self.client.get(reverse("admin:index")).context["waiting_items"]
        self.assertEqual({item["label"]: item["count"] for item in items}["Оголошення на модерації"], 0)


class SiteSectionsTests(TestCase):
    def _state(self, flag: str) -> dict:
        return next(row for row in dashboard.site_sections() if row["flag"] == flag)

    def test_every_module_has_its_name(self):
        self.assertEqual(set(dashboard.MODULE_LABELS), set(MODULE_FLAGS))

    @override_settings(LOTS_ENABLED=False)
    def test_switched_off_section(self):
        self.assertEqual((self._state("LOTS_ENABLED")["enabled"], self._state("LOTS_ENABLED")["blocked"]), (False, False))

    @override_settings(SERVICES_ENABLED=False, SERVICE_FEED_ENABLED=True)
    def test_part_of_a_switched_off_section_does_not_look_working(self):
        row = self._state("SERVICE_FEED_ENABLED")
        self.assertEqual((row["enabled"], row["blocked"]), (False, True))
        self.client.force_login(make_admin_role())
        self.assertContains(self.client.get(URL), "Не працює: вимкнено основний розділ")

    @override_settings(C2C_ENABLED=True, C2C_PUBLIC_POSTING_ENABLED=True, PAYMENTS_ENABLED=False)
    def test_catalogue_and_payments_are_read_from_their_own_switches(self):
        states = [self._state(f)["enabled"] for f in ("C2C_ENABLED", "C2C_PUBLIC_POSTING_ENABLED", "PAYMENTS_ENABLED")]
        self.assertEqual(states, [True, True, False])
