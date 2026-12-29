"""The data migration adds insurance to the untouched default list only."""
from importlib import import_module

from django.apps import apps

from pricing.models import DEFAULT_EXCLUSIONS_TEXT, CalculatorSettings
from tests.base import CleanCacheTestCase

migration = import_module('pricing.migrations.0026_insurance_exclusion')


class InsuranceExclusionMigrationTests(CleanCacheTestCase):
    def migrated(self, text):
        row = CalculatorSettings.load()
        row.exclusions_text = text
        row.save()
        migration.add_insurance(apps, None)
        row.refresh_from_db()
        return row.exclusions_text

    def test_untouched_default_gets_insurance(self):
        for text in (migration.OLD_TEXT, migration.OLD_TEXT.replace('\n', '\r\n')):
            with self.subTest(text=text):
                self.assertEqual(self.migrated(text), DEFAULT_EXCLUSIONS_TEXT)

    def test_owner_text_stays(self):
        own = migration.OLD_TEXT + '\nМоє доповнення'

        self.assertEqual(self.migrated(own), own)
