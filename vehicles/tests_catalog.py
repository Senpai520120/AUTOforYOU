"""Make/model catalogue (8.1): resolving, listing API, filters, data commands, admin merge. No network."""
import json
import tempfile
from importlib import import_module
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.apps import apps
from django.core.management import call_command
from django.db.models import ProtectedError
from django.test import override_settings
from rest_framework.test import APITestCase

from local_listings.models import LocalListing
from saved_searches.models import SavedSearch
from saved_searches.tasks import _matching_listings
from tests.base import CleanCacheTestCase
from tests.factories import (
    REQUIRED_SPECS,
    auth_client,
    catalog_ids,
    make_catalog,
    make_local_listing,
    make_region_city,
    make_user,
    nhtsa_response,
)
from vehicles.catalog import canonical_make_name, merge_makes, resolve_make, resolve_model
from vehicles.models import VehicleMake, VehicleMakeAlias, VehicleModel

URL = '/api/v1/local/listings/'


def vw(model='Golf'):
    make, model_ref = make_catalog('Volkswagen', model)
    for alias in ('VW', 'Фольксваген'):
        VehicleMakeAlias.objects.get_or_create(alias='vw' if alias == 'VW' else 'фольксваген', defaults={'make': make})
    return make, model_ref


def linked(owner, make, model, **kw):
    return make_local_listing(owner, make_ref=make, model_ref=model, **kw)


class TestStandardSpellings(CleanCacheTestCase):
    SPELLINGS = {
        'Renault': ('рено',), 'Peugeot': ('Пежо',), 'Hyundai': ('хендай', 'хюндай'), 'Volkswagen': ('фольксваген',),
        'Chevrolet': ('шевроле',), 'Citroën': ('сітроен',), 'Porsche': ('порше',), 'Jaguar': ('ягуар',),
        'Lexus': ('лексус',), 'Mercedes-Benz': ('мерседес', 'Мерседес-Бенц'), 'BMW': ('бмв',), 'Audi': ('ауді', 'ауди'),
        'Suzuki': ('сузукі',), 'Daewoo': ('деу',), 'Skoda': ('шкода',),
    }

    def test_a_new_make_is_found_by_its_cyrillic_spellings(self):
        makes = {name: make_catalog(name, 'X')[0] for name in self.SPELLINGS}
        for name, spellings in self.SPELLINGS.items():
            for spelling in spellings:
                with self.subTest(spelling=spelling):
                    self.assertEqual(resolve_make(spelling), makes[name])

    def test_migration_adds_them_to_existing_makes_and_keeps_admin_choices(self):
        renault = make_catalog('Renault', 'Duster')[0]
        other = make_catalog('Dacia', 'Logan')[0]
        VehicleMakeAlias.objects.all().delete()
        VehicleMakeAlias.objects.create(make=other, alias='рено')
        add_aliases = import_module('vehicles.migrations.0007_standard_make_aliases').add_aliases

        add_aliases(apps, None)
        add_aliases(apps, None)

        self.assertEqual(resolve_make('рено'), other)
        self.assertEqual(list(renault.aliases.values_list('alias', flat=True)), [])
        self.assertEqual(sorted(other.aliases.values_list('alias', flat=True)), sorted(['дачия', 'дачіа', 'дачія', 'рено']))

    def test_saving_a_make_again_does_not_bring_a_removed_spelling_back(self):
        make = make_catalog('Renault', 'Duster')[0]
        make.aliases.all().delete()
        make.save()
        self.assertIsNone(resolve_make('рено'))

    def test_a_make_named_with_the_spelling_keeps_it(self):
        cyrillic = make_catalog('Пежо', '308')[0]
        peugeot = make_catalog('Peugeot', '308')[0]
        self.assertEqual(resolve_make('пежо'), cyrillic)
        self.assertNotIn('пежо', peugeot.aliases.values_list('alias', flat=True))


class TestResolve(CleanCacheTestCase):
    def test_aliases_case_and_spaces(self):
        make, golf = vw()
        for text in ('vw', '  ФОЛЬКСВАГЕН ', 'volks wagen'):
            with self.subTest(text=text):
                self.assertEqual(resolve_make(text), make)
        self.assertEqual(canonical_make_name('VW'), 'Volkswagen')
        self.assertEqual(canonical_make_name('Zzz'), 'Zzz')
        self.assertIsNone(resolve_make(None))
        self.assertEqual(resolve_model(make, 'GOLF'), golf)
        self.assertIsNone(resolve_model(make_catalog('Toyota', 'Camry')[0], 'Golf'))

    def test_inactive_make_is_not_resolved(self):
        make, _ = vw()
        VehicleMake.objects.filter(pk=make.pk).update(is_active=False)
        self.assertIsNone(resolve_make('vw'))


class TestListingApi(APITestCase):
    def setUp(self):
        self.region, self.city = make_region_city()
        self.user = make_user()
        self.client = auth_client(self.user)
        self.make, self.golf = vw()

    def payload(self, **kw):
        data = {
            **REQUIRED_SPECS, 'make_id': self.make.pk, 'model_id': self.golf.pk, 'year': 2015, 'mileage_km': 1000, 'price': '5000',
            'currency': 'USD', 'fuel_type': 'petrol', 'transmission': 'manual', 'body_type': 'hatchback',
            'region': self.region.pk, 'city': self.city.pk, 'contact_phone': '+380501234567',
            'agreed_to_rules': True, 'legal_confirmed': True,
        }
        data.update(kw)
        return {k: v for k, v in data.items() if v is not None}

    def test_names_are_filled_from_the_catalogue(self):
        resp = self.client.post(URL, self.payload(make='Вигадана', model='Теж'), format='json')
        self.assertEqual(resp.status_code, 201, resp.content)
        body = resp.json()
        self.assertEqual((body['make'], body['model'], body['make_id'], body['model_id']),
                         ('Volkswagen', 'Golf', self.make.pk, self.golf.pk))

    def test_text_only_is_refused(self):
        resp = self.client.post(URL, self.payload(make_id=None, model_id=None, make='VW', model='Golf'), format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()['make_id'], ['Оберіть марку зі списку'])
        self.assertEqual(resp.json()['model_id'], ['Оберіть модель зі списку'])

    def test_model_of_another_make_is_refused(self):
        other = catalog_ids('Toyota', 'Camry')['model_id']
        resp = self.client.post(URL, self.payload(model_id=other), format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()['model_id'], ['Модель не належить обраній марці'])

    def test_inactive_make_is_refused(self):
        VehicleMake.objects.filter(pk=self.make.pk).update(is_active=False)
        resp = self.client.post(URL, self.payload(), format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('make_id', resp.json())

    def test_changing_the_model_sends_to_moderation_same_value_does_not(self):
        listing = linked(self.user, self.make, self.golf)
        url = f'{URL}{listing.pk}/'
        same = {'make_id': self.make.pk, 'model_id': self.golf.pk}
        self.assertEqual(self.client.patch(url, same, format='json').status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.ACTIVE)
        passat = make_catalog('Volkswagen', 'Passat')[1]
        self.assertEqual(self.client.patch(url, {'model_id': passat.pk}, format='json').status_code, 200)
        listing.refresh_from_db()
        self.assertEqual((listing.model, listing.status), ('Passat', LocalListing.Status.PENDING))

    def test_patch_of_the_make_alone_needs_a_model_of_it(self):
        listing = linked(self.user, self.make, self.golf)
        other = catalog_ids('Toyota', 'Camry')['make_id']
        resp = self.client.patch(f'{URL}{listing.pk}/', {'make_id': other}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('model_id', resp.json())


class TestCatalogFilter(APITestCase):
    def setUp(self):
        self.make, self.golf = vw()
        self.owner = make_user()
        self.golf_ad = linked(self.owner, self.make, self.golf)
        self.unlinked = make_local_listing(self.owner, make='Volkswagen', model='Jetta')
        linked(self.owner, *make_catalog('Toyota', 'Camry'))

    def found(self, **params):
        resp = self.client.get(URL, params)
        self.assertEqual(resp.status_code, 200, resp.content)
        return {row['id'] for row in resp.json()['results']}

    def test_by_ids(self):
        self.assertEqual(self.found(make_id=self.make.pk, model_id=self.golf.pk), {self.golf_ad.pk})

    def test_old_link_with_an_alias(self):
        self.assertEqual(self.found(make='vw'), {self.golf_ad.pk, self.unlinked.pk})
        self.assertEqual(self.found(make='vw', model='golf'), {self.golf_ad.pk})

    def test_unknown_text_is_empty_and_partial_text_still_searches(self):
        self.assertEqual(self.found(make='Zzz'), set())
        self.assertEqual(len(self.found(make='Toyo')), 1)

    def test_bad_id_is_400(self):
        self.assertEqual(self.client.get(URL, {'make_id': 'x'}).status_code, 400)

    def test_saved_search_with_an_alias_matches(self):
        search = SavedSearch.objects.create(user=make_user(), name='vw', filters={'make': 'VW'})
        SavedSearch.objects.filter(pk=search.pk).update(created_at=search.created_at.replace(year=2000))
        search.refresh_from_db()
        qs, _ = _matching_listings(search)
        self.assertIn(self.golf_ad.pk, set(qs.values_list('pk', flat=True)))


@override_settings(LOCAL_MAKES_CACHE_SECONDS=77)
class TestCatalogEndpoints(APITestCase):
    def test_anonymous_lists_with_aliases_and_cache_header(self):
        make, golf = vw()
        VehicleModel.objects.create(make=make, name='Old', is_active=False)
        resp = self.client.get('/api/v1/local/makes/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), [{'id': make.pk, 'name': 'Volkswagen', 'aliases': ['фольксваген', 'фольцваген', 'вольксваген', 'vw']}])
        self.assertIn('max-age=77', resp['Cache-Control'])
        models = self.client.get(f'/api/v1/local/makes/{make.pk}/models/')
        self.assertEqual(models.json(), [{'id': golf.pk, 'name': 'Golf', 'aliases': [], 'usual_bodies': []}])

    def test_unknown_make_is_404(self):
        self.assertEqual(self.client.get('/api/v1/local/makes/999999/models/').status_code, 404)


class TestVinPrefillIds(CleanCacheTestCase):
    def prefill(self, **fields):
        with patch('httpx.get', return_value=nhtsa_response(**fields)):
            resp = self.client.get('/api/v1/local/vin-prefill/1HGCM82633A004352/')
        self.assertEqual(resp.status_code, 200, resp.content)
        return resp.json()

    def test_recognised(self):
        make, civic = make_catalog('Honda', 'Civic')
        body = self.prefill()
        self.assertEqual((body['make_id'], body['model_id']), (make.pk, civic.pk))

    def test_not_recognised_is_empty_not_an_error(self):
        body = self.prefill()
        self.assertEqual((body['make_id'], body['model_id']), (None, None))


class TestCommands(CleanCacheTestCase):
    def run_command(self, *args):
        out = StringIO()
        call_command(*args, stdout=out)
        return out.getvalue()

    def catalog_file(self, name, text):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / name
        path.write_text(text, encoding='utf-8')
        return str(path)

    def test_import_is_idempotent_and_dry_run_writes_nothing(self):
        path = self.catalog_file('c.csv', 'make,model,make_aliases,model_aliases\nVolkswagen,Golf,VW|Фольксваген,Гольф\n')
        self.assertIn('New makes: 1, models: 1 (dry-run', self.run_command('import_vehicle_catalog', f'--file={path}', '--dry-run'))
        self.assertFalse(VehicleMake.objects.exists())
        self.run_command('import_vehicle_catalog', f'--file={path}')
        self.assertIn('New makes: 0, models: 0', self.run_command('import_vehicle_catalog', f'--file={path}'))
        make = resolve_make('фольксваген')
        self.assertEqual(resolve_model(make, 'гольф').name, 'Golf')

    def test_import_json(self):
        data = [{'make': 'Renault', 'aliases': ['Рено'], 'models': [{'name': 'Duster'}]}]
        with override_settings(VEHICLE_CATALOG_FILE=self.catalog_file('c.json', json.dumps(data))):
            self.run_command('import_vehicle_catalog')
        self.assertEqual(resolve_model(resolve_make('рено'), 'duster').name, 'Duster')

    def test_link_dry_run_link_and_report(self):
        vw()
        owner = make_user()
        known = make_local_listing(owner, make='vw', model='golf')
        unknown = make_local_listing(owner, make='Zaz', model='Lanos')
        make_local_listing(owner, make='zaz ', model='Lanos')
        self.run_command('link_listings_to_catalog', '--dry-run')
        known.refresh_from_db()
        self.assertIsNone(known.make_ref)
        report = self.run_command('link_listings_to_catalog')
        known.refresh_from_db()
        unknown.refresh_from_db()
        self.assertEqual((known.make, known.model), ('Volkswagen', 'Golf'))
        self.assertIsNone(unknown.make_ref)
        self.assertIn('Not recognized: «Zaz» «Lanos»', report)
        self.assertIn('Similar spellings: «Zaz», «zaz »', report)
        self.assertIn('Linked listings: 0', self.run_command('link_listings_to_catalog'))

    def test_data_migration_merges_spellings(self):
        import importlib

        owner = make_user()
        ads = [make_local_listing(owner, make=text) for text in ('Toyota', 'toyota ', 'TOYOTA')]
        migration = importlib.import_module('local_listings.migrations.0024_make_model_refs')
        with patch.object(migration, 'link_listings', migration.link_listings):
            migration.link_listings(apps, type('Editor', (), {'connection': type('C', (), {'vendor': 'sqlite'})})())
        self.assertEqual(list(VehicleMake.objects.values_list('name', flat=True)), ['Toyota'])
        make = VehicleMake.objects.get()
        self.assertEqual(LocalListing.objects.filter(pk__in=[a.pk for a in ads], make_ref=make).count(), 3)


class TestMergeAndAdmin(CleanCacheTestCase):
    def test_merge_moves_listings_models_and_keeps_the_old_spelling(self):
        target, golf = vw()
        source, source_golf = make_catalog('Volkswagen AG', 'Golf')
        polo = make_catalog('Volkswagen AG', 'Polo')[1]
        owner = make_user()
        first = linked(owner, source, source_golf)
        second = linked(owner, source, polo)
        merge_makes(target, [target, source])
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.make_ref, first.model_ref, first.make), (target, golf, 'Volkswagen'))
        self.assertEqual((second.make_ref, second.model_ref.make), (target, target))
        self.assertEqual(resolve_make('volkswagen ag'), target)

    def test_merge_rewrites_the_ids_kept_in_saved_searches(self):
        target, golf = vw()
        source, source_golf = make_catalog('Volkswagen AG', 'Golf')
        polo = make_catalog('Volkswagen AG', 'Polo')[1]
        other, camry = make_catalog('Toyota', 'Camry')
        user = make_user()
        search = SavedSearch.objects.create(user=user, name='a', filters={
            'make_id': f'{source.pk},{other.pk},{target.pk}', 'model_id': str(source_golf.pk), 'year_min': '2015'})
        moved = SavedSearch.objects.create(user=user, name='b', filters={'model_id': str(polo.pk)})
        foreign = SavedSearch.objects.create(user=user, name='c', filters={'make_id': str(other.pk),
                                                                          'model_id': str(camry.pk)})
        merge_makes(target, [target, source])
        for row in (search, moved, foreign):
            row.refresh_from_db()
        self.assertEqual(search.filters, {
            'make_id': f'{target.pk},{other.pk}', 'model_id': str(golf.pk), 'year_min': '2015'})
        self.assertEqual(moved.filters, {'model_id': str(polo.pk)})
        self.assertEqual(foreign.filters, {'make_id': str(other.pk), 'model_id': str(camry.pk)})

    def test_make_with_listings_cannot_be_deleted(self):
        make, golf = vw()
        linked(make_user(), make, golf)
        with self.assertRaises(ProtectedError):
            make.delete()

    def test_admin_action_asks_for_the_target_then_merges(self):
        target, _ = vw()
        source, _ = make_catalog('Volkswagen AG', 'Polo')
        self.client.force_login(make_user(is_staff=True, is_superuser=True))
        data = {'action': 'merge', '_selected_action': [target.pk, source.pk]}
        page = self.client.post('/admin/vehicles/vehiclemake/', data)
        self.assertContains(page, 'name="target"')
        self.client.post('/admin/vehicles/vehiclemake/', {**data, 'target': target.pk})
        source.refresh_from_db()
        self.assertFalse(source.is_active)
