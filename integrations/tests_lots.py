"""Lot import (3.3): validation, duplicates, atomicity, CLI and the admin form. No network."""
from decimal import Decimal
from io import StringIO
from json import dumps
from unittest.mock import patch

from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.settings import api_settings
from rest_framework.throttling import ScopedRateThrottle

from integrations.importer import import_lot
from integrations.providers import normalize_lot
from listings.models import Listing
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_admin_role, make_broker, make_listing, make_user, make_vehicle
from vehicles.catalog import get_or_create_make
from vehicles.models import Vehicle, VehicleMake

URL = '/api/v1/lots/import/'
VIN = '1HGBH41JXMN109186'


def lot(**overrides):
    data = {
        'vin': VIN, 'make': 'Honda', 'model': 'Civic', 'year': 2021, 'fuel_type': 'petrol',
        'engine_cc': 2000, 'mileage_km': 45000, 'price': '12500',
    }
    data.update(overrides)
    return {key: value for key, value in data.items() if value is not None}


class LotValidationTests(TestCase):

    def test_bad_values_are_field_errors(self):
        cases = {
            'year': ['abc', 1800, 3000, None],
            'mileage_km': ['10k', -1, None],
            'engine_cc': ['-5', 'two', 20000, 0, None],
            'fuel_type': ['coal', None],
            'make': [None, ''],
            'model': [None],
            'vin': ['SHORT', 'O' * 17],
            'price': [None, '0', '-1', 'free'],
        }
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    self.assertIn(field, normalize_lot(lot(**{field: value}))['field_errors'])

    def test_electric_needs_no_engine(self):
        data = normalize_lot(lot(fuel_type='electric', engine_cc=None))
        self.assertEqual(data['engine_cc'], 0)

    def test_final_bid_is_the_price_when_price_is_missing(self):
        self.assertEqual(normalize_lot(lot(price=None, final_bid='900'))['price'], Decimal('900'))


class LotImportRuleTests(TestCase):

    def setUp(self):
        self.seller = make_admin_role()

    def _import(self, **overrides):
        return import_lot(normalize_lot(lot(**overrides)), self.seller)

    def test_make_gets_the_catalogue_spelling(self):
        get_or_create_make('Volkswagen', VehicleMake)
        _, listing, _ = self._import(make='VOLKSWAGEN')
        self.assertEqual(listing.vehicle.make, 'Volkswagen')

    def test_sold_listing_is_neither_duplicated_nor_repriced(self):
        _, listing, _ = self._import()
        Listing.objects.filter(pk=listing.pk).update(status=Listing.ListingStatus.SOLD)
        _, _, created = self._import(price='1')
        self.assertFalse(created)
        self.assertEqual(Listing.objects.count(), 1)
        self.assertEqual(Listing.objects.get().price, Decimal('12500'))

    def test_in_stock_listing_is_repriced_not_duplicated(self):
        listing = make_listing(make_vehicle(vin=VIN), self.seller, status='in_stock')
        _, _, created = self._import(price='13000')
        self.assertFalse(created)
        listing.refresh_from_db()
        self.assertEqual(listing.price, Decimal('13000'))

    def test_failure_on_listing_leaves_no_vehicle(self):
        with patch('integrations.importer.Listing.objects.create', side_effect=RuntimeError), \
                self.assertRaises(RuntimeError):
            self._import()
        self.assertFalse(Vehicle.objects.exists())


class LotImportApiTests(CleanCacheTestCase):

    def setUp(self):
        super().setUp()
        self.client = auth_client(make_admin_role())

    def _post(self, **body):
        return self.client.post(URL, body, format='json')

    def test_bad_lot_is_400_with_field_errors(self):
        resp = self._post(lot_data=lot(year='abc', price=None))
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(sorted(resp.data['field_errors']), ['year'])
        self.assertFalse(Vehicle.objects.exists())

    def test_missing_price_is_named(self):
        resp = self._post(lot_data=lot(price=None))
        self.assertEqual(resp.data['field_errors']['price'], 'Не вказано ціну')

    def test_url_import_is_not_configured(self):
        resp = self._post(source='apify', lot_url='https://example.test/lot/1')
        self.assertEqual(resp.status_code, 503)
        self.assertIs(resp.data['configured'], False)
        self.assertNotIn('VIN', resp.data['error'])

    @override_settings(LOTS_MODE='off')
    def test_mode_off_refuses(self):
        self.assertEqual(self._post(lot_data=lot()).status_code, 503)
        self.assertFalse(Listing.objects.exists())

    def test_throttled_after_the_rate(self):
        rates = {**api_settings.DEFAULT_THROTTLE_RATES, 'lot_import': '1/hour'}
        with patch.object(ScopedRateThrottle, 'THROTTLE_RATES', rates):
            self.assertEqual(self._post(lot_data=lot()).status_code, 201)
            self.assertEqual(self._post(lot_data=lot()).status_code, 429)
        self.assertIn('lot_import', settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'])


class ImportLotCommandTests(TestCase):

    def setUp(self):
        self.seller = make_broker()

    def _call(self, data, **options):
        call_command('import_lot', json_str=dumps(data), stdout=StringIO(), **options)

    def test_creates_listing_for_the_given_seller(self):
        self._call(lot(), seller_email=self.seller.email)
        self.assertEqual(Listing.objects.get().seller, self.seller)

    def test_seller_from_settings(self):
        with override_settings(LOTS_IMPORT_SELLER_EMAIL=self.seller.email):
            self._call(lot())
        self.assertEqual(Listing.objects.get().seller, self.seller)

    def test_no_seller_is_an_error_even_with_a_superuser(self):
        make_admin_role(is_superuser=True)
        with self.assertRaisesMessage(CommandError, 'LOTS_IMPORT_SELLER_EMAIL'):
            self._call(lot())

    def test_bad_value_is_a_command_error(self):
        with self.assertRaisesMessage(CommandError, 'year'):
            self._call(lot(year='abc'), seller_email=self.seller.email)


class ImportLotAdminTests(TestCase):

    def setUp(self):
        self.url = reverse('admin:integrations_import_lot')
        self.admin = make_admin_role(is_staff=True, is_superuser=True)

    def test_form_creates_a_listing(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(self.url), 'Не налаштовано')
        resp = self.client.post(self.url, lot(auction='copart'))
        self.assertRedirects(resp, self.url)
        self.assertEqual(Listing.objects.get().vehicle.vin, VIN)

    def test_field_error_is_shown_and_nothing_is_saved(self):
        self.client.force_login(self.admin)
        resp = self.client.post(self.url, lot(year='abc', auction='copart'))
        self.assertIn('year', resp.context['form'].errors)
        self.assertFalse(Vehicle.objects.exists())

    def test_staff_without_admin_role_gets_403(self):
        self.client.force_login(make_broker(is_staff=True))
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_ordinary_user_is_sent_to_admin_login(self):
        self.client.force_login(make_user())
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/login/', resp.url)

    @override_settings(LOTS_ENABLED=False)
    def test_hidden_with_the_module(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 404)


class SellerNotPublicTests(TestCase):
    """B13: the public lot catalogue must not expose internal user ids."""

    def test_list_and_detail_have_no_seller(self):
        listing = make_listing(make_vehicle(), make_user())
        rows = self.client.get('/api/v1/listings/').json()['results']
        self.assertEqual([row['id'] for row in rows], [listing.pk])
        self.assertNotIn('seller', rows[0])
        self.assertNotIn('seller', self.client.get(f'/api/v1/listings/{listing.pk}/').json())
