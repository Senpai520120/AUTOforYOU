import io
import os
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import httpx
from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import DatabaseError, connection
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from PIL import Image as PILImage
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework.throttling import SimpleRateThrottle

from integrations.models import VinReport
from listings.models import Listing
from local_listings.models import PromotionTariff
from local_listings.tasks import expire_listings, warn_expiring_listings
from local_listings.views import LocalConfigSerializer
from payments.models import Payment
from pricing.models import ExchangeRate
from shipments.models import Shipment
from tests.base import CleanCacheTestCase
from tests.factories import (
    REQUIRED_SPECS,
    TEST_PASSWORD,
    auth_client,
    catalog_ids,
    make_local_listing,
    make_moderator,
    make_region_city,
    make_staff,
    make_user,
    nhtsa_response,
)
from tests.test_uploads import admin_form_data, image_bytes, use_temp_media

from .models import City, LocalListing, LocalListingImage, Region
from .services import approve_listing, reject_listing

# ─── Helpers ──────────────────────────────────────────────────────────────────

def _make_region(name='Тестова область'):
    return Region.objects.get_or_create(name=name, defaults={'slug': 'test-region'})[0]


def _make_city(region=None, name='Тестове місто'):
    if region is None:
        region = _make_region()
    return City.objects.get_or_create(region=region, slug='test-city', defaults={'name': name})[0]


def _listing_payload(region, city, **extra):
    base = {
        **REQUIRED_SPECS, **catalog_ids('Toyota', 'Camry'), 'year': 2020,
        'mileage_km': 50000, 'engine_cc': 2500,
        'fuel_type': 'petrol', 'transmission': 'auto',
        'body_type': 'sedan', 'condition': 'used',
        'price': '500000', 'currency': 'UAH', 'price_type': 'fixed',
        'region': region.pk, 'city': city.pk,
        'description': 'Тест', 'contact_phone': '+380501234567',
        'agreed_to_rules': True, 'legal_confirmed': True,
    }
    base.update(extra)
    return base


def _make_listing(owner, region, city, status_val=LocalListing.Status.ACTIVE, **kw):
    # A thin wrapper: in this file region/city are passed positionally, the status — status_val.
    return make_local_listing(owner, status=status_val, region=region, city=city, **kw)


# ─── Test: new submission → pending ──────────────────────────────────────────

class TestLocalListingCreate(APITestCase):
    def setUp(self):
        self.user = make_user('owner@test.com')
        self.region = _make_region()
        self.city = _make_city(self.region)
        self.client = auth_client(self.user)

    def test_create_sets_pending(self):
        payload = _listing_payload(self.region, self.city)
        r = self.client.post('/api/v1/local/listings/', payload, format='json')
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data['status'], 'pending')

    def test_pending_not_in_public_catalog(self):
        payload = _listing_payload(self.region, self.city)
        self.client.post('/api/v1/local/listings/', payload, format='json')
        self.client.credentials()
        r = self.client.get('/api/v1/local/listings/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['count'], 0)

    def test_create_anonymous_401(self):
        self.client.credentials()
        r = self.client.post('/api/v1/local/listings/', _listing_payload(self.region, self.city), format='json')
        self.assertEqual(r.status_code, 401)

    def test_create_without_agreed_to_rules_400(self):
        payload = _listing_payload(self.region, self.city, agreed_to_rules=False)
        r = self.client.post('/api/v1/local/listings/', payload, format='json')
        self.assertEqual(r.status_code, 400)

    def test_phone_not_in_list_response(self):
        # The public list shows only ACTIVE: we create such a listing directly,
        # otherwise (pending via the API) the list is empty and the check verifies nothing.
        _make_listing(self.user, self.region, self.city, status_val=LocalListing.Status.ACTIVE,
                      contact_phone='+380501234567')
        self.client.credentials()
        r = self.client.get('/api/v1/local/listings/')
        self.assertEqual(r.status_code, 200)
        results = r.data['results']
        self.assertEqual(len(results), 1)
        for item in results:
            self.assertNotIn('contact_phone', item)


# ─── Test: moderation (approve / reject) ─────────────────────────────────────

class TestModerationService(APITestCase):
    def setUp(self):
        self.owner = make_user('owner2@test.com')
        self.admin = make_staff(superuser=True)
        self.region = _make_region('Модерація-область')
        self.city = _make_city(self.region, 'Модерація-місто')
        self.listing = _make_listing(
            self.owner, self.region, self.city,
            status_val=LocalListing.Status.PENDING,
        )

    def test_approve_listing_makes_active(self):
        approve_listing(self.listing, self.admin)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.ACTIVE)
        self.assertEqual(self.listing.moderated_by, self.admin)
        self.assertIsNotNone(self.listing.moderated_at)

    def test_approved_listing_appears_in_catalog(self):
        approve_listing(self.listing, self.admin)
        r = self.client.get('/api/v1/local/listings/')
        self.assertEqual(r.data['count'], 1)

    def test_reject_listing(self):
        reject_listing(self.listing, self.admin, reason='Невірне фото')
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.REJECTED)
        self.assertEqual(self.listing.rejection_reason, 'Невірне фото')

    def test_rejection_reason_visible_to_owner(self):
        reject_listing(self.listing, self.admin, reason='Тест')
        self.client = auth_client(self.owner)
        r = self.client.get(f'/api/v1/local/listings/{self.listing.pk}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['rejection_reason'], 'Тест')

    def test_rejected_listing_hidden_from_stranger(self):
        # Before, an outsider saw the listing itself, and only the rejection reason was masked.
        # Now a non-ACTIVE listing is fully unavailable.
        reject_listing(self.listing, self.admin, reason='Таємна причина')
        stranger = make_user('stranger@test.com')
        self.client = auth_client(stranger)
        r = self.client.get(f'/api/v1/local/listings/{self.listing.pk}/')
        self.assertEqual(r.status_code, 404)

    def test_rejected_listing_not_in_public_catalog(self):
        reject_listing(self.listing, self.admin, reason='X')
        r = self.client.get('/api/v1/local/listings/')
        self.assertEqual(r.data['count'], 0)


# ─── Test: re-moderation on editing ──────────────────────────────────────────

class TestRemoderation(APITestCase):
    def setUp(self):
        self.owner = make_user('remod@test.com')
        self.admin = make_staff('adm2@test.com', superuser=True)
        self.region = _make_region('Ремод-область')
        self.city = _make_city(self.region, 'Ремод-місто')
        self.listing = _make_listing(
            self.owner, self.region, self.city,
            status_val=LocalListing.Status.ACTIVE,
        )
        self.client = auth_client(self.owner)

    def test_substantive_edit_active_returns_pending(self):
        r = self.client.patch(
            f'/api/v1/local/listings/{self.listing.pk}/',
            {'price': '600000'},  # price is substantive
            format='json',
        )
        self.assertEqual(r.status_code, 200)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.PENDING)

    def test_non_substantive_edit_stays_active(self):
        r = self.client.patch(
            f'/api/v1/local/listings/{self.listing.pk}/',
            {'contact_phone': '+380991112233'},  # not substantive
            format='json',
        )
        self.assertEqual(r.status_code, 200)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.ACTIVE)

    def test_edit_to_an_impossible_year_is_refused(self):
        year = self.listing.year
        for wrong in (1899, timezone.localdate().year + 2):
            with self.subTest(year=wrong):
                r = self.client.patch(f'/api/v1/local/listings/{self.listing.pk}/', {'year': wrong}, format='json')
                self.assertEqual(r.status_code, 400)
                self.assertIn('year', r.json())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.year, year)

    def test_substantive_edit_expired_returns_pending(self):
        self.listing.status = LocalListing.Status.EXPIRED
        self.listing.save(update_fields=['status'])
        r = self.client.patch(f'/api/v1/local/listings/{self.listing.pk}/', {'price': '600000'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.PENDING)

    def test_non_substantive_edit_expired_stays_expired(self):
        self.listing.status = LocalListing.Status.EXPIRED
        self.listing.save(update_fields=['status'])
        r = self.client.patch(
            f'/api/v1/local/listings/{self.listing.pk}/', {'contact_phone': '+380991112233'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.EXPIRED)

    def test_edit_rejected_returns_pending(self):
        self.listing.status = LocalListing.Status.REJECTED
        self.listing.rejection_reason = 'Стара причина'
        self.listing.save()
        r = self.client.patch(
            f'/api/v1/local/listings/{self.listing.pk}/',
            {'contact_phone': '+380501110000'},  # even non-substantive
            format='json',
        )
        self.assertEqual(r.status_code, 200)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.PENDING)
        self.assertEqual(self.listing.rejection_reason, '')


# ─── Test: listing limit ─────────────────────────────────────────────────────

class TestLocalListingLimit(APITestCase):
    def setUp(self):
        self.user = make_user('limit@test.com')
        self.region = _make_region('Лімітна область')
        self.city = _make_city(self.region, 'Лімітне місто')
        self.client = auth_client(self.user)

    def test_exceeds_limit_returns_error(self):
        max_active = getattr(settings, 'LOCAL_LISTING_MAX_ACTIVE', 10)
        # fill with ACTIVE
        for i in range(max_active):
            LocalListing.objects.create(
                owner=self.user, make='Kia', model='Sportage', year=2021,
                mileage_km=10000, fuel_type='petrol', transmission='auto',
                body_type='suv', price='400000', currency='UAH',
                price_type='fixed', region=self.region, city=self.city,
                status=LocalListing.Status.ACTIVE, agreed_to_rules=True,
            )
        payload = _listing_payload(self.region, self.city, make='Honda')
        r = self.client.post('/api/v1/local/listings/', payload, format='json')
        self.assertEqual(r.status_code, 400)

    def test_pending_counts_toward_limit(self):
        max_active = getattr(settings, 'LOCAL_LISTING_MAX_ACTIVE', 10)
        # fill with PENDING
        for i in range(max_active):
            LocalListing.objects.create(
                owner=self.user, make='Kia', model='Sportage', year=2021,
                mileage_km=10000, fuel_type='petrol', transmission='auto',
                body_type='suv', price='400000', currency='UAH',
                price_type='fixed', region=self.region, city=self.city,
                status=LocalListing.Status.PENDING, agreed_to_rules=True,
            )
        payload = _listing_payload(self.region, self.city, make='Honda')
        r = self.client.post('/api/v1/local/listings/', payload, format='json')
        self.assertEqual(r.status_code, 400)


# ─── Test: owner rights ──────────────────────────────────────────────────────

class TestLocalListingOwnership(APITestCase):
    def setUp(self):
        self.owner = make_user('own@test.com')
        self.other = make_user('other@test.com')
        self.region = _make_region('Права область')
        self.city = _make_city(self.region, 'Права місто')
        self.listing = _make_listing(
            self.owner, self.region, self.city,
            status_val=LocalListing.Status.ACTIVE,
        )

    def test_owner_can_patch(self):
        self.client = auth_client(self.owner)
        r = self.client.patch(
            f'/api/v1/local/listings/{self.listing.pk}/',
            {'contact_phone': '+380990000000'}, format='json',
        )
        self.assertEqual(r.status_code, 200)

    def test_other_user_cannot_patch(self):
        self.client = auth_client(self.other)
        r = self.client.patch(
            f'/api/v1/local/listings/{self.listing.pk}/',
            {'contact_phone': '+380990000001'}, format='json',
        )
        self.assertEqual(r.status_code, 403)

    def test_other_user_cannot_delete(self):
        self.client = auth_client(self.other)
        r = self.client.delete(f'/api/v1/local/listings/{self.listing.pk}/')
        self.assertEqual(r.status_code, 403)

    def test_owner_can_delete(self):
        self.client = auth_client(self.owner)
        r = self.client.delete(f'/api/v1/local/listings/{self.listing.pk}/')
        self.assertEqual(r.status_code, 204)

    def test_stranger_cannot_see_pending(self):
        self.listing.status = LocalListing.Status.PENDING
        self.listing.save()
        self.client = auth_client(self.other)
        r = self.client.get('/api/v1/local/listings/')
        self.assertEqual(r.data['count'], 0)


# ─── Test: my listings (cabinet) ─────────────────────────────────────────────

class TestMyListings(APITestCase):
    def setUp(self):
        self.owner = make_user('my@test.com')
        self.admin = make_staff('adm3@test.com', superuser=True)
        self.region = _make_region('Мої область')
        self.city = _make_city(self.region, 'Мої місто')

    def test_my_listings_shows_all_statuses(self):
        _make_listing(self.owner, self.region, self.city, status_val=LocalListing.Status.ACTIVE)
        _make_listing(self.owner, self.region, self.city, status_val=LocalListing.Status.PENDING)
        _make_listing(self.owner, self.region, self.city, status_val=LocalListing.Status.REJECTED)
        self.client = auth_client(self.owner)
        r = self.client.get('/api/v1/local/my-listings/')
        self.assertEqual(r.status_code, 200)
        statuses = {item['status'] for item in r.data['results']}
        self.assertIn('active', statuses)
        self.assertIn('pending', statuses)
        self.assertIn('rejected', statuses)

    def test_my_listings_requires_auth(self):
        r = self.client.get('/api/v1/local/my-listings/')
        self.assertEqual(r.status_code, 401)

    def test_my_listings_only_own(self):
        other = make_user('notmy@test.com')
        _make_listing(other, self.region, self.city)
        self.client = auth_client(self.owner)
        r = self.client.get('/api/v1/local/my-listings/')
        self.assertEqual(r.data['count'], 0)


# ─── Test: filters ───────────────────────────────────────────────────────────

class TestLocalListingFilters(APITestCase):
    def setUp(self):
        self.user = make_user('filt@test.com')
        self.r1 = Region.objects.create(name='Київська область', slug='kyivska')
        self.r2 = Region.objects.create(name='Одеська область', slug='odeska')
        self.c1 = City.objects.create(region=self.r1, name='Київ', slug='kyiv')
        self.c2 = City.objects.create(region=self.r2, name='Одеса', slug='odesa')
        # 6.7 (05-Q3): the price in the catalog is computed in USD at the rate at the time of saving.
        cache.clear()
        self.addCleanup(cache.clear)
        ExchangeRate.objects.create(from_currency='UAH', to_currency='USD', rate=Decimal('0.025'), date=timezone.localdate())

        def _mk(region, city, fuel, price, year):
            return LocalListing.objects.create(
                owner=self.user, make='Ford', model='Focus', year=year,
                mileage_km=30000, fuel_type=fuel, transmission='manual',
                body_type='hatchback', price=price, currency='UAH',
                price_type='fixed', region=region, city=city,
                status=LocalListing.Status.ACTIVE, agreed_to_rules=True,
            )

        self.l1 = _mk(self.r1, self.c1, 'petrol', '300000', 2018)
        self.l2 = _mk(self.r2, self.c2, 'diesel', '500000', 2020)
        self.l3 = _mk(self.r1, self.c1, 'electric', '800000', 2022)

    def test_filter_by_region(self):
        r = self.client.get(f'/api/v1/local/listings/?region={self.r1.pk}')
        ids = {item['id'] for item in r.data['results']}
        self.assertIn(self.l1.pk, ids)
        self.assertNotIn(self.l2.pk, ids)

    def test_filter_by_fuel_type(self):
        r = self.client.get('/api/v1/local/listings/?fuel_type=diesel')
        ids = {item['id'] for item in r.data['results']}
        self.assertIn(self.l2.pk, ids)
        self.assertNotIn(self.l1.pk, ids)

    def test_filter_by_price_range(self):
        # 300000/500000/800000 UAH * 0.025 = 7500/12500/20000 USD
        r = self.client.get('/api/v1/local/listings/?price_min=10000&price_max=15000&price_currency=USD')
        ids = {item['id'] for item in r.data['results']}
        self.assertIn(self.l2.pk, ids)
        self.assertNotIn(self.l1.pk, ids)

    def test_invalid_price_param_returns_400_with_key(self):
        # 2.17 (B6): a non-numeric/infinite price in the public catalog — 400 with the parameter key, not 500.
        for name in ('price_min', 'price_max'):
            for bad in ('abc', '1e999', '--', 'NaN', 'Infinity', '-Infinity'):
                with self.subTest(param=name, value=bad):
                    r = APIClient().get('/api/v1/local/listings/', {name: bad})
                    self.assertEqual(r.status_code, 400)
                    self.assertEqual(list(r.json()), [name])

    def test_valid_price_param_returns_200(self):
        r = APIClient().get('/api/v1/local/listings/', {'price_min': '10000.50', 'price_max': '15000'})
        self.assertEqual(r.status_code, 200)

    def test_filter_by_year_range(self):
        r = self.client.get('/api/v1/local/listings/?year_min=2019&year_max=2021')
        ids = {item['id'] for item in r.data['results']}
        self.assertIn(self.l2.pk, ids)
        self.assertNotIn(self.l1.pk, ids)

    def test_filter_pending_not_shown(self):
        hidden = LocalListing.objects.create(
            owner=self.user, make='Opel', model='Astra', year=2017,
            mileage_km=90000, fuel_type='petrol', transmission='manual',
            body_type='hatchback', price='200000', currency='UAH',
            price_type='fixed', region=self.r1, city=self.c1,
            status=LocalListing.Status.PENDING, agreed_to_rules=True,
        )
        r = self.client.get('/api/v1/local/listings/')
        ids = {item['id'] for item in r.data['results']}
        self.assertNotIn(hidden.pk, ids)


# ─── Test: VIN prefill ───────────────────────────────────────────────────────

class TestVinPrefill(APITestCase):
    def test_vin_prefill_from_nhtsa(self):
        with patch('httpx.get') as mock_get:
            mock_get.return_value = nhtsa_response(Make='HONDA', Model='Accord', ModelYear='2003',
                                                   DisplacementCC='2354', FuelTypePrimary='Gasoline')
            r = self.client.get('/api/v1/local/vin-prefill/1HGCM82633A004352/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['make'], 'HONDA')
        self.assertEqual(r.data['engine_cc'], 2354)
        self.assertFalse(r.data['cached'])

    def test_vin_prefill_from_cache(self):
        vin = '1HGCM82633A004352'
        cached = {'demo': False, 'provider': 'nhtsa_vpic', 'vin': vin, 'make': 'Honda', 'model': 'Accord', 'year': 2003,
                  'valid': True}
        VinReport.objects.create(vin=vin, provider='nhtsa_vpic', report_data=cached, demo=False)
        with patch('httpx.get') as mock_get:
            r = self.client.get(f'/api/v1/local/vin-prefill/{vin}/')
            mock_get.assert_not_called()
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data['cached'])

    def test_vin_prefill_is_throttled_with_expensive_scope(self):
        cache.clear()
        rates = {**settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'], 'expensive': '2/min'}
        with override_settings(REST_FRAMEWORK={**settings.REST_FRAMEWORK, 'DEFAULT_THROTTLE_RATES': rates}),                 patch.object(SimpleRateThrottle, 'THROTTLE_RATES', rates),                 patch('httpx.get', return_value=nhtsa_response()):
            codes = [self.client.get('/api/v1/local/vin-prefill/1HGCM82633A004352/').status_code for _ in range(3)]
        cache.clear()
        self.assertEqual(codes, [200, 200, 429])

    def test_vin_prefill_rejects_forbidden_letters_without_network(self):
        with patch('httpx.get') as mock_get:
            r = self.client.get('/api/v1/local/vin-prefill/1HGCM82633A00435Q/')
            mock_get.assert_not_called()
        self.assertEqual(r.status_code, 400)

    def test_vin_prefill_network_error_is_generic_503(self):
        with patch('httpx.get', side_effect=httpx.ConnectError('boom internal host 10.0.0.5')):
            r = self.client.get('/api/v1/local/vin-prefill/1HGCM82633A004352/')
        self.assertEqual(r.status_code, 503)
        self.assertNotIn('10.0.0.5', r.content.decode())

    def test_vin_too_short_returns_400(self):
        r = self.client.get('/api/v1/local/vin-prefill/SHORT/')
        self.assertEqual(r.status_code, 400)


# ─── Test: regions ───────────────────────────────────────────────────────────

class TestRegionsAPI(APITestCase):
    def test_regions_list(self):
        from django.core.management import call_command
        call_command('seed_regions', verbosity=0)
        r = self.client.get('/api/v1/local/regions/')
        self.assertGreaterEqual(len(r.data), 25)

    def test_cities_by_region(self):
        region = Region.objects.create(name='Тест-регіон', slug='test-reg-api')
        City.objects.create(region=region, name='Тест-місто', slug='test-city-api', is_major=True)
        City.objects.create(region=region, name='Тест-село', slug='test-village-api')  # 8.2: not in the quick list
        r = self.client.get(f'/api/v1/local/regions/{region.pk}/cities/')
        self.assertEqual([c['name'] for c in r.data], ['Тест-місто'])


# ─── Test: listing photos ────────────────────────────────────────────────────


def _make_image_file(name='photo.jpg', fmt='JPEG', size=(100, 100), content_type='image/jpeg'):
    buf = io.BytesIO()
    img = PILImage.new('RGB', size, color=(200, 100, 50))
    img.save(buf, format=fmt)
    buf.seek(0)
    from django.core.files.uploadedfile import SimpleUploadedFile
    return SimpleUploadedFile(name, buf.read(), content_type=content_type)


class TestListingImageUpload(APITestCase):
    def setUp(self):
        self.media_root = use_temp_media(self)
        cache.clear()  # throttle 'uploads' counters do not carry over between tests
        self.owner = make_user('owner@img.com')
        self.other = make_user('other@img.com')
        self.admin = make_staff('adm@img.com', superuser=True)
        region = _make_region('img-область')
        city = _make_city(region, 'img-місто')
        self.listing = _make_listing(self.owner, region, city)
        self.url = f'/api/v1/local/listings/{self.listing.pk}/images/'

    def _auth(self, user):
        self.client = auth_client(user)

    def test_upload_single_image_owner(self):
        self._auth(self.owner)
        r = self.client.post(self.url, {'images': _make_image_file()}, format='multipart')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(len(r.data), 1)
        self.assertTrue(r.data[0]['is_primary'])

    def test_first_image_becomes_primary(self):
        self._auth(self.owner)
        self.client.post(self.url, {'images': _make_image_file('a.jpg')}, format='multipart')
        self.client.post(self.url, {'images': _make_image_file('b.jpg')}, format='multipart')
        imgs = LocalListingImage.objects.filter(listing=self.listing)
        self.assertEqual(imgs.filter(is_primary=True).count(), 1)

    def test_upload_multiple_images(self):
        self._auth(self.owner)
        files = [_make_image_file(f'p{i}.jpg') for i in range(3)]
        r = self.client.post(self.url, {'images': files}, format='multipart')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(len(r.data), 3)

    def test_non_owner_gets_404(self):
        self._auth(self.other)
        r = self.client.post(self.url, {'images': _make_image_file()}, format='multipart')
        self.assertEqual(r.status_code, 404)

    def test_unauthenticated_gets_401(self):
        r = self.client.post(self.url, {'images': _make_image_file()}, format='multipart')
        self.assertEqual(r.status_code, 401)

    def test_wrong_content_type_rejected(self):
        self._auth(self.owner)
        bad = _make_image_file('file.gif', fmt='GIF', content_type='image/gif')
        r = self.client.post(self.url, {'images': bad}, format='multipart')
        self.assertEqual(r.status_code, 400)

    def test_no_files_returns_400(self):
        self._auth(self.owner)
        r = self.client.post(self.url, {}, format='multipart')
        self.assertEqual(r.status_code, 400)

    def test_exceeding_limit_rejected(self):
        self._auth(self.owner)
        for i in range(15):
            LocalListingImage.objects.create(listing=self.listing, image=f'fake{i}.jpg')
        r = self.client.post(self.url, {'images': _make_image_file()}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertIn('ліміт', r.data['detail'])

    def test_admin_can_upload(self):
        self._auth(self.admin)
        r = self.client.post(self.url, {'images': _make_image_file()}, format='multipart')
        self.assertEqual(r.status_code, 201)

    # ─── 23-D19: type by content, size, EXIF, name (task 1.10) ───────────────────

    @override_settings(LOCAL_LISTING_PHOTO_MAX_SIZE_MB=1, UPLOAD_IMAGE_MAX_SIZE_MB=50)
    def test_file_over_c2c_limit_rejected(self):
        self._auth(self.owner)
        big = SimpleUploadedFile('big.jpg', b'\xff\xd8' + b'0' * (1024 * 1024), content_type='image/jpeg')
        r = self.client.post(self.url, {'images': big}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertIn('завеликий', r.data['detail'][0])
        self.assertFalse(LocalListingImage.objects.filter(listing=self.listing).exists())

    def test_html_with_jpeg_content_type_rejected(self):
        self._auth(self.owner)
        evil = SimpleUploadedFile('x.jpg', b'<html><script>alert(1)</script></html>', content_type='image/jpeg')
        r = self.client.post(self.url, {'images': evil}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertIn('не є зображенням', r.data['detail'][0])
        self.assertFalse(LocalListingImage.objects.filter(listing=self.listing).exists())

    def test_png_with_text_content_type_accepted(self):
        self._auth(self.owner)
        png = _make_image_file('pic.txt', fmt='PNG', content_type='text/plain')
        r = self.client.post(self.url, {'images': png}, format='multipart')
        self.assertEqual(r.status_code, 201)
        img = LocalListingImage.objects.get(listing=self.listing)
        self.assertRegex(img.image.name, r'^local_listings/[0-9a-f]{32}\.jpg$')

    def test_saved_file_has_no_gps_and_uuid_name(self):
        self._auth(self.owner)
        src = SimpleUploadedFile('home-kyiv.jpg', image_bytes(gps=True), content_type='image/jpeg')
        r = self.client.post(self.url, {'images': src}, format='multipart')
        self.assertEqual(r.status_code, 201)
        img = LocalListingImage.objects.get(listing=self.listing)
        self.assertRegex(img.image.name, r'^local_listings/[0-9a-f]{32}\.jpg$')
        self.assertTrue(img.image.path.startswith(self.media_root))
        with PILImage.open(img.image.path) as saved:
            self.assertEqual(dict(saved.getexif()), {})
        self.assertNotIn('home-kyiv', r.data[0]['image'])

    def test_one_bad_file_of_three_creates_nothing(self):
        self._auth(self.owner)
        files = [
            _make_image_file('a.jpg'),
            SimpleUploadedFile('b.jpg', b'not an image', content_type='image/jpeg'),
            _make_image_file('c.jpg'),
        ]
        r = self.client.post(self.url, {'images': files}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(r.data['detail']), 1)
        self.assertTrue(r.data['detail'][0].startswith('b.jpg:'))
        self.assertFalse(LocalListingImage.objects.filter(listing=self.listing).exists())

    def test_db_failure_leaves_no_orphan_files(self):
        # The second row fails only after the file is written: the rows are rolled back, the files are deleted.
        self._auth(self.owner)
        original = LocalListingImage.save
        calls = []

        def flaky_save(instance, *args, **kwargs):
            original(instance, *args, **kwargs)
            calls.append(instance.image.name)
            if len(calls) == 2:
                raise DatabaseError('boom')

        files = [_make_image_file('a.jpg'), _make_image_file('b.jpg')]
        with patch.object(LocalListingImage, 'save', flaky_save), self.assertRaises(DatabaseError):
            self.client.post(self.url, {'images': files}, format='multipart')
        self.assertEqual(len(calls), 2)
        self.assertFalse(LocalListingImage.objects.filter(listing=self.listing).exists())
        for name in calls:
            self.assertFalse(os.path.exists(os.path.join(self.media_root, name)), name)

    def test_upload_throttled(self):
        self._auth(self.owner)
        with patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'uploads': '2/hour'}):
            for _ in range(2):
                r = self.client.post(self.url, {'images': _make_image_file()}, format='multipart')
                self.assertEqual(r.status_code, 201)
            r = self.client.post(self.url, {'images': _make_image_file()}, format='multipart')
        self.assertEqual(r.status_code, 429)

    def test_existing_string_values_untouched(self):
        # The field does not touch values already saved (a path string).
        img = LocalListingImage.objects.create(listing=self.listing, image='old/name.jpg')
        img.is_primary = True
        img.save()
        img.refresh_from_db()
        self.assertEqual(img.image.name, 'old/name.jpg')


class TestLocalListingImageAdminUpload(APITestCase):
    """Point 2: inline photo in the C2C admin — a field error, not 500; the file is cleaned."""

    def setUp(self):
        use_temp_media(self)
        self.admin = make_staff('adm-ll-upl@img.com', superuser=True)
        region = _make_region('adm-upl-область')
        self.listing = _make_listing(self.owner_user(), region, _make_city(region, 'adm-upl-місто'))
        self.client.force_login(self.admin)

    def owner_user(self):
        return make_user('own-ll-upl@img.com')

    def _post(self, upload):
        url = f'/admin/local_listings/locallisting/{self.listing.pk}/change/'
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        data = admin_form_data(page.context['adminform'].form, page.context['inline_admin_formsets'])
        data['images-0-image'] = upload
        return self.client.post(url, data)

    def test_html_file_gives_field_error(self):
        r = self._post(SimpleUploadedFile('x.jpg', b'<html></html>', content_type='image/jpeg'))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.context['inline_admin_formsets'][0].formset.errors[0]['image'])
        self.assertFalse(LocalListingImage.objects.filter(listing=self.listing).exists())

    @override_settings(LOCAL_LISTING_PHOTO_MAX_SIZE_MB=1, UPLOAD_IMAGE_MAX_SIZE_MB=50)
    def test_over_c2c_limit_gives_field_error(self):
        big = io.BytesIO()
        PILImage.effect_noise((800, 800), 100).convert('RGB').save(big, format='PNG')
        self.assertGreater(big.tell(), 1024 * 1024)
        r = self._post(SimpleUploadedFile('big.png', big.getvalue(), content_type='image/png'))
        self.assertEqual(r.status_code, 200)
        self.assertIn('завеликий', str(r.context['inline_admin_formsets'][0].formset.errors[0]['image']))

    def test_valid_jpeg_saved_clean(self):
        r = self._post(SimpleUploadedFile('home.jpg', image_bytes(gps=True), content_type='image/jpeg'))
        self.assertEqual(r.status_code, 302)
        img = LocalListingImage.objects.get(listing=self.listing)
        self.assertRegex(img.image.name, r'^local_listings/[0-9a-f]{32}\.jpg$')
        with PILImage.open(img.image.path) as saved:
            self.assertEqual(dict(saved.getexif()), {})


class TestListingImageDelete(APITestCase):
    def setUp(self):
        self.owner = make_user('del_owner@img.com')
        self.other = make_user('del_other@img.com')
        region = _make_region('del-область')
        city = _make_city(region, 'del-місто')
        self.listing = _make_listing(self.owner, region, city)
        self.img1 = LocalListingImage.objects.create(listing=self.listing, image='a.jpg', is_primary=True)
        self.img2 = LocalListingImage.objects.create(listing=self.listing, image='b.jpg', is_primary=False)

    def _url(self, img_id):
        return f'/api/v1/local/listings/{self.listing.pk}/images/{img_id}/'

    def test_delete_non_primary(self):
        self.client = auth_client(self.owner)
        r = self.client.delete(self._url(self.img2.pk))
        self.assertEqual(r.status_code, 204)
        self.assertFalse(LocalListingImage.objects.filter(pk=self.img2.pk).exists())

    def test_delete_primary_promotes_next(self):
        self.client = auth_client(self.owner)
        self.client.delete(self._url(self.img1.pk))
        self.img2.refresh_from_db()
        self.assertTrue(self.img2.is_primary)

    def test_non_owner_delete_gets_404(self):
        self.client = auth_client(self.other)
        r = self.client.delete(self._url(self.img1.pk))
        self.assertEqual(r.status_code, 404)


class TestForeignListingImageViaOwnListing(APITestCase):
    """23-D14: a photo of someone else's listing cannot be touched via the pk of YOUR listing (IDOR by img_id)."""

    def setUp(self):
        self.attacker = make_user('idor_attacker@img.com')
        victim = make_user('idor_victim@img.com')
        region = _make_region('idor-область')
        city = _make_city(region, 'idor-місто')
        self.own = _make_listing(self.attacker, region, city)
        self.victim_listing = _make_listing(victim, region, city)
        self.victim_img = LocalListingImage.objects.create(
            listing=self.victim_listing, image='v.jpg', is_primary=False)
        self.url = f'/api/v1/local/listings/{self.own.pk}/images/{self.victim_img.pk}/'
        self.client = auth_client(self.attacker)

    def test_delete_404_and_image_kept(self):
        self.assertEqual(self.client.delete(self.url).status_code, 404)
        self.assertTrue(LocalListingImage.objects.filter(pk=self.victim_img.pk).exists())

    def test_patch_primary_404_and_flag_unchanged(self):
        self.assertEqual(self.client.patch(self.url).status_code, 404)
        self.victim_img.refresh_from_db()
        self.assertFalse(self.victim_img.is_primary)

    def test_foreign_ad_answers_like_a_missing_one(self):
        # 10.31: a 403 here told a stranger that a hidden or pending ad with this number exists
        LocalListing.objects.filter(pk=self.victim_listing.pk).update(status=LocalListing.Status.PENDING)
        for listing_id in (self.victim_listing.pk, 999999):
            images = f'/api/v1/local/listings/{listing_id}/images/'
            for method, url in (('post', images), ('patch', f'{images}{self.victim_img.pk}/'),
                                ('delete', f'{images}{self.victim_img.pk}/')):
                with self.subTest(method=method, listing=listing_id):
                    response = getattr(self.client, method)(url)
                    self.assertEqual(response.status_code, 404)
                    self.assertEqual(response.json(), {'detail': 'No LocalListing matches the given query.'})
        self.assertTrue(LocalListingImage.objects.filter(pk=self.victim_img.pk).exists())

    def test_anonymous_401(self):
        anon = APIClient()
        self.assertEqual(anon.delete(self.url).status_code, 401)
        self.assertEqual(anon.patch(self.url).status_code, 401)


class TestListingImageSetPrimary(APITestCase):
    def setUp(self):
        self.owner = make_user('prim_owner@img.com')
        region = _make_region('prim-область')
        city = _make_city(region, 'prim-місто')
        self.listing = _make_listing(self.owner, region, city)
        self.img1 = LocalListingImage.objects.create(listing=self.listing, image='x.jpg', is_primary=True)
        self.img2 = LocalListingImage.objects.create(listing=self.listing, image='y.jpg', is_primary=False)

    def _url(self, img_id):
        return f'/api/v1/local/listings/{self.listing.pk}/images/{img_id}/'

    def test_set_primary(self):
        self.client = auth_client(self.owner)
        r = self.client.patch(self._url(self.img2.pk))
        self.assertEqual(r.status_code, 200)
        self.img1.refresh_from_db()
        self.img2.refresh_from_db()
        self.assertFalse(self.img1.is_primary)
        self.assertTrue(self.img2.is_primary)

    def test_non_owner_set_primary_gets_404(self):
        other = make_user('prim_other@img.com')
        self.client = auth_client(other)
        r = self.client.patch(self._url(self.img2.pk))
        self.assertEqual(r.status_code, 404)


# ─── Tests: validity period and Celery tasks ─────────────────────────────────


def _make_tariff(code='test_renew', ttype='renew', price='49.00', days=30):
    return PromotionTariff.objects.get_or_create(
        code=code,
        defaults=dict(name=code, type=ttype, price=price, currency='UAH',
                      duration_days=days, active=True, is_confirmed=True),
    )[0]


class TestExpiresAt(APITestCase):
    def setUp(self):
        cache.clear()  # catalog throttle counters from previous classes (LocMem is not rolled back)
        self.region = _make_region('exp-обл')
        self.city = _make_city(self.region, 'exp-місто')
        self.owner = make_user('exp@test.com')

    def test_expires_at_set_on_create(self):
        listing = _make_listing(self.owner, self.region, self.city)
        self.assertIsNotNone(listing.expires_at)
        self.assertGreater(listing.expires_at, timezone.now())

    def test_active_listing_excluded_after_expiry(self):
        listing = _make_listing(self.owner, self.region, self.city, status_val=LocalListing.Status.ACTIVE)
        listing.expires_at = timezone.now() - timedelta(days=1)
        listing.save(update_fields=['expires_at'])
        # Run expire task
        expire_listings()
        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.EXPIRED)

    def test_expired_not_in_catalog(self):
        listing = _make_listing(self.owner, self.region, self.city, status_val=LocalListing.Status.EXPIRED)
        r = self.client.get('/api/v1/local/listings/')
        ids = [item['id'] for item in r.data['results']]
        self.assertNotIn(listing.id, ids)


class TestExpiryTasks(APITestCase):
    def setUp(self):
        self.region = _make_region('task-обл')
        self.city = _make_city(self.region, 'task-місто')
        self.owner = make_user('task_owner@test.com')

    def test_warn_expiring_sends_once(self):
        listing = _make_listing(self.owner, self.region, self.city, status_val=LocalListing.Status.ACTIVE)
        listing.expires_at = timezone.now() + timedelta(days=2)
        listing.expiry_warned = False
        listing.save(update_fields=['expires_at', 'expiry_warned'])

        warn_expiring_listings()
        listing.refresh_from_db()
        self.assertTrue(listing.expiry_warned)

        # Second run — no duplicate (flag already True)
        from notifications.models import Notification
        count_before = Notification.objects.filter(user=self.owner).count()
        warn_expiring_listings()
        count_after = Notification.objects.filter(user=self.owner).count()
        self.assertEqual(count_before, count_after)

    def test_expire_task_idempotent(self):
        listing = _make_listing(self.owner, self.region, self.city, status_val=LocalListing.Status.ACTIVE)
        listing.expires_at = timezone.now() - timedelta(hours=1)
        listing.save(update_fields=['expires_at'])

        expire_listings()
        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.EXPIRED)

        # Second run — stays expired, no error
        expire_listings()
        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.EXPIRED)

    def test_expire_skips_listing_renewed_after_selection(self):
        """The owner renewed the listing between the selection and the UPDATE: it stays active, no notification."""
        from django.db.models.query import QuerySet

        from notifications.models import Notification

        listing = _make_listing(self.owner, self.region, self.city, status_val=LocalListing.Status.ACTIVE)
        listing.expires_at = timezone.now() - timedelta(hours=1)
        listing.save(update_fields=['expires_at'])
        original_update = QuerySet.update
        pk = listing.pk

        def renew_then_update(qs, **kwargs):
            # The «Продление» (renewal) happens after the task has selected the listing.
            original_update(LocalListing.objects.filter(pk=pk), expires_at=timezone.now() + timedelta(days=30))
            return original_update(qs, **kwargs)

        with patch.object(QuerySet, 'update', renew_then_update), \
                patch('integrations.tasks.send_notification.delay') as send:
            result = expire_listings()

        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.ACTIVE)
        self.assertEqual(result, 'expired=0')
        self.assertEqual(Notification.objects.filter(user=self.owner).count(), 0)
        send.assert_not_called()

    def test_warn_not_sent_for_non_active(self):
        listing = _make_listing(self.owner, self.region, self.city, status_val=LocalListing.Status.PENDING)
        listing.expires_at = timezone.now() + timedelta(days=1)
        listing.expiry_warned = False
        listing.save(update_fields=['expires_at', 'expiry_warned'])

        warn_expiring_listings()
        listing.refresh_from_db()
        self.assertFalse(listing.expiry_warned)


# ─── Tests: promote endpoint + callback ──────────────────────────────────────


@override_settings(LIQPAY_PUBLIC_KEY='test_pub', LIQPAY_PRIVATE_KEY='test_priv')
class PromotionTariffConstraintTests(APITestCase):
    def test_price_must_be_positive_in_db(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            PromotionTariff.objects.create(code='zero', name='z', type='top', price=0, currency='UAH')

    def test_price_validator_and_currency_choices(self):
        from django.core.exceptions import ValidationError
        tariff = PromotionTariff(code='bad', name='b', type='top', price='0.00', currency='XXX', duration_days=1)
        with self.assertRaises(ValidationError) as ctx:
            tariff.full_clean()
        self.assertEqual(set(ctx.exception.message_dict), {'price', 'currency'})


@override_settings(LIQPAY_PUBLIC_KEY='test_pub', LIQPAY_PRIVATE_KEY='test_priv')
class TestPromoteEndpoint(APITestCase):
    def setUp(self):
        self.owner = make_user('promo_owner@test.com')
        self.other = make_user('promo_other@test.com')
        region = _make_region('promo-обл')
        city = _make_city(region, 'promo-місто')
        self.listing = _make_listing(self.owner, region, city)
        self.tariff = _make_tariff('promo_top', 'top', '99.00', 7)  # RENEW is not purchasable since 4.3a
        self.url = f'/api/v1/local/listings/{self.listing.pk}/promote/'

    def test_promote_creates_payment(self):
        self.client = auth_client(self.owner)
        r = self.client.post(self.url, {'tariff': self.tariff.code}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertIn('checkout_url', r.data)
        self.assertIn('order_id', r.data)
        self.assertTrue(Payment.objects.filter(
            local_listing=self.listing,
            tariff=self.tariff,
            purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE,
        ).exists())

    def test_promote_sandbox_mode_checkout(self):
        import base64
        import json
        self.client = auth_client(self.owner)
        with override_settings(LIQPAY_MODE='sandbox'):
            r = self.client.post(self.url, {'tariff': self.tariff.code}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertIs(r.data['sandbox'], True)
        self.assertEqual(json.loads(base64.b64decode(r.data['form_data']['data']))['sandbox'], 1)

    def test_promote_real_mode_checkout(self):
        import base64
        import json
        self.client = auth_client(self.owner)
        with override_settings(LIQPAY_MODE='real'):
            r = self.client.post(self.url, {'tariff': self.tariff.code}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(json.loads(base64.b64decode(r.data['form_data']['data']))['sandbox'], 0)

    def _assert_unavailable(self):
        self.client = auth_client(self.owner)
        r = self.client.post(self.url, {'tariff': self.tariff.code}, format='json')
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.data['detail'], 'Оплата тимчасово недоступна')
        self.assertIs(r.data['configured'], False)
        self.assertFalse(Payment.objects.filter(local_listing=self.listing).exists())

    @override_settings(LIQPAY_PUBLIC_KEY='', LIQPAY_PRIVATE_KEY='')
    def test_promote_empty_keys_503_no_payment(self):
        self._assert_unavailable()

    @override_settings(LIQPAY_PUBLIC_KEY='your_liqpay_public_key', LIQPAY_PRIVATE_KEY='your_liqpay_private_key')
    def test_promote_placeholder_keys_503(self):
        self._assert_unavailable()

    @override_settings(LIQPAY_MODE='off')
    def test_promote_mode_off_503(self):
        self._assert_unavailable()

    def test_promote_non_owner_404(self):
        self.client = auth_client(self.other)
        r = self.client.post(self.url, {'tariff': self.tariff.code}, format='json')
        self.assertEqual(r.status_code, 404)
        self.assertFalse(Payment.objects.exists())

    def test_promote_anonymous_401(self):
        r = self.client.post(self.url, {'tariff': self.tariff.code}, format='json')
        self.assertEqual(r.status_code, 401)

    def test_promote_unknown_listing_404(self):
        self.client = auth_client(self.owner)
        r = self.client.post('/api/v1/local/listings/999999/promote/', {'tariff': self.tariff.code}, format='json')
        self.assertEqual(r.status_code, 404)

    def _promote_with_status(self, status_, tariff):
        self.listing.status = status_
        self.listing.save(update_fields=['status'])
        self.client = auth_client(self.owner)
        return self.client.post(self.url, {'tariff': tariff.code}, format='json')

    def test_promote_top_and_bump_only_for_active_400(self):
        top = _make_tariff('t_top', 'top', '99.00', 7)
        bump = _make_tariff('t_bump', 'bump', '29.00', 0)
        for status_ in ('draft', 'pending', 'rejected', 'expired', 'sold', 'hidden'):
            for tariff in (top, bump):
                with self.subTest(status=status_, tariff=tariff.type):
                    self.assertEqual(self._promote_with_status(status_, tariff).status_code, 400)
        self.assertFalse(Payment.objects.exists())

    def test_promote_top_active_201(self):
        top = _make_tariff('t_top', 'top', '99.00', 7)
        self.assertEqual(self._promote_with_status('active', top).status_code, 201)

    def test_promote_renew_is_closed_for_every_status_404(self):
        # 4.3a (Q9): there is no paid renewal, even if the RENEW tariff is enabled in the admin
        for status_ in ('active', 'expired', 'sold', 'pending'):
            with self.subTest(status=status_):
                self.assertEqual(self._promote_with_status(status_, _make_tariff()).status_code, 404)
        self.assertFalse(Payment.objects.exists())

    def test_promote_missing_tariff_400(self):
        self.client = auth_client(self.owner)
        r = self.client.post(self.url, {}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_tariffs_list_public(self):
        r = self.client.get('/api/v1/local/tariffs/')
        self.assertEqual(r.status_code, 200)
        # Seeds 4 tariffs
        self.assertGreaterEqual(len(r.data), 4)


@override_settings(LIQPAY_PUBLIC_KEY='test_pub', LIQPAY_PRIVATE_KEY='test_priv', LIQPAY_SANDBOX=True)
class TestCallbackAppliesTariff(APITestCase):
    def setUp(self):

        self.owner = make_user('cb_owner@test.com')
        region = _make_region('cb-обл')
        city = _make_city(region, 'cb-місто')
        self.listing = _make_listing(self.owner, region, city, status_val=LocalListing.Status.ACTIVE)
        self.listing.expires_at = timezone.now() + timedelta(days=30)
        self.listing.save(update_fields=['expires_at'])

    def _make_callback(self, payment, liqpay_status='sandbox'):
        """Build a valid LiqPay callback payload (test keys)."""
        import base64
        import hashlib
        import json

        from django.conf import settings
        private_key = settings.LIQPAY_PRIVATE_KEY  # 'test_priv' from the class's override_settings
        payload = {
            'order_id': payment.order_id,
            'status': liqpay_status,
            'payment_id': '12345',
            'action': 'pay',
            'amount': str(payment.amount),
            'currency': payment.currency,
        }
        data = base64.b64encode(json.dumps(payload).encode()).decode()
        sig_str = private_key + data + private_key
        signature = base64.b64encode(hashlib.sha1(sig_str.encode()).digest()).decode()
        return {'data': data, 'signature': signature}

    def _create_payment(self, tariff):
        return Payment.objects.create(
            user=self.owner,
            local_listing=self.listing,
            tariff=tariff,
            order_id=f'test-promo-{tariff.code}-cb',
            amount=tariff.price,
            currency=tariff.currency,
            purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE,
        )

    def test_renew_extends_expires_at(self):
        tariff = _make_tariff('cb_renew', 'renew', '49.00', 30)
        payment = self._create_payment(tariff)
        old_expires = self.listing.expires_at
        cb = self._make_callback(payment)
        self.client.post('/api/v1/payments/liqpay/callback/', cb)
        self.listing.refresh_from_db()
        self.assertGreater(self.listing.expires_at, old_expires)

    def test_top_sets_promoted_until(self):
        tariff = _make_tariff('cb_top', 'top', '99.00', 7)
        payment = self._create_payment(tariff)
        cb = self._make_callback(payment)
        self.client.post('/api/v1/payments/liqpay/callback/', cb)
        self.listing.refresh_from_db()
        self.assertIsNotNone(self.listing.promoted_until)
        self.assertGreater(self.listing.promoted_until, timezone.now())

    def test_bump_sets_bumped_at(self):
        tariff = _make_tariff('cb_bump', 'bump', '29.00', 0)
        payment = self._create_payment(tariff)
        cb = self._make_callback(payment)
        self.client.post('/api/v1/payments/liqpay/callback/', cb)
        self.listing.refresh_from_db()
        self.assertIsNotNone(self.listing.bumped_at)

    def test_renew_revives_expired_listing(self):
        self.listing.status = LocalListing.Status.EXPIRED
        self.listing.expires_at = timezone.now() - timedelta(days=1)
        self.listing.moderated_at = timezone.now() - timedelta(days=5)  # approved and not edited (B1)
        self.listing.save(update_fields=['status', 'expires_at', 'moderated_at'])
        tariff = _make_tariff('cb_renew2', 'renew', '49.00', 30)
        payment = self._create_payment(tariff)
        cb = self._make_callback(payment)
        self.client.post('/api/v1/payments/liqpay/callback/', cb)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.ACTIVE)

    def test_edit_expired_then_renew_callback_does_not_publish(self):
        # edit EXPIRED -> PENDING; a previously paid RENEW must not make an unverified listing ACTIVE
        self.listing.status = LocalListing.Status.EXPIRED
        self.listing.save(update_fields=['status'])
        payment = self._create_payment(_make_tariff('cb_renew3', 'renew', '49.00', 30))
        r = auth_client(self.owner).patch(
            f'/api/v1/local/listings/{self.listing.pk}/', {'price': '777000'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.client.post('/api/v1/payments/liqpay/callback/', self._make_callback(payment))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.PENDING)

    def test_renew_for_pending_listing_404(self):
        self.listing.status = LocalListing.Status.PENDING
        self.listing.save(update_fields=['status'])
        tariff = _make_tariff('cb_renew4', 'renew', '49.00', 30)
        r = auth_client(self.owner).post(
            f'/api/v1/local/listings/{self.listing.pk}/promote/', {'tariff': tariff.code}, format='json')
        self.assertEqual(r.status_code, 404)

    def test_duplicate_callback_idempotent(self):
        tariff = _make_tariff('cb_bump2', 'bump', '29.00', 0)
        payment = self._create_payment(tariff)
        cb = self._make_callback(payment)
        self.client.post('/api/v1/payments/liqpay/callback/', cb)
        self.listing.refresh_from_db()
        first_bumped = self.listing.bumped_at
        # Second call — payment already COMPLETED, callback ignored
        self.client.post('/api/v1/payments/liqpay/callback/', cb)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.bumped_at, first_bumped)


class TestCatalogTopSorting(APITestCase):
    def setUp(self):
        cache.clear()  # catalog throttle counters from previous classes (LocMem is not rolled back)
        self.region = _make_region('sort-обл')
        self.city = _make_city(self.region, 'sort-місто')
        self.owner = make_user('sort@test.com')

    def test_top_listing_appears_first(self):
        normal = _make_listing(self.owner, self.region, self.city,
                               status_val=LocalListing.Status.ACTIVE,
                               make='Звичайне')
        top = _make_listing(self.owner, self.region, self.city,
                            status_val=LocalListing.Status.ACTIVE,
                            make='Топове')
        top.promoted_until = timezone.now() + timedelta(days=7)
        top.save(update_fields=['promoted_until'])

        r = self.client.get('/api/v1/local/listings/')
        self.assertEqual(r.status_code, 200)
        ids = [item['id'] for item in r.data['results']]
        self.assertIn(top.id, ids)
        self.assertIn(normal.id, ids)
        self.assertLess(ids.index(top.id), ids.index(normal.id))


# ─── C2C-6: Contact protection ───────────────────────────────────────────────

class TestContactEndpoint(APITestCase):
    def setUp(self):
        cache.clear()  # catalog throttle counters from previous classes (LocMem is not rolled back)
        self.owner = make_user('cowner@test.com')
        self.buyer = make_user('cbuyer@test.com')
        self.region = _make_region('Контакт-область')
        self.city = _make_city(self.region, 'Контакт-місто')
        self.listing = _make_listing(
            self.owner, self.region, self.city,
            status_val=LocalListing.Status.ACTIVE,
            contact_phone='+380501234567',
        )

    def test_phone_not_in_list(self):
        r = self.client.get('/api/v1/local/listings/')
        results = r.data.get('results', [])
        self.assertTrue(results)
        for item in results:
            self.assertNotIn('contact_phone', item)

    def test_phone_not_in_detail(self):
        r = self.client.get(f'/api/v1/local/listings/{self.listing.pk}/')
        self.assertIsNone(r.data.get('contact_phone'))

    def test_contact_endpoint_anon_401(self):
        r = self.client.get(f'/api/v1/local/listings/{self.listing.pk}/contact/')
        self.assertEqual(r.status_code, 401)

    def test_contact_endpoint_auth_returns_phone(self):
        self.client = auth_client(self.buyer)
        r = self.client.get(f'/api/v1/local/listings/{self.listing.pk}/contact/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['contact_phone'], '+380501234567')

    def test_contact_endpoint_owner_returns_own_phone(self):
        self.client = auth_client(self.owner)
        r = self.client.get(f'/api/v1/local/listings/{self.listing.pk}/contact/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['contact_phone'], '+380501234567')

    def test_contact_endpoint_nonexistent_404(self):
        self.client = auth_client(self.buyer)
        r = self.client.get('/api/v1/local/listings/99999/contact/')
        self.assertEqual(r.status_code, 404)


# ─── C2C-6: Anti-spam in listings ────────────────────────────────────────────

class TestAntispamListing(CleanCacheTestCase, APITestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user('spam@test.com')
        self.region = _make_region('Спам-область')
        self.city = _make_city(self.region, 'Спам-місто')
        self.client = auth_client(self.user)

    def _post(self, description):
        payload = _listing_payload(self.region, self.city, description=description)
        return self.client.post('/api/v1/local/listings/', payload, format='json')

    def test_phone_in_description_flags_listing(self):
        r = self._post('Чудова машина, тел. +380501234567 для зв\'язку')
        self.assertEqual(r.status_code, 201)
        pk = r.data['id']
        listing = LocalListing.objects.get(pk=pk)
        self.assertTrue(listing.has_contact_in_text)
        self.assertEqual(listing.status, LocalListing.Status.PENDING)

    def test_url_in_description_flags_listing(self):
        r = self._post('Докладніше на https://olx.ua/listing/123')
        self.assertEqual(r.status_code, 201)
        listing = LocalListing.objects.get(pk=r.data['id'])
        self.assertTrue(listing.has_contact_in_text)

    def test_normal_numbers_do_not_flag(self):
        r = self._post('Рік 2020, пробіг 120000 км, двигун 2500 куб, ціна 450000 грн')
        self.assertEqual(r.status_code, 201)
        listing = LocalListing.objects.get(pk=r.data['id'])
        self.assertFalse(listing.has_contact_in_text)

    def test_year_not_flagged(self):
        r = self._post('Авто 2019 року, стан відмінний')
        self.assertEqual(r.status_code, 201)
        listing = LocalListing.objects.get(pk=r.data['id'])
        self.assertFalse(listing.has_contact_in_text)


# ─── C2C-6: User ban ─────────────────────────────────────────────────────────

class TestBannedUser(APITestCase):
    def setUp(self):
        self.banned = make_user('banned@test.com')
        self.region = _make_region('Бан-область')
        self.city = _make_city(self.region, 'Бан-місто')
        self.listing = _make_listing(
            self.banned, self.region, self.city,
            status_val=LocalListing.Status.ACTIVE,
        )
        self.banned.is_banned = True
        self.banned.is_active = False
        self.banned.save(update_fields=['is_banned', 'is_active'])
        LocalListing.objects.filter(
            owner=self.banned,
            status__in=[LocalListing.Status.ACTIVE, LocalListing.Status.PENDING],
        ).update(status=LocalListing.Status.HIDDEN)

    def test_banned_user_cannot_get_jwt(self):
        r = self.client.post('/api/v1/auth/token/', {
            'email': 'banned@test.com', 'password': TEST_PASSWORD
        }, format='json')
        self.assertEqual(r.status_code, 401)

    def test_banned_user_listings_hidden(self):
        r = self.client.get('/api/v1/local/listings/')
        ids = [item['id'] for item in r.data.get('results', [])]
        self.assertNotIn(self.listing.pk, ids)

    def test_banned_user_cannot_create_listing(self):
        self.client = auth_client(self.banned)
        payload = _listing_payload(self.region, self.city)
        r = self.client.post('/api/v1/local/listings/', payload, format='json')
        self.assertEqual(r.status_code, 401)


# ─── Listing visibility by status (detail + contact) ─────────────────────────

class TestListingVisibilityByStatus(APITestCase):
    """
    Three views of one entity used to have three different visibility rules:
    the list filtered ACTIVE, contact — ACTIVE+PENDING, and the detail did not filter
    at all. Because of this the admin action «сховати оголошення» (hide the listing) hid nothing.
    """

    def setUp(self):
        self.owner = make_user('vis_owner@test.com')
        self.stranger = make_user('vis_stranger@test.com')
        self.staff = make_moderator('vis_staff@test.com')
        self.region = Region.objects.create(name='Одеська', slug='odeska')
        self.city = City.objects.create(name='Одеса', slug='odesa', region=self.region)
        self.listing = _make_listing(self.owner, self.region, self.city)

    def _set_status(self, value):
        self.listing.status = value
        self.listing.save(update_fields=['status'])

    def _get_detail(self):
        return self.client.get(f'/api/v1/local/listings/{self.listing.pk}/')

    def test_anonymous_sees_only_active(self):
        for value in ['pending', 'rejected', 'hidden', 'expired', 'draft']:
            with self.subTest(status=value):
                self._set_status(value)
                self.assertEqual(self._get_detail().status_code, 404)

        self._set_status(LocalListing.Status.ACTIVE)
        self.assertEqual(self._get_detail().status_code, 200)

    def test_hidden_listing_unavailable_to_stranger(self):
        # This very scenario is what the hide_listing admin action must cover.
        self._set_status(LocalListing.Status.HIDDEN)
        self.client = auth_client(self.stranger)
        self.assertEqual(self._get_detail().status_code, 404)

    def test_owner_sees_own_listing_in_any_status(self):
        self.client = auth_client(self.owner)
        for value in ['pending', 'rejected', 'hidden', 'expired']:
            with self.subTest(status=value):
                self._set_status(value)
                self.assertEqual(self._get_detail().status_code, 200)

    def test_staff_sees_any_listing(self):
        self.client = auth_client(self.staff)
        self._set_status(LocalListing.Status.HIDDEN)
        self.assertEqual(self._get_detail().status_code, 200)

    def test_contact_not_exposed_before_moderation(self):
        # The phone must not be returned until the listing has passed moderation.
        self._set_status(LocalListing.Status.PENDING)
        self.client = auth_client(self.stranger)
        r = self.client.get(f'/api/v1/local/listings/{self.listing.pk}/contact/')
        self.assertEqual(r.status_code, 404)

    def test_contact_available_for_active(self):
        self._set_status(LocalListing.Status.ACTIVE)
        self.client = auth_client(self.stranger)
        r = self.client.get(f'/api/v1/local/listings/{self.listing.pk}/contact/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('contact_phone', r.data)


# ─── N+1 in the catalog ──────────────────────────────────────────────────────

class TestCatalogQueryCount(APITestCase):
    """
    The number of queries must not depend on the number of listings.

    Before the fix the serializer counted the seller badge with a separate COUNT for each
    item: a catalog of 20 listings made 23 queries, 20 of them identical.
    In the cabinet it was worse — there was also the average rating and the deal counter, i.e.
    three queries per item.
    """

    def setUp(self):
        cache.clear()  # catalog throttle counters from previous classes (LocMem is not rolled back)
        self.owner = make_user('qc_owner@test.com')
        self.region = _make_region('QC-область')
        self.city = _make_city(self.region, 'QC-місто')
        for i in range(5):
            _make_listing(self.owner, self.region, self.city, model=f'Model{i}')

    def test_catalog_query_count_is_flat(self):
        # COUNT for pagination + page ids + listing selection + image prefetch + price history prefetch.
        # The seller's statistics come as subqueries inside the main selection.
        with self.assertNumQueries(5):
            resp = self.client.get('/api/v1/local/listings/')
            _ = resp.data

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['count'], 5)

    def test_catalog_does_not_scale_with_listings(self):
        """Four times more listings — the same number of queries."""
        for i in range(15):
            _make_listing(self.owner, self.region, self.city, model=f'Extra{i}')

        with self.assertNumQueries(5):
            resp = self.client.get('/api/v1/local/listings/')
            _ = resp.data

        self.assertEqual(resp.data['count'], 20)

    def test_equal_sort_values_do_not_repeat_between_pages(self):
        for _ in range(20):
            _make_listing(self.owner, self.region, self.city)
        pages = [
            [row['id'] for row in self.client.get(f'/api/v1/local/listings/?ordering=year&page={n}').data['results']]
            for n in (1, 2)
        ]
        ids = pages[0] + pages[1]
        self.assertEqual(ids, sorted(ids, reverse=True))
        self.assertEqual(len(set(ids)), 25)

    def test_my_listings_query_count_is_flat(self):
        # The cabinet uses LocalListingOwnerSerializer — it also has the average
        # rating and the deal counter, i.e. the worst case before the fix.
        self.client = auth_client(self.owner)

        with self.assertNumQueries(7):  # +1: SiteSettings (reminder threshold for can_renew), +1: tab counters (9.14)
            resp = self.client.get('/api/v1/local/my-listings/')
            _ = resp.data

        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_seller_stats_still_correct(self):
        """The subqueries must count the same as the previous separate queries."""
        from deals.models import Deal

        listing = LocalListing.objects.filter(owner=self.owner).first()
        # 4.6: one confirmed deal per listing, so each deal gets its own listing.
        for i in range(3):
            Deal.objects.create(
                listing=listing if i == 0 else make_local_listing(self.owner),
                seller=self.owner,
                buyer=make_user(f'qc_buyer{i}@test.com'),
                status=Deal.Status.CONFIRMED,
            )

        resp = self.client.get(f'/api/v1/local/listings/{listing.pk}/')

        self.assertEqual(resp.data['seller_deal_count'], 3)
        # SELLER_BADGE_THRESHOLD defaults to 3
        self.assertTrue(resp.data['seller_has_badge'])


class TestOwnerNameAndIsOwner(APITestCase):
    """Task 1.9 (05-S3, 10-S1): owner_name without email, is_owner only for the owner."""

    def setUp(self):
        self.region = _make_region('Імена область')
        self.city = _make_city(self.region, 'Імена місто')
        self.owner = make_user('hidden.owner@example.com')
        self.listing = _make_listing(self.owner, self.region, self.city)
        self.detail = f'/api/v1/local/listings/{self.listing.pk}/'

    def test_nameless_owner_is_anonymous_in_list_and_detail(self):
        lst = self.client.get('/api/v1/local/listings/')
        self.assertEqual(lst.status_code, 200)
        self.assertEqual(lst.data['results'][0]['owner_name'], 'Користувач')
        det = self.client.get(self.detail)
        self.assertEqual(det.data['owner_name'], 'Користувач')
        self.assertNotIn('hidden.owner', det.content.decode())
        self.assertNotIn('hidden.owner', lst.content.decode())

    def test_named_owner_short_form(self):
        self.owner.first_name, self.owner.last_name = 'Олена', 'Коваль'
        self.owner.save()
        lst = self.client.get('/api/v1/local/listings/')
        self.assertEqual(lst.data['results'][0]['owner_name'], 'Олена К.')
        self.assertEqual(self.client.get(self.detail).data['owner_name'], 'Олена К.')

    def test_is_owner_true_only_for_owner(self):
        self.assertIs(auth_client(self.owner).get(self.detail).data['is_owner'], True)

    def test_is_owner_false_for_other_user(self):
        self.assertIs(auth_client(make_user()).get(self.detail).data['is_owner'], False)

    def test_is_owner_false_for_anonymous(self):
        self.assertIs(self.client.get(self.detail).data['is_owner'], False)


class TestModerationAuditLog(APITestCase):
    """1.13: moderation writes the journal; repeated moderation does not overwrite past records."""

    def setUp(self):
        self.moderator = make_moderator()
        self.listing = make_local_listing(make_user(), status=LocalListing.Status.PENDING)

    def test_approve_and_reject_logged_history_kept(self):
        from audit.models import AuditAction, AuditLog
        with patch('local_listings.services._notify_owner'):
            approve_listing(self.listing, self.moderator)
            reject_listing(self.listing, self.moderator, 'Фото не того авто')
        rows = AuditLog.objects.filter(target_type='local_listings.locallisting', target_id=str(self.listing.pk))
        approve = rows.get(action=AuditAction.LISTING_APPROVE)
        reject = rows.get(action=AuditAction.LISTING_REJECT)
        self.assertEqual(approve.actor, self.moderator)
        self.assertEqual(approve.before, {'status': 'pending'})
        self.assertEqual(approve.after, {'status': 'active'})
        self.assertEqual(reject.reason, 'Фото не того авто')
        self.assertEqual(reject.before, {'status': 'active'})
        self.assertEqual(reject.actor_role_snapshot, 'moderator')

    def test_audit_failure_rolls_back_moderation(self):
        with patch('audit.services.AuditLog.objects.create', side_effect=RuntimeError('db down')), \
                patch('local_listings.services._notify_owner') as notify:
            with self.assertRaisesMessage(RuntimeError, 'db down'):
                approve_listing(self.listing, self.moderator)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.PENDING)
        notify.assert_not_called()


class TestModerationRaceWithBlock(APITestCase):
    """Review 1.13: a listing hidden by a block after the selection does not become active."""

    def test_stale_pending_not_approved_after_block(self):
        from audit.models import AuditAction, AuditLog
        from users.services import block_user
        owner = make_user()
        listing = make_local_listing(owner, status=LocalListing.Status.PENDING)
        stale = LocalListing.objects.get(pk=listing.pk)  # action selection before locking
        block_user(owner, None, 'Спам')
        with patch('local_listings.services._notify_owner') as notify:
            approve_listing(stale, make_moderator())
            reject_listing(stale, make_moderator(), 'x')
        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.BLOCKED)
        notify.assert_not_called()
        self.assertFalse(AuditLog.objects.filter(
            action__in=[AuditAction.LISTING_APPROVE, AuditAction.LISTING_REJECT]).exists())

    def test_banned_owner_pending_not_approved(self):
        owner = make_user(is_banned=True)
        listing = make_local_listing(owner, status=LocalListing.Status.PENDING)
        with patch('local_listings.services._notify_owner'):
            approve_listing(listing, make_moderator())
        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.PENDING)


# ─── Task 4.2: listing form ──────────────────────────────────────────────────

@override_settings(C2C_PUBLIC_POSTING_ENABLED=True)
class TestListingForm42(APITestCase):
    PHONE = '+380501112233'

    def setUp(self):
        cache.clear()
        self.owner = make_user()
        self.listing = make_local_listing(self.owner, status=LocalListing.Status.ACTIVE,
                                          price='15000', contact_phone=self.PHONE, description='Гарне авто')
        self.url = f'/api/v1/local/listings/{self.listing.pk}/'
        self.client_owner = auth_client(self.owner)

    def _patch(self, data):
        return self.client_owner.patch(self.url, data, format='json')

    # 10-Q1
    def test_patch_without_phone_keeps_phone(self):
        resp = self._patch({'price': '16000'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.contact_phone, self.PHONE)

    def test_patch_empty_phone_rejected(self):
        resp = self._patch({'contact_phone': ''})
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('contact_phone', resp.json())
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.contact_phone, self.PHONE)

    def test_patch_garbage_phone_rejected(self):
        resp = self._patch({'contact_phone': 'abc'})
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('contact_phone', resp.json())

    def test_patch_local_phone_format_accepted(self):
        resp = self._patch({'contact_phone': '0671234567'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()['contact_phone'], '+380671234567')

    def test_owner_detail_returns_phone(self):
        resp = self.client_owner.get(f'/api/v1/local/my-listings/{self.listing.pk}/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()['contact_phone'], self.PHONE)

    def test_owner_detail_hidden_from_others(self):
        resp = auth_client(make_user()).get(f'/api/v1/local/my-listings/{self.listing.pk}/')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_owner_detail_anonymous_401(self):
        resp = APIClient().get(f'/api/v1/local/my-listings/{self.listing.pk}/')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_public_detail_hides_phone_even_for_owner(self):
        resp = self.client_owner.get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIsNone(resp.json()['contact_phone'])

    # 10-Q3
    def test_phone_only_change_keeps_active(self):
        self._patch({'contact_phone': '+380671234567'})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.ACTIVE)

    def test_same_values_keep_active(self):
        self._patch({'year': 2020, 'price': '15000.00',
                     'description': '  Гарне авто  ', 'contact_phone': self.PHONE})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.ACTIVE)

    def test_changed_price_goes_to_pending(self):
        self._patch({'price': '15500'})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.PENDING)

    # 05-Q10
    def test_is_owner_flag(self):
        self.assertTrue(self.client_owner.get(self.url).json()['is_owner'])
        self.assertFalse(auth_client(make_user()).get(self.url).json()['is_owner'])
        self.assertFalse(APIClient().get(self.url).json()['is_owner'])

    # 10-Q4
    @override_settings(ANTISPAM_MODE='hard')
    def test_create_with_contact_in_description_field_error(self):
        region, city = make_region_city()
        resp = auth_client(make_user()).post('/api/v1/local/listings/', {
            **REQUIRED_SPECS, **catalog_ids('BMW', 'X5'), 'year': 2019, 'mileage_km': 1000, 'fuel_type': 'petrol',
            'transmission': 'auto', 'body_type': 'suv', 'price': '20000', 'currency': 'USD',
            'price_type': 'fixed', 'region': region.pk, 'city': city.pk, 'agreed_to_rules': True, 'legal_confirmed': True,
            'description': 'Дзвоніть +380501234567', 'contact_phone': self.PHONE,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('description', resp.json())

    @override_settings(LOCAL_LISTING_MAX_ACTIVE=1)
    def test_active_limit_is_non_field_error(self):
        region, city = make_region_city()
        resp = self.client_owner.post('/api/v1/local/listings/', {
            **REQUIRED_SPECS, **catalog_ids('BMW', 'X5'), 'year': 2019, 'mileage_km': 1000, 'fuel_type': 'petrol',
            'transmission': 'auto', 'body_type': 'suv', 'price': '20000', 'currency': 'USD',
            'price_type': 'fixed', 'region': region.pk, 'city': city.pk, 'agreed_to_rules': True, 'legal_confirmed': True,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('ліміт', resp.json()['non_field_errors'][0])

    @override_settings(LOCAL_LISTING_MAX_ACTIVE=1)
    def test_active_limit_not_applied_to_staff(self):
        staff = make_staff()
        make_local_listing(staff)
        region, city = make_region_city()
        resp = auth_client(staff).post('/api/v1/local/listings/', {
            **REQUIRED_SPECS, **catalog_ids('BMW', 'X5'), 'year': 2019, 'mileage_km': 1000, 'fuel_type': 'petrol',
            'transmission': 'auto', 'body_type': 'suv', 'price': '20000', 'currency': 'USD',
            'price_type': 'fixed', 'region': region.pk, 'city': city.pk, 'agreed_to_rules': True, 'legal_confirmed': True,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)


class TestLocalConfig42(APITestCase):

    @override_settings(LOCAL_LISTING_MAX_PHOTOS=7, LOCAL_LISTING_PHOTO_MAX_SIZE_MB=3, LOCAL_LISTING_MAX_ACTIVE=4,
                       C2C_PUBLIC_POSTING_ENABLED=False)
    def test_config_values_and_posting_flag(self):
        data = APIClient().get('/api/v1/local/config/').json()
        self.assertEqual(data['max_photos'], 7)
        self.assertEqual(data['photo_max_size_mb'], 3)
        self.assertEqual(data['max_active_listings'], 4)
        self.assertIn('image/jpeg', data['allowed_types'])
        self.assertFalse(data['posting_open'])
        self.assertEqual(set(data), set(LocalConfigSerializer().fields))  # the schema names every field
        self.assertFalse(auth_client(make_user()).get('/api/v1/local/config/').json()['posting_open'])
        self.assertTrue(auth_client(make_staff()).get('/api/v1/local/config/').json()['posting_open'])

    @override_settings(C2C_PUBLIC_POSTING_ENABLED=True)
    def test_posting_open_when_flag_on(self):
        self.assertTrue(auth_client(make_user()).get('/api/v1/local/config/').json()['posting_open'])


@override_settings(C2C_PUBLIC_POSTING_ENABLED=True)
class TestListingForm42Review(APITestCase):
    """Review 4.2: rights of the owner endpoint, currency is substantive, the limit for a broker."""

    def setUp(self):
        cache.clear()
        self.listing = make_local_listing(make_user(), contact_phone='+380501112233', currency='UAH')
        self.url = f'/api/v1/local/my-listings/{self.listing.pk}/'

    def test_moderator_sees_foreign_listing_with_phone(self):
        resp = auth_client(make_moderator()).get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()['contact_phone'], '+380501112233')

    def test_broker_and_plain_staff_get_404(self):
        from tests.factories import make_broker
        self.assertEqual(auth_client(make_broker()).get(self.url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(auth_client(make_staff()).get(self.url).status_code, status.HTTP_404_NOT_FOUND)

    def test_currency_change_goes_to_pending(self):
        resp = auth_client(self.listing.owner).patch(
            f'/api/v1/local/listings/{self.listing.pk}/', {'currency': 'USD'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.PENDING)

    @override_settings(LOCAL_LISTING_MAX_ACTIVE=1)
    def test_broker_is_limited(self):
        from tests.factories import make_broker
        broker = make_broker()
        make_local_listing(broker)
        region, city = make_region_city()
        resp = auth_client(broker).post('/api/v1/local/listings/', {
            **REQUIRED_SPECS, **catalog_ids('BMW', 'X5'), 'year': 2019, 'mileage_km': 1000, 'fuel_type': 'petrol',
            'transmission': 'auto', 'body_type': 'suv', 'price': '20000', 'currency': 'USD',
            'price_type': 'fixed', 'region': region.pk, 'city': city.pk, 'agreed_to_rules': True, 'legal_confirmed': True,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('non_field_errors', resp.json())


# ─── 4.4: catalog query validation, multi-currency price, indexes ─────────────

CATALOG_URL = '/api/v1/local/listings/'


class CatalogQueryValidationTests(APITestCase):
    """05-Q4 / B6: invalid catalog parameters answer 400 with the field name, never 500 or silent ignore."""

    def test_invalid_values_give_400_with_field_key(self):
        cases = {
            'price_min': 'abc', 'price_max': '--', 'year_min': 'xx', 'year_max': '2020.5', 'region': 'abc',
            'city': 'abc', 'mileage_max': 'abc', 'ordering': 'hack', 'price_currency': 'GBP',
            'fuel_type': 'plutonium', 'transmission': 'warp', 'body_type': 'tank', 'make': 'x' * 101,
        }
        for name, bad in cases.items():
            with self.subTest(param=name, value=bad):
                resp = APIClient().get(CATALOG_URL, {name: bad})
                self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(list(resp.json()), [name])

    def test_blank_and_unknown_params_are_ignored(self):
        resp = APIClient().get(CATALOG_URL, {'price_min': '', 'region': '', 'ordering': '', 'utm_source': 'x'})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_nul_character_is_rejected(self):
        resp = APIClient().get(CATALOG_URL, {'make': 'To\x00yota'})
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_valid_choice_and_ordering_work(self):
        for ordering in ('price', '-price', 'created_at', '-created_at'):
            with self.subTest(ordering=ordering):
                resp = APIClient().get(CATALOG_URL, {'ordering': ordering, 'fuel_type': 'petrol'})
                self.assertEqual(resp.status_code, status.HTTP_200_OK)


class CatalogMultiCurrencyTests(CleanCacheTestCase):
    """05-Q3: prices of UAH/USD/EUR listings are compared in one currency by the latest exchange rates."""

    @classmethod
    def setUpTestData(cls):
        today = timezone.localdate()
        ExchangeRate.objects.create(from_currency='USD', to_currency='UAH', rate=Decimal('40'), date=today)
        ExchangeRate.objects.create(from_currency='EUR', to_currency='UAH', rate=Decimal('44'), date=today)
        owner = make_user()
        # in UAH: 400 000 / 400 000 / 396 000
        cls.uah = make_local_listing(owner, price='400000', currency='UAH')
        cls.usd = make_local_listing(owner, price='10000', currency='USD')
        cls.eur = make_local_listing(owner, price='9000', currency='EUR')

    def _ids(self, **params):
        resp = APIClient().get(CATALOG_URL, params)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        return [row['id'] for row in resp.json()['results']]

    def test_price_max_in_default_uah_uses_rates(self):
        self.assertEqual(self._ids(price_max='398000'), [self.eur.pk])

    def test_price_min_in_default_uah_uses_rates(self):
        self.assertCountEqual(self._ids(price_min='399000'), [self.uah.pk, self.usd.pk])

    def test_price_currency_usd_converts_bounds(self):
        # 400 000 UAH = 10 000 USD, 9 000 EUR = 9 900 USD
        self.assertCountEqual(self._ids(price_currency='USD', price_max='10000'), [self.uah.pk, self.usd.pk, self.eur.pk])
        self.assertCountEqual(self._ids(price_currency='USD', price_max='9950'), [self.eur.pk])

    def test_price_currency_eur_converts_bounds(self):
        # 396 000 UAH = 9 000 EUR
        self.assertEqual(self._ids(price_currency='EUR', price_max='9001'), [self.eur.pk])

    def test_ordering_by_price_uses_uah_amount(self):
        LocalListing.objects.filter(pk=self.usd.pk).update(price=Decimal('10100'))  # 404 000 UAH
        self.assertEqual(self._ids(ordering='price'), [self.eur.pk, self.uah.pk, self.usd.pk])
        self.assertEqual(self._ids(ordering='-price'), [self.usd.pk, self.uah.pk, self.eur.pk])

    def test_currency_without_rate_is_excluded_from_filter_and_sorted_last_with_warning(self):
        ExchangeRate.objects.filter(from_currency='EUR').delete()
        cache.clear()
        with self.assertLogs('local_listings.filters', level='WARNING') as logs:
            ids = self._ids(price_max='1000000')
        self.assertCountEqual(ids, [self.uah.pk, self.usd.pk])
        self.assertIn('EUR', logs.output[0])
        with self.assertLogs('local_listings.filters', level='WARNING'):
            ordered = self._ids(ordering='price')
        self.assertEqual(ordered[-1], self.eur.pk)

    def test_filter_currency_without_rate_returns_nothing(self):
        ExchangeRate.objects.filter(to_currency='UAH', from_currency='EUR').delete()
        cache.clear()
        with self.assertLogs('local_listings.filters', level='WARNING'):
            self.assertEqual(self._ids(price_currency='EUR', price_max='1000000'), [])

    def test_response_has_rates_date_the_oldest_used_rate(self):
        ExchangeRate.objects.filter(from_currency='EUR').update(date=timezone.localdate() - timedelta(days=3))
        cache.clear()
        resp = APIClient().get(CATALOG_URL)
        self.assertEqual(
            resp.json()['price_currency_rates_date'], (timezone.localdate() - timedelta(days=3)).isoformat())

    def test_rates_date_is_null_without_rates(self):
        ExchangeRate.objects.all().delete()
        cache.clear()
        resp = APIClient().get(CATALOG_URL)
        self.assertIsNone(resp.json()['price_currency_rates_date'])

    def test_cross_rate_via_usd_is_used_without_direct_pair(self):
        ExchangeRate.objects.filter(from_currency='EUR').delete()
        ExchangeRate.objects.create(from_currency='EUR', to_currency='USD', rate=Decimal('1.1'), date=timezone.localdate())
        cache.clear()
        self.assertEqual(self._ids(price_max='398000'), [self.eur.pk])  # 9000 EUR * 1.1 * 40 = 396 000


class CatalogVisibilityTests(APITestCase):
    """G1.3 / 05-Q13: only active, not expired listings are in the catalog."""

    def test_non_public_statuses_and_expired_are_excluded(self):
        owner = make_user()
        shown = make_local_listing(owner)
        for st in (LocalListing.Status.BLOCKED, LocalListing.Status.DELETED, LocalListing.Status.HIDDEN,
                   LocalListing.Status.PENDING, LocalListing.Status.EXPIRED, LocalListing.Status.SOLD):
            make_local_listing(owner, status=st)
        make_local_listing(owner, expires_at=timezone.now() - timedelta(hours=1))
        ids = [row['id'] for row in APIClient().get(CATALOG_URL).json()['results']]
        self.assertEqual(ids, [shown.pk])


class CatalogIndexTests(TransactionTestCase):
    """Н-14a / 04-Q7: indexes exist (checked by column set, not name), migrations are clean and reversible."""

    @staticmethod
    def _index_columns(model):
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(cursor, model._meta.db_table)
        return {tuple(info['columns']) for info in constraints.values() if info['index']}

    def test_local_listing_indexes(self):
        columns = self._index_columns(LocalListing)
        self.assertIn(('status', 'created_at'), columns)
        self.assertIn(('mileage_km',), columns)
        self.assertIn(('city_id',), columns)  # FK index already covers city: no extra index is added

    def test_imported_listing_and_shipment_indexes(self):
        self.assertIn(('channel', 'created_at'), self._index_columns(Listing))
        self.assertIn(('status',), self._index_columns(Shipment))

    def test_models_and_migrations_are_in_sync(self):
        call_command('makemigrations', check=True, dry_run=True, stdout=io.StringIO(), stderr=io.StringIO())

    def test_migrate_back_and_forward_keeps_rows_and_catalog_result(self):
        owner = make_user()
        make_local_listing(owner, mileage_km=50000)
        make_local_listing(owner, mileage_km=150000)
        make_local_listing(owner, mileage_km=90000)
        url = '/api/v1/local/listings/?mileage_max=100000&ordering=-created_at'

        def snapshot():
            cache.clear()  # cached exchange rates would save the second run a query
            with CaptureQueriesContext(connection) as queries:
                ids = [row['id'] for row in APIClient().get(url).json()['results']]
            return ids, len(queries)

        before = snapshot()
        self.assertEqual(len(before[0]), 2)
        try:
            call_command('migrate', 'local_listings', '0020', verbosity=0)
            self.assertNotIn(('mileage_km',), self._index_columns(LocalListing))
            self.assertEqual(LocalListing.objects.count(), 3)
        finally:
            call_command('migrate', verbosity=0)
        self.assertIn(('mileage_km',), self._index_columns(LocalListing))
        self.assertEqual(LocalListing.objects.count(), 3)
        self.assertEqual(snapshot(), before)
