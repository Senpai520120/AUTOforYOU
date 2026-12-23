"""9.4: the moderation queue - order, filters, the summary line."""
from datetime import timedelta

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from local_listings.models import LocalListing
from tests.factories import make_dealer, make_local_listing, make_moderator, make_user

_QUEUE = 'admin:local_listings_pendinglocallistingproxy_changelist'
Status = LocalListing.Status


def _waiting(listing, days):
    LocalListing.objects.filter(pk=listing.pk).update(pending_since=timezone.now() - timedelta(days=days))


class PendingSinceTests(TestCase):
    def setUp(self):
        self.listing = make_local_listing(make_user(), status=Status.ACTIVE)

    def _to(self, status):
        self.listing.status = status
        self.listing.save(update_fields=['status'])
        return LocalListing.objects.get(pk=self.listing.pk).pending_since

    def test_set_when_the_ad_enters_the_queue(self):
        self.assertIsNone(self.listing.pending_since)
        self.assertIsNotNone(self._to(Status.PENDING))

    def test_kept_while_the_ad_stays_in_the_queue(self):
        self._to(Status.PENDING)
        _waiting(self.listing, 5)
        self.listing = LocalListing.objects.get(pk=self.listing.pk)
        self.assertLess(self._to(Status.PENDING), timezone.now() - timedelta(days=4))

    def test_kept_when_the_same_object_is_saved_again(self):
        first = self._to(Status.PENDING)
        self.assertEqual(self._to(Status.PENDING), first)

    def test_restarted_when_the_ad_enters_again(self):
        self._to(Status.PENDING)
        self._to(Status.HIDDEN)
        _waiting(self.listing, 5)
        self.listing = LocalListing.objects.get(pk=self.listing.pk)
        self.assertGreater(self._to(Status.PENDING), timezone.now() - timedelta(hours=1))


class QueueAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.moderator = make_moderator()
        cls.fresh = make_local_listing(make_user(), status=Status.PENDING)
        cls.old = make_local_listing(make_user(), status=Status.PENDING)
        _waiting(cls.old, 4)

    def setUp(self):
        self.client.force_login(self.moderator)

    def _ids(self, **params):
        response = self.client.get(reverse(_QUEUE), params)
        return [obj.pk for obj in response.context['cl'].result_list]

    def test_longest_waiting_first(self):
        middle = make_local_listing(make_user(), status=Status.PENDING)
        _waiting(middle, 2)
        self.assertEqual(self._ids(), [self.old.pk, middle.pk, self.fresh.pk])

    def test_paid_top_goes_first(self):
        LocalListing.objects.filter(pk=self.fresh.pk).update(promoted_until=timezone.now() + timedelta(days=1))
        self.assertEqual(self._ids(), [self.fresh.pk, self.old.pk])

    def test_ended_top_gives_no_priority(self):
        LocalListing.objects.filter(pk=self.fresh.pk).update(promoted_until=timezone.now() - timedelta(days=1))
        self.assertEqual(self._ids(), [self.old.pk, self.fresh.pk])

    def test_summary_counts_the_whole_queue_even_when_filtered(self):
        make_local_listing(make_user(), status=Status.ACTIVE)
        response = self.client.get(reverse(_QUEUE), {'fuel_type': 'diesel'})
        self.assertContains(response, 'Чекають на перевірку: 2. Найдовше чекає: 4 дн. 0 год.', count=1)

    def test_summary_of_an_empty_queue(self):
        LocalListing.objects.update(status=Status.ACTIVE)
        response = self.client.get(reverse(_QUEUE))
        self.assertEqual(response.context['queue_summary'], 'Чекають на перевірку: 0.')

    def test_waiting_filter(self):
        self.assertEqual(self._ids(waiting='3'), [self.old.pk])

    def test_seller_type_filter(self):
        dealer_ad = make_local_listing(make_dealer(), status=Status.PENDING, seller_type='dealer')
        self.assertContains(self.client.get(reverse(_QUEUE)), '?seller_type__exact=dealer', count=1)
        self.assertEqual(self._ids(seller_type__exact='dealer'), [dealer_ad.pk])

    def test_account_age_filter(self):
        veteran = make_local_listing(make_user(), status=Status.PENDING)
        for listing, days in ((self.old, 10), (veteran, 40)):
            owner = listing.owner
            type(owner).objects.filter(pk=owner.pk).update(created_at=timezone.now() - timedelta(days=days))
        self.assertEqual(self._ids(account_age='month'), [self.old.pk])
        self.assertEqual(self._ids(account_age='new'), [self.fresh.pk])
        self.assertEqual(self._ids(account_age='old'), [veteran.pk])

    def test_queries_do_not_grow_with_rows(self):
        self.client.get(reverse(_QUEUE))
        with CaptureQueriesContext(connection) as before:
            self.client.get(reverse(_QUEUE))
        for _ in range(3):
            make_local_listing(make_user(), status=Status.PENDING)
        with self.assertNumQueries(len(before)):
            self.client.get(reverse(_QUEUE))
