"""9.10: the `ids` filter of the public catalog, used by «recently viewed»."""
from datetime import timedelta

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from local_listings.models import LocalListing
from tests.factories import make_local_listing, make_staff, make_user
from users.services import block_user

URL = '/api/v1/local/listings/'


class TestCatalogIdsFilter(APITestCase):
    def setUp(self):
        self.seller = make_user()
        self.first = make_local_listing(self.seller)
        self.second = make_local_listing(self.seller)
        self.other = make_local_listing(self.seller)

    def _ids(self, value):
        response = self.client.get(URL, {'ids': value})
        self.assertEqual(response.status_code, 200)
        return {item['id'] for item in response.data['results']}

    def test_returns_only_the_asked_ads_in_any_order(self):
        expected = {self.first.pk, self.second.pk}
        self.assertEqual(self._ids(f'{self.first.pk},{self.second.pk}'), expected)
        self.assertEqual(self._ids(f'{self.second.pk},{self.first.pk}'), expected)

    def test_non_public_ads_are_not_returned_by_id(self):
        Status = LocalListing.Status
        closed = [
            make_local_listing(self.seller, status=status)
            for status in (Status.SOLD, Status.HIDDEN, Status.PENDING, Status.REJECTED, Status.BLOCKED, Status.DELETED)
        ]
        closed.append(make_local_listing(self.seller, expires_at=timezone.now() - timedelta(days=1)))
        self.assertEqual(self._ids(','.join(str(ad.pk) for ad in closed)), set())

    def test_ads_of_a_banned_seller_are_not_returned(self):
        block_user(self.seller, make_staff(superuser=True), 'spam')
        self.assertEqual(self._ids(f'{self.first.pk},{self.second.pk}'), set())

    def test_invalid_value_is_rejected(self):
        pk = self.first.pk
        for value in ('abc', f'{pk},abc', '-1', '0', '1.5', '²', f'{pk},', str(2**31), '1' * 5000):
            with self.subTest(value=value[:20]):
                response = self.client.get(URL, {'ids': value})
                self.assertEqual(response.status_code, 400)
                self.assertIn('ids', response.data)

    def test_blank_value_gives_nothing_rather_than_all_ads(self):
        self.assertEqual(self._ids(''), set())

    def test_only_the_first_twelve_ids_are_used(self):
        missing = [str(self.other.pk + n) for n in range(1, 12)]
        self.assertEqual(self._ids(','.join([*missing, str(self.first.pk), str(self.second.pk)])), {self.first.pk})

    @override_settings(C2C_ENABLED=False)
    def test_closed_section_answers_like_the_plain_list(self):
        self.assertEqual(self.client.get(URL, {'ids': str(self.first.pk)}).status_code, 404)
        self.assertEqual(self.client.get(URL).status_code, 404)
