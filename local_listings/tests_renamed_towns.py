"""Towns renamed in 2022 and 2024: the seed, the search by a former name and the migration of existing rows."""
from importlib import import_module
from io import StringIO

from django.apps import apps
from django.core.management import call_command

from local_listings.models import City, Region
from local_listings.places import RENAMED_TOWNS, search_cities
from tests.base import CleanCacheTestCase

migration = import_module('local_listings.migrations.0053_renamed_towns')


class TestRenamedTowns(CleanCacheTestCase):
    def _town(self, region_name, name, slug, **fields):
        region, _ = Region.objects.get_or_create(name=region_name, defaults={'slug': f'r{Region.objects.count()}'})
        return City.objects.create(region=region, name=name, slug=slug, **{'is_major': True, **fields})

    def _migrate(self):
        migration.forwards(apps, None)

    def test_seed_has_present_names_only(self):
        call_command('seed_regions', stdout=StringIO())
        for region, former, present in RENAMED_TOWNS:
            with self.subTest(former=former):
                names = City.objects.filter(region__name=region, name__in=[former, present])
                self.assertEqual(list(names.values_list('name', flat=True)), [present])

    def test_search_finds_a_town_by_its_former_name(self):
        town = self._town('Львівська область', 'Шептицький', 'sheptytskyy')
        village = self._town('Одеська область', 'Шептицький', 'sheptytskyy')
        self.assertEqual(list(search_cities('червоногр')), [town])
        self.assertEqual(list(search_cities('шептиц', region_id=village.region_id)), [village])
        self.assertEqual(list(search_cities('червоногр', region_id=village.region_id)), [])

    def test_migration_renames_the_row_and_keeps_its_id(self):
        town = self._town('Дніпропетровська область', 'Новомосковськ', 'novomoskovsk')
        self._migrate()
        town.refresh_from_db()
        self.assertEqual((town.name, town.slug, town.search_name, town.is_active), ('Самар', 'samar', 'самар', True))
        self.assertIsNotNone(town.latitude)

    def test_migration_hides_the_former_name_when_the_present_one_exists(self):
        former = self._town('Житомирська область', 'Новоград-Волинський', 'novohrad')
        present = self._town('Житомирська область', 'Звягель', 'zvyahel', is_major=False)
        self._migrate()
        former.refresh_from_db()
        present.refresh_from_db()
        self.assertEqual((former.name, former.is_active), ('Новоград-Волинський', False))
        self.assertEqual((present.is_active, present.is_major), (True, True))

    def test_migration_hides_wrong_places_and_leaves_registry_rows(self):
        wrong = self._town('Дніпропетровська область', 'Дніпрорудне', 'dniprorudne')
        right = self._town('Запорізька область', 'Дніпрорудне', 'dniprorudne')
        registry = self._town('Одеська область', 'Южне', 'yuzhne', katottg='UA51100370010073621')
        self._migrate()
        for city in (wrong, right, registry):
            city.refresh_from_db()
        self.assertFalse(wrong.is_active)
        self.assertTrue(right.is_active)
        self.assertEqual(registry.name, 'Южне')
