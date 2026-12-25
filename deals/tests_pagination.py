"""9.40: the deals list is read by pages on request; without `page` it stays the plain array of older clients."""
from django.test import TestCase
from django.utils import timezone

from tests.factories import auth_client, make_local_listing, make_user

from .models import Deal

URL = '/api/v1/deals/'


class DealListPaginationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = make_user()
        buyer = make_user()
        cls.deals = [
            Deal.objects.create(listing=make_local_listing(cls.seller), seller=cls.seller, buyer=buyer)
            for _ in range(21)
        ]
        # one moment for all of them: only the second key of the ordering decides the pages
        Deal.objects.update(created_at=timezone.now())

    def _ids(self, rows):
        return [row['id'] for row in rows]

    def test_without_page_the_answer_is_the_whole_array(self):
        response = auth_client(self.seller).get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._ids(response.data), [d.pk for d in reversed(self.deals)])

    def test_pages_split_the_list_without_gaps(self):
        client = auth_client(self.seller)
        first = client.get(URL, {'page': 1})
        second = client.get(URL, {'page': 2})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data['count'], 21)
        self.assertIsNone(second.data['next'])
        self.assertEqual(self._ids(first.data['results'] + second.data['results']),
                         [d.pk for d in reversed(self.deals)])

    def test_a_stranger_pages_through_nothing(self):
        response = auth_client(make_user()).get(URL, {'page': 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['results'], [])

    def test_anonymous_is_refused(self):
        self.assertEqual(self.client.get(URL, {'page': 1}).status_code, 401)
