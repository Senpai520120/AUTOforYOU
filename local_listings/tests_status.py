"""9.5: the table of status moves, the journal, and the guard against writing the status around them."""

import ast
import threading
import unittest
from collections import Counter
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.contrib.admin.sites import site
from django.db import connection
from django.test import RequestFactory, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from local_listings.models import ListingStatusChange, LocalListing
from local_listings.services import (
    approve_listing,
    block_listing,
    reject_listing,
    renew_listing_free,
    soft_delete_listing,
    unblock_listing,
)
from local_listings.status import TransitionRefused, Trigger, change_status, change_status_bulk
from local_listings.tasks import expire_listings
from tests.factories import auth_client, make_local_listing, make_moderator, make_staff, make_user

Status = LocalListing.Status

# Every place that assigns "a status" in a module that deals with private ads: (file, function) -> times.
# A new write of LocalListing.status does not belong here: it goes through local_listings/status.py.
ALLOWED_STATUS_WRITES = {
    ('local_listings/status.py', 'change_status'): 1,
    ('local_listings/status.py', 'change_status_bulk'): 1,
    # the object in memory takes the status the locked row has
    ('local_listings/services.py', 'soft_delete_listing'): 1,
    # the value goes to save_owner_edit(), which writes it through change_status()
    ('local_listings/serializers.py', 'create'): 1,
    ('local_listings/transitions.py', 'resolve_owner_edit'): 3,
    ('local_listings/dealer_feed.py', '_change'): 1,
    # demo and e2e data: the initial status of a new ad, or any status set again on every run
    ('local_listings/management/commands/seed_demo_listings.py', '_listing'): 1,
    ('users/management/commands/e2e_seed.py', '_local_listings'): 3,
    ('users/management/commands/e2e_seed.py', '_lifecycle_listings'): 1,
    ('users/management/commands/e2e_seed.py', '_shipment'): 1,
    ('users/management/commands/e2e_seed.py', '_dealer_page'): 1,
    ('local_listings/dealer_pages.py', '_send_to_moderation'): 1,
    ('local_listings/dealer_pages.py', 'withdraw'): 1,
    ('local_listings/dealer_pages.py', 'after_owner_edit'): 1,
    ('local_listings/dealer_pages.py', 'publish'): 1,
    ('local_listings/dealer_pages.py', '_close'): 1,
    ('local_listings/dealer_pages.py', 'unblock'): 1,
    # other models
    ('services/management/commands/seed_demo_masters.py', '_create_master'): 1,
    ('payments/services.py', '_settle'): 1,
    ('payments/services.py', 'mark_refunded'): 1,
    ('local_listings/dealer_feed.py', '__init__'): 1,
    ('local_listings/dealer_feed.py', '_close_dead_runs'): 1,
    ('local_listings/dealer_feed.py', '_finish'): 1,
    ('instagram/admin.py', 'mark_deleted_by_hand'): 1,
    ('instagram/service.py', 'request_removal'): 2,
    ('leads/serializers.py', 'to_representation'): 1,
    ('leads/services.py', 'create_lead'): 1,
    ('leads/services.py', 'change_status'): 3,
    ('leads/services.py', '_move_reminder'): 1,
    ('leads/services.py', 'anonymize_user_leads'): 1,
    ('leads/services.py', 'take_lead'): 1,
    ('leads/views.py', 'get'): 1,
    ('payments/services.py', 'revert_payment_effect'): 1,
    ('payments/views.py', 'post'): 1,
    ('payments/services.py', 'apply_provider_answer'): 3,
    ('payments/services.py', '_settle_pending'): 1,
    ('reports/services.py', 'close_report'): 1,
    ('services/workflow.py', '_send_to_moderation'): 1,
    ('services/workflow.py', 'reject_profile'): 1,
    ('services/workflow.py', 'block_profile'): 1,
    ('services/workflow.py', 'change_request_status'): 1,
    ('services/workflow.py', 'end_accepted_between'): 1,
    ('services/workflow.py', 'set_client_outcome'): 1,
    ('telegram_bot/channel.py', '_record_skip'): 1,
    ('telegram_bot/channel.py', 'request_delete'): 1,
    ('telegram_bot/tasks.py', 'publish_to_channel'): 1,
    ('telegram_bot/tasks.py', '_mark_gone'): 1,
    ('users/services.py', 'apply_for_dealer'): 1,
    ('users/services.py', '_decide'): 1,
    ('deals/services.py', 'cancel_open_deals'): 1,
    ('deals/services.py', 'cancel_deals_of'): 1,
    ('deals/services.py', 'confirm_deal'): 1,
    ('deals/services.py', 'cancel_deal'): 1,
    ('deals/services.py', 'cancel_deal_by_admin'): 1,
    ('instagram/service.py', 'publish_step'): 1,
    ('instagram/service.py', '_release_stale'): 2,
    ('leads/services.py', 'broker_change_status'): 1,
    ('leads/views.py', 'get_queryset'): 1,
    ('payments/services.py', 'unlock_listing_for_payment'): 1,
    ('services/workflow.py', 'after_owner_edit'): 1,
    ('services/workflow.py', 'publish_profile'): 1,
    ('services/workflow.py', 'unblock_profile'): 1,
    ('telegram_bot/channel.py', 'release_stuck'): 1,
    ('telegram_bot/tasks.py', '_finish'): 1,
    ('users/management/commands/e2e_seed.py', '_payments'): 1,
    ('users/management/commands/e2e_seed.py', '_services'): 1,
}


def _status_writes(tree):
    """(function name, line) of every write of a ``status`` in the module."""
    found = []

    def visit(node, function):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Attribute) and target.attr == "status":
                    found.append((function, node.lineno))
                if isinstance(target, ast.Subscript) and getattr(target.slice, "value", None) == "status":
                    found.append((function, node.lineno))
        if isinstance(node, ast.Call):
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name in ("update", "create", "update_or_create", "get_or_create", "setattr"):
                keywords = [kw.arg for kw in node.keywords]
                in_defaults = any(
                    kw.arg == "defaults"
                    and isinstance(kw.value, ast.Dict)
                    and any(getattr(key, "value", None) == "status" for key in kw.value.keys)
                    for kw in node.keywords
                )
                by_name = name == "setattr" and len(node.args) > 1 and getattr(node.args[1], "value", None) == "status"
                if "status" in keywords or in_defaults or by_name:
                    found.append((function, node.lineno))
        for child in ast.iter_child_nodes(node):
            visit(child, function)

    visit(tree, "")
    return found


def _project_modules():
    base = Path(settings.BASE_DIR).resolve()
    roots = {Path(config.path).resolve() for config in apps.get_app_configs()}
    for root in roots:
        if base not in root.parents or "site-packages" in root.parts:
            continue
        for path in root.rglob("*.py"):
            relative = path.relative_to(base).as_posix()
            if "/migrations/" in relative or path.name.startswith("tests"):
                continue
            yield relative, path.read_text(encoding="utf-8")


class StatusWritesGuardTests(TestCase):
    def test_no_module_writes_the_status_of_an_ad_past_change_status(self):
        counts, places = Counter(), {}
        for relative, source in _project_modules():
            if "LocalListing" not in source and "local_listing" not in source:
                continue
            for function, line in _status_writes(ast.parse(source)):
                counts[relative, function] += 1
                places.setdefault((relative, function), []).append(line)
        unexpected = {
            f"{relative}:{places[relative, function]} ({function})"
            for (relative, function), times in counts.items()
            if ALLOWED_STATUS_WRITES.get((relative, function), 0) != times
        }
        self.assertEqual(
            unexpected,
            set(),
            "Use local_listings.status.change_status(); a write of another model goes to ALLOWED_STATUS_WRITES.",
        )

    def test_the_scan_sees_every_way_of_writing(self):
        source = (
            "def f(ad, qs, data):\n"
            '    ad.status = "x"\n'
            '    qs.update(status="x")\n'
            '    data["status"] = "x"\n'
            '    setattr(ad, "status", "x")\n'
            '    qs.update_or_create(pk=1, defaults={"status": "x"})\n'
        )
        self.assertEqual([line for _, line in _status_writes(ast.parse(source))], [2, 3, 4, 5, 6])


def journal(listing):
    return list(
        ListingStatusChange.objects.filter(listing=listing)
        .order_by("pk")
        .values_list("from_status", "to_status", "trigger", "actor_id")
    )


class ChangeStatusTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.listing = make_local_listing(self.owner, Status.PENDING)

    def test_an_allowed_move_is_saved_and_journalled(self):
        moderator = make_moderator()
        change_status(self.listing, Status.ACTIVE, Trigger.APPROVE, actor=moderator, reason="ok")
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Status.ACTIVE)
        self.assertEqual(journal(self.listing), [("pending", "active", "approve", moderator.pk)])
        self.assertEqual(ListingStatusChange.objects.get().reason, "ok")

    def test_a_move_outside_the_table_changes_nothing(self):
        with self.assertRaises(TransitionRefused):
            change_status(self.listing, Status.SOLD, Trigger.DEAL)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Status.PENDING)
        self.assertEqual(journal(self.listing), [])

    def test_the_status_is_read_from_the_row_not_from_the_object(self):
        stale = LocalListing.objects.get(pk=self.listing.pk)
        soft_delete_listing(self.listing)
        with self.assertRaises(TransitionRefused):
            change_status(stale, Status.ACTIVE, Trigger.APPROVE)
        self.assertEqual(LocalListing.objects.get(pk=stale.pk).status, Status.DELETED)

    def test_the_same_status_writes_the_fields_without_a_journal_row(self):
        self.listing.rejection_reason = "note"
        change_status(self.listing, Status.PENDING, Trigger.REJECT, update_fields=["rejection_reason"])
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.rejection_reason, "note")
        self.assertEqual(journal(self.listing), [])

    def test_a_failed_journal_row_rolls_the_status_back(self):
        with patch.object(ListingStatusChange, "save", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            change_status(self.listing, Status.ACTIVE, Trigger.APPROVE)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Status.PENDING)

    def test_one_refused_ad_stops_the_whole_bulk_move(self):
        other = make_local_listing(self.owner, Status.ACTIVE)
        with self.assertRaises(TransitionRefused):
            change_status_bulk(LocalListing.objects.all(), Status.EXPIRED, Trigger.EXPIRE)
        other.refresh_from_db()
        self.assertEqual(other.status, Status.ACTIVE)
        self.assertEqual(ListingStatusChange.objects.count(), 0)


class JournalledPathsTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.moderator = make_moderator()

    def test_moderation_block_and_delete(self):
        ad = make_local_listing(self.owner, Status.PENDING)
        with patch("local_listings.services._notify_owner"):
            approve_listing(ad, self.moderator)
            reject_listing(ad, self.moderator, "фото")
        ad = make_local_listing(self.owner, Status.ACTIVE)
        block_listing(ad, self.moderator, "шахрайство", "moderator")
        unblock_listing(ad, self.moderator)
        soft_delete_listing(ad, actor=self.owner)
        mine, staff = self.owner.pk, self.moderator.pk
        self.assertEqual(
            journal(ad),
            [
                # an ad that was never approved does not return to the catalogue
                ("active", "blocked", "block", staff),
                ("blocked", "pending", "unblock", staff),
                ("pending", "deleted", "owner_delete", mine),
            ],
        )
        self.assertEqual(ListingStatusChange.objects.filter(trigger="reject").get().reason, "фото")

    def test_owner_edit_through_the_api(self):
        ad = make_local_listing(self.owner, Status.ACTIVE, moderated_at=timezone.now())
        url = reverse("local-listing-detail", args=[ad.pk])
        response = auth_client(self.owner).patch(url, {"status": "hidden"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(journal(ad), [("active", "hidden", "owner_hide", self.owner.pk)])

    def test_expiry_and_renewal(self):
        ad = make_local_listing(self.owner, Status.ACTIVE, expires_at=timezone.now() - timedelta(days=1))
        expire_listings()
        renew_listing_free(ad, actor=self.owner)
        self.assertEqual(
            journal(ad),
            [
                ("active", "expired", "expire", None),
                ("expired", "active", "owner_renew", self.owner.pk),
            ],
        )

    def test_an_ad_entered_in_the_admin_starts_the_journal(self):
        admin = make_staff(superuser=True)
        ad = make_local_listing(self.owner, Status.ACTIVE)
        request = RequestFactory().post("/")
        request.user = admin
        model_admin = site._registry[LocalListing]
        form = type("Form", (), {"changed_data": []})()
        ad.pk, ad._state.adding = None, True
        model_admin.save_model(request, ad, form, change=False)
        self.assertEqual(journal(ad), [("", "active", "staff_create", admin.pk)])

    def test_the_journal_is_shown_read_only_on_the_ad(self):
        admin = make_staff(superuser=True)
        ad = make_local_listing(self.owner, Status.PENDING)
        change_status(ad, Status.ACTIVE, Trigger.APPROVE, reason="journal-marker")
        self.client.force_login(admin)
        response = self.client.get(reverse("admin:local_listings_locallisting_change", args=[ad.pk]))
        self.assertContains(response, "journal-marker")
        self.assertNotContains(response, 'name="status_journal"')


@unittest.skipUnless(connection.vendor == "postgresql", "row locks need PostgreSQL")
class ConcurrentStatusTests(TransactionTestCase):
    def test_two_writers_cannot_both_move_a_pending_ad(self):
        ad = make_local_listing(make_user(), Status.PENDING)
        barrier, results = threading.Barrier(2), []

        def move(target, trigger):
            try:
                barrier.wait(timeout=10)
                change_status(LocalListing.objects.get(pk=ad.pk), target, trigger)
                results.append(target)
            except TransitionRefused:
                results.append(None)
            finally:
                connection.close()

        threads = [
            threading.Thread(target=move, args=args)
            for args in (
                (Status.ACTIVE, Trigger.APPROVE),
                (Status.REJECTED, Trigger.REJECT),
            )
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        rows = list(ListingStatusChange.objects.order_by("pk").values_list("from_status", "to_status"))
        ad.refresh_from_db()
        # REJECT is allowed after APPROVE, APPROVE is not allowed after REJECT: the journal must be a chain.
        self.assertEqual(rows[0][0], "pending")
        self.assertEqual([row[0] for row in rows[1:]], [row[1] for row in rows[:-1]])
        self.assertEqual(rows[-1][1], ad.status)
