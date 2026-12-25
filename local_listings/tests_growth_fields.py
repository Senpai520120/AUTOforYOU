"""9.1: power, taxi, owners, exchange, VIN and plate privacy, one ad per VIN. No network."""
from unittest import skipUnless
from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from instagram.content import caption
from saved_searches.models import SavedSearch
from saved_searches.tasks import _matching_listings
from telegram_bot.channel import post_content
from tests.factories import (
    REQUIRED_SPECS,
    auth_client,
    catalog_ids,
    make_local_listing,
    make_moderator,
    make_region_city,
    make_staff,
    make_user,
)
from tests.races import overtaken
from users.export import build_user_export
from users.services import anonymize_user

from .models import BlockedSource, LocalListing
from .moderation_hints import collect_hints
from .services import VIN_OWN_DUPLICATE, ListingNotReadyError, approve_listing, unblock_listings_of_user

URL = '/api/v1/local/listings/'
VIN = '1HGCM82633A004352'
PLATE = 'AA1234BB'
Status = LocalListing.Status


def listing_body(region, city, **kw):
    return {
        **REQUIRED_SPECS, **catalog_ids(), 'year': 2015, 'mileage_km': 1000, 'price': '5000', 'currency': 'USD',
        'fuel_type': 'petrol', 'transmission': 'manual', 'body_type': 'sedan', 'region': region.pk, 'city': city.pk,
        'contact_phone': '+380501234567', 'agreed_to_rules': True, 'legal_confirmed': True, **kw,
    }


class ApiCase(APITestCase):
    def setUp(self):
        cache.clear()  # creation and edits are throttled per user id, and ids repeat between tests
        self.region, self.city = make_region_city()
        self.user = make_user()
        self.client = auth_client(self.user)

    def post(self, **kw):
        return self.client.post(URL, listing_body(self.region, self.city, **kw), format='json')

    def patch(self, listing, **data):
        return self.client.patch(f'{URL}{listing.pk}/', data, format='json')


class TestNewFields(ApiCase):
    def test_all_optional(self):
        self.assertEqual(self.post().status_code, 201)
        ad = LocalListing.objects.get()
        self.assertEqual(
            (ad.engine_power_hp, ad.was_taxi, ad.owners_count, ad.exchange, ad.exchange_note, ad.plate_number,
             ad.show_vin, ad.show_plate),
            (None, None, None, None, '', '', False, False),
        )

    def test_saved_and_normalised(self):
        resp = self.post(engine_power_hp=150, was_taxi=False, owners_count=2, exchange=True,
                         exchange_note='на кросовер', plate_number=' аа 1234-вв ', show_plate=True)
        self.assertEqual(resp.status_code, 201, resp.content)
        ad = LocalListing.objects.get()
        self.assertEqual(
            (ad.engine_power_hp, ad.was_taxi, ad.owners_count, ad.exchange, ad.exchange_note, ad.plate_number),
            (150, False, 2, True, 'на кросовер', PLATE),
        )

    def test_bad_values(self):
        for field, value in (('engine_power_hp', 0), ('engine_power_hp', 2001), ('owners_count', 0),
                             ('owners_count', 100), ('plate_number', 'A1'), ('plate_number', 'ПРИВІТ1'),
                             ('plate_number', 'AA1234BB99'), ('exchange_note', 'x' * 201)):
            with self.subTest(field=field, value=value):
                cache.clear()
                resp = self.post(**{field: value, 'exchange': True})
                self.assertEqual(resp.status_code, 400)
                self.assertIn(field, resp.json())

    def test_no_wish_without_exchange(self):
        self.assertEqual(self.post(exchange=False, exchange_note='на кросовер').status_code, 201)
        self.assertEqual(LocalListing.objects.get().exchange_note, '')

    @override_settings(ANTISPAM_MODE='hard')
    def test_no_contacts_in_the_wish(self):
        resp = self.post(exchange=True, exchange_note='пишіть @some_seller_name')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('exchange_note', resp.json())


class TestRemoderation(ApiCase):
    def published(self, **kw):
        return make_local_listing(self.user, moderated_at=timezone.now(), **kw)

    def test_what_goes_back_to_the_moderator(self):
        for data in ({'vin': VIN}, {'plate_number': PLATE}, {'was_taxi': True}, {'owners_count': 3},
                     {'exchange': True, 'exchange_note': 'на бус'}):
            with self.subTest(data=data):
                ad = self.published()
                self.assertEqual(self.patch(ad, **data).status_code, 200)
                ad.refresh_from_db()
                self.assertEqual(ad.status, Status.PENDING)
                ad.delete()

    def test_what_stays_published(self):
        ad = self.published(vin=VIN, exchange=True, exchange_note='на бус')
        for data in ({'engine_power_hp': 100}, {'show_vin': True}, {'exchange': False}):
            with self.subTest(data=data):
                self.assertEqual(self.patch(ad, **data).status_code, 200)
                ad.refresh_from_db()
                self.assertEqual(ad.status, Status.ACTIVE)
        self.assertEqual(ad.exchange_note, '')


class TestPrivacy(ApiCase):
    """A hidden VIN or plate reaches only the owner and a moderator."""

    def setUp(self):
        super().setUp()
        self.ad = make_local_listing(make_user(), vin=VIN, plate_number=PLATE, import_origin='usa')
        self.url = f'{URL}{self.ad.pk}/'

    def assert_hidden(self, response):
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        for secret in (VIN, VIN[-6:], PLATE):
            self.assertNotIn(secret, body)

    def test_detail_list_and_compare(self):
        anonymous = auth_client(make_user())
        anonymous.credentials()
        for client in (anonymous, auth_client(make_user())):
            self.assert_hidden(client.get(self.url))
            self.assert_hidden(client.get(URL))
            self.assert_hidden(client.get(URL, {'ids': str(self.ad.pk)}))
        data = self.client.get(self.url).json()
        self.assertEqual((data['vin'], data['plate_number']), ('', ''))
        self.assertNotIn('show_vin', data)

    def test_search_does_not_find_by_them(self):
        for text in (VIN, PLATE):
            with self.subTest(text=text):
                self.assertEqual(self.client.get(URL, {'search': text}).json()['results'], [])
        self.assertNotIn(VIN.lower(), self.ad.search_key)

    def test_each_mark_opens_its_own_value(self):
        LocalListing.objects.filter(pk=self.ad.pk).update(show_plate=True)
        data = self.client.get(self.url).json()
        self.assertEqual((data['vin'], data['plate_number']), ('', PLATE))
        LocalListing.objects.filter(pk=self.ad.pk).update(show_plate=False, show_vin=True)
        data = self.client.get(self.url).json()
        self.assertEqual((data['vin'], data['plate_number']), ('***********004352', ''))

    @override_settings(LISTING_SHOW_VIN=True)
    def test_a_link_with_a_hidden_vin_is_hidden_too(self):
        dashed = '-'.join((VIN[:3], VIN[3:9], VIN[9:]))
        for path in (VIN, dashed, dashed.lower().replace('-', '_'), '%20'.join(VIN), f'{VIN[:8]}/{VIN[8:]}'):
            with self.subTest(path=path):
                link = f'https://auction.example.com/{path}'
                LocalListing.objects.filter(pk=self.ad.pk).update(auction_history_url=link)
                self.assertEqual(self.client.get(self.url).json()['auction_history_url'], '')

    def test_owner_and_moderator(self):
        mine = reverse('local-my-listing-detail', args=[self.ad.pk])
        for user in (self.ad.owner, make_moderator()):
            for url in (self.url, mine):
                data = auth_client(user).get(url).json()
                self.assertEqual((data['vin'], data['plate_number'], data['show_vin']), (VIN, PLATE, False))
        self.assertEqual(auth_client(make_user()).get(mine).status_code, 404)

    def test_posts_and_captions(self):
        LocalListing.objects.filter(pk=self.ad.pk).update(show_vin=True, show_plate=True)
        ad = LocalListing.objects.get(pk=self.ad.pk)
        post, buttons, _ = post_content(ad)
        for text in (post, str(buttons), caption(ad)):
            self.assertNotIn(VIN[-6:], text)
            self.assertNotIn(PLATE, text)

    def test_export_and_erasing(self):
        owner = self.ad.owner
        LocalListing.objects.filter(pk=self.ad.pk).update(exchange=True, exchange_note='на бус', engine_power_hp=99)
        row = build_user_export(owner)['local_listings'][0]
        self.assertEqual(
            (row['vin'], row['plate_number'], row['exchange_note'], row['engine_power_hp']), (VIN, PLATE, 'на бус', 99))
        anonymize_user(owner)
        ad = LocalListing.objects.get(pk=self.ad.pk)
        self.assertEqual((ad.vin, ad.plate_number, ad.exchange_note, ad.show_vin, ad.show_plate), ('', '', '', False, False))


class TestOneAdPerVin(ApiCase):
    def own(self, **kw):
        return make_local_listing(self.user, vin=VIN, **kw)

    def assert_refused(self, response, other):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {'vin': [VIN_OWN_DUPLICATE.format(other.pk)]})

    def test_own_published_or_waiting_ad_holds_the_vin(self):
        other = self.own()
        for status in (Status.ACTIVE, Status.PENDING):
            with self.subTest(status=status):
                LocalListing.objects.filter(pk=other.pk).update(status=status)
                cache.clear()
                self.assert_refused(self.post(vin=VIN.lower()), other)
        self.assertEqual(LocalListing.objects.count(), 1)

    def test_own_ad_in_another_status_frees_it(self):
        other = self.own()
        for status in (Status.SOLD, Status.EXPIRED, Status.HIDDEN, Status.REJECTED, Status.DELETED, Status.BLOCKED):
            with self.subTest(status=status):
                LocalListing.objects.filter(pk=other.pk).update(status=status)
                cache.clear()
                resp = self.post(vin=VIN)
                self.assertEqual(resp.status_code, 201, resp.content)
                LocalListing.objects.filter(pk=resp.json()['id']).delete()

    def test_edit_to_the_vin_of_an_own_ad(self):
        other = self.own()
        for status in (Status.ACTIVE, Status.PENDING, Status.REJECTED, Status.HIDDEN):
            with self.subTest(status=status):
                cache.clear()
                ad = make_local_listing(self.user, status=status)
                self.assert_refused(self.patch(ad, vin=VIN), other)
                ad.refresh_from_db()
                self.assertEqual((ad.vin, ad.status), ('', status))
                ad.delete()

    def test_hiding_with_the_vin_first_does_not_get_round(self):
        other = self.own()
        ad = make_local_listing(self.user, status=Status.PENDING)
        self.assert_refused(self.patch(ad, status='hidden', vin=VIN), other)
        LocalListing.objects.filter(pk=other.pk).update(status=Status.HIDDEN)
        self.assertEqual(self.patch(ad, status='hidden', vin=VIN).status_code, 200)
        LocalListing.objects.filter(pk=other.pk).update(status=Status.ACTIVE)
        self.assert_refused(self.patch(ad, status='active'), other)

    def test_rejected_ad_cannot_come_back_next_to_an_own_one(self):
        ad = self.own(status=Status.REJECTED)
        other = self.own()
        self.assert_refused(self.patch(ad, description='виправлено'), other)

    def test_old_duplicates_stay_editable(self):
        for owner in (self.user, make_user()):
            with self.subTest(own=owner == self.user):
                cache.clear()
                make_local_listing(owner, vin=VIN)
                for status in (Status.ACTIVE, Status.PENDING):
                    ad = self.own(status=status, moderated_at=timezone.now())
                    self.assertEqual(self.patch(ad, mileage_km=10).status_code, 200)

    def test_another_sellers_vin_is_accepted_and_hinted(self):
        other = make_local_listing(make_user(), vin=VIN)
        for status, hint in ((Status.ACTIVE, 'в активному оголошенні'), (Status.PENDING, 'в оголошенні на модерації'),
                             (Status.BLOCKED, 'у заблокованому оголошенні')):
            with self.subTest(status=status):
                LocalListing.objects.filter(pk=other.pk).update(status=status)
                cache.clear()
                resp = self.post(vin=VIN)
                self.assertEqual(resp.status_code, 201, resp.content)
                ad = LocalListing.objects.get(pk=resp.json()['id'])
                self.assertEqual(ad.status, Status.PENDING)
                self.assertIn(f'{hint}: #{other.pk}', ' '.join(collect_hints([ad])[ad.pk]))
                ad.delete()

    def test_the_moderator_is_told_which_ad_is_in_the_way(self):
        other = make_local_listing(make_user(), vin=VIN)
        ad = self.own(status=Status.PENDING)
        with self.assertRaisesMessage(ListingNotReadyError, f'№{other.pk}'):
            approve_listing(ad, make_moderator())
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.PENDING)

    def test_admin_form_cannot_publish_a_second_one(self):
        other = make_local_listing(make_user(), vin=VIN)
        ad = LocalListing.objects.get(pk=make_local_listing(self.user).pk)
        ad.vin = VIN
        with patch('local_listings.services.lock_vin') as lock, \
                self.assertRaisesMessage(ValidationError, f'№{other.pk}'):
            ad.full_clean()
        lock.assert_called_once_with(VIN)

    def test_unban_walks_the_ads_in_vin_order(self):
        admin = make_moderator()
        for vin in ('1HGCM82633A000002', '1HGCM82633A000001'):
            make_local_listing(self.user, status=Status.BLOCKED, vin=vin, blocked_source=BlockedSource.USER_BAN)
        with patch('local_listings.services._unblock') as unblock:
            unblock_listings_of_user(self.user, admin)
        self.assertEqual([c.args[0].vin for c in unblock.call_args_list], ['1HGCM82633A000001', '1HGCM82633A000002'])


class TestOldReleaseInserts(ApiCase):
    def test_a_row_without_the_new_columns_is_accepted(self):
        ad = make_local_listing(self.user)
        new = {'engine_power_hp', 'was_taxi', 'owners_count', 'exchange', 'exchange_note', 'plate_number',
               'show_plate', 'show_vin'}
        columns = ', '.join(f.column for f in LocalListing._meta.concrete_fields if f.column not in new | {'id'})
        table = LocalListing._meta.db_table
        with connection.cursor() as cursor:
            cursor.execute(f'INSERT INTO {table} ({columns}) SELECT {columns} FROM {table} WHERE id = %s', [ad.pk])
        self.assertEqual(LocalListing.objects.filter(show_vin=False, show_plate=False, plate_number='').count(), 2)


class TestFilters(ApiCase):
    def setUp(self):
        super().setUp()
        self.strong = make_local_listing(self.user, engine_power_hp=200, was_taxi=False, exchange=True)
        self.weak = make_local_listing(self.user, engine_power_hp=90, was_taxi=True, exchange=False)
        self.unknown = make_local_listing(self.user)

    def ids(self, **params):
        response = self.client.get(URL, params)
        self.assertEqual(response.status_code, 200, response.data)
        return sorted(row['id'] for row in response.data['results'])

    def test_each_filter(self):
        for params, expected in (
            ({'engine_power_min': 200}, [self.strong.pk]),
            ({'engine_power_max': 90}, [self.weak.pk]),
            ({'was_taxi': 'false'}, [self.strong.pk]),
            ({'exchange': 'true'}, [self.strong.pk]),
        ):
            with self.subTest(params=params):
                self.assertEqual(self.ids(**params), expected)

    def test_saved_search(self):
        filters = {'engine_power_min': '100', 'exchange': 'true', 'was_taxi': 'false'}
        resp = self.client.post('/api/v1/saved-searches/', {'name': 'x', 'filters': filters}, format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(resp.json()['filters'], filters)
        saved = SavedSearch.objects.get()
        saved.created_at = timezone.now() - timezone.timedelta(days=1)
        saved.user = make_user()  # the owner's own ads are never reported to them
        LocalListing.objects.update(moderated_at=timezone.now())
        self.assertEqual(list(_matching_listings(saved)[0].values_list('pk', flat=True)), [self.strong.pk])


@skipUnless(connection.vendor == 'postgresql', 'row and advisory locks: PostgreSQL only')
class TestVinRaces(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.region, self.city = make_region_city()

    def submit(self, user, body):
        return lambda: auth_client(user).post(URL, body, format='json').status_code

    def test_two_submissions_of_one_seller(self):
        seller = make_user()
        body = listing_body(self.region, self.city, vin=VIN)
        # build_search_key runs inside LocalListing.save(): the check is done, the ad is not written yet
        results = overtaken(
            'local_listings.models.build_search_key', self.submit(seller, body), self.submit(seller, body))
        self.assertEqual(results, (201, 400))
        self.assertEqual(LocalListing.objects.filter(vin=VIN).count(), 1)

    def test_two_sellers_approved_at_once(self):
        first, second = (make_local_listing(make_user(), status=Status.PENDING, vin=VIN) for _ in range(2))
        moderator = make_staff()

        def approve_second():
            try:
                approve_listing(second, moderator)
            except ListingNotReadyError:
                return 'refused'
            return 'approved'

        results = overtaken(
            'local_listings.services.publish_price',
            lambda: approve_listing(first, moderator).status, approve_second,
        )
        self.assertEqual(results, (Status.ACTIVE, 'refused'))
