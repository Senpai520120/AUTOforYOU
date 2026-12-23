"""8.3: drive, colour, customs and accident answers, mileage bound, publication date, new filters and sorting."""
from datetime import timedelta

from django.test import override_settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.test import APITestCase

from tests.base import CleanCacheTestCase
from tests.factories import (
    REQUIRED_SPECS,
    auth_client,
    catalog_ids,
    make_local_listing,
    make_region_city,
    make_user,
)

from .models import LocalListing

URL = '/api/v1/local/listings/'


class TestSubmission(CleanCacheTestCase, APITestCase):
    def setUp(self):
        super().setUp()
        self.region, self.city = make_region_city()
        self.client = auth_client(make_user())

    def payload(self, **kw):
        return {
            **REQUIRED_SPECS, **catalog_ids(), 'year': 2015, 'mileage_km': 1000, 'price': '5000', 'currency': 'USD',
            'fuel_type': 'petrol', 'transmission': 'manual', 'body_type': 'sedan', 'region': self.region.pk,
            'city': self.city.pk, 'contact_phone': '+380501234567', 'agreed_to_rules': True, 'legal_confirmed': True,
            **kw,
        }

    def test_each_new_field_is_required(self):
        data = {k: v for k, v in self.payload().items() if k not in REQUIRED_SPECS}
        resp = self.client.post(URL, data, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(set(resp.json()), set(REQUIRED_SPECS))

    def test_values_are_returned(self):
        resp = self.client.post(URL, self.payload(), format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual({k: resp.json()[k] for k in REQUIRED_SPECS}, REQUIRED_SPECS)

    @override_settings(LOCAL_LISTING_MILEAGE_MAX=5000)
    def test_mileage_bound(self):
        over = self.client.post(URL, self.payload(mileage_km=5001), format='json')
        self.assertEqual(over.status_code, 400)
        self.assertIn('mileage_km', over.json())
        self.assertEqual(self.client.post(URL, self.payload(mileage_km=5000), format='json').status_code, 201)

    @override_settings(LOCAL_LISTING_MILEAGE_MAX=5000)
    def test_mileage_bound_on_edit_and_in_the_config(self):
        listing = make_local_listing(make_user(), mileage_km=10)
        resp = auth_client(listing.owner).patch(f'{URL}{listing.pk}/', {'mileage_km': 5001}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(self.client.get('/api/v1/local/config/').json()['mileage_max'], 5000)


class TestSaleNotice(APITestCase):
    """10.35: the text comes from the settings; empty by default, so the form shows nothing."""

    def notice(self):
        return self.client.get('/api/v1/local/config/').json()['sale_notice']

    def test_empty_by_default_and_served_when_set(self):
        with override_settings(LOCAL_LISTING_SALE_NOTICE=''):
            self.assertEqual(self.notice(), '')
        with override_settings(LOCAL_LISTING_SALE_NOTICE='Текст юриста'):
            self.assertEqual(self.notice(), 'Текст юриста')


class TestEditOldListing(APITestCase):
    def patch(self, data):
        listing = make_local_listing(make_user())
        resp = auth_client(listing.owner).patch(f'{URL}{listing.pk}/', data, format='json')
        listing.refresh_from_db()
        return resp, listing

    def test_edit_without_the_new_fields_keeps_active(self):
        resp, listing = self.patch({'mileage_km': 60000})
        self.assertEqual((resp.status_code, listing.status), (200, LocalListing.Status.ACTIVE))

    def test_accident_and_customs_are_substantive_colour_is_not(self):
        for field, value, status in (('accident', True, 'pending'), ('customs_cleared', False, 'pending'),
                                     ('color', 'red', 'active'), ('drive_type', 'awd', 'active')):
            with self.subTest(field=field):
                resp, listing = self.patch({field: value})
                self.assertEqual((resp.status_code, listing.status), (200, status))

    def test_an_answer_cannot_be_taken_back(self):
        resp, _ = self.patch({'customs_cleared': None})
        self.assertEqual(resp.status_code, 400)


class TestCatalogNewFilters(APITestCase):
    def setUp(self):
        owner = make_user()
        self.cleared = make_local_listing(
            owner, year=2020, mileage_km=100, customs_cleared=True, accident=False, drive_type='awd', color='black')
        self.not_cleared = make_local_listing(
            owner, year=2010, mileage_km=900, customs_cleared=False, accident=True, drive_type='rear', color='red')
        self.unknown = make_local_listing(owner, year=2015, mileage_km=500)

    def ids(self, **params):
        resp = self.client.get(URL, params)
        self.assertEqual(resp.status_code, 200, resp.content)
        return [row['id'] for row in resp.json()['results']]

    def test_filters(self):
        for params, expected in (
            ({'customs_cleared': 'true'}, self.cleared), ({'customs_cleared': 'false'}, self.not_cleared),
            ({'accident': 'false'}, self.cleared), ({'drive_type': 'awd'}, self.cleared),
            ({'color': 'red'}, self.not_cleared),
        ):
            with self.subTest(params=params):
                self.assertEqual(self.ids(**params), [expected.pk])

    def test_filters_do_not_show_hidden_listings(self):
        LocalListing.objects.filter(pk=self.cleared.pk).update(status=LocalListing.Status.PENDING)
        self.assertEqual(self.ids(customs_cleared='true'), [])

    def test_garbage_is_400(self):
        for params in ({'drive_type': 'xxx'}, {'customs_cleared': 'maybe'}, {'ordering': 'hack'}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(URL, params).status_code, 400)

    def test_sorting(self):
        self.assertEqual(self.ids(ordering='year'), [self.not_cleared.pk, self.unknown.pk, self.cleared.pk])
        self.assertEqual(self.ids(ordering='-mileage_km'), [self.not_cleared.pk, self.unknown.pk, self.cleared.pk])
        self.assertEqual(self.ids(ordering='mileage_km'), [self.cleared.pk, self.unknown.pk, self.not_cleared.pk])

    def test_published_at_is_the_approval_date_else_creation(self):
        approved = timezone.now() - timedelta(days=3)
        LocalListing.objects.filter(pk=self.cleared.pk).update(moderated_at=approved)
        rows = {r['id']: r for r in self.client.get(URL).json()['results']}
        self.assertEqual(parse_datetime(rows[self.cleared.pk]['published_at']), approved)
        self.assertEqual(parse_datetime(rows[self.unknown.pk]['published_at']), self.unknown.created_at)
        self.assertNotIn('contact_phone', rows[self.cleared.pk])
