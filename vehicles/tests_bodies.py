from collections import Counter
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase

from integrations.management.commands import import_model_bodies
from integrations.tests_mvs import HEADER, _Site, make_zip, row
from tests.base import CleanCacheTestCase
from tests.factories import make_catalog
from vehicles.bodies import is_unusual_body, usual_bodies


class UsualBodiesTest(SimpleTestCase):
    def test_golf_has_no_sedan(self):
        golf = Counter({'ХЕТЧБЕК': 14775, 'УНІВЕРСАЛ': 7195, 'КАБРІОЛЕТ': 16, 'СЕДАН': 9})
        self.assertEqual(usual_bodies(golf), ['hatchback', 'minivan', 'suv', 'wagon'])

    def test_too_few_cars_say_nothing(self):
        self.assertEqual(usual_bodies(Counter({'СЕДАН': 29})), [])
        self.assertEqual(usual_bodies(Counter({'СЕДАН': 30})), ['sedan'])

    def test_unknown_body_is_not_counted(self):
        self.assertEqual(usual_bodies(Counter({'ФУРГОН': 1000, 'СЕДАН': 30})), ['sedan'])


class ImportModelBodiesTest(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.make, self.model = make_catalog('Skoda', 'Octavia')

    def load(self, rows):
        site = _Site(make_zip(rows))
        with mock.patch.object(import_model_bodies, 'make_client', site.client), \
                mock.patch('core.safe_download._resolve', return_value=['93.184.216.34']):
            call_command('import_model_bodies', verbosity=0)
        self.model.refresh_from_db()

    def test_model_learns_its_bodies(self):
        car = row(brand='SKODA')
        car[HEADER.index('BODY')] = 'універсал'
        self.load([car] * 30)
        self.assertEqual(self.model.usual_bodies, ['minivan', 'suv', 'wagon'])

    def test_trucks_are_not_counted(self):
        truck = row(brand='SKODA', kind='ВАНТАЖНИЙ')
        truck[HEADER.index('BODY')] = 'УНІВЕРСАЛ'
        self.load([row(brand='SKODA')] + [truck] * 40)
        self.assertEqual(self.model.usual_bodies, [])

    def test_empty_file_keeps_what_was_known(self):
        self.model.usual_bodies = ['wagon']
        self.model.save()
        with self.assertRaisesMessage(CommandError, 'немає легкових авто'):
            self.load([row(kind='ВАНТАЖНИЙ')])
        self.model.refresh_from_db()
        self.assertEqual(self.model.usual_bodies, ['wagon'])

    def test_what_is_questioned(self):
        self.assertFalse(is_unusual_body(self.model.pk, 'sedan'))  # nothing is known yet
        self.model.usual_bodies = ['wagon']
        self.model.save()
        self.assertTrue(is_unusual_body(self.model.pk, 'sedan'))
        self.assertFalse(is_unusual_body(self.model.pk, 'wagon'))
        self.assertFalse(is_unusual_body(self.model.pk, 'other'))
        self.assertFalse(is_unusual_body(None, 'sedan'))
