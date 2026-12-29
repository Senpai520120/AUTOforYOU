"""Complaints: thresholds of the automatic hiding and what is written about the outcome. Found untested by the mutation run."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from local_listings.models import LocalListing
from reports import mine, services
from reports.models import Report
from tests.factories import make_local_listing, make_moderator, make_user


class AutohideTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ad = make_local_listing(make_user())

    def hide(self, *, trusted, everybody, threshold=2, paid=False):
        LocalListing.objects.filter(pk=self.ad.pk).update(status='active', autohide_deferred_at=None)
        config = SimpleNamespace(autohide_reports=threshold, autohide_account_days=1)
        with patch('reports.services.ModerationThresholds.load', return_value=config), \
                patch('reports.services._trusted_reporters', return_value=trusted), patch('reports.services._people', return_value=everybody), \
                patch('reports.services._seller_has_paid', return_value=paid), patch('reports.services.notify_moderators') as told:
            return services.autohide_reported_listing(self.ad.pk), told.called

    def test_threshold(self):
        for trusted, everybody, paid, hidden, told in (
            (1, 1, False, False, False), (2, 2, False, True, False), (3, 3, False, True, False),
            (1, 2, False, False, True), (1, 3, False, False, True), (2, 2, True, False, True),
        ):
            with self.subTest(trusted=trusted, everybody=everybody, paid=paid):
                self.assertEqual(self.hide(trusted=trusted, everybody=everybody, paid=paid), (hidden, told))

    def test_switched_off(self):
        for threshold, hidden in ((0, False), (services.MIN_AUTOHIDE_REPORTS - 1, False), (services.MIN_AUTOHIDE_REPORTS, True)):
            with self.subTest(threshold=threshold):
                self.assertIs(self.hide(trusted=9, everybody=9, threshold=threshold)[0], hidden)

    def test_paid_days(self):
        now = timezone.now()
        with patch('reports.services.timezone.now', return_value=now):
            for shift, paid in ((-1, False), (0, False), (1, True)):
                self.ad.promoted_until = now + timedelta(seconds=shift)
                with self.subTest(shift=shift):
                    self.assertIs(services._seller_has_paid(self.ad), paid)


class OutcomeTests(TestCase):
    def test_what_is_written(self):
        moderator, D = make_moderator(), Report.Decision
        for status, decision, given, kept in (
            (Report.Status.DISMISSED, '', True, False), (Report.Status.REVIEWED, D.WARNING, None, True),
            (Report.Status.REVIEWED, D.BLOCKED, False, True),
        ):
            report = Report.objects.create(reporter=make_user(), listing=make_local_listing(make_user()), reason=Report.Reason.choices[0][0])
            with self.subTest(status=status, decision=decision), patch('reports.services.notify_report_reviewed'):
                self.assertIs(services.close_report(report, moderator, status, decision=decision, action_taken=given), True)
                report.refresh_from_db()
                self.assertIs(report.action_taken, kept)

    def test_a_link_only_to_a_page_that_is_open(self):
        for from_page, visible, url in ((True, {5}, '/sellers/5'), (True, set(), ''), (False, {5}, ''), (False, set(), '')):
            with self.subTest(from_page=from_page, visible=visible):
                target = mine._target(Report(reported_user_id=5, from_seller_page=from_page), {'sellers': visible, 'masters': set()})
                self.assertEqual((target['kind'], target['url']), ('user', url))
