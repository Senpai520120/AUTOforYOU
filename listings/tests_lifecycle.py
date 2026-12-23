"""Lot availability (11.3): what leaves the catalogue and what stays reachable."""
from django.contrib.messages import get_messages
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from favorites.models import Favorite
from integrations.importer import import_lot
from integrations.models import LotSource
from integrations.providers import normalize_lot
from listings.lifecycle import mark_active, mark_unavailable
from listings.models import Listing
from notifications.models import Notification
from site_settings.models import SiteSettings
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_admin_role, make_listing, make_user, make_vehicle


class AvailabilityTests(CleanCacheTestCase):

    def setUp(self):
        super().setUp()
        self.seller = make_user()
        self.active = make_listing(make_vehicle(), self.seller)
        self.removed = make_listing(make_vehicle(), self.seller)
        self.sold = make_listing(make_vehicle(), self.seller)
        mark_unavailable(self.removed.pk, 'removed')
        mark_unavailable(self.sold.pk, 'sold')

    def _listed(self, url):
        return [row['id'] for row in self.client.get(url).json()['results']]

    def test_catalogue_lists_only_actual_lots(self):
        self.assertEqual(self._listed('/api/v1/listings/'), [self.active.pk])

    def test_public_vehicle_list_follows(self):
        self.assertEqual(self._listed('/api/v1/vehicles/'), [self.active.vehicle_id])

    def test_page_of_a_gone_lot_stays_with_its_state(self):
        data = self.client.get(f'/api/v1/listings/{self.sold.pk}/').json()
        self.assertEqual(data['availability'], 'sold')

    def test_internal_source_fields_are_not_public(self):
        data = self.client.get(f'/api/v1/listings/{self.active.pk}/').json()
        for field in ('external_id', 'source_url', 'lot_source'):
            self.assertNotIn(field, data)

    def test_hidden_lot_has_no_public_trace(self):
        Listing.objects.filter(pk=self.active.pk).update(is_hidden=True)
        self.assertEqual(self.client.get(f'/api/v1/listings/{self.active.pk}/').status_code, 404)
        self.assertEqual(self._listed('/api/v1/listings/'), [])
        self.assertEqual(self._listed('/api/v1/vehicles/'), [])
        client = auth_client(make_user())
        target = {'listing_type': 'imported', 'listing_id': self.active.pk}
        self.assertEqual(client.post('/api/v1/favorites/', target).status_code, 404)
        message = client.post('/api/v1/messages/start/', {**target, 'text': 'Добрий день'}, format='json')
        self.assertEqual(message.status_code, 404)
        self.assertEqual(self._lead(client, self.active.pk), self._lead(client, 10**6))

    def _lead(self, client, listing_id):
        site = SiteSettings.load()
        site.partner_name = 'Партнер Тест'
        site.save()
        resp = client.post('/api/v1/leads/', {
            'name': 'Іван', 'phone': '0671234567', 'contact_method': 'telegram', 'consent': True,
            'partner_consent': True, 'listing_id': listing_id,
        }, format='json')
        return resp.status_code, resp.json()

    def test_no_lead_for_a_lot_that_is_not_on_offer(self):
        client = auth_client(make_user())
        unknown = self._lead(client, 10**6)
        self.assertEqual(unknown[0], 400)
        Listing.objects.filter(pk=self.active.pk).update(is_demo=True)
        for listing in (self.active, self.removed, self.sold):
            with self.subTest(listing=listing.pk):
                self.assertEqual(self._lead(client, listing.pk), unknown)
        Listing.objects.filter(pk=self.active.pk).update(is_demo=False, status='sold')
        self.assertEqual(self._lead(client, self.active.pk), unknown)

    def test_transition_happens_once_and_sold_is_not_revived(self):
        self.assertFalse(mark_unavailable(self.removed.pk, 'sold'))
        self.assertFalse(mark_active(self.sold.pk))
        self.assertTrue(mark_active(self.removed.pk))
        self.removed.refresh_from_db()
        self.assertIsNone(self.removed.unavailable_since)

    def test_manual_import_brings_a_removed_lot_back(self):
        vehicle = self.removed.vehicle
        data = normalize_lot({
            'vin': '1HGBH41JXMN109186', 'make': 'Honda', 'model': 'Civic', 'year': 2021, 'fuel_type': 'petrol',
            'engine_cc': 2000, 'mileage_km': 1, 'price': '5',
        })
        vehicle.vin = data['vin']
        vehicle.save(update_fields=['vin'])
        _, listing, created = import_lot(data, self.seller)
        self.assertFalse(created)
        self.assertEqual(listing.availability, 'active')

    def test_one_external_id_per_source(self):
        source = LotSource.objects.create(code='csv', title='CSV', adapter='csv')
        Listing.objects.filter(pk=self.active.pk).update(lot_source=source, external_id='A1')
        with self.assertRaises(IntegrityError), transaction.atomic():
            Listing.objects.filter(pk=self.removed.pk).update(lot_source=source, external_id='A1')

    def test_demo_and_gone_lots_are_not_published(self):
        admin = make_admin_role(is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        Listing.objects.filter(pk=self.active.pk).update(is_demo=True)
        resp = self.client.post(reverse('admin:listings_listing_changelist'), {
            'action': 'publish_to_telegram', '_selected_action': [self.active.pk, self.sold.pk],
        }, follow=True)
        text = ' '.join(str(m) for m in get_messages(resp.wsgi_request))
        self.assertIn('пропущено (демо або неактуальне): 2', text)


class FavoriteMarkTests(TestCase):
    """11.8: favourites keep a gone lot with a mark; the notification is off unless the source asks."""

    def setUp(self):
        self.user = make_user()
        self.source = LotSource.objects.create(code='csv', title='CSV', adapter='csv')
        self.listing = make_listing(make_vehicle(), make_user(), lot_source=self.source, external_id='A1')
        Favorite.objects.create(user=self.user, imported_listing=self.listing)

    def _mark_sold(self):
        with self.captureOnCommitCallbacks(execute=True):
            mark_unavailable(self.listing.pk, 'sold')

    def test_favorite_keeps_the_card_with_its_state(self):
        self._mark_sold()
        [row] = auth_client(self.user).get('/api/v1/favorites/').data['results']
        self.assertEqual((row['unavailable'], row['availability']), (False, 'sold'))

    def test_no_notification_by_default(self):
        self._mark_sold()
        self.assertFalse(Notification.objects.exists())

    def test_notification_once_when_switched_on(self):
        LotSource.objects.update(notify_favorites=True)
        self._mark_sold()
        self._mark_sold()
        note = Notification.objects.get()
        self.assertEqual((note.user, note.link), (self.user, f'/listings/{self.listing.pk}'))
        self.assertIn('авто продано', note.title)
