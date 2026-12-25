"""9.88: makes and models of the catalogue from the names of the open MVS register."""
from django.test import SimpleTestCase, TestCase

from tests.factories import make_catalog
from vehicles.catalog import add_catalogue, resolve_make, resolve_model
from vehicles.models import VehicleMake, VehicleModel
from vehicles.registry_names import catalogue


class RegistryNamesTest(SimpleTestCase):
    def models(self, make, **cars):
        rows = {(make, name.replace('_', ' ')): count for name, count in cars.items()}
        return next(iter(catalogue({**rows, (make, 'FILLER'): 100}).values()))

    def test_versions_of_a_model_are_its_spellings(self):
        models = self.models('SKODA', OCTAVIA=500, OCTAVIA_A5=90, OCTAVIA_TOUR_COMBI=6, OCTAVIA_TYPO=4)
        self.assertEqual(models, {'Octavia': ['OCTAVIA A5', 'OCTAVIA TOUR COMBI'], 'Filler': []})

    def test_model_named_after_another_one(self):
        models = self.models('NISSAN', ROGUE=500, ROGUE_SPORT=90, ROGUE_SPORT_SV=40, ROGUE_SV=70)
        self.assertEqual(models['Rogue Sport'], ['ROGUE SPORT SV'])
        self.assertEqual(models['Rogue'], ['ROGUE SV'])

    def test_engine_index_is_a_series(self):
        self.assertEqual(self.models('BMW', **{'320D': 40, 'M340I': 9, 'X5 XDRIVE 30D': 50, 'I3': 40}),
                         {'3 Series': ['320D', 'M340I'], 'X5': ['X5 XDRIVE 30D'], 'i3': [], 'Filler': []})
        models = self.models('MERCEDES-BENZ', **{'E 220 CDI': 40, 'GLC 300': 40, 'ML 350': 40, '313 CDI': 90, 'VITO 111 CDI': 5, 'VITO': 50})
        self.assertEqual(set(models), {'E-Class', 'GLC', 'M-Class', 'Vito', 'Filler'})

    def test_lada(self):
        models = self.models('ВАЗ', **{'21093': 40, '210994-20': 40, '217030': 40, '21074': 40, '2121': 40})
        self.assertEqual(set(models), {'2109', '21099', 'Priora', '2107', 'Niva', 'Filler'})

    def test_two_spellings_of_one_model(self):
        self.assertEqual(self.models('HYUNDAI', **{'SANTA FE': 90, 'SANTAFE': 40})['Santa Fe'], [])

    def test_rare_names_and_not_makes_are_left_out(self):
        self.assertEqual(catalogue({('FCB', 'X'): 900, ('OPEL', 'ASTRA'): 99}), {})
        self.assertNotIn('Speedster', self.models('OPEL', ASTRA=100, SPEEDSTER=29))


class AddCatalogueTest(TestCase):
    MAKES = {'Skoda': {'Octavia': ['OCTAVIA A5'], 'Fabia': ['FABIA COMBI', 'OCTAVIA']}}

    def test_adds_and_keeps_what_is_there(self):
        make, octavia = make_catalog('Škoda', 'OCTAVIA')
        make.name = 'Skoda'
        make.save()
        self.assertEqual(add_catalogue(self.MAKES, {'Skoda': ['шкода']}), (0, 1))
        octavia.refresh_from_db()
        self.assertEqual(octavia.name, 'OCTAVIA')
        self.assertEqual(resolve_model(resolve_make('шкода'), 'octavia a5'), octavia)
        self.assertEqual(list(VehicleModel.objects.get(name='Fabia').aliases.values_list('alias', flat=True)), ['fabiacombi'])
        self.assertEqual(add_catalogue(self.MAKES, {'Skoda': ['шкода']}), (0, 0))

    def test_alias_of_a_make_that_is_a_make(self):
        make_catalog('Lada', 'Niva')
        add_catalogue({'ВАЗ': {'2107': []}}, {'ВАЗ': ['lada']})
        self.assertEqual(resolve_make('lada'), VehicleMake.objects.get(name='Lada'))
