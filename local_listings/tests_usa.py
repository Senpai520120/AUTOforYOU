"""4.11: «brought from the USA», VIN, auction history link. No network at all."""
from unittest.mock import patch

from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from tests.factories import (
    REQUIRED_SPECS,
    auth_client,
    catalog_ids,
    make_local_listing,
    make_region_city,
    make_staff,
    make_user,
)

from .models import AuctionHost, LocalListing
from .services import ListingNotReadyError, approve_listing
from .validators import _public_host

URL = '/api/v1/local/listings/'
VIN = '1HGCM82633A004352'
LINK = 'https://auction.example.com/lot/0671234567'


class TestPublicHost(SimpleTestCase):
    def test_only_public_https_hosts(self):
        self.assertEqual(_public_host(LINK), 'auction.example.com')
        for url in (
            'http://example.com', 'javascript:alert(1)', 'data:text/html,x', 'ftp://example.com', '//example.com',
            'https://user:pass@example.com', 'https://127.0.0.1', 'https://10.0.0.1/x', 'https://[::1]/',
            'https://localhost', 'https://a.localhost', 'https://2130706433', 'https://127.1', 'https://0x7f.0x1',
            'https://exa mple.com', 'https://', 'https://evil.com\\@example.com', 'https://[bad',
        ):
            with self.subTest(url=url):
                self.assertEqual(_public_host(url), '')


class TestSubmission(APITestCase):
    def setUp(self):
        cache.clear()  # listing creation is throttled per user id, and ids repeat between tests
        self.region, self.city = make_region_city()
        self.user = make_user()
        self.client = auth_client(self.user)

    def post(self, **kw):
        return self.client.post(URL, {
            **REQUIRED_SPECS, **catalog_ids(), 'year': 2015, 'mileage_km': 1000, 'price': '5000', 'currency': 'USD',
            'fuel_type': 'petrol', 'transmission': 'manual', 'body_type': 'sedan', 'region': self.region.pk,
            'city': self.city.pk, 'contact_phone': '+380501234567', 'agreed_to_rules': True, 'legal_confirmed': True,
            **kw,
        }, format='json')

    def test_vin_is_normalised_and_the_badge_accepted(self):
        with patch('socket.socket.connect') as connect, patch('httpx.get') as get:
            resp = self.post(import_origin='usa', vin=f' {VIN.lower()} ', auction_history_url=LINK)
            self.assertEqual(resp.status_code, 201, resp.content)
            self.client.get(f'{URL}{resp.json()["id"]}/')
        connect.assert_not_called()
        get.assert_not_called()
        listing = LocalListing.objects.get()
        self.assertEqual((listing.vin, listing.import_origin, listing.auction_history_url), (VIN, 'usa', LINK))

    def test_badge_needs_a_vin_and_without_the_tick_there_is_none(self):
        resp = self.post(import_origin='usa')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()['vin'], ['Для позначки «Пригнано зі США» вкажіть VIN'])
        self.assertEqual(self.post().status_code, 201)
        self.assertEqual(LocalListing.objects.get().import_origin, '')

    def test_bad_vin(self):
        for vin in (VIN[:-1], VIN + '1', 'I' + VIN[1:], VIN[:8] + ' ' + VIN[9:]):
            with self.subTest(vin=vin):
                resp = self.post(vin=vin)
                self.assertEqual(resp.status_code, 400)
                self.assertIn('vin', resp.json())

    def test_taken_vin_gets_the_same_answer_as_a_free_one(self):
        make_local_listing(make_user(), vin=VIN)
        taken, free = self.post(vin=VIN), self.post(vin='1HGCM82633A004353')
        self.assertEqual((taken.status_code, free.status_code), (201, 201))
        self.assertEqual(self.without(taken.json(), 'id', 'vin', 'created_at', 'updated_at'),
                         self.without(free.json(), 'id', 'vin', 'created_at', 'updated_at'))
        self.assertEqual(LocalListing.objects.get(pk=taken.json()['id']).status, LocalListing.Status.PENDING)

    def test_patch_never_tells_a_used_vin_from_a_free_one(self):
        statuses = (LocalListing.Status.ACTIVE, LocalListing.Status.PENDING, LocalListing.Status.BLOCKED)
        listing = make_local_listing(self.user, status=LocalListing.Status.PENDING)
        answers = []
        for number in range(20):
            vin = f'1HGCM82633A0100{number:02d}'
            if number % 2:
                make_local_listing(make_user(), vin=vin, status=statuses[number // 2 % 3])
            cache.clear()
            resp = self.client.patch(f'{URL}{listing.pk}/', {'vin': vin}, format='json')
            answers.append((resp.status_code, self.without(resp.json(), 'vin')))
        self.assertEqual(answers[0][0], 200)
        self.assertEqual(answers, [answers[0]] * 20)

    @staticmethod
    def without(data, *keys):
        return {key: value for key, value in data.items() if key not in keys}

    def test_hidden_listing_with_a_taken_vin_returns_through_the_moderator(self):
        hidden = make_local_listing(self.user, status=LocalListing.Status.HIDDEN, vin=VIN, moderated_at=timezone.now())
        url = f'{URL}{hidden.pk}/'
        other = make_local_listing(make_user(), vin=VIN)
        for other_status, expected in (('active', 'pending'), ('sold', 'active')):
            LocalListing.objects.filter(pk=other.pk).update(status=other_status)
            LocalListing.objects.filter(pk=hidden.pk).update(status='hidden')
            self.assertEqual(self.client.patch(url, {'status': 'active'}, format='json').status_code, 200)
            hidden.refresh_from_db()
            self.assertEqual(hidden.status, expected)

    def test_second_listing_with_the_vin_is_not_approved(self):
        make_local_listing(make_user(), vin=VIN)
        pending = make_local_listing(self.user, status=LocalListing.Status.PENDING, vin=VIN)
        with self.assertRaisesMessage(ListingNotReadyError, 'таким VIN'):
            approve_listing(pending, make_staff())

    def test_bad_link_and_allowlist(self):
        self.assertIn('auction_history_url', self.post(auction_history_url='javascript:alert(1)').json())
        AuctionHost.objects.create(domain='Example.com')
        resp = self.post(auction_history_url='https://notexample.com/lot')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('auction_history_url', resp.json())
        self.assertEqual(self.post(auction_history_url=LINK).status_code, 201)

    @override_settings(ANTISPAM_MODE='hard')
    def test_messenger_link_is_refused_a_lot_number_is_not_a_phone(self):
        self.assertIn('auction_history_url', self.post(auction_history_url='https://t.me/some_seller').json())
        self.assertEqual(self.post(auction_history_url=LINK).status_code, 201)

    def test_clearing_the_vin_of_a_badged_listing_is_refused_new_link_goes_to_moderation(self):
        listing = make_local_listing(self.user, vin=VIN, import_origin='usa')
        url = f'{URL}{listing.pk}/'
        self.assertEqual(self.client.patch(url, {'vin': ''}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(url, {'auction_history_url': LINK}, format='json').status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.PENDING)

    def test_someone_else_cannot_change_it(self):
        listing = make_local_listing(make_user())
        resp = self.client.patch(f'{URL}{listing.pk}/', {'vin': VIN}, format='json')
        self.assertEqual(resp.status_code, 403)


class TestPublicOutput(APITestCase):
    def setUp(self):
        self.listing = make_local_listing(make_user(), vin=VIN, import_origin='usa', show_vin=True)
        make_local_listing(make_user())
        self.url = f'{URL}{self.listing.pk}/'

    def test_vin_is_masked_for_others(self):
        for client in (self.client, auth_client(make_user())):
            self.assertEqual(client.get(self.url).json()['vin'], '***********004352')
        self.assertNotIn(VIN, self.client.get(URL).content.decode())

    def test_link_with_the_vin_is_hidden_from_others(self):
        link = f'https://auction.example.com/lot/{VIN.lower()}'
        LocalListing.objects.filter(pk=self.listing.pk).update(auction_history_url=link)
        self.assertEqual(self.client.get(self.url).json()['auction_history_url'], '')
        self.assertNotIn(VIN.lower(), self.client.get(URL).content.decode())
        self.assertEqual(auth_client(self.listing.owner).get(self.url).json()['auction_history_url'], link)
        with override_settings(LISTING_SHOW_VIN=True):
            self.assertEqual(self.client.get(self.url).json()['auction_history_url'], link)
        LocalListing.objects.filter(pk=self.listing.pk).update(auction_history_url=LINK)
        self.assertEqual(self.client.get(self.url).json()['auction_history_url'], LINK)

    def test_owner_and_moderator_see_it_in_full(self):
        moderator = make_staff()
        moderator.user_permissions.add(Permission.objects.get(codename='moderate_locallisting'))
        for user in (self.listing.owner, moderator):
            self.assertEqual(auth_client(user).get(self.url).json()['vin'], VIN)
        mine = auth_client(self.listing.owner).get(reverse('local-my-listing-detail', args=[self.listing.pk]))
        self.assertEqual(mine.json()['vin'], VIN)

    @override_settings(LISTING_SHOW_VIN=True)
    def test_setting_opens_the_vin(self):
        self.assertEqual(self.client.get(self.url).json()['vin'], VIN)

    def test_filter(self):
        rows = self.client.get(URL, {'imported_from_usa': 'true'}).json()['results']
        self.assertEqual([r['id'] for r in rows], [self.listing.pk])


class TestAdminForms(APITestCase):
    def test_add_and_change_forms_render_with_the_new_fields(self):
        self.client.force_login(make_staff(is_superuser=True))
        listing = make_local_listing(make_user(), vin=VIN)
        for url in ('/admin/local_listings/locallisting/add/', f'/admin/local_listings/locallisting/{listing.pk}/change/',
                    '/admin/local_listings/auctionhost/add/'):
            self.assertEqual(self.client.get(url).status_code, 200, url)
