"""9.5: a block for a term - it ends by itself and puts back exactly what it changed."""

import threading
import time
import unittest
from datetime import timedelta
from unittest.mock import patch

from celery.exceptions import Retry
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.db import OperationalError, connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditAction, AuditLog
from audit.tasks import purge_audit_log
from local_listings.models import ListingStatusChange, LocalListing, PromotionTariff
from local_listings.services import block_listing, unblock_listing
from local_listings.status import Trigger, change_status
from payments.models import Payment
from payments.services import apply_payment_effect
from reports.models import Report
from tests.factories import TEST_PASSWORD, make_local_listing, make_moderator, make_staff, make_user
from users.models import UserBlock
from users.services import anonymize_user, block_user, change_block_term, lift_expired_ban
from users.tasks import anonymize_due_accounts, lift_expired_bans, send_password_reset_email_task

Status = LocalListing.Status


def end_term():
    UserBlock.objects.filter(unblocked_at__isnull=True).update(expires_at=timezone.now() - timedelta(seconds=1))


def make_viewer():
    viewer = make_staff()
    viewer.user_permissions.add(Permission.objects.get(codename="view_customuser"))
    return viewer


class Base(TestCase):
    def setUp(self):
        self.admin = make_staff(superuser=True)
        self.person = make_user()
        mail = patch("users.services.send_email")
        self.mail = mail.start()
        self.addCleanup(mail.stop)

    def block(self, days=7, reason="Спам"):
        until = timezone.now() + timedelta(days=days) if days else None
        with self.captureOnCommitCallbacks(execute=True):
            return block_user(self.person, self.admin, reason, expires_at=until)

    def sent(self):
        return [call.args for call in self.mail.call_args_list]

    def fresh(self):
        self.person.refresh_from_db()
        return self.person

    def login(self):
        return self.client.post(
            "/api/v1/auth/token/",
            {"email": self.person.email, "password": TEST_PASSWORD},
            content_type="application/json",
        )


class BlockWithTermTests(Base):
    def test_the_person_gets_the_reason_and_the_term(self):
        block = self.block(reason="Підроблені фото")
        self.assertEqual((block.was_active, block.reason_shown), (True, True))
        until = timezone.localtime(block.expires_at).strftime("%d.%m.%Y %H:%M")
        [(to, _, body)] = self.sent()
        self.assertEqual(to, self.person.email)
        self.assertIn("Підроблені фото", body)
        self.assertIn(f"до {until}", body)
        response = self.login()
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()["detail"],
            f"Акаунт заблоковано до {until}. Причина: Підроблені фото. Зверніться до підтримки",
        )
        log = AuditLog.objects.get(action=AuditAction.USER_BLOCK)
        self.assertEqual(log.after["expires_at"], block.expires_at.isoformat())

    def test_a_term_in_the_past_is_refused(self):
        with self.assertRaisesMessage(ValidationError, "майбутньому"):
            block_user(self.person, self.admin, "x", expires_at=timezone.now() - timedelta(minutes=1))
        self.assertFalse(self.fresh().is_banned)


class TermEndTests(Base):
    def test_sign_in_after_the_term_restores_what_the_block_changed(self):
        live = make_local_listing(self.person, Status.ACTIVE, moderated_at=timezone.now())
        waiting = make_local_listing(self.person, Status.PENDING)
        hidden = make_local_listing(self.person, Status.HIDDEN)
        over = make_local_listing(self.person, Status.ACTIVE, moderated_at=timezone.now())
        taken = make_local_listing(self.person, Status.ACTIVE, moderated_at=timezone.now())
        self.block()
        block_listing(taken, self.admin, "окреме порушення", "moderator")  # the moderator takes this one over
        LocalListing.objects.filter(pk=over.pk).update(expires_at=timezone.now() - timedelta(days=1))
        end_term()
        self.mail.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            response = self.login()

        self.assertEqual(response.status_code, 200, response.content)
        person = self.fresh()
        self.assertEqual((person.is_banned, person.is_active), (False, True))
        statuses = {ad.pk: ad.status for ad in LocalListing.objects.filter(owner=person)}
        self.assertEqual(
            statuses,
            {
                live.pk: "active",
                waiting.pk: "pending",
                hidden.pk: "hidden",
                over.pk: "expired",
                taken.pk: "blocked",
            },
        )
        block = UserBlock.objects.get()
        self.assertIsNotNone(block.unblocked_at)
        self.assertIsNone(block.unblocked_by)
        self.assertIsNone(AuditLog.objects.get(action=AuditAction.USER_UNBLOCK).actor)
        self.assertEqual([args[1] for args in self.sent()], ["AUTOforYOU: доступ відновлено"])

    def test_the_task_ends_only_terms_that_are_over(self):
        self.block()
        permanent, later = make_user(), make_user()
        block_user(permanent, self.admin, "назавжди")
        UserBlock.objects.filter(user=self.person).update(expires_at=timezone.now() - timedelta(seconds=1))
        block_user(later, self.admin, "ще триває", expires_at=timezone.now() + timedelta(days=1))
        self.assertEqual(lift_expired_bans(), 1)
        for user in (self.person, permanent, later):
            user.refresh_from_db()
        self.assertEqual([u.is_banned for u in (self.person, permanent, later)], [False, True, True])

    def test_an_account_switched_off_before_the_block_stays_off(self):
        self.person.is_active = False
        self.person.save(update_fields=["is_active"])
        self.block()
        end_term()
        self.assertEqual(lift_expired_bans(), 1)
        self.assertEqual((self.fresh().is_banned, self.person.is_active), (False, False))

    def test_ads_stay_down_while_the_account_waits_for_deletion(self):
        ad = make_local_listing(self.person, Status.ACTIVE, moderated_at=timezone.now())
        self.block()
        self.person.__class__.objects.filter(pk=self.person.pk).update(deletion_scheduled_at=timezone.now())
        end_term()
        lift_expired_bans()
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.HIDDEN)

    def test_a_new_block_after_a_finished_term_is_a_new_block(self):
        self.block()
        end_term()
        self.assertIsNotNone(self.block(reason="знову"))
        self.assertEqual(UserBlock.objects.count(), 2)
        self.assertTrue(self.fresh().is_banned)


class OtherWaysInTests(Base):
    def setUp(self):
        super().setUp()
        self.person.telegram_id = 555001
        self.person.save(update_fields=["telegram_id"])
        self.block()
        end_term()
        self.person.refresh_from_db()

    def test_external_sign_in(self):
        from users.oidc import _ensure_can_sign_in

        _ensure_can_sign_in(self.person)
        self.assertFalse(self.fresh().is_banned)

    def test_telegram_bot(self):
        from telegram_bot.ad_dialog import linked_user

        self.assertEqual(linked_user(555001), self.person)

    def test_telegram_phone_confirmation(self):
        from telegram_bot.phone_verify import OK, TelegramContactVerifier

        result = TelegramContactVerifier().confirm(telegram_id=555001, contact_user_id=555001, phone_number="+380671112233")
        self.assertEqual(result, OK)

    def test_password_reset_letter(self):
        with patch("users.emails.send_password_reset_email") as letter:
            send_password_reset_email_task(self.person.email)
        letter.assert_called_once()

    def test_a_running_term_still_refuses(self):
        UserBlock.objects.update(expires_at=timezone.now() + timedelta(days=1))
        self.assertFalse(lift_expired_ban(self.person))
        self.assertTrue(self.fresh().is_banned)


class ChangeTermTests(Base):
    def test_prolong_shorten_and_make_permanent(self):
        self.block(days=7)
        for until in (timezone.now() + timedelta(days=30), timezone.now() + timedelta(days=1), None):
            self.assertTrue(change_block_term(self.person, self.admin, until, "нова причина"))
            self.assertEqual(UserBlock.objects.get().expires_at, until)
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.USER_BLOCK_TERM).count(), 3)

    def test_nobody_changes_their_own_block(self):
        self.block()
        with self.assertRaisesMessage(ValidationError, "самого себе"):
            change_block_term(self.person, self.person, None, "x")

    def test_a_finished_term_cannot_be_prolonged(self):
        self.block()
        end_term()
        self.assertFalse(change_block_term(self.person, self.admin, None, "x"))
        self.assertFalse(self.fresh().is_banned)


class AdminTermTests(Base):
    def act(self, action, **data):
        self.client.force_login(self.admin)
        return self.client.post(
            reverse("admin:users_customuser_changelist"),
            {
                "action": action,
                "_selected_action": [self.person.pk],
                "apply": "1",
                "reason": "Причина",
                **data,
            },
        )

    def test_block_for_days_and_until_a_date(self):
        before = timezone.now()
        self.assertEqual(self.act("ban_users", term="7").status_code, 302)
        block = UserBlock.objects.get()
        self.assertAlmostEqual(block.expires_at, before + timedelta(days=7), delta=timedelta(minutes=1))
        day = timezone.localdate() + timedelta(days=3)
        self.assertEqual(self.act("change_ban_term", term="date", until=day.isoformat()).status_code, 302)
        block.refresh_from_db()
        end = timezone.localtime(block.expires_at)
        self.assertEqual((end.date(), end.hour, end.minute), (day + timedelta(days=1), 0, 0))

    def test_a_date_without_a_day_is_asked_again(self):
        response = self.act("ban_users", term="date")
        self.assertContains(response, "останній день блокування: сьогодні або пізніше")
        self.assertFalse(UserBlock.objects.exists())

    def test_without_the_right_to_change_users_the_term_is_not_changed(self):
        self.block()
        until = UserBlock.objects.get().expires_at
        self.admin = make_moderator()
        self.act("change_ban_term", term="30")
        self.assertEqual(UserBlock.objects.get().expires_at, until)

    def test_a_moderator_blocks_for_a_term_from_a_complaint(self):
        report = Report.objects.create(reporter=make_user(), reported_user=self.person, reason=Report.Reason.SPAM)
        self.client.force_login(make_moderator())
        response = self.client.post(
            reverse("admin:reports_report_changelist"),
            {
                "action": "ban_reported_user",
                "_selected_action": [report.pk],
                "apply": "1",
                "reason": "Спам",
                "term": "1",
            },
        )
        self.assertEqual(response.status_code, 302, response.content)
        self.assertIsNotNone(UserBlock.objects.get(user=self.person).expires_at)


class RepeatedDecisionTests(Base):
    """A second decision to block a blocked person prolongs the block, never shortens it."""

    def report(self):
        return Report.objects.create(reporter=make_user(), reported_user=self.person, reason=Report.Reason.SPAM)

    def decide(self, *reports, **data):
        self.client.force_login(make_moderator())
        return self.client.post(
            reverse("admin:reports_report_changelist"),
            {
                "action": "ban_reported_user",
                "_selected_action": [report.pk for report in reports],
                "apply": "1",
                "reason": "Повторна скарга",
                **data,
            },
            follow=True,
        )

    def test_a_longer_term_prolongs_and_says_so(self):
        before = self.block(days=1).expires_at
        report = self.report()
        response = self.decide(report, term="30")
        block = UserBlock.objects.get()
        self.assertGreater(block.expires_at, before + timedelta(days=28))
        self.assertEqual(block.reason, "Повторна скарга")
        self.assertContains(response, "Заблоковано користувачів, скарги закриті: 0.")
        self.assertContains(response, "строк продовжено: 1, строк не змінено (чинний не коротший): 0.")
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.REVIEWED)

    def test_a_shorter_term_changes_nothing_and_says_so(self):
        before = self.block(days=30)
        response = self.decide(self.report(), term="1")
        block = UserBlock.objects.get()
        self.assertEqual((block.expires_at, block.reason), (before.expires_at, "Спам"))
        self.assertContains(response, "строк продовжено: 0, строк не змінено (чинний не коротший): 1.")

    def test_a_permanent_block_is_never_given_a_term(self):
        self.block(days=None)
        self.decide(self.report(), term="30")
        self.assertIsNone(UserBlock.objects.get().expires_at)

    def test_two_complaints_about_one_person_are_one_decision(self):
        response = self.decide(self.report(), self.report(), term="1")
        self.assertContains(response, "скарги закриті: 1.")
        self.assertNotContains(response, "Уже були заблоковані")

    def test_the_users_action_reports_the_blocked_ones(self):
        self.block(days=1)
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("admin:users_customuser_changelist"),
            {"action": "ban_users", "_selected_action": [self.person.pk], "apply": "1", "reason": "Ще раз"},
            follow=True,
        )
        self.assertContains(response, "Заблоковано: 0.")
        self.assertContains(response, "строк продовжено: 1")
        self.assertIsNone(UserBlock.objects.get().expires_at)


class KeepDisabledTests(Base):
    def act(self, actor):
        self.client.force_login(actor)
        return self.client.post(
            reverse("admin:users_customuser_changelist"),
            {"action": "keep_disabled", "_selected_action": [self.person.pk]},
            follow=True,
        )

    def test_the_account_stays_off_after_the_term_and_gets_no_welcome_letter(self):
        self.block()
        response = self.act(self.admin)
        self.assertContains(response, "Залишаться вимкненими після блокування: 1.")
        self.assertEqual(AuditLog.objects.get(action=AuditAction.USER_KEEP_DISABLED).actor, self.admin)
        end_term()
        self.mail.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            lift_expired_bans()
        self.assertEqual((self.fresh().is_banned, self.person.is_active), (False, False))
        self.assertEqual(self.sent(), [])

    def test_the_view_right_alone_is_not_enough(self):
        self.block()
        self.act(make_viewer())
        self.assertTrue(UserBlock.objects.get().was_active)


class BlockLetterTests(Base):
    def test_an_unconfirmed_address_learns_no_reason(self):
        self.person.is_email_verified = False
        self.person.save(update_fields=["is_email_verified"])
        self.block(reason="Секретна причина")
        [(_, _, body)] = self.sent()
        self.assertIn("Ваш акаунт заблоковано", body)
        self.assertNotIn("Секретна", body)

    def test_an_anonymised_account_gets_nothing(self):
        self.person.deleted_at = timezone.now()
        self.person.save(update_fields=["deleted_at"])
        self.block()
        self.assertEqual(self.sent(), [])


class StatusJournalCleanupTests(Base):
    def test_anonymising_the_owner_erases_the_reasons(self):
        ad = make_local_listing(self.person, Status.ACTIVE)
        other = make_local_listing(make_user(), Status.ACTIVE)
        for listing in (ad, other):
            block_listing(listing, self.admin, "Шахрайство Івана", "moderator")
        anonymize_user(self.person)
        self.assertEqual(set(ad.status_changes.values_list("reason", flat=True)), {""})
        ad.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((ad.blocked_reason, other.blocked_reason), ("", "Шахрайство Івана"))
        self.assertEqual(other.status_changes.get().reason, "Шахрайство Івана")

    @override_settings(AUDIT_LOG_RETENTION_DAYS=30)
    def test_old_rows_go_with_the_audit_log(self):
        ad = make_local_listing(self.person, Status.ACTIVE)
        block_listing(ad, self.admin, "стара", "moderator")
        ListingStatusChange.objects.update(created_at=timezone.now() - timedelta(days=31))
        unblock_listing(ad, self.admin)
        purge_audit_log()
        self.assertEqual(list(ad.status_changes.values_list("trigger", flat=True)), ["unblock"])

    def test_the_admin_shows_the_latest_rows_only(self):
        ad = make_local_listing(self.person, Status.ACTIVE)
        ListingStatusChange.objects.bulk_create(
            ListingStatusChange(
                listing=ad, to_status=Status.ACTIVE, trigger="approve", reason=f"row-{n:03}",
                created_at=timezone.now() - timedelta(minutes=100 - n),
            )
            for n in range(52)
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin:local_listings_locallisting_change", args=[ad.pk]))
        self.assertNotContains(response, "row-001")
        self.assertContains(response, "row-002")
        self.assertContains(response, "row-051")


class BannedOwnerAdsTests(Base):
    def test_a_moderator_unblocking_the_ad_does_not_publish_it(self):
        ad = make_local_listing(self.person, Status.ACTIVE, moderated_at=timezone.now())
        self.block()
        ad.refresh_from_db()
        unblock_listing(ad, self.admin)
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.HIDDEN)

    def test_a_late_paid_renewal_waits_for_a_person(self):
        ad = make_local_listing(
            self.person, Status.EXPIRED, moderated_at=timezone.now(), expires_at=timezone.now() - timedelta(days=1),
        )
        tariff = PromotionTariff.objects.create(code="late-renew", name="R", type="renew", price="10", duration_days=30)
        payment = Payment.objects.create(
            user=self.person, local_listing=ad, tariff=tariff, purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE,
            status=Payment.Status.COMPLETED, amount=10, currency="UAH", order_id="late-1",
        )
        self.block()
        apply_payment_effect(payment)
        ad.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(ad.status, Status.EXPIRED)
        self.assertLess(ad.expires_at, timezone.now())
        self.assertIsNone(payment.applied_at)  # left for manual handling, the paid days are not lost


class BlockRightsTests(Base):
    def test_view_right_alone_does_not_change_a_term(self):
        until = self.block().expires_at
        self.client.force_login(make_viewer())
        self.client.post(
            reverse("admin:users_customuser_changelist"),
            {
                "action": "change_ban_term",
                "_selected_action": [self.person.pk],
                "apply": "1",
                "reason": "x",
                "term": "30",
            },
        )
        self.assertEqual(UserBlock.objects.get().expires_at, until)

    def test_staff_and_superuser_are_refused_as_by_block(self):
        self.block()
        accounts = self.person.__class__.objects.filter(pk=self.person.pk)
        for flag in ("is_staff", "is_superuser"):
            accounts.update(is_staff=False, is_superuser=False)
            accounts.update(**{flag: True})
            with self.subTest(flag=flag), self.assertRaisesMessage(ValidationError, "Співробітника"):
                change_block_term(self.person, self.admin, None, "x")


class AnonymizeRetryTests(Base):
    def test_a_deadlock_is_retried(self):
        self.person.deletion_scheduled_at = timezone.now() - timedelta(days=4000)
        self.person.save(update_fields=["deletion_scheduled_at"])
        with patch("users.services.anonymize_user", side_effect=OperationalError("deadlock")):
            with self.assertRaisesMessage(Retry, "Retry in 60s"):
                anonymize_due_accounts.apply()


@unittest.skipUnless(connection.vendor == "postgresql", "row locks need PostgreSQL")
class ConcurrentTermEndTests(TransactionTestCase):
    def test_a_term_ends_once(self):
        person = make_user()
        block_user(person, make_staff(superuser=True), "x", expires_at=timezone.now() + timedelta(days=1))
        end_term()
        barrier, results = threading.Barrier(2), []

        def lift():
            try:
                user = person.__class__.objects.get(pk=person.pk)
                barrier.wait(timeout=10)
                results.append(lift_expired_ban(user))
            finally:
                connection.close()

        threads = [threading.Thread(target=lift) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.USER_UNBLOCK).count(), 1)


@unittest.skipUnless(connection.vendor == "postgresql", "row locks need PostgreSQL")
class BanDeadlockTests(TransactionTestCase):
    def run_both(self, first, second):
        """``second`` starts while ``first`` holds its locks in an open transaction."""
        holding, errors = threading.Event(), []

        def holder():
            try:
                with transaction.atomic():
                    first()
                    holding.set()
                    time.sleep(1.5)  # ``second`` is waiting for these locks by now
            except Exception as exc:  # reported to the test thread
                errors.append(exc)
            finally:
                holding.set()
                connection.close()

        def waiter():
            try:
                holding.wait(timeout=10)
                second()
            except Exception as exc:
                errors.append(exc)
            finally:
                connection.close()

        threads = [threading.Thread(target=holder), threading.Thread(target=waiter)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(errors, [])

    def test_ban_against_hiding_of_the_ad(self):
        owner, admin = make_user(), make_staff(superuser=True)
        ad = make_local_listing(owner, Status.ACTIVE, moderated_at=timezone.now())
        self.run_both(
            lambda: change_status(ad, Status.HIDDEN, Trigger.OWNER_HIDE, actor=owner),
            lambda: block_user(owner.__class__.objects.get(pk=owner.pk), admin, "x"),
        )
        ad.refresh_from_db()
        self.assertEqual((ad.status, ad.status_before_block), (Status.BLOCKED, Status.HIDDEN))

    def test_prolong_against_lift(self):
        person, admin = make_user(), make_staff(superuser=True)
        block_user(person, admin, "x", expires_at=timezone.now() + timedelta(days=1))
        UserBlock.objects.update(expires_at=timezone.now() + timedelta(seconds=1))
        new_until = timezone.now() + timedelta(days=30)
        stale = person.__class__.objects.get(pk=person.pk)
        results = []

        def lift():
            time.sleep(1.2)  # the old term is over, the new one is not committed yet
            results.append(lift_expired_ban(stale))

        self.run_both(lambda: change_block_term(person, admin, new_until, "довше"), lift)
        self.assertEqual(results, [False])
        person.refresh_from_db()
        self.assertTrue(person.is_banned)
