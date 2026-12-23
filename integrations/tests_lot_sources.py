"""Lot source adapters (11.2): demo and CSV only, no network."""
import tempfile
from io import BytesIO

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from favorites.models import Favorite
from integrations.importer import import_lot
from integrations.lot_cleanup import delete_source_lots, delete_source_photos
from integrations.lot_sources import SourceUnavailable, get_adapter
from integrations.models import LotSource
from integrations.providers import normalize_lot
from listings.models import Listing
from shipments.models import Shipment
from tests.factories import make_admin_role, make_lead, make_listing, make_user, make_vehicle
from vehicles.models import Vehicle, VehicleImage

HEADER = 'external_id;vin;make;model;year;fuel_type;engine_cc;mileage_km;price;source_url;state'
ROW = 'A1;1HGBH41JXMN109186;Honda;Civic;2021;petrol;2000;100;900;https://example.test/a1;'


def _png() -> bytes:
    buffer = BytesIO()
    Image.new('RGB', (2, 2), 'red').save(buffer, 'PNG')
    return buffer.getvalue()


def csv_source(*rows, header=HEADER):
    return LotSource(code='csv', adapter='csv', csv_data='\n'.join((header, *rows)))


class CsvAdapterTests(SimpleTestCase):

    def test_row_becomes_a_valid_lot(self):
        [lot] = get_adapter(csv_source(ROW)).inventory()
        self.assertEqual((lot.external_id, lot.source_url, lot.state), ('A1', 'https://example.test/a1', 'active'))
        self.assertNotIn('error', normalize_lot(lot.data))

    def test_unsafe_source_url_is_dropped(self):
        [lot] = get_adapter(csv_source(ROW.replace('https://example.test/a1', 'javascript:alert(1)'))).inventory()
        self.assertEqual(lot.source_url, '')

    def test_fetch_new_skips_known_and_sold(self):
        source = csv_source(ROW, 'A2;V;;;;;;;;;sold', 'A3;V;;;;;;;;;')
        self.assertEqual([lot.external_id for lot in get_adapter(source).fetch_new({'A1'})], ['A3'])

    def test_check_alive_reports_missing_and_sold(self):
        source = csv_source(ROW, 'A2;V;;;;;;;;;sold')
        self.assertEqual(
            get_adapter(source).check_alive(['A1', 'A2', 'A3']),
            {'A1': 'active', 'A2': 'sold', 'A3': 'removed'},
        )

    def test_mapped_columns(self):
        source = csv_source(ROW, header=HEADER.replace('external_id', 'Lot #').replace('price', 'Bid'))
        source.column_mapping = {'external_id': 'Lot #', 'price': 'Bid'}
        [lot] = get_adapter(source).inventory()
        self.assertEqual((lot.external_id, lot.data['price']), ('A1', '900'))

    def test_bad_rows_are_reported_and_do_not_stop_the_others(self):
        adapter = get_adapter(csv_source(
            'B1;1HGBH41JXMN109186;Honda;Civic;abc;petrol;2000;1;900;;', ROW, ROW,
        ))
        self.assertEqual([lot.external_id for lot in adapter.inventory()], ['B1', 'A1'])
        self.assertEqual(len(adapter.rejected), 2)
        self.assertIn('year', adapter.rejected[0])
        self.assertTrue(adapter.complete)

    def test_unknown_state_and_cut_file_never_prove_removal(self):
        self.assertEqual(get_adapter(csv_source(ROW + 'gone')).check_alive(['A1']), {'A1': 'unknown'})
        for broken in ('A9;V', ';V;;;;;;;;;'):
            with self.subTest(row=broken):
                self.assertEqual(get_adapter(csv_source(ROW, broken)).check_alive(['Z']), {'Z': 'unknown'})

    def test_unusable_file_is_not_an_empty_inventory(self):
        for source in (csv_source(), csv_source(header=''), csv_source(ROW, header='a;b'),
                       csv_source(*[ROW] * 5001)):
            with self.subTest(data=source.csv_data), self.assertRaises(SourceUnavailable):
                get_adapter(source).inventory()


class DemoAdapterTests(SimpleTestCase):

    def test_demo_lots_are_valid_and_marked(self):
        adapter = get_adapter(LotSource(code='demo', adapter='demo'))
        self.assertTrue(adapter.is_demo)
        for lot in adapter.inventory():
            data = normalize_lot(lot.data)
            self.assertNotIn('error', data)
            self.assertEqual(data['make'], 'DEMO')


class LotSourceAdminTests(TestCase):

    def test_new_source_is_off_and_takes_an_uploaded_file(self):
        self.client.force_login(make_admin_role(is_staff=True, is_superuser=True))
        resp = self.client.post(reverse('admin:integrations_lotsource_add'), {
            'code': 'csv', 'title': 'CSV', 'adapter': 'csv', 'daily_limit': 5,
            'csv_file': SimpleUploadedFile('lots.csv', f'{HEADER}\n{ROW}'.encode('utf-8-sig')),
        })
        self.assertEqual(resp.status_code, 302)
        source = LotSource.objects.get()
        self.assertFalse(source.enabled)
        self.assertFalse(source.photos_allowed)
        self.assertTrue(source.csv_data.startswith('external_id'))
        self.assertIsNotNone(source.csv_uploaded_at)

    def test_bad_upload_and_mapping_are_refused(self):
        self.client.force_login(make_admin_role(is_staff=True, is_superuser=True))
        good = f'{HEADER}\n{ROW}'.encode()
        cases = [
            ('lots.txt', good, '{}', 'csv_file'),
            ('lots.csv', 'він'.encode('cp1251'), '{}', 'csv_file'),
            ('lots.csv', b'a;b\n1;2', '{}', 'csv_file'),
            ('lots.csv', good, '{"seller": "vin"}', 'column_mapping'),
        ]
        for name, content, mapping, field in cases:
            with self.subTest(name=name, field=field, content=content[:10]):
                resp = self.client.post(reverse('admin:integrations_lotsource_add'), {
                    'code': 'csv', 'title': 'CSV', 'adapter': 'csv', 'daily_limit': 5, 'column_mapping': mapping,
                    'csv_file': SimpleUploadedFile(name, content),
                })
                self.assertIn(field, resp.context['adminform'].form.errors)
        self.assertFalse(LotSource.objects.exists())


class SourceTakedownTests(TestCase):

    def setUp(self):
        self.admin = make_admin_role(is_staff=True, is_superuser=True)
        self.source = LotSource.objects.create(
            code='csv', title='CSV', adapter='csv', enabled=True, photos_allowed=True,
            disclaimer='Не повʼязані з аукціоном', licence_note='секретна угода',
        )
        self.client.force_login(self.admin)

    def _lot(self, external_id, **kw):
        kw.setdefault('owns_vehicle', True)
        listing = make_listing(make_vehicle(), self.admin, lot_source=self.source, external_id=external_id, **kw)
        VehicleImage.objects.create(
            vehicle=listing.vehicle, source_url='https://example.test/p.jpg', lot_source=self.source,
        )
        return listing

    def test_disclaimer_is_public_licence_note_is_not(self):
        listing = self._lot('A1')
        body = self.client.get(f'/api/v1/listings/{listing.pk}/').content.decode()
        self.assertIn('Не повʼязані з аукціоном', body)
        self.assertNotIn('секретна угода', body)

    def test_photo_links_are_stored_only_when_allowed(self):
        data = normalize_lot({
            'vin': '1HGBH41JXMN109186', 'make': 'Honda', 'model': 'Civic', 'year': 2021, 'fuel_type': 'petrol',
            'engine_cc': 2000, 'mileage_km': 1, 'price': '5', 'photos': ['https://example.test/1.jpg', 'ftp://x/2'],
        })
        vehicle, _, _ = import_lot(data, self.admin)
        self.assertFalse(vehicle.images.exists())
        import_lot(data, self.admin, photo_source=self.source)
        self.assertEqual([i.source_url for i in vehicle.images.all()], ['https://example.test/1.jpg'])

    def _save_source(self, **extra):
        resp = self.client.post(reverse('admin:integrations_lotsource_change', args=[self.source.pk]), {
            'code': 'csv', 'title': 'CSV', 'adapter': 'csv', 'daily_limit': 5, 'column_mapping': '{}', **extra,
        })
        self.assertEqual(resp.status_code, 302)

    def test_switching_photos_off_removes_only_what_the_source_stored(self):
        listing = self._lot('A1')
        by_hand = VehicleImage.objects.create(vehicle=listing.vehicle, source_url='https://example.test/own.jpg')
        self._save_source()
        self.assertEqual(list(VehicleImage.objects.all()), [by_hand])

    def test_saving_a_source_without_photo_permission_deletes_nothing(self):
        LotSource.objects.update(photos_allowed=False)
        self._lot('A1')
        self._save_source()
        self.assertEqual(VehicleImage.objects.count(), 1)

    def _stored_photo(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)
        return VehicleImage.objects.create(
            vehicle=self._lot('A1').vehicle, image=ContentFile(_png(), name='lot.png'), lot_source=self.source,
        )

    def test_deleted_photo_leaves_no_file(self):
        image = self._stored_photo()
        storage, name = image.image.storage, image.image.name
        self.assertTrue(storage.exists(name))
        with self.captureOnCommitCallbacks(execute=True):
            delete_source_lots(self.source)
        self.assertFalse(storage.exists(name))

    def test_file_another_row_uses_is_kept(self):
        image = self._stored_photo()
        storage, name = image.image.storage, image.image.name
        VehicleImage.objects.create(vehicle=make_vehicle(), image=name)
        with self.captureOnCommitCallbacks(execute=True):
            delete_source_photos(self.source)
        self.assertTrue(storage.exists(name))

    def test_delete_all_asks_first_and_keeps_referenced_lots_hidden(self):
        free = self._lot('A1')
        favourited = self._lot('A2')
        lead = make_lead(listing=self._lot('A3'))
        Favorite.objects.create(user=make_user(), imported_listing=favourited)
        url = reverse('admin:integrations_lotsource_changelist')
        post = {'action': 'delete_all_lots', '_selected_action': [self.source.pk]}

        self.assertContains(self.client.post(url, post), 'лотів 3')
        self.assertEqual(Listing.objects.count(), 3)

        self.client.post(url, {**post, 'confirm': 'yes'})
        self.assertFalse(Listing.objects.filter(pk=free.pk).exists())
        self.assertFalse(Vehicle.objects.filter(pk=free.vehicle_id).exists())
        self.assertEqual(sorted(Listing.objects.values_list('is_hidden', flat=True)), [True, True])
        self.assertEqual(Favorite.objects.count(), 1)
        lead.refresh_from_db()
        self.assertIsNotNone(lead.listing_id)
        self.assertFalse(VehicleImage.objects.exists())
        self.source.refresh_from_db()
        self.assertFalse(self.source.enabled)

    def test_takedown_keeps_vehicles_in_shipments_and_those_it_did_not_create(self):
        shipped = self._lot('A1')
        shipment = Shipment.objects.create(container_no='TEST0000001')
        shipment.vehicles.add(shipped.vehicle)
        foreign = self._lot('A2', owns_vehicle=False)

        delete_source_lots(self.source)

        self.assertFalse(Listing.objects.exists())
        self.assertEqual(list(shipment.vehicles.all()), [shipped.vehicle])
        self.assertTrue(Vehicle.objects.filter(pk=foreign.vehicle_id).exists())
