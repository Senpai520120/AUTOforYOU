"""9.40: «Мої скарги» - the author's own complaints and how they were checked."""
from django.contrib import admin
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from local_listings.models import BlockedSource, LocalListing
from local_listings.services import approve_listing, block_listing, reject_listing, unblock_listing
from messaging.models import Conversation
from services.models import FeedStatus, ProReview, ServiceRequest
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_local_listing,
    make_moderator,
    make_open_request,
    make_pro,
    make_user,
)

from .models import Report
from .services import close_open_request_reports, close_report, warn_user

URL = reverse('report-mine')


@override_settings(C2C_ENABLED=True, C2C_PUBLIC_POSTING_ENABLED=True)
class MyReportsTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = make_user()
        cls.seller = make_user(first_name='Таємний')
        cls.moderator = make_moderator()
        cls.listing = make_local_listing(cls.seller)

    def complain(self, **target):
        target = target or {'listing': self.listing}
        return Report.objects.create(reporter=self.author, reason='fraud', comment='мій коментар', **target)

    def rows(self, user=None):
        response = auth_client(user or self.author).get(URL)
        self.assertEqual(response.status_code, 200)
        return response.json()['results']

    def test_anonymous_gets_401(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)

    def test_only_own_complaints_are_listed(self):
        report = self.complain()
        self.assertEqual([row['id'] for row in self.rows()], [report.pk])
        self.assertEqual(self.rows(self.seller), [])
        self.assertEqual(self.rows(self.moderator), [])

    def test_row_has_nothing_about_moderator_measure_or_reported_person(self):
        self.complain(reported_user=self.seller, from_seller_page=True)
        warn_user(self.seller, self.moderator, 'внутрішня примітка')
        row = self.rows()[0]
        self.assertEqual(set(row), {'id', 'reason', 'reason_label', 'created_at', 'state', 'target'})
        self.assertEqual(row['reason_label'], 'Шахрайство')
        self.assertEqual(row['state'], 'helped')
        self.assertEqual(
            row['target'], {'kind': 'user', 'available': True, 'title': '', 'url': f'/sellers/{self.seller.pk}'})

    def test_complaint_from_a_dialogue_does_not_reveal_the_seller_page(self):
        self.complain(reported_user=self.seller, conversation=Conversation.objects.create(initiator=self.author))
        [row] = self.rows()
        self.assertEqual((row['target']['kind'], row['target']['url']), ('user', ''))

    def test_person_without_a_public_page_has_no_link(self):
        self.complain(reported_user=make_user())
        self.assertEqual(self.rows()[0]['target']['url'], '')

    def test_states(self):
        report = self.complain()
        self.assertEqual(self.rows()[0]['state'], 'new')
        close_report(report, self.moderator, Report.Status.DISMISSED, decision=Report.Decision.REJECTED)
        self.assertEqual(self.rows()[0]['state'], 'no_violation')
        Report.objects.filter(pk=report.pk).update(status=Report.Status.REVIEWED, decision='', action_taken=None)
        self.assertEqual(self.rows()[0]['state'], 'checked')

    def test_status_changed_by_hand_wins_over_the_old_outcome(self):
        report = self.complain()
        for status, state in ((Report.Status.DISMISSED, 'no_violation'), (Report.Status.NEW, 'new')):
            Report.objects.filter(pk=report.pk).update(status=status, action_taken=True)
            self.assertEqual(self.rows()[0]['state'], state)

    def test_an_answer_typed_in_the_admin_drops_the_old_outcome(self):
        report = self.complain()
        close_report(report, self.moderator, Report.Status.REVIEWED, action_taken=True)
        report.status = Report.Status.REVIEWED
        form = type('Form', (), {'changed_data': ['decision']})()
        admin.site._registry[Report].save_model(None, report, form, True)
        self.assertEqual(self.rows()[0]['state'], 'checked')

    def test_approval_and_lifting_a_ban_block_are_not_a_refusal(self):
        pending = make_local_listing(self.seller, status=LocalListing.Status.PENDING)
        self.complain(listing=pending)
        approve_listing(pending, self.moderator)
        self.assertEqual(self.rows()[0]['state'], 'checked')
        blocked = make_local_listing(self.seller)
        block_listing(blocked, self.moderator, 'бан', BlockedSource.USER_BAN)
        self.complain(listing=blocked)
        unblock_listing(blocked, self.moderator)
        self.assertEqual(self.rows()[0]['state'], 'checked')

    def test_rejected_ad_is_helped_and_shown_without_content(self):
        pending = make_local_listing(self.seller, status=LocalListing.Status.PENDING)
        self.complain(listing=pending)
        reject_listing(pending, self.moderator, 'причина')
        row = self.rows()[0]
        self.assertEqual(row['state'], 'helped')
        self.assertEqual(row['target'], {'kind': 'listing', 'available': False, 'title': '', 'url': ''})

    def test_public_ad_is_named_and_linked(self):
        self.complain()
        ad = self.listing
        self.assertEqual(self.rows()[0]['target'], {
            'kind': 'listing', 'available': True, 'title': f'{ad.make} {ad.model} {ad.year}', 'url': f'/local/{ad.pk}',
        })

    def test_hidden_review_is_unavailable(self):
        master = make_pro()
        request = ServiceRequest.objects.create(
            author=self.seller, master=master, category=master.services.first().category, description='опис', contact_phone='+380501234567', status='done',
            consent_at=timezone.now())
        review = ProReview.objects.create(request=request, quality=5, politeness=5, punctuality=5)
        self.complain(pro_review=review)
        self.assertEqual(self.rows()[0]['target']['url'], f'/services/pro/{master.pk}')
        ProReview.objects.filter(pk=review.pk).update(is_published=False)
        self.assertEqual(
            self.rows()[0]['target'], {'kind': 'review', 'available': False, 'title': '', 'url': ''})

    def test_closed_request_is_unavailable(self):
        open_request = make_open_request(self.seller)
        self.complain(open_request=open_request)
        self.assertTrue(self.rows()[0]['target']['available'])
        type(open_request).objects.filter(pk=open_request.pk).update(status=FeedStatus.CLOSED)
        self.assertEqual(
            self.rows()[0]['target'], {'kind': 'request', 'available': False, 'title': '', 'url': ''})
        close_open_request_reports(open_request.pk, self.moderator)
        self.assertEqual(self.rows()[0]['state'], 'helped')

    def test_pages_and_constant_queries(self):
        client = auth_client(self.author)
        self.complain()
        self.complain(reported_user=self.seller)
        with CaptureQueriesContext(connection) as few:
            client.get(URL)
        for _ in range(21):
            self.complain(listing=make_local_listing(make_user()))
            Report.objects.filter(reporter=self.author, status='new').update(status='reviewed')
        self.complain()
        self.complain(reported_user=self.seller)
        with CaptureQueriesContext(connection) as many:
            body = client.get(URL).json()
        self.assertEqual(len(many), len(few))
        self.assertEqual(body['count'], 25)
        self.assertEqual(len(body['results']), 20)


@override_settings(C2C_ENABLED=True, C2C_PUBLIC_POSTING_ENABLED=True)
class WantedReasonTests(CleanCacheTestCase):
    """9.28: «Підозра на розшук або заставу» is a reason about an ad only."""

    def test_accepted_for_an_ad(self):
        listing = make_local_listing(make_user())
        response = auth_client(make_user()).post(
            reverse('report-create'), {'listing': listing.pk, 'reason': 'wanted_or_pledge'}, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            Report.objects.get().get_reason_display(), 'Підозра на розшук або заставу')

    def test_refused_for_a_request_of_the_feed(self):
        master = make_pro()
        open_request = make_open_request(make_user())
        response = auth_client(master.user).post(
            reverse('service-feed-report', kwargs={'pk': open_request.pk}), {'reason': 'wanted_or_pledge'},
            format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('reason', response.json())
