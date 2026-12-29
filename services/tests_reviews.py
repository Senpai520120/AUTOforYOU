"""Reviews and bookings: what a master must not be able to hide or inflate."""
from datetime import timedelta
from unittest.mock import patch

from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from messaging.models import ContactBlock
from notifications.models import Notification
from services import workflow
from services.account import anonymize_services_data, export_services_data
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
        self.assertEqual(self.review_code(), status.HTTP_400_BAD_REQUEST)
        ServiceRequest.objects.filter(pk=self.request.pk).update(accepted_at=timezone.now() - timedelta(days=1))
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


class BlockedPairTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.master, self.client_user = make_pro(), make_user()

    def request(self, state=RequestStatus.NEW, **extra):
        return make_request(self.client_user, self.master, state, contact_phone='+380671112233', **extra)

    def shown(self):
        rows = auth_client(self.master.user).get(reverse('service-requests-incoming')).json()['results']
        return [(row['status'], row['contact_phone']) for row in rows]

    def answer(self, request, state):
        return auth_client(self.master.user).post(
            reverse('service-request-status', args=[request.pk]), {'status': state}, format='json').status_code

    def test_a_block_of_either_side_hides_the_phone_and_refuses_acceptance(self):
        request = self.request()
        for blocker, blocked in ((self.client_user, self.master.user), (self.master.user, self.client_user)):
            with self.subTest(by_client=blocker == self.client_user):
                block = ContactBlock.objects.create(blocker=blocker, blocked=blocked)
                self.assertEqual(self.shown(), [('new', '')])
                self.assertEqual(self.answer(request, 'accepted'), status.HTTP_400_BAD_REQUEST)
                block.delete()
        self.assertEqual(self.shown(), [('new', '+380671112233')])
        self.assertEqual(self.answer(request, 'accepted'), status.HTTP_200_OK)

    def test_a_block_between_others_changes_nothing(self):
        ContactBlock.objects.create(blocker=self.client_user, blocked=make_user())
        ContactBlock.objects.create(blocker=make_user(), blocked=self.master.user)
        self.request()
        self.assertEqual(self.shown(), [('new', '+380671112233')])

    def test_a_block_ends_an_accepted_job_like_a_booking(self):
        for by_client, expected in ((True, 'cancelled'), (False, 'declined')):
            with self.subTest(by_client=by_client):
                ContactBlock.objects.all().delete()
                request = self.request(RequestStatus.ACCEPTED, accepted_at=timezone.now())
                done = self.request(RequestStatus.DONE)
                pair = (self.client_user, self.master.user)
                blocker, blocked = pair if by_client else pair[::-1]
                ContactBlock.objects.create(blocker=blocker, blocked=blocked)
                request.refresh_from_db()
                done.refresh_from_db()
                self.assertEqual((request.status, done.status), (expected, 'done'))

    def test_the_export_hides_the_words_of_a_feed_request_that_did_not_happen(self):
        words = dict(description='Секрет клієнта', car_make='BMW', car_year=2020)
        self.request(RequestStatus.CANCELLED, from_feed=True, **words)
        self.request(RequestStatus.DONE, from_feed=True, **words)
        self.request(RequestStatus.DECLINED, **words)
        rows = export_services_data(self.master.user)['service_requests_received']
        self.assertEqual(
            [(row['description'], row['car_make'], row['car_year']) for row in rows],
            [('', '', None), ('Секрет клієнта', 'BMW', 2020), ('Секрет клієнта', 'BMW', 2020)])
