"""scripts/check_upgrade.py: what counts as a record lost or damaged by migrations."""
import importlib.util
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.test import SimpleTestCase, TestCase

from tests.factories import make_user

_spec = importlib.util.spec_from_file_location(
    'check_upgrade', Path(settings.BASE_DIR) / 'scripts' / 'check_upgrade.py')
check_upgrade = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_upgrade)


def table(*rows):
    return {'count': len(rows), 'rows': {str(row['id']): {k: repr(v) for k, v in row.items()} for row in rows}}


def compare(before, after, losses=None, changes=None):
    return check_upgrade.compare(before, after, losses or {}, changes or {})


class CompareTests(SimpleTestCase):
    def test_added_rows_columns_and_tables_are_fine(self):
        before = {'a': table({'id': 1, 'x': 'y'})}
        after = {'a': table({'id': 1, 'x': 'y', 'new': 2}, {'id': 2, 'x': 'z'}), 'b': table({'id': 1})}
        self.assertEqual(compare(before, after), [])

    def test_replaced_row_is_lost_although_the_count_is_the_same(self):
        problems = compare({'a': table({'id': 1})}, {'a': table({'id': 2})})
        self.assertEqual(problems, ['a: rows with these ids are gone: 1'])

    def test_table_without_id_that_shrank(self):
        problems = compare({'a': {'count': 2, 'rows': {}}}, {'a': {'count': 1, 'rows': {}}})
        self.assertEqual(problems, ['a: 2 rows before, 1 after'])

    def test_table_that_is_gone_unless_allowed_or_empty(self):
        before = {'a': table({'id': 1}), 'empty': table()}
        self.assertEqual(compare(before, {}), ['a: the table is gone, it had 1 rows'])
        self.assertEqual(compare(before, {}, losses={'a': 'why'}), [])

    def test_changed_value_and_removed_column_unless_allowed(self):
        before = {'a': table({'id': 1, 'price': '5', 'note': 'n'})}
        after = {'a': table({'id': 1, 'price': '6'})}
        self.assertEqual(compare(before, after), [
            'a.note: changed or removed, for example in id 1',
            'a.price: changed or removed, for example in id 1',
        ])
        self.assertEqual(compare(before, after, changes={'a.note': 'why', 'a.price': 'why'}), [])


class DatabaseTests(TestCase):
    def test_snapshot_holds_every_row_and_main_models_are_read(self):
        user = make_user()
        before = check_upgrade.snapshot(connection)
        stored = before['users_customuser']
        self.assertEqual((stored['count'], stored['rows'][str(user.pk)]['email']), (1, repr(user.email)))
        self.assertEqual(check_upgrade.unreadable_models(before, labels=('users.CustomUser',)), [])

    def test_main_model_without_old_rows_is_a_problem(self):
        problems = check_upgrade.unreadable_models({}, labels=('users.CustomUser',))
        self.assertEqual(problems, [
            'users.CustomUser: no rows in the old database, the upgrade of this model is not checked'])
