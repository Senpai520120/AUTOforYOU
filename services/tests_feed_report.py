"""A master's complaint about a request of the feed (9.74)."""
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission
from django.urls import reverse
from rest_framework import status

from messaging.models import ContactBlock
from notifications.models import Notification
from reports.models import Report, against_q
from services.account import anonymize_services_data
from services.models import ServiceCategory
from tests.factories import make_open_request, make_pro, make_staff, make_user

from .tests_feed import FeedTestCase

REASON = {'reason': 'fraud', 'comment': 'Схоже на обман'}


class FeedReportTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.request = make_open_request(self.client_user)

    def report(self, user, request=None, data=None):
        return self.post(user, f'feed/{(request or self.request).pk}/report/', data or REASON)

    def test_master_complains_once(self):
        self.assertEqual(self.report(self.master.user).status_code, status.HTTP_201_CREATED)
        row = Report.objects.get()
        self.assertEqual((row.open_request_id, row.reporter_id), (self.request.pk, self.master.user_id))
        again = self.report(self.master.user)
        self.assertEqual(again.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(again.data['detail'], 'Ви вже поскаржилися на цю заявку.')
        # A decided complaint still counts: once means once.
        Report.objects.update(status=Report.Status.DISMISSED)
        self.assertEqual(self.report(self.master.user).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.report(self.other_master.user).status_code, status.HTTP_201_CREATED)

    def test_feed_tells_the_master_about_his_own_complaint_only(self):
        self.report(self.master.user)
        self.assertEqual([row['reported'] for row in self.get(self.master.user, 'feed/').data['results']], [True])
        self.assertEqual(
            [row['reported'] for row in self.get(self.other_master.user, 'feed/').data['results']], [False])

    def test_request_the_master_cannot_see_is_404(self):
        hidden = make_open_request(make_user(), hidden_at='2026-01-01T00:00:00Z')
        closed = make_open_request(make_user(), status='closed')
        blocker = make_user()
        ContactBlock.objects.create(blocker=blocker, blocked=self.master.user)
        other_speciality = make_open_request(make_user(), category=ServiceCategory.objects.exclude(
            slug='avtoelektryk').first().slug)
        for row in (hidden, closed, make_open_request(blocker), other_speciality):
            self.assertEqual(self.report(self.master.user, row).status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(Report.objects.exists())

    def test_who_is_not_a_published_master_gets_404(self):
        for user in (make_user(), self.client_user, make_pro(make_user(), status='draft').user):
            self.assertEqual(self.report(user).status_code, status.HTTP_404_NOT_FOUND)

    def test_anonymous_is_401(self):
        response = self.client.post(reverse('service-feed-report', args=[self.request.pk]), REASON)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_complaints_are_throttled(self):
        requests = [make_open_request(make_user()) for _ in range(2)]
        with patch.dict('rest_framework.throttling.ScopedRateThrottle.THROTTLE_RATES', {'reports': '1/hour'}):
            self.assertEqual(self.report(self.master.user, requests[0]).status_code, status.HTTP_201_CREATED)
            self.assertEqual(
                self.report(self.master.user, requests[1]).status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_moderator_is_told_without_the_text_and_a_party_is_not(self):
        moderator = make_staff()
        moderator.groups.add(Group.objects.get(name='Модератори'))
        author_moderator = self.client_user
        author_moderator.groups.add(Group.objects.get(name='Модератори'))
        self.report(self.master.user)
        notice = Notification.objects.get(user=moderator)
        self.assertNotIn('Не заводиться', notice.title + notice.text)
        self.assertFalse(Notification.objects.filter(user=author_moderator).exists())
        self.assertTrue(Report.objects.filter(against_q(self.client_user)).exists())

    def test_complaint_survives_the_leaving_author_without_his_words(self):
        self.report(self.master.user)
        anonymize_services_data(self.client_user)
        self.assertEqual(Report.objects.get().open_request.description, '')


class FeedReportAdminTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.request = make_open_request(self.client_user)
        for master in (self.master, self.other_master):
            self.post(master.user, f'feed/{self.request.pk}/report/', REASON)
        self.url = reverse('admin:reports_report_changelist')

    def act(self, user):
        self.client.force_login(user)
        return self.client.post(self.url, {
            'action': 'hide_reported_open_request', '_selected_action': [Report.objects.first().pk],
            'reason': 'Обман', 'apply': '1',
        }, follow=True)

    def test_hiding_closes_every_complaint_about_the_request(self):
        self.act(make_staff(superuser=True))
        self.request.refresh_from_db()
        self.assertIsNotNone(self.request.hidden_at)
        self.assertEqual(set(Report.objects.values_list('status', flat=True)), {'reviewed'})

    def test_hiding_from_the_list_of_requests_closes_the_complaints(self):
        self.client.force_login(make_staff(superuser=True))
        self.client.post(reverse('admin:services_openrequest_changelist'), {
            'action': 'hide_open_requests', '_selected_action': [self.request.pk], 'reason': 'Обман', 'apply': '1'})
        self.assertEqual(set(Report.objects.values_list('status', flat=True)), {'reviewed'})

    def test_needs_the_right_to_moderate_masters(self):
        staff = make_staff()
        staff.user_permissions.set(
            Permission.objects.filter(content_type__app_label='reports'))
        self.act(staff)
        self.request.refresh_from_db()
        self.assertIsNone(self.request.hidden_at)
