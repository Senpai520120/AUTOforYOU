"""9.4: an ad leaves the catalog when enough trusted users complain."""
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditAction, AuditLog
from local_listings.models import LocalListing, ModerationThresholds
from local_listings.moderation_hints import collect_hints
from local_listings.services import approve_listing, block_listing, reject_listing, unblock_listing
from notifications.models import Notification
from payments.models import Payment
from reports import services
from reports.models import Report
from reports.services import autohide_reported_listing
from reports.tasks import hide_unprotected_listings
from tests.factories import auth_client, make_admin_role, make_local_listing, make_moderator, make_user
from users.services import block_user, unblock_user

Status = LocalListing.Status


def _old_user(**kw):
    kw.setdefault('phone_verified_at', timezone.now())
    user = make_user(**kw)
    type(user).objects.filter(pk=user.pk).update(created_at=timezone.now() - timedelta(days=30))
    return user


class AutohideTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ModerationThresholds.objects.create(autohide_reports=2, autohide_account_days=7)
        cls.moderator = make_moderator()
        cls.owner = make_user()

    def setUp(self):
        self.listing = make_local_listing(self.owner, moderated_at=timezone.now() - timedelta(days=1))

    def _report(self, user=None, **kw):
        return Report.objects.create(reporter=user or _old_user(), listing=self.listing, reason='fraud', **kw)

    def _status_after_check(self):
        autohide_reported_listing(self.listing.pk)
        self.listing.refresh_from_db()
        return self.listing.status

    def _assert_not_counted(self, **kw):
        """One good complaint and one that must not count."""
        self._report()
        self._report(**kw)
        self.assertEqual(self._status_after_check(), Status.ACTIVE)

    def test_two_complaints_from_the_site_hide_the_ad(self):
        url = reverse('report-create')
        data = {'listing': self.listing.pk, 'reason': 'fraud'}
        with self.captureOnCommitCallbacks(execute=True), mock.patch(
                'integrations.tasks.send_notification.delay'):
            for _ in range(2):
                self.assertEqual(auth_client(_old_user()).post(url, data).status_code, 201)
        self.listing.refresh_from_db()
        self.assertEqual((self.listing.status, self.listing.moderated_at), (Status.PENDING, None))
        log = AuditLog.objects.get(action=AuditAction.LISTING_HIDE)
        self.assertEqual((log.actor, log.target_id), (None, str(self.listing.pk)))
        notices = Notification.objects.filter(type__in=['listing_hidden', 'moderation_pending'])
        self.assertEqual(
            sorted(notices.values_list('user_id', 'type')),
            sorted([(self.owner.pk, 'listing_hidden'), (self.moderator.pk, 'moderation_pending')]))

    def test_anonymous_complaint_is_refused(self):
        response = self.client.post(reverse('report-create'), {'listing': self.listing.pk, 'reason': 'fraud'})
        self.assertEqual(response.status_code, 401)

    def test_off_by_default(self):
        ModerationThresholds.objects.all().delete()
        for _ in range(5):
            self._report()
        self.assertEqual(self._status_after_check(), Status.ACTIVE)

    def test_stored_threshold_of_one_is_off(self):
        ModerationThresholds.objects.update(autohide_reports=1)
        self._report()
        self.assertEqual(self._status_after_check(), Status.ACTIVE)
        self.assertIsNone(self.listing.autohide_deferred_at)

    def test_handled_complaint_does_not_count(self):
        self._assert_not_counted(status=Report.Status.REVIEWED)

    def test_young_account_does_not_count(self):
        self._assert_not_counted(user=make_user())

    def test_unverified_email_does_not_count(self):
        self._assert_not_counted(user=_old_user(verified=False))

    def test_banned_account_does_not_count(self):
        self._assert_not_counted(user=_old_user(is_banned=True))

    def test_disabled_account_does_not_count(self):
        self._assert_not_counted(user=_old_user(is_active=False))

    def test_deleted_account_does_not_count(self):
        self._assert_not_counted(user=_old_user(deleted_at=timezone.now()))

    def test_unverified_phone_does_not_count(self):
        self._assert_not_counted(user=_old_user(phone_verified_at=None))

    def test_author_answered_about_this_ad_cannot_hide_it_again(self):
        for status in (Report.Status.DISMISSED, Report.Status.REVIEWED):
            with self.subTest(status=status):
                Report.objects.all().delete()
                user = _old_user()
                self._report(user, status=status)
                self._assert_not_counted(user=user)

    def _dismissed_elsewhere(self, user, count):
        for _ in range(count):
            Report.objects.create(
                reporter=user, listing=make_local_listing(self.owner), reason='spam', status=Report.Status.DISMISSED)

    def test_rejected_complaints_are_forgotten_after_half_a_year(self):
        for age, status in ((179, Status.ACTIVE), (181, Status.PENDING)):
            with self.subTest(age=age):
                Report.objects.all().delete()
                user = _old_user()
                self._dismissed_elsewhere(user, 3)
                Report.objects.update(created_at=timezone.now() - timedelta(days=age))
                self._report()
                self._report(user)
                self.assertEqual(self._status_after_check(), status)

    def test_author_often_wrong_does_not_count(self):
        user = _old_user()
        self._dismissed_elsewhere(user, 3)
        self._assert_not_counted(user=user)

    def test_author_wrong_twice_still_counts(self):
        user = _old_user()
        self._dismissed_elsewhere(user, 2)
        self._report()
        self._report(user)
        self.assertEqual(self._status_after_check(), Status.PENDING)

    def test_unblock_settles_the_older_complaints(self):
        self._report()
        block_listing(self.listing, self.moderator, 'перевірка', 'moderator')
        unblock_listing(self.listing, self.moderator)
        self._report()
        self.assertEqual(self._status_after_check(), Status.ACTIVE)
        self._report()
        self.assertEqual(self._status_after_check(), Status.PENDING)

    def test_owner_does_not_count(self):
        type(self.owner).objects.filter(pk=self.owner.pk).update(
            created_at=timezone.now() - timedelta(days=30), phone_verified_at=timezone.now())
        self._assert_not_counted(user=self.owner)

    def test_dismissed_complaint_does_not_count(self):
        self._assert_not_counted(status=Report.Status.DISMISSED)

    def test_complaints_from_before_the_approval_do_not_count(self):
        self._report()
        self._report()
        LocalListing.objects.filter(pk=self.listing.pk).update(moderated_at=timezone.now())
        self.assertEqual(self._status_after_check(), Status.ACTIVE)

    def test_ad_outside_the_catalog_is_left_alone(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=Status.HIDDEN)
        self._report()
        self._report()
        self.assertEqual(self._status_after_check(), Status.HIDDEN)
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.LISTING_HIDE).exists())

    def test_second_check_does_nothing(self):
        self._report()
        self._report()
        self.assertTrue(autohide_reported_listing(self.listing.pk))
        self.assertFalse(autohide_reported_listing(self.listing.pk))
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.LISTING_HIDE).count(), 1)

    def test_the_row_is_locked_before_counting(self):
        self._report()
        self._report()
        calls = []
        lock, count = LocalListing.objects.select_for_update, services._trusted_reporters

        def locked(*args, **kwargs):
            calls.append('lock')
            return lock(*args, **kwargs)

        def counted(*args):
            calls.append('count')
            return count(*args)

        with mock.patch.object(LocalListing.objects, 'select_for_update', locked), mock.patch.object(
                services, '_trusted_reporters', counted):
            autohide_reported_listing(self.listing.pk)
        self.assertEqual(calls[:2], ['lock', 'count'])

    def test_queue_hint_tells_about_the_complaints(self):
        self._report()
        self._report()
        self._report(status=Report.Status.DISMISSED)
        self.assertIn('Нерозглянуті скарги: 2', collect_hints([self.listing])[self.listing.pk])


class PaidAdTests(TestCase):
    """The paid days of a seller do not burn because of other people's complaints."""

    @classmethod
    def setUpTestData(cls):
        ModerationThresholds.objects.create(autohide_reports=2)
        cls.moderator = make_moderator()

    def setUp(self):
        self.listing = make_local_listing(make_user())

    def _promote(self, days=1):
        LocalListing.objects.filter(pk=self.listing.pk).update(promoted_until=timezone.now() + timedelta(days=days))

    def _payment(self, age=timedelta(), **kw):
        values = dict(purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE, status=Payment.Status.PENDING,
                      local_listing=self.listing, amount='100.00', currency='UAH', order_id='o-1')
        payment = Payment.objects.create(**{**values, **kw})
        Payment.objects.filter(pk=payment.pk).update(created_at=timezone.now() - age)

    def _complain(self, count=2):
        for _ in range(count):
            Report.objects.create(reporter=_old_user(), listing=self.listing, reason='fraud')
        with self.captureOnCommitCallbacks(execute=True), mock.patch('integrations.tasks.send_notification.delay'):
            hidden = autohide_reported_listing(self.listing.pk)
        self.listing.refresh_from_db()
        return hidden

    def _notices(self):
        return Notification.objects.filter(type='autohide_deferred', user=self.moderator).count()

    def test_promoted_ad_stays_and_moderators_are_told_once(self):
        self._promote()
        self.assertFalse(self._complain())
        self.assertFalse(self._complain(1))
        self.assertEqual((self.listing.status, self._notices()), (Status.ACTIVE, 1))

    def test_ended_promotion_does_not_protect(self):
        self._promote(days=-1)
        self.assertTrue(self._complain())

    def test_unpaid_checkout_does_not_protect(self):
        self._payment()
        self.assertTrue(self._complain())

    def test_payment_in_processing_protects(self):
        self._payment(liqpay_status='processing')
        self.assertFalse(self._complain())

    def test_money_held_by_liqpay_protects_after_the_checkout_time(self):
        self._payment(age=timedelta(days=2), liqpay_status='wait_accept')
        self.assertFalse(self._complain())

    def test_failed_payment_does_not_protect(self):
        self._payment(status=Payment.Status.FAILED)
        self.assertTrue(self._complain())

    def _run_periodic_check(self):
        with self.captureOnCommitCallbacks(execute=True), mock.patch('integrations.tasks.send_notification.delay'):
            result = hide_unprotected_listings()
        self.listing.refresh_from_db()
        return result

    def test_ad_is_hidden_when_the_protection_ends_without_a_new_complaint(self):
        self._promote()
        self._complain()
        with self.settings(C2C_ENABLED=True):
            self.assertEqual(self._run_periodic_check(), {'hidden': 0})
            self._promote(days=-1)
            self.assertEqual(self._run_periodic_check(), {'hidden': 1})
        self.assertEqual((self.listing.status, self.listing.autohide_deferred_at), (Status.PENDING, None))
        self.assertEqual(self._notices(), 1)

    def test_periodic_check_goes_on_after_a_failed_ad(self):
        self._promote()
        self._complain()
        other = make_local_listing(make_user(), autohide_deferred_at=timezone.now())
        seen = []

        def check(pk):
            seen.append(pk)
            if len(seen) == 1:
                raise RuntimeError('boom')
            return True

        with self.settings(C2C_ENABLED=True), mock.patch.object(services, 'autohide_reported_listing', check):
            with self.assertLogs('reports.tasks', level='ERROR'):
                self.assertEqual(hide_unprotected_listings(), {'hidden': 1})
        self.assertEqual(sorted(seen), sorted([self.listing.pk, other.pk]))

    def test_periodic_check_is_scheduled(self):
        entry = settings.CELERY_BEAT_SCHEDULE['hide-unprotected-reported-listings']
        self.assertEqual(entry['task'], hide_unprotected_listings.name)

    def test_next_crossing_is_told_again(self):
        self._promote()
        self._complain()
        Report.objects.update(status=Report.Status.DISMISSED)
        self._complain(1)
        self._complain(1)
        self.assertEqual(self._notices(), 2)

    def test_approval_and_unblock_reset_the_mark(self):
        for reset in (self._approve, self._block_and_unblock):
            with self.subTest(reset=reset.__name__):
                LocalListing.objects.filter(pk=self.listing.pk).update(autohide_deferred_at=timezone.now())
                self.listing.refresh_from_db()
                reset()
                self.listing.refresh_from_db()
                self.assertIsNone(self.listing.autohide_deferred_at)

    def _approve(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=Status.PENDING)
        self.listing.refresh_from_db()
        with self.settings(LOCAL_LISTING_MIN_PHOTOS=0):
            approve_listing(self.listing, self.moderator)

    def _block_and_unblock(self):
        block_listing(self.listing, self.moderator, 'перевірка', 'moderator')
        unblock_listing(self.listing, self.moderator)

    def test_complaint_list_and_hint_show_the_deferred_ad(self):
        self._promote()
        self._complain()
        self.client.force_login(self.moderator)
        response = self.client.get(reverse('admin:reports_report_changelist'))
        self.assertContains(response, 'Багато скарг, не приховано', count=2)
        self.assertIn('Багато скарг, оголошення не приховано автоматично',
                      collect_hints([self.listing])[self.listing.pk])


class HideAfterAutohideTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ModerationThresholds.objects.create(autohide_reports=2)
        cls.moderator = make_moderator()

    def setUp(self):
        self.listing = make_local_listing(make_user())
        self.reports = [Report.objects.create(reporter=_old_user(), listing=self.listing, reason='fraud')
                        for _ in range(2)]
        self.client.force_login(self.moderator)

    def _hide(self):
        response = self.client.post(reverse('admin:reports_report_changelist'), {
            'action': 'hide_listing', '_selected_action': [r.pk for r in self.reports],
            'apply': '1', 'reason': 'шахрайство',
        }, follow=True)
        self.listing.refresh_from_db()
        return [str(message) for message in response.context['messages']]

    def _open_reports(self):
        return Report.objects.filter(status=Report.Status.NEW).count()

    def test_auto_hidden_ad_is_blocked(self):
        self.assertTrue(autohide_reported_listing(self.listing.pk))
        self.assertEqual(self._hide(), ['Оголошення сховано, скарги закриті: 2.'])
        self.assertEqual((self.listing.status, self._open_reports()), (Status.BLOCKED, 0))

    def test_ad_outside_the_catalog_only_gets_its_complaints_closed(self):
        for status in (Status.SOLD, Status.REJECTED, Status.DELETED):
            with self.subTest(status=status):
                Report.objects.update(status=Report.Status.NEW)
                LocalListing.objects.filter(pk=self.listing.pk).update(status=status)
                self.assertEqual(
                    self._hide(), ['Оголошення вже не в каталозі, тому не блокувалося; скарги закриті: 2.'])
                self.assertEqual(self.listing.status, status)
                self.assertEqual(
                    list(Report.objects.values_list('status', flat=True)), [Report.Status.REVIEWED] * 2)

    def test_ban_block_becomes_a_complaint_block_that_survives_the_unban(self):
        actor = make_admin_role()
        block_user(self.listing.owner, actor, 'порушення')
        self.assertEqual(self._open_reports(), 2)
        self.assertEqual(self._hide(), ['Оголошення сховано, скарги закриті: 2.'])
        self.assertEqual(self.listing.blocked_source, 'report')
        self.assertIn('шахрайство', self.listing.blocked_reason)
        log = AuditLog.objects.filter(action=AuditAction.LISTING_BLOCK).latest('pk')
        self.assertEqual((log.actor, log.before, log.after), (
            self.moderator, {'status': 'blocked', 'source': 'user_ban'}, {'status': 'blocked', 'source': 'report'}))
        unblock_user(self.listing.owner, actor, 'помилка')
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Status.BLOCKED)

    def test_ad_sold_during_the_action_does_not_stop_the_rest(self):
        other = make_local_listing(make_user())
        self.reports.append(Report.objects.create(reporter=_old_user(), listing=other, reason='fraud'))

        def racing(listing, *args, **kwargs):
            if listing.pk == self.listing.pk:
                raise ValidationError('sold meanwhile')
            return block_listing(listing, *args, **kwargs)

        with mock.patch('reports.admin.block_listing', racing):
            messages = self._hide()
        self.assertEqual(messages, [
            'Оголошення сховано, скарги закриті: 1.',
            'Статус оголошення щойно змінився, повторіть дію. Скарги лишилися відкритими: 2.',
        ])
        other.refresh_from_db()
        self.assertEqual((other.status, self._open_reports()), (Status.BLOCKED, 2))

    def test_complaint_without_an_ad_stays_open(self):
        report = Report.objects.create(reporter=_old_user(), reported_user=make_user(), reason='fraud')
        self.reports = [report]
        self.assertEqual(self._hide(), ['Скарги не на оголошення лишилися відкритими: 1.'])
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.NEW)

    def test_already_blocked_ad_closes_its_complaints(self):
        block_listing(self.listing, self.moderator, 'раніше', 'moderator')
        self._hide()
        self.assertEqual(self._open_reports(), 0)


class DecisionsCloseComplaintsTests(TestCase):
    """Every decision of a moderator about an ad answers its open complaints; nothing else does."""

    @classmethod
    def setUpTestData(cls):
        cls.moderator = make_moderator()
        cls.admin = make_admin_role()

    def setUp(self):
        self.listing = make_local_listing(make_user(), moderated_at=timezone.now() - timedelta(days=1))
        self.report = Report.objects.create(reporter=_old_user(), listing=self.listing, reason='fraud')

    def _to_queue(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=Status.PENDING)
        self.listing.refresh_from_db()

    def _approve(self):
        self._to_queue()
        with self.settings(LOCAL_LISTING_MIN_PHOTOS=0):
            approve_listing(self.listing, self.moderator)

    def _reject(self):
        self._to_queue()
        reject_listing(self.listing, self.moderator, 'фото')

    def _block(self):
        block_listing(self.listing, self.moderator, 'перевірка', 'moderator')

    def _unblock_a_banned_ad(self):
        block_user(self.listing.owner, self.admin, 'порушення')
        self.listing.refresh_from_db()
        unblock_listing(self.listing, self.moderator)

    def test_each_decision_closes_the_open_complaints_as_reviewed(self):
        for decide in (self._approve, self._reject, self._block, self._unblock_a_banned_ad):
            with self.subTest(decision=decide.__name__):
                self.setUp()
                LocalListing.objects.filter(pk=self.listing.pk).update(autohide_deferred_at=timezone.now())
                with self.captureOnCommitCallbacks(execute=True), mock.patch(
                        'integrations.tasks.send_notification.delay'):
                    decide()
                self.report.refresh_from_db()
                self.listing.refresh_from_db()
                self.assertEqual(
                    (self.report.status, self.listing.autohide_deferred_at), (Report.Status.REVIEWED, None))
                log = AuditLog.objects.get(action=AuditAction.REPORT_REVIEW, target_id=str(self.report.pk))
                self.assertEqual(log.actor, self.moderator)
                self.assertTrue(Notification.objects.filter(
                    type='report_reviewed', user=self.report.reporter).exists())

    def test_ban_and_unban_of_the_owner_close_nothing(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(autohide_deferred_at=timezone.now())
        block_user(self.listing.owner, self.admin, 'порушення')
        unblock_user(self.listing.owner, self.admin, 'помилка')
        self.report.refresh_from_db()
        self.listing.refresh_from_db()
        self.assertEqual((self.listing.status, self.report.status), (Status.ACTIVE, Report.Status.NEW))
        self.assertIsNotNone(self.listing.autohide_deferred_at)

    def test_failed_decision_closes_nothing(self):
        self._to_queue()
        with mock.patch('local_listings.services.log_action', side_effect=RuntimeError), self.assertRaises(
                RuntimeError):
            reject_listing(self.listing, self.moderator, 'фото')
        with mock.patch('reports.services.log_action', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            reject_listing(LocalListing.objects.get(pk=self.listing.pk), self.moderator, 'фото')
        self.listing.refresh_from_db()
        self.report.refresh_from_db()
        self.assertEqual((self.listing.status, self.report.status), (Status.PENDING, Report.Status.NEW))


class TooFewCountTests(TestCase):
    """Many people complain, but not enough of them may hide an ad: a person is told."""

    @classmethod
    def setUpTestData(cls):
        ModerationThresholds.objects.create(autohide_reports=2)
        cls.moderator = make_moderator()

    def setUp(self):
        self.listing = make_local_listing(make_user())

    def _complain(self, **kw):
        report = Report.objects.create(
            reporter=_old_user(phone_verified_at=None, **kw), listing=self.listing, reason='fraud')
        with self.captureOnCommitCallbacks(execute=True), mock.patch('integrations.tasks.send_notification.delay'):
            autohide_reported_listing(self.listing.pk)
        self.listing.refresh_from_db()
        return report

    def _notices(self):
        return Notification.objects.filter(type='autohide_deferred', user=self.moderator)

    def test_moderators_are_told_once_and_the_ad_stays(self):
        self._complain()
        self.assertFalse(self._notices().exists())
        self._complain()
        self._complain()
        self.assertEqual(self.listing.status, Status.ACTIVE)
        self.assertEqual(
            [notice.text for notice in self._notices()],
            [f'{self.listing.make} {self.listing.model} {self.listing.year}: багато скарг, '
             'але оголошення не приховано автоматично. Перегляньте скарги.'])

    def test_disabled_accounts_do_not_add_up_to_the_signal(self):
        self._complain()
        self._complain(is_active=False)
        self.assertFalse(self._notices().exists())

    def test_filter_lists_the_complaints_that_wait_for_a_decision(self):
        waiting = [self._complain(), self._complain()]
        returned = make_local_listing(make_user(), status=Status.PENDING)
        waiting.append(Report.objects.create(reporter=_old_user(), listing=returned, reason='spam'))
        Report.objects.create(reporter=_old_user(), listing=make_local_listing(make_user()), reason='spam')
        Report.objects.create(
            reporter=_old_user(), listing=returned, reason='spam', status=Report.Status.REVIEWED)
        self.client.force_login(self.moderator)
        response = self.client.get(reverse('admin:reports_report_changelist'), {'awaiting': '1'})
        self.assertEqual(
            sorted(report.pk for report in response.context['cl'].result_list),
            sorted(report.pk for report in waiting))


class ThresholdsAdminTests(TestCase):
    def setUp(self):
        self.url = reverse('admin:local_listings_moderationthresholds_change', args=[ModerationThresholds.load().pk])

    def test_admin_change_is_audited(self):
        self.client.force_login(make_admin_role())
        self.client.post(self.url, {
            'autohide_reports': 3, 'autohide_account_days': 7, 'price_free_change_percent': 0})
        log = AuditLog.objects.get(action=AuditAction.SETTINGS_CHANGE)
        self.assertEqual((log.before, log.after), ({'autohide_reports': 0}, {'autohide_reports': 3}))

    def test_one_complaint_cannot_be_the_threshold(self):
        with self.assertRaisesMessage(ValidationError, 'або від 2'):
            ModerationThresholds(pk=1, autohide_reports=1).full_clean()
        self.client.force_login(make_admin_role())
        response = self.client.post(self.url, {
            'autohide_reports': 1, 'autohide_account_days': 7, 'price_free_change_percent': 0})
        self.assertContains(response, 'або від 2')
        self.assertEqual(ModerationThresholds.load().autohide_reports, 0)

    def test_moderator_cannot_change_thresholds(self):
        self.client.force_login(make_moderator())
        self.assertEqual(self.client.post(self.url, {'autohide_reports': 1}).status_code, 403)
