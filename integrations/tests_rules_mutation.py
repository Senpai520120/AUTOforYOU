"""Edges of the outside data that the mutation run found untested: the MVS register, lot files, NHTSA limits."""
import io
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from integrations import mvs
from integrations.lot_sources import SourceUnavailable, get_adapter
from integrations.models import LotSource
from integrations.services import _safety_lookup_allowed
from tests.base import CleanCacheTestCase
from tests.factories import make_catalog


class MvsFileTests(SimpleTestCase):
    HEADER = ('OPER', 'D_REG', 'BRAND', 'MODEL', 'VIN', 'MAKE_YEAR', 'KIND', 'FUEL', 'CAPACITY')

    def row(self, **changes):
        values = {
            'OPER': '100 - ПЕРВИННА', 'D_REG': '05.03.2026', 'BRAND': 'BMW', 'MODEL': 'X5', 'VIN': 'WVWZZZ1JZXW000001',
            'MAKE_YEAR': '2020', 'KIND': 'легковий', 'FUEL': 'ДИЗЕЛЬ', 'CAPACITY': '1995', **changes,
        }
        return mvs.parse_row(mvs._header_index(self.HEADER), [values[name] for name in self.HEADER])

    def test_year_of_an_archive(self):
        for name, url, year in (
            ('Дані 2025', '', 2025), ('z01012026_z01062026', '', 2026), ('', 'https://data.gov.ua/2019/reg2024.zip', 2024),
            ('z31122025', '', None), ('120255', '', None), ('', '', None), (None, None, None),
        ):
            with self.subTest(name=name, url=url):
                self.assertEqual(mvs._resource_year({'name': name, 'url': url}), year)

    def test_encoding(self):
        text = 'Легковий'
        self.assertEqual(mvs._encoding('\ufeffa'.encode()), 'utf-8-sig')
        self.assertEqual(mvs._encoding(text.encode()[:-1]), 'utf-8')  # cut in the middle of a letter
        self.assertEqual(mvs._encoding(text.encode('cp1251')), 'cp1251')

    def test_unpacked_size_is_counted(self):
        budget = [5]
        reader = mvs._LimitedReader(io.BytesIO(b'1234567'), budget)
        self.assertEqual(reader.read(5), b'12345')
        with self.assertRaises(mvs.MvsImportError):
            reader.read(1)

    def test_too_long_line_is_dropped_and_the_next_one_is_kept(self):
        limit = mvs.MAX_LINE
        lines = ['a' * (limit - 1) + '\n', 'b' * (limit * 2 + 5) + '\n', 'c\n', 'd' * limit]
        self.assertEqual(list(mvs._lines(io.StringIO(''.join(lines)))), [lines[0], '\n', 'c\n', '\n'])

    def test_header(self):
        renamed = ("CD.OPER_CODE||'-'||CD.OPERAS", *self.HEADER[1:])
        self.assertEqual(mvs._header_index(renamed)['OPER'], 0)
        for header in (self.HEADER[1:], (*self.HEADER, 'OWNER'), (*renamed, 'X.OPER_CODE')):
            with self.subTest(header=header), self.assertRaises(mvs.MvsImportError):
                mvs._header_index(header)

    def test_row(self):
        kind, fields = self.row()
        self.assertEqual(kind, 'store')
        self.assertEqual((fields['operation'], fields['reg_date'], fields['make_year'], fields['engine_cc']),
                         ('100', date(2026, 3, 5), 2020, 1995))
        self.assertEqual(self.row(OPER='ПЕРЕРЕЄСТРАЦІЯ')[1]['operation'], 'ПЕРЕРЕЄСТРАЦІЯ')
        for changes, expected in (
            ({'KIND': 'ВАНТАЖНИЙ'}, 'skip'), ({'VIN': 'НЕМАЄ'}, 'skip'), ({'D_REG': '2026'}, 'bad'), ({'OPER': ''}, 'bad'),
            ({'D_REG': (date.today() + timedelta(days=1)).isoformat()}, 'bad'), ({'BRAND': 'BM\ufffd'}, 'bad'),
            ({'MODEL': 'X\x005'}, 'bad'), ({'D_REG': date.today().isoformat()}, 'store'),
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.row(**changes)[0], expected)
        index = mvs._header_index(self.HEADER)
        self.assertEqual([mvs.parse_row(index, row)[0] for row in (None, ['x'] * 8, ['x'] * 10)], ['bad'] * 3)

    def test_numbers(self):
        for value, expected in (
            ('1', 1), ('30000', 30000), ('1995,5', 1995), ('0', None), ('30001', None), ('NaN', None), ('Infinity', None), ('', None),
        ):
            with self.subTest(value=value):
                self.assertEqual(mvs._parse_int(value, 1, 30000), expected)

    def test_when_a_new_file_may_replace_the_active_one(self):
        day = date(2026, 5, 1)

        def refused(force=False, active_day=day, new_day=day, bad=5, stored=80, active=True):
            batch = SimpleNamespace(slice_date=new_day, rows_bad=bad, rows_read=100, rows_stored=stored)
            old = SimpleNamespace(slice_date=active_day, rows_stored=100) if active else None
            try:
                mvs._check_against_active(batch, old, force)
            except mvs.MvsImportError:
                return True
            return False
        self.assertFalse(refused())
        self.assertFalse(refused(active=False, stored=1))
        self.assertFalse(refused(force=True, bad=99, stored=1))
        self.assertFalse(refused(active_day=None))
        older = day - timedelta(days=1)
        for options in ({'bad': 6}, {'stored': 79}, {'new_day': older}, {'new_day': older, 'force': True}):
            with self.subTest(options=options):
                self.assertTrue(refused(**options))


class LotFileTests(SimpleTestCase):
    HEADER = 'external_id;vin;make;model;year;fuel_type;engine_cc;mileage_km;price;source_url;state'

    def row(self, number='A1', url='https://a.test/1', state=''):
        return f'{number};1HGBH41JXMN109186;Honda;Civic;2021;petrol;2000;100;900;{url};{state}'

    def read(self, *rows, header=HEADER, mapping=None):
        source = LotSource(code='csv', adapter='csv', csv_data='\n'.join((header, *rows)), column_mapping=mapping or {})
        adapter = get_adapter(source)
        return adapter, adapter.inventory()

    def test_repeated_lot_is_rejected_and_the_file_stays_complete(self):
        adapter, lots = self.read(self.row(), self.row(url='https://a.test/2'))
        self.assertEqual([lot.external_id for lot in lots], ['A1'])
        self.assertEqual(len(adapter.rejected), 1)
        self.assertIn('рядок 3', adapter.rejected[0])
        self.assertTrue(adapter.complete)

    def test_cut_row_or_a_row_without_a_number_makes_the_file_incomplete(self):
        for bad in ('A2;1HGBH41JXMN109186', self.row('A2') + ';extra', self.row(''), self.row('A' * 65)):
            with self.subTest(row=bad):
                adapter, lots = self.read(self.row(), bad)
                self.assertFalse(adapter.complete)
                self.assertEqual((len(lots), len(adapter.rejected)), (1, 1))
        self.assertTrue(self.read(self.row('A' * 64))[0].complete)

    def test_file_without_lots_or_columns_is_refused(self):
        for rows, options in (((), {}), ((self.row(),), {'header': 'make;model'}), ((self.row(),), {'mapping': {'price': 'cost'}})):
            with self.subTest(options=options), self.assertRaises(SourceUnavailable):
                self.read(*rows, **options)

    def test_too_many_rows(self):
        rows = [self.row(f'A{n}') for n in range(3)]
        with patch('integrations.lot_sources.CSV_MAX_ROWS', 3):
            self.assertEqual(len(self.read(*rows)[1]), 3)
        with patch('integrations.lot_sources.CSV_MAX_ROWS', 2), self.assertRaises(SourceUnavailable):
            self.read(*rows)


class SafetyLookupLimitTests(CleanCacheTestCase):
    @override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
    def test_unknown_models_do_not_take_the_lookups_of_real_cars(self):
        make_catalog('Toyota', 'Camry')
        cache.clear()
        with patch('integrations.services.time.time', return_value=1_000_000):
            self.assertEqual([_safety_lookup_allowed('Zzz', str(n)) for n in range(3)], [True, False, False])
            self.assertEqual([_safety_lookup_allowed('Toyota', 'Camry') for _ in range(5)], [True] * 3 + [False] * 2)
        with patch('integrations.services.time.time', return_value=1_000_060):
            self.assertTrue(_safety_lookup_allowed('Toyota', 'Camry'))
