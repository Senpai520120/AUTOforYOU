"""ROADMAP 9.14: tabs of «Мої оголошення» with counters, computed on the server for the owner only."""
from rest_framework.test import APIClient

from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_local_listing, make_user

from .models import LocalListing

S = LocalListing.Status
URL = '/api/v1/local/my-listings/'
# How many own ads of each status: different numbers, so a status counted in the wrong tab shows.
OWN = {S.ACTIVE: 1, S.PENDING: 2, S.REJECTED: 3, S.BLOCKED: 4, S.DRAFT: 5, S.HIDDEN: 6, S.SOLD: 7, S.EXPIRED: 8,
       S.DELETED: 9}
TABS = {
    'current': (S.ACTIVE, S.PENDING, S.REJECTED, S.BLOCKED, S.DRAFT, S.HIDDEN),
    'active': (S.ACTIVE,),
    'pending': (S.PENDING,),
    'rejected': (S.REJECTED, S.BLOCKED),
    'draft': (S.DRAFT,),
    'hidden': (S.HIDDEN,),
    'archive': (S.SOLD, S.EXPIRED, S.DELETED),
}


class MyListingsTabTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user()
        for status, number in OWN.items():
            for _ in range(number):
                make_local_listing(cls.owner, status=status)
        make_local_listing(make_user(), status=S.ACTIVE)

    def _get(self, user=None, **params):
        response = auth_client(user or self.owner).get(URL, params)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_each_tab_has_its_statuses_and_its_count(self):
        for tab, statuses in TABS.items():
            with self.subTest(tab=tab):
                data = self._get(section=tab)
                self.assertEqual(data['count'], sum(OWN[s] for s in statuses))
                self.assertLessEqual({row['status'] for row in data['results']}, {str(s) for s in statuses})

    def test_counts_are_the_same_on_every_tab_and_without_one(self):
        expected = {tab: sum(OWN[s] for s in statuses) for tab, statuses in TABS.items()}
        for params in ({}, {'section': 'pending'}):
            with self.subTest(params=params):
                self.assertEqual(self._get(**params)['counts'], expected)

    def test_next_page_stays_in_the_tab(self):
        for _ in range(16):  # 4 blocked + 3 rejected + 16 = 23, over one page of 20
            make_local_listing(self.owner, status=S.REJECTED)
        first = self._get(section='rejected')
        self.assertIn('section=rejected', first['next'])
        second = self._get(section='rejected', page=2)
        self.assertEqual(len(second['results']), 3)
        self.assertLessEqual({row['status'] for row in second['results']}, {'rejected', 'blocked'})

    def test_a_stranger_counts_only_their_own(self):
        other = make_user()
        make_local_listing(other, status=S.DRAFT)
        data = self._get(other)
        self.assertEqual(data['counts'], {**{tab: 0 for tab in TABS}, 'current': 1, 'draft': 1})
        self.assertEqual(data['count'], 1)

    def test_guest_gets_401(self):
        self.assertEqual(APIClient().get(URL, {'section': 'pending'}).status_code, 401)
