"""9.70, no limit of offers: the client's sorted list, the collected notice and the choice among hundreds."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework import status
from rest_framework.test import APIClient

from notifications.models import Notification, NotificationPreference
from services.models import OpenRequest, ProProfile, RequestOffer
from services.tasks import maintain_open_requests
from tests.factories import auth_client, make_offer, make_open_request, make_pro, make_user

from .tests_feed import ANSWER, API, CHOICE, FeedTestCase, types_of


class OfferListTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.request = make_open_request(self.client_user)
        self.path = f'open-requests/{self.request.pk}/offers/'

    def offer(self, *, price='800', **profile):
        return make_offer(self.request, make_pro(**profile), price_uah=price)

    def ids(self, query=''):
        response = self.get(self.client_user, self.path + query)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return [row['id'] for row in response.data['results']]

    def test_recommended_is_verified_then_weighted_rating_then_jobs_then_earlier(self):
        single_five = self.offer(rating_avg='5.00', rating_count=1)
        forty_good = self.offer(rating_avg='4.90', rating_count=40)
        verified = self.offer(is_verified=True)
        no_reviews = self.offer()
        no_reviews_worked = self.offer(jobs_done_count=3)
        no_reviews_later = self.offer()
        expected = [verified, forty_good, single_five, no_reviews_worked, no_reviews, no_reviews_later]
        self.assertEqual(self.ids(), [offer.pk for offer in expected])
        self.assertEqual(self.ids('?sort=recommended'), self.ids())

    def test_rating_price_and_newest(self):
        dear = self.offer(price='900', is_verified=True)
        rated = self.offer(price='800', rating_avg='4.90', rating_count=40)
        cheap = self.offer(price='700')
        self.assertEqual(self.ids('?sort=rating'), [rated.pk, dear.pk, cheap.pk])
        self.assertEqual(self.ids('?sort=price'), [cheap.pk, rated.pk, dear.pk])
        self.assertEqual(self.ids('?sort=newest'), [cheap.pk, rated.pk, dear.pk])

    def test_unknown_sort_is_refused(self):
        response = self.get(self.client_user, self.path + '?sort=cheapest')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_pages_hold_every_offer_once(self):
        offers = [self.offer() for _ in range(23)]
        first = self.get(self.client_user, self.path).data
        second = self.get(self.client_user, self.path + '?page=2').data
        self.assertEqual((first['count'], len(first['results']), second['next']), (23, 20, None))
        self.assertEqual([row['id'] for row in first['results'] + second['results']], [o.pk for o in offers])

    def test_queries_do_not_grow_with_the_offers(self):
        client = auth_client(self.client_user)

        def queries():
            with CaptureQueriesContext(connection) as captured:
                response = client.get(API + self.path)
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            return len(captured)

        self.offer()
        one = queries()
        for _ in range(30):
            self.offer()
        with self.assertNumQueries(one):
            client.get(API + self.path)

    def test_only_the_author_reads_the_list(self):
        self.assertEqual(APIClient().get(API + self.path).status_code, status.HTTP_401_UNAUTHORIZED)
        response = self.get(make_user(), self.path + '?sort=cheapest')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class CollectedNoticeTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.request = make_open_request(self.client_user)

    def answer(self, profile=None):
        profile = profile or make_pro()
        response = self.post(profile.user, f'feed/{self.request.pk}/offers/', ANSWER)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return response.data['id']

    def run_upkeep(self):
        with self.captureOnCommitCallbacks(execute=True):
            maintain_open_requests()

    def an_hour_passes(self):
        """The last notice and everything before it move 61 minutes back."""
        shift = timedelta(minutes=61)
        row = OpenRequest.objects.get(pk=self.request.pk)
        OpenRequest.objects.filter(pk=row.pk).update(offers_notified_at=row.offers_notified_at - shift)
        for offer in RequestOffer.objects.all():
            RequestOffer.objects.filter(pk=offer.pk).update(created_at=offer.created_at - shift)

    def notices(self):
        return list(Notification.objects.filter(user=self.client_user).order_by('pk').values_list('text', flat=True))

    def test_the_first_offer_is_told_at_once_and_the_rest_in_one_notice_an_hour_later(self):
        for _ in range(4):
            self.answer()
        self.run_upkeep()
        self.assertEqual(len(self.notices()), 1)
        self.an_hour_passes()
        self.run_upkeep()
        self.run_upkeep()
        self.assertEqual(types_of(self.client_user), ['open_request_offer'] * 2)
        self.assertEqual(self.notices()[-1], 'Послуга: Автоелектрик. Нових відгуків: 3.')

    def test_the_next_notice_counts_only_what_came_after_the_last(self):
        self.answer()
        self.answer()
        self.an_hour_passes()
        self.run_upkeep()
        self.answer()
        self.run_upkeep()  # less than an hour after the notice
        self.assertEqual(len(self.notices()), 2)
        self.an_hour_passes()
        self.run_upkeep()
        self.assertEqual(self.notices()[-1], 'Послуга: Автоелектрик. Нових відгуків: 1.')

    def test_answering_again_does_not_ring_again(self):
        master = make_pro()
        first = self.answer(master)
        self.an_hour_passes()
        self.post(master.user, f'offers/{first}/withdraw/')
        self.answer(master)
        self.run_upkeep()
        self.assertEqual(len(self.notices()), 1)

    def test_withdrawn_and_invisible_offers_are_not_counted(self):
        self.answer()
        gone = make_pro()
        self.post(gone.user, f'offers/{self.answer(gone)}/withdraw/')
        hidden = make_pro()
        self.answer(hidden)
        ProProfile.objects.filter(pk=hidden.pk).update(status='blocked')
        self.an_hour_passes()
        self.run_upkeep()
        self.assertEqual(len(self.notices()), 1)

    def test_a_switched_off_group_gets_neither_site_nor_telegram(self):
        NotificationPreference.objects.create(user=self.client_user, muted=['requests:site', 'requests:telegram'])
        self.answer()
        self.answer()
        self.an_hour_passes()
        self.run_upkeep()
        self.assertEqual(self.notices(), [])

    def test_telegram_is_told_once_without_names_or_texts(self):
        with patch('integrations.tasks.send_notification.delay') as telegram:
            self.answer()
            self.answer()
            self.an_hour_passes()
            self.run_upkeep()
            self.run_upkeep()
        self.assertEqual(telegram.call_count, 2)
        self.assertNotIn(ANSWER['text'], telegram.call_args.args[1])
        self.assertNotIn('Майстер', telegram.call_args.args[1])


class ChooseAmongManyTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.request = make_open_request(self.client_user)
        self.chosen = make_offer(self.request, self.master)
        self.path = f'open-requests/{self.request.pk}/offers/{self.chosen.pk}/choose/'

    def choose_queries(self):
        client = auth_client(self.client_user)
        with CaptureQueriesContext(connection) as captured, self.captureOnCommitCallbacks(execute=True):
            response = client.post(API + self.path, CHOICE, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return len(captured)

    def test_every_other_master_is_told_in_a_constant_number_of_queries(self):
        losers = [make_offer(self.request).master.user_id for _ in range(40)]
        quiet, leaving = losers[:2]
        NotificationPreference.objects.create(user_id=quiet, muted=['requests:site'])
        get_user_model().objects.filter(pk=leaving).update(is_active=False)
        many = self.choose_queries()
        self.assertEqual(RequestOffer.objects.filter(status='not_chosen').count(), 40)
        told = set(Notification.objects.filter(type='open_request_ended').values_list('user_id', flat=True))
        self.assertEqual(told, set(losers) - {quiet, leaving})
        self.assertLess(many, 40)
