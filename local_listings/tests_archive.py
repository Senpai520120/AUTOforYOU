"""Task 9.12: the seller's cabinet splits own listings into the current ones and the archive."""

from datetime import timedelta
from unittest import mock

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from tests.factories import auth_client, make_local_listing, make_user

from .models import LocalListing

S = LocalListing.Status
URL = '/api/v1/local/my-listings/'
ARCHIVED = (S.SOLD, S.EXPIRED, S.DELETED)
CURRENT = (S.DRAFT, S.PENDING, S.REJECTED, S.ACTIVE, S.HIDDEN, S.BLOCKED)


class MyListingsSectionTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user()
        cls.ids = {status: make_local_listing(cls.owner, status=status).pk for status in S}
        cls.foreign_sold = make_local_listing(make_user(), status=S.SOLD)

    def _ids(self, section, user=None):
        response = auth_client(user or self.owner).get(URL, {'section': section} if section else {})
        self.assertEqual(response.status_code, 200)
        return sorted(row['id'] for row in response.json()['results'])

    def _expected(self, statuses):
        return sorted(self.ids[status] for status in statuses)

    def test_archive_has_only_own_sold_expired_and_deleted(self):
        self.assertEqual(self._ids('archive'), self._expected(ARCHIVED))

    def test_current_has_the_other_statuses(self):
        self.assertEqual(self._ids('current'), self._expected(CURRENT))

    def test_without_a_section_only_deleted_are_left_out(self):
        self.assertEqual(self._ids(None), self._expected([s for s in S if s != S.DELETED]))

    def test_another_seller_sees_only_their_own_archive(self):
        self.assertEqual(self._ids('archive', self.foreign_sold.owner), [self.foreign_sold.pk])

    def test_unknown_section_is_refused(self):
        response = auth_client(self.owner).get(URL, {'section': 'all'})
        self.assertEqual(response.status_code, 400)

    def test_guest_gets_401(self):
        self.assertEqual(APIClient().get(URL, {'section': 'archive'}).status_code, 401)

    def test_filter_is_applied_before_pagination(self):
        response = auth_client(self.owner).get(URL, {'section': 'archive'})
        self.assertEqual(response.json()['count'], 3)


class ArchiveQueryCountTests(APITestCase):
    def _queries(self, owner):
        client = auth_client(owner)
        with CaptureQueriesContext(connection) as context:
            response = client.get(URL, {'section': 'archive'})
        self.assertEqual(response.status_code, 200)
        return len(context)

    def test_number_of_queries_does_not_grow_with_listings(self):
        one, many = make_user(), make_user()
        sold_at = timezone.now() - timedelta(days=1)
        make_local_listing(one, status=S.SOLD, sold_at=sold_at)
        for _ in range(5):
            make_local_listing(many, status=S.SOLD, sold_at=sold_at)
        self.assertEqual(self._queries(many), self._queries(one))


class ArchiveActionsTests(APITestCase):
    """The archive adds no actions: what was refused for these statuses stays refused."""

    def test_deleted_listing_cannot_be_renewed(self):
        owner = make_user()
        listing = make_local_listing(owner, status=S.DELETED, expires_at=timezone.now() - timedelta(days=1))
        response = auth_client(owner).post(f'/api/v1/local/listings/{listing.pk}/renew/', {})
        self.assertEqual(response.status_code, 404)

    def test_renewing_another_sellers_expired_listing_is_refused(self):
        listing = make_local_listing(make_user(), status=S.EXPIRED, expires_at=timezone.now() - timedelta(days=1))
        response = auth_client(make_user()).post(f'/api/v1/local/listings/{listing.pk}/renew/', {})
        self.assertEqual(response.status_code, 404)

    def test_expired_listing_in_the_archive_can_be_renewed_and_a_sold_one_cannot(self):
        owner = make_user()
        expired = make_local_listing(owner, status=S.EXPIRED, expires_at=timezone.now() - timedelta(days=1))
        sold = make_local_listing(owner, status=S.SOLD)
        rows = auth_client(owner).get(URL, {'section': 'archive'}).json()['results']
        self.assertEqual({row['id']: row['can_renew'] for row in rows}, {expired.pk: True, sold.pk: False})


class RenewFromArchiveRulesTests(APITestCase):
    """An expired ad left the catalog, so its return obeys the rules of publication."""

    VIN = '1FADP3F20JL000001'

    def setUp(self):
        self.owner = make_user()

    def _expired(self, **kwargs):
        return make_local_listing(self.owner, status=S.EXPIRED, expires_at=timezone.now() - timedelta(days=1), **kwargs)

    def _renew(self, listing, user=None):
        response = auth_client(user or self.owner).post(f'/api/v1/local/listings/{listing.pk}/renew/', {})
        listing.refresh_from_db()
        return response

    def test_guest_gets_401(self):
        listing = self._expired()
        self.assertEqual(APIClient().post(f'/api/v1/local/listings/{listing.pk}/renew/', {}).status_code, 401)

    def test_vin_of_another_active_ad_sends_it_to_moderation(self):
        make_local_listing(make_user(), status=S.ACTIVE, vin=self.VIN)
        listing = self._expired(vin=self.VIN)
        with mock.patch('local_listings.services.notify_pending') as notify:
            response = self._renew(listing)
        self.assertEqual((response.status_code, response.json()['status'], listing.status), (200, 'pending', S.PENDING))
        notify.assert_called_once()

    def test_vin_of_a_sold_ad_does_not_matter(self):
        make_local_listing(make_user(), status=S.SOLD, vin=self.VIN)
        listing = self._expired(vin=self.VIN)
        self.assertEqual((self._renew(listing).status_code, listing.status), (200, S.ACTIVE))

    @override_settings(LOCAL_LISTING_MAX_ACTIVE=1)
    def test_full_limit_of_active_ads_refuses_the_renewal(self):
        make_local_listing(self.owner, status=S.PENDING)
        listing = self._expired()
        response = self._renew(listing)
        self.assertEqual((response.status_code, listing.status, listing.free_renewals_used), (400, S.EXPIRED, 0))
        self.assertIn('ліміт активних оголошень (1)', response.json()['detail'])

    @override_settings(LOCAL_LISTING_MAX_ACTIVE=1)
    def test_active_ad_is_renewed_with_a_full_limit(self):
        listing = make_local_listing(self.owner, status=S.ACTIVE, expires_at=timezone.now() + timedelta(days=1))
        self.assertEqual(self._renew(listing).status_code, 200)
