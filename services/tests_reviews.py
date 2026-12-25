"""Reviews and bookings: what a master must not be able to hide or inflate."""
from datetime import timedelta
from unittest.mock import patch

from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from notifications.models import Notification
from services import workflow
from services.account import anonymize_services_data
from services.models import (
    Booking,
    BookingStatus,
    ClientOutcome,
    ProProfile,
    ProReview,
    RequestStatus,
    ServiceCategory,
    ServiceRequest,
)
from services.tasks import maintain_open_requests
from services.tests_booking import BookingTestCase, make_slot, opened_phone
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_pro, make_user

SCORES = {'quality': 5, 'politeness': 5, 'punctuality': 5}


def make_request(author, master, state=RequestStatus.NEW, **extra):
    return ServiceRequest.objects.create(
        author=author, master=master, category=ServiceCategory.objects.first(), status=state,
        consent_at=timezone.now(), **extra)


def review(request, points):
    return ProReview.objects.create(request=request, quality=points, politeness=points, punctuality=points)


class RatingTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.master = make_pro()

    def rating(self):
        self.master.refresh_from_db()
        return str(self.master.rating_avg), self.master.rating_count

    def test_one_author_counts_once_with_his_latest_published_review(self):
        fan, other = make_user(), make_user()
        review(make_request(fan, self.master, RequestStatus.DONE), 5)
        latest = review(make_request(fan, self.master, RequestStatus.DONE), 2)
        review(make_request(other, self.master, RequestStatus.DONE), 4)
        self.assertEqual(self.rating(), ('3.00', 2))
        latest.is_published = False
        latest.save()
        self.assertEqual(self.rating(), ('4.50', 2))

    def test_one_five_does_not_beat_many_good_reviews_in_the_catalogue(self):
        ProProfile.objects.filter(pk=self.master.pk).update(rating_avg='5.00', rating_count=1)
        solid = make_pro(display_name='Досвідчений')
        ProProfile.objects.filter(pk=solid.pk).update(rating_avg='4.90', rating_count=50)
        rows = self.client.get(reverse('service-pros')).json()['results']
        self.assertEqual([row['id'] for row in rows], [solid.pk, self.master.pk])


class ReviewAfterDeclineTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.master, self.author = make_pro(), make_user()
        self.request = make_request(self.author, self.master)
        ServiceRequest.objects.filter(pk=self.request.pk).update(desired_date=timezone.localdate())

    def master_sets(self, state):
        response = auth_client(self.master.user).post(
            reverse('service-request-status', args=[self.request.pk]), {'status': state}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def review_code(self):
        return auth_client(self.author).post(
            reverse('service-request-review', args=[self.request.pk]), SCORES, format='json').status_code

    def listed(self):
        return auth_client(self.author).get(reverse('service-requests')).json()['results'][0]['can_review']

    def test_declining_an_accepted_job_does_not_stop_the_review(self):
        self.master_sets('accepted')
        self.master_sets('declined')
        self.assertTrue(self.listed())
        self.assertEqual(self.review_code(), status.HTTP_201_CREATED)

    def test_a_job_reported_as_not_done_can_be_reviewed(self):
        self.master_sets('accepted')
        workflow.set_client_outcome(self.request.pk, ClientOutcome.NOT_DONE)
        self.assertEqual(self.review_code(), status.HTTP_201_CREATED)

    def test_a_job_without_a_date_is_reviewed_a_day_after_it_was_accepted(self):
        ServiceRequest.objects.filter(pk=self.request.pk).update(desired_date=None)
        self.master_sets('accepted')
        workflow.set_client_outcome(self.request.pk, ClientOutcome.NOT_DONE)
        self.assertEqual(self.review_code(), status.HTTP_400_BAD_REQUEST)
        ServiceRequest.objects.filter(pk=self.request.pk).update(accepted_at=timezone.now() - timedelta(days=1))
        self.assertEqual(self.review_code(), status.HTTP_201_CREATED)

    def test_a_job_never_accepted_cannot_be_reviewed(self):
        self.master_sets('declined')
        self.assertFalse(self.listed())
        self.assertEqual(self.review_code(), status.HTTP_400_BAD_REQUEST)

    def test_no_review_before_the_day_of_the_job(self):
        ServiceRequest.objects.filter(pk=self.request.pk).update(
            desired_date=timezone.localdate() + timedelta(days=2))
        self.master_sets('accepted')
        self.master_sets('declined')
        self.assertEqual(self.review_code(), status.HTTP_400_BAD_REQUEST)

    def test_author_hears_of_the_first_reply_only(self):
        answered = review(self.request, 4)
        url = reverse('service-review-reply', args=[answered.pk])
        for text in ('Дякую', 'Дякую за відгук'):
            response = auth_client(self.master.user).post(url, {'reply': text}, format='json')
            self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            list(Notification.objects.filter(user=self.author).values_list('title', flat=True)),
            ['Майстер відповів на ваш відгук'])

    def test_deleted_master_declines_and_deleted_client_cancels(self):
        other = make_request(make_user(), make_pro(self.author, display_name='Сам майстер'))
        anonymize_services_data(self.author)
        self.request.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((self.request.status, other.status), (RequestStatus.CANCELLED, RequestStatus.DECLINED))


class EndedBookingTests(BookingTestCase):
    def booked(self, **slot):
        row = self.book(make_slot(self.master, **slot))
        self.assertEqual(row.status_code, status.HTTP_201_CREATED)
        return Booking.objects.get(pk=row.data['id'])

    def test_moderator_taking_a_master_off_ends_future_bookings(self):
        for operation in (workflow.block_profile, workflow.reject_profile):
            with self.subTest(operation.__name__):
                ProProfile.objects.filter(pk=self.master.pk).update(status='published')
                self.client_user = opened_phone(make_user(), self.master)
                row = self.booked(days=1 if operation is workflow.block_profile else 2)
                operation(ProProfile.objects.get(pk=self.master.pk), 'Порушення')
                row.refresh_from_db()
                self.assertEqual(row.status, BookingStatus.DECLINED)
                self.assertIn('booking_declined', self.notices(self.client_user))

    def test_unanswered_proposal_expires_and_the_client_is_told(self):
        row = self.booked()
        maintain_open_requests()
        row.refresh_from_db()
        self.assertEqual(row.status, BookingStatus.PROPOSED)
        with patch('django.utils.timezone.now', return_value=row.slot.starts_at + timedelta(minutes=1)):
            maintain_open_requests()
        row.refresh_from_db()
        self.assertEqual(row.status, BookingStatus.EXPIRED)
        self.assertEqual(
            list(Notification.objects.filter(user=self.client_user).values_list('title', flat=True)),
            ['Запис скасовано'])
