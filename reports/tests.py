from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase
from rest_framework.throttling import SimpleRateThrottle

from audit.models import AuditAction, AuditLog
from local_listings.models import LocalListing
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_local_listing, make_staff, make_user

from .models import Report


class TestReportCreate(APITestCase):
    URL = '/api/v1/reports/'

    def setUp(self):
        cache.clear()
        self.reporter = make_user('rep@test.com')
        self.owner = make_user('owner@test.com')
        self.listing = make_local_listing(self.owner, make='BMW', model='X5', year=2021,
                                          body_type='suv', price='900000')
        self.client = auth_client(self.reporter)

    def post(self, listing, **extra):
        return self.client.post(self.URL, {'listing': listing, 'reason': 'spam', **extra}, format='json')

    def test_create_listing_report(self):
        r = self.post(self.listing.pk, comment='Це спам')
        self.assertEqual(r.status_code, 201)
        report = Report.objects.get()
        self.assertEqual(report.status, Report.Status.NEW)
        self.assertEqual(report.reporter, self.reporter)
        self.assertEqual(report.listing, self.listing)
        self.assertEqual(r.json(), {'id': report.pk, 'listing': self.listing.pk, 'reason': 'spam', 'comment': 'Це спам'})

    def test_anon_cannot_report(self):
        r = APIClient().post(self.URL, {'listing': self.listing.pk, 'reason': 'spam'}, format='json')
        self.assertEqual(r.status_code, 401)

    @override_settings(EMAIL_VERIFICATION_REQUIRED=True)
    def test_unverified_email_is_403(self):
        r = auth_client(make_user(verified=False)).post(
            self.URL, {'listing': self.listing.pk, 'reason': 'spam'}, format='json')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['code'], 'email_not_verified')
        self.assertFalse(Report.objects.exists())

    def test_duplicate_report_rejected(self):
        self.post(self.listing.pk)
        r = self.post(self.listing.pk, reason='duplicate')
        self.assertEqual(r.status_code, 400)
        self.assertIn('Ви вже подали скаргу на це оголошення.', str(r.json()))
        self.assertEqual(Report.objects.count(), 1)

    def test_listing_is_required(self):
        r = self.client.post(self.URL, {'reason': 'spam'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('listing', r.json())

    def test_reported_user_from_client_is_ignored(self):
        """B9: the violator is the owner of the ad; a foreign id in reported_user has no effect."""
        stranger = make_user()
        r = self.post(self.listing.pk, reported_user=stranger.pk)
        self.assertEqual(r.status_code, 201)
        self.assertIsNone(Report.objects.get().reported_user)

    def test_report_on_user_without_listing_is_impossible(self):
        r = self.client.post(self.URL, {'reported_user': self.owner.pk, 'reason': 'fraud'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Report.objects.exists())

    def test_cannot_report_own_listing(self):
        r = auth_client(self.owner).post(self.URL, {'listing': self.listing.pk, 'reason': 'spam'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Report.objects.exists())

    def test_hidden_and_missing_listing_give_identical_404(self):
        """B9: the answer does not reveal whether a hidden ad exists."""
        missing = self.post(999999)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json(), {'detail': 'Оголошення не знайдено.'})
        for st in LocalListing.Status:
            if st == LocalListing.Status.ACTIVE:
                continue
            LocalListing.objects.filter(pk=self.listing.pk).update(status=st)
            with self.subTest(status=st):
                r = self.post(self.listing.pk)
                self.assertEqual(r.status_code, missing.status_code)
                self.assertEqual(r.json(), missing.json())
        self.assertFalse(Report.objects.exists())

    def test_comment_over_limit_is_400_not_saved(self):
        with override_settings(REPORT_COMMENT_MAX_LENGTH=10):
            r = self.post(self.listing.pk, comment='x' * 11)
            self.assertEqual(r.status_code, 400)
            self.assertIn('comment', r.json())
            self.assertFalse(Report.objects.exists())
            self.assertEqual(self.post(self.listing.pk, comment='x' * 10).status_code, 201)

    def test_default_comment_limit_is_1000(self):
        r = self.post(self.listing.pk, comment='x' * 1001)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.post(self.listing.pk, comment='x' * 1000).status_code, 201)

    def test_reports_rate_limit_third_is_429(self):
        others = [make_local_listing(self.owner) for _ in range(3)]
        rates = {**SimpleRateThrottle.THROTTLE_RATES, 'reports': '2/hour'}
        with mock.patch.object(SimpleRateThrottle, 'THROTTLE_RATES', rates):
            for listing in others[:2]:
                self.assertEqual(self.post(listing.pk).status_code, 201)
            r = self.post(others[2].pk)
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.json()['detail'], 'Забагато скарг, спробуйте пізніше.')
        self.assertEqual(Report.objects.count(), 2)


class TestReportAdminActionsAudit(CleanCacheTestCase):
    """1.13: actions on complaints are written to the journal with the author; without the change permission there
are no actions."""
    URL = '/admin/reports/report/'

    def setUp(self):
        super().setUp()
        self.admin = make_staff(superuser=True)
        self.owner = make_user('owner-rep@test.com')
        self.listing = make_local_listing(self.owner)
        self.report = Report.objects.create(reporter=make_user(), listing=self.listing, reason='fraud')

    def _post(self, user, action, **extra):
        self.client.force_login(user)
        return self.client.post(self.URL, {'action': action, '_selected_action': [self.report.pk], **extra})

    def test_hide_listing_logs_listing_and_report(self):
        resp = self._post(self.admin, 'hide_listing', apply='1', reason='Підозра на шахрайство')
        self.assertEqual(resp.status_code, 302)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.BLOCKED)  # 4.3a: blocking by complaint
        hide = AuditLog.objects.get(action=AuditAction.LISTING_BLOCK)
        self.assertEqual(hide.actor, self.admin)
        self.assertEqual(hide.target_id, str(self.listing.pk))
        self.assertIn(f'report#{self.report.pk}', hide.reason)
        review = AuditLog.objects.get(action=AuditAction.REPORT_REVIEW)
        self.assertEqual(review.after, {'status': Report.Status.REVIEWED})

    def test_dismiss_logs(self):
        self._post(self.admin, 'dismiss_report')
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, Report.Status.DISMISSED)
        row = AuditLog.objects.get(action=AuditAction.REPORT_DISMISS)
        self.assertEqual(row.actor, self.admin)
        self.assertEqual(row.target_id, str(self.report.pk))

    def test_ban_reported_user_requires_reason(self):
        resp = self._post(self.admin, 'ban_reported_user', apply='1', reason='')
        self.assertContains(resp, 'Причину блокування вказати обов&#x27;язково')
        self.owner.refresh_from_db()
        self.assertFalse(self.owner.is_banned)
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.USER_BLOCK).exists())

    def test_ban_reported_user_blocks_with_reason_and_logs(self):
        resp = self._post(self.admin, 'ban_reported_user', apply='1', reason='Шахрайство за скаргою')
        self.assertEqual(resp.status_code, 302)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_banned)
        self.assertEqual(self.owner.blocks.get().reason, 'Шахрайство за скаргою')
        row = AuditLog.objects.get(action=AuditAction.USER_BLOCK)
        self.assertEqual(row.actor, self.admin)
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, Report.Status.REVIEWED)

    def test_view_only_staff_has_no_actions(self):
        from django.contrib.auth.models import Permission
        staff = make_staff()
        staff.user_permissions.add(Permission.objects.get(codename='view_report'))
        resp = self._post(staff, 'dismiss_report')
        self.assertEqual(resp.status_code, 200)
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, Report.Status.NEW)
        self.assertFalse(AuditLog.objects.exists())


class TestReportNotifications(CleanCacheTestCase):
    """4.5b (05-Q9): moderators, owner and reporter notifications; 05-Q16; 05-Q18."""
    URL = '/admin/reports/report/'
    SEND = 'integrations.tasks.send_notification.delay'

    def setUp(self):
        super().setUp()
        from tests.factories import make_moderator
        self.moderator = make_moderator('mod-rep@test.com')
        self.plain_staff = make_staff('staff-rep@test.com')
        self.owner = make_user('owner-notify@test.com')
        self.reporter = make_user('reporter-notify@test.com')
        self.listing = make_local_listing(self.owner, make='Audi', model='A4', year=2019)

    def _types(self, user):
        from notifications.models import Notification
        return list(Notification.objects.filter(user=user).values_list('type', flat=True))

    def _post_report(self):
        with mock.patch(self.SEND), self.captureOnCommitCallbacks(execute=True):
            return auth_client(self.reporter).post(
                '/api/v1/reports/', {'listing': self.listing.pk, 'reason': 'fraud'}, format='json')

    def test_new_report_notifies_moderator_only(self):
        self.assertEqual(self._post_report().status_code, 201)
        self.assertEqual(self._types(self.moderator), ['report_new'])
        self.assertEqual(self._types(self.plain_staff), [])
        self.assertEqual(self._types(self.owner), [])

    def test_hide_with_reason_notifies_owner_and_reporter(self):
        from django.core import mail
        report = Report.objects.create(reporter=self.reporter, listing=self.listing, reason='fraud')
        self.client.force_login(self.moderator)
        with mock.patch(self.SEND) as send, self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(self.URL, {
                'action': 'hide_listing', '_selected_action': [report.pk], 'apply': '1', 'reason': 'Підозра на шахрайство',
            })
        self.assertEqual(resp.status_code, 302)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.BLOCKED)
        self.assertIn('Підозра на шахрайство', self.listing.blocked_reason)
        self.assertEqual(self._types(self.owner), ['listing_hidden'])
        self.assertEqual(self._types(self.reporter), ['report_reviewed'])
        self.assertTrue(any(call.args[0] == self.owner.pk for call in send.call_args_list))
        letter = [m for m in mail.outbox if 'приховано за скаргою' in m.subject]
        self.assertEqual(len(letter), 1)
        self.assertIn('Підозра на шахрайство', letter[0].body)
        self.assertEqual(letter[0].from_email, settings.DEFAULT_FROM_EMAIL)
        self.assertEqual(letter[0].to, [self.owner.email])

    def test_hide_without_reason_does_nothing(self):
        report = Report.objects.create(reporter=self.reporter, listing=self.listing, reason='fraud')
        self.client.force_login(self.moderator)
        with mock.patch(self.SEND), self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(self.URL, {
                'action': 'hide_listing', '_selected_action': [report.pk], 'apply': '1', 'reason': '',
            })
        self.assertEqual(resp.status_code, 200)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.ACTIVE)
        self.assertEqual(self._types(self.owner), [])

    def test_dismiss_notifies_reporter_not_owner(self):
        report = Report.objects.create(reporter=self.reporter, listing=self.listing, reason='spam')
        self.client.force_login(self.moderator)
        with mock.patch(self.SEND), self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.URL, {'action': 'dismiss_report', '_selected_action': [report.pk]})
        self.assertEqual(self._types(self.reporter), ['report_reviewed'])
        self.assertEqual(self._types(self.owner), [])

    def test_plain_staff_cannot_hide(self):
        report = Report.objects.create(reporter=self.reporter, listing=self.listing, reason='fraud')
        self.client.force_login(self.plain_staff)
        resp = self.client.post(self.URL, {
            'action': 'hide_listing', '_selected_action': [report.pk], 'apply': '1', 'reason': 'x',
        })
        self.assertEqual(resp.status_code, 403)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.ACTIVE)

    def test_ban_without_apply_shows_confirmation_and_does_not_ban(self):
        report = Report.objects.create(reporter=self.reporter, listing=self.listing, reason='fraud')
        self.client.force_login(make_staff(superuser=True))
        resp = self.client.post(self.URL, {'action': 'ban_reported_user', '_selected_action': [report.pk]})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Блокування користувача за скаргою')
        self.owner.refresh_from_db()
        self.assertFalse(self.owner.is_banned)
        self.assertEqual(self._types(self.reporter), [])

    def test_ban_closing_report_notifies_reporter(self):
        report = Report.objects.create(reporter=self.reporter, listing=self.listing, reason='fraud')
        self.client.force_login(make_staff(superuser=True))
        with mock.patch(self.SEND), self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.URL, {
                'action': 'ban_reported_user', '_selected_action': [report.pk], 'apply': '1', 'reason': 'Шахрайство',
            })
        self.assertEqual(self._types(self.reporter), ['report_reviewed'])

    def test_race_integrity_error_is_400_not_500(self):
        # the validate() duplicate check is bypassed, so the unique constraint is what rejects the second report
        from reports import serializers as report_serializers
        Report.objects.create(reporter=self.reporter, listing=self.listing, reason='spam')
        with mock.patch.object(report_serializers.Report.objects, 'filter') as flt:
            # validate() sees no duplicate; after the IntegrityError the open complaint is found
            flt.return_value.exists.side_effect = [False, True]
            flt.return_value.first.return_value = self.listing
            resp = auth_client(self.reporter).post(
                '/api/v1/reports/', {'listing': self.listing.pk, 'reason': 'spam'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(Report.objects.count(), 1)

    def test_report_creation_survives_telegram_failure(self):
        with mock.patch(self.SEND, side_effect=RuntimeError('tg down')), \
                self.assertLogs('local_listings.moderation_notify', level='ERROR'):
            with self.captureOnCommitCallbacks(execute=True):
                resp = auth_client(self.reporter).post(
                    '/api/v1/reports/', {'listing': self.listing.pk, 'reason': 'fraud'}, format='json')
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(self._types(self.moderator), ['report_new'])

    def test_staff_without_moderate_perm_cannot_ban_via_report(self):
        from django.contrib.auth.models import Permission
        report = Report.objects.create(reporter=self.reporter, listing=self.listing, reason='fraud')
        staff = make_staff('ban-staff@test.com')
        staff.user_permissions.add(*Permission.objects.filter(codename__in=['view_report', 'change_report']))
        staff = type(staff).objects.get(pk=staff.pk)
        self.client.force_login(staff)
        self.client.post(self.URL, {
            'action': 'ban_reported_user', '_selected_action': [report.pk], 'apply': '1', 'reason': 'x',
        })
        self.owner.refresh_from_db()
        self.assertFalse(self.owner.is_banned)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.NEW)
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.USER_BLOCK).exists())

    def test_moderator_form_post_cannot_change_status_or_reporter(self):
        report = Report.objects.create(reporter=self.reporter, listing=self.listing, reason='spam')
        other = make_user('impostor@test.com')
        self.client.force_login(self.moderator)
        self.client.post(f'{self.URL}{report.pk}/change/', {
            'reporter': other.pk, 'listing': self.listing.pk, 'reason': 'spam', 'comment': 'x',
            'status': Report.Status.DISMISSED,
        })
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.NEW)
        self.assertEqual(report.reporter, self.reporter)
        self.assertEqual(report.comment, '')

    def test_hide_two_reports_on_one_listing_notifies_owner_once(self):
        first = Report.objects.create(reporter=self.reporter, listing=self.listing, reason='spam')
        second = Report.objects.create(reporter=make_user('rep2@test.com'), listing=self.listing, reason='fraud')
        self.client.force_login(self.moderator)
        with mock.patch(self.SEND), self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.URL, {
                'action': 'hide_listing', '_selected_action': [first.pk, second.pk], 'apply': '1', 'reason': 'Спам',
            })
        self.assertEqual(self._types(self.owner), ['listing_hidden'])
        self.assertEqual(Report.objects.filter(status=Report.Status.REVIEWED).count(), 2)
