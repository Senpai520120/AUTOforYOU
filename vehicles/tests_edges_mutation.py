"""The catalogue of makes and models: how the register becomes a catalogue and what a merge keeps.
Found untested by the mutation run."""
from collections import Counter
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, TestCase

from local_listings.models import LocalListing
from tests.factories import make_catalog, make_local_listing, make_user
from vehicles import bodies, catalog, registry_names, signals
from vehicles.models import VehicleMake, VehicleMakeAlias, VehicleModel, VehicleModelAlias


class RegisterNamesTests(SimpleTestCase):
    def test_short_words_stay_capital(self):
        self.assertEqual(registry_names.make_name('ABCD EFG HI'), 'Abcd EFG HI')
        self.assertEqual(registry_names._spelled('ABCD EFG HI'), 'Abcd EFG HI')

    def models(self, cars):
        with patch('vehicles.registry_names.MIN_MODEL_CARS', 10):
            return {name: dict(raw) for name, raw in registry_names._models_of_make('Nomake', Counter(cars)).items()}

    def test_a_version_belongs_to_the_model_it_begins_with(self):
        self.assertEqual(self.models({'ABCD': 10, 'ABCD LONG': 3}), {'Abcd': {'ABCD': 10, 'ABCD LONG': 3}})
        self.assertEqual(self.models({'ABCD': 9, 'ABCD LONG': 3}), {'Abcd': {'ABCD': 9}, 'Abcd Long': {'ABCD LONG': 3}})
        self.assertEqual(self.models({'ABCD': 50, 'ABCD LONG': 20, 'ABCD LONG X': 1}),
                         {'Abcd': {'ABCD': 50, 'ABCD LONG': 20, 'ABCD LONG X': 1}})

    def test_a_car_of_its_own(self):
        self.assertEqual(self.models({'GOLF': 50, 'GOLF PLUS': 1, 'GOLF PLUS TDI': 1, 'GOLF TDI': 1}),
                         {'Golf': {'GOLF': 50, 'GOLF TDI': 1}, 'Golf Plus': {'GOLF PLUS': 1, 'GOLF PLUS TDI': 1}})

    def test_the_most_frequent_spelling_names_the_model(self):
        self.assertEqual(self.models({'QWERT 35': 3, 'QWERT35': 20}), {'Qwert35': {'QWERT35': 20, 'QWERT 35': 3}})
        self.assertEqual(self.models({'QWERT 35': 20, 'QWERT35': 3}), {'Qwert 35': {'QWERT 35': 20, 'QWERT35': 3}})
        self.assertEqual(list(self.models({'QWERT35': 5, 'QWERT 35': 5})), ['Qwert 35'])

    def test_what_gets_into_the_catalogue(self):
        with patch.multiple('vehicles.registry_names', MIN_MAKE_CARS=20, MIN_MODEL_CARS=10, MIN_ALIAS_CARS=3):
            found = registry_names.catalogue({
                ('NOMAKE', 'RARE'): 19, ('OTHERMAKE', 'ABCD'): 10, ('OTHERMAKE', 'ABCD LONG'): 3, ('OTHERMAKE', 'ABCD SHORT'): 2,
                ('OTHERMAKE', 'FEW'): 9, ('', 'X'): 99, ('OTHERMAKE', ''): 99})
        self.assertEqual(found, {'Othermake': {'Abcd': ['ABCD LONG']}})


class UsualBodiesTests(SimpleTestCase):
    def test_share_and_number_of_cars(self):
        first, second = list(bodies.REGISTER_BODIES)[:2]
        with patch.multiple('vehicles.bodies', MIN_CARS=10, MIN_SHARE=bodies.MIN_SHARE):
            edge = 1000 * bodies.MIN_SHARE
            self.assertEqual(int(edge), edge)
            both = sorted({*bodies.REGISTER_BODIES[first], *bodies.REGISTER_BODIES[second]})
            self.assertEqual(bodies.usual_bodies(Counter({first: 1000 - int(edge), second: int(edge)})), both)
            self.assertEqual(bodies.usual_bodies(Counter({first: 1001 - int(edge), second: int(edge) - 1})), sorted(bodies.REGISTER_BODIES[first]))
            self.assertEqual(bodies.usual_bodies(Counter({first: 9, 'unknown': 50})), [])
            self.assertEqual(bodies.usual_bodies(Counter({first: 10})), sorted(bodies.REGISTER_BODIES[first]))


class CatalogueTests(TestCase):
    def test_a_record_is_found_by_any_spelling(self):
        make, model = make_catalog('Testmake', 'Alpha')
        self.assertEqual(catalog.get_or_create_make(' TESTMAKE ', VehicleMake), make)
        self.assertEqual(catalog.get_or_create_model(make, 'ALPHA', VehicleModel), model)
        VehicleMakeAlias.objects.create(make=make, alias='tstmk')
        self.assertEqual(catalog.get_or_create_make('tstmk', VehicleMake), make)

    def test_free_address(self):
        self.assertEqual([VehicleMake.objects.create(name=name).slug for name in ('Абв', 'Абв!', 'Абв?')], ['абв', 'абв-2', 'абв-3'])
        self.assertEqual(VehicleMake.objects.create(name='Другий', slug='own').slug, 'own')

    def test_a_taken_spelling_does_not_stop_the_next_one(self):
        make, _ = make_catalog('Testmake', 'Alpha')
        make_catalog('Taken', 'Beta')
        with patch('vehicles.catalog._standard_aliases', return_value={make.search_key: ['taken', 'free']}):
            catalog.add_standard_aliases(make, VehicleMake, VehicleMakeAlias)
        self.assertEqual(list(make.aliases.values_list('alias', flat=True)), ['free'])

    def test_new_catalogue(self):
        make_catalog('Taken', 'Beta')
        catalog.add_catalogue({'Newmake': {'Gamma': ['GAMMA LONG', 'gamma']}}, {'Newmake': ['taken', 'nwmk']})
        make = VehicleMake.objects.get(name='Newmake')
        self.assertEqual(list(make.aliases.values_list('alias', flat=True)), ['nwmk'])
        self.assertEqual(VehicleModelAlias.objects.filter(model__make=make).count(), 1)

    def test_texts_of_old_ads_get_their_records(self):
        owner = make_user()
        ads = [make_local_listing(owner) for _ in range(3)]
        for ad, (make, model) in zip(ads, (('Oldmake', 'Delta'), ('OLDMAKE', 'delta'), ('Oldmake', ''))):
            LocalListing.objects.filter(pk=ad.pk).update(make=make, model=model, make_ref=None, model_ref=None)
        self.assertEqual(catalog.adopt_listing_texts(LocalListing.objects.all(), VehicleMake, VehicleModel), 3)
        rows = [LocalListing.objects.get(pk=ad.pk) for ad in ads]
        self.assertEqual(len({row.make_ref_id for row in rows}), 1)
        self.assertEqual([row.model_ref and row.model_ref.name for row in rows], ['Delta', 'Delta', None])

    def test_merge(self):
        target, twin = make_catalog('Target', 'Alpha')
        source, own = make_catalog('Source', 'Beta')
        doubles = [catalog.get_or_create_model(source, name, VehicleModel) for name in ('Alpha', 'Gamma')]
        VehicleModelAlias.objects.create(model=doubles[0], alias='alfa')
        ad = make_local_listing(make_user())
        LocalListing.objects.filter(pk=ad.pk).update(make_ref=source, model_ref=doubles[0])
        catalog.merge_makes(target, [target, source])
        for model in (own, *doubles, source, target):
            model.refresh_from_db()
        ad.refresh_from_db()
        self.assertEqual((own.make, doubles[1].make, doubles[0].make), (target, target, source))
        self.assertEqual((own.is_active, doubles[0].is_active, source.is_active, target.is_active), (True, False, False, True))
        self.assertEqual((ad.make_ref, ad.model_ref, ad.make, ad.model), (target, twin, 'Target', 'Alpha'))
        self.assertEqual(list(twin.aliases.values_list('alias', flat=True)), ['alfa'])

    def test_a_lost_file_is_only_logged(self):
        storage = MagicMock()
        storage.delete.side_effect = OSError
        with self.assertLogs('vehicles', 'WARNING'):
            signals._delete_file(storage, 'a.jpg')
