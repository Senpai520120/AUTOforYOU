"""Outside data: lots of a source, the registers, NHTSA, form tokens, senders of mail. Edges found untested by the mutation run."""
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework import serializers

from integrations import captcha, importer, lot_collect, mvs, mvs_lookup, services
from integrations import serializers as integration_serializers
from integrations.email import EmailProvider
from integrations.lot_sources import SourceLot, SourceUnavailable, get_adapter
from integrations.models import LotSource, LotSyncRun, OutboxMessage, write_outbox
from integrations.providers import NHTSAVinDecodeProvider, _short
from integrations.views import _car_of
from listings.models import Listing
from tests.base import CleanCacheTestCase
from tests.factories import make_admin_role, make_listing, make_vehicle
from vehicles.models import VehicleImage


class LotRulesTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.source = LotSource.objects.create(code='s', title='S', adapter='demo', enabled=True, daily_limit=3, seller=make_admin_role())

    def lots(self, count):
        for number in range(1, count + 1):
            listing = make_listing(make_vehicle(), self.source.seller, lot_source=self.source, external_id=str(number), price=Decimal(100))
            listing.refresh_from_db()

    def adapter(self, states, listed=None, **kw):
        rows = [SourceLot(external_id=key, data={}) for key in (listed if listed is not None else [k for k, state in states.items() if state != 'removed'])]
        return SimpleNamespace(inventory=lambda: rows, check_alive=lambda ids: states, seen_at=lambda: None, complete=True, rejected=[], **kw)

    def test_an_answer_that_lost_most_lots_is_not_believed(self):
        self.lots(4)
        states = dict.fromkeys('1234', 'active')
        with self.assertRaisesMessage(SourceUnavailable, 'зникло 3 з 4'):
            lot_collect._check(self.source, self.adapter({**states, '1': 'removed', '2': 'removed', '3': 'removed'}))
        with self.assertRaisesMessage(SourceUnavailable, 'жодного з 4'):
            lot_collect._check(self.source, self.adapter(states, listed=['9']))
        run = lot_collect._check(self.source, self.adapter({**states, '1': 'removed', '2': 'removed'}))
        self.assertEqual((run.found, run.removed), (4, 2))

    def test_the_only_lot_may_go(self):
        self.lots(1)
        self.assertEqual(lot_collect._check(self.source, self.adapter({'1': 'removed'}, listed=[])).removed, 1)

    def test_when_it_was_seen(self):
        self.lots(1)
        seen = timezone.now() - timedelta(days=2)
        adapter = self.adapter({'1': 'active'})
        adapter.seen_at = lambda: seen
        lot_collect._check(self.source, adapter)
        self.assertEqual(Listing.objects.get().last_seen_at, seen)

    def test_which_prices_follow_the_source(self):
        self.lots(1)
        listing = Listing.objects.get()
        for price, status, expected in ((None, 'in_stock', 100), (90, 'in_stock', 90), (110, 'in_stock', 110), (70, 'sold', 100)):
            Listing.objects.update(price=100, status=status)
            listing.refresh_from_db()
            with self.subTest(price=price, status=status), \
                    patch('integrations.lot_collect.normalize_lot', return_value={'price': price and Decimal(price)}):
                lot_collect._refresh(listing, SourceLot(external_id='1', data={}), timezone.now())
                self.assertEqual(Listing.objects.get().price, expected)

    def test_one_bad_lot_among_good_ones(self):
        with patch('integrations.lot_collect._create_lot', side_effect=[IntegrityError, None, None, None]):
            run = lot_collect._collect(self.source, get_adapter(self.source))
        self.assertEqual((run.created, run.errors, run.found), (3, 1, 4))
        self.assertIn('не вдалося зберегти', run.message)

    def test_over_the_limit_already(self):
        LotSyncRun.objects.create(source=self.source, kind='collect', created=5)
        with patch('integrations.lot_collect._create_lot') as create:
            self.assertEqual(lot_collect._collect(self.source, get_adapter(self.source)).created, 0)
        create.assert_not_called()

    def test_no_seller(self):
        self.source.seller = None
        with override_settings(LOTS_IMPORT_SELLER_EMAIL=''):
            self.assertIsNone(lot_collect._seller(self.source))
            self.assertEqual(lot_collect._collect(self.source, None).errors, 1)
        seller = make_admin_role()
        with override_settings(LOTS_IMPORT_SELLER_EMAIL=seller.email):
            self.assertEqual(lot_collect._seller(self.source), seller)
        self.assertEqual(get_user_model().objects.filter(email='').count(), 0)

    def test_new_lots_are_marked(self):
        for allowed in (True, False):
            self.source.photos_allowed = allowed
            with self.subTest(allowed=allowed), patch('integrations.lot_collect.import_lot', return_value=(None, SimpleNamespace(pk=0), True)) as run:
                lot_collect._create_lot(self.source, get_adapter(self.source), SourceLot(external_id='1', data={}), {}, self.source.seller)
                self.assertEqual(run.call_args.kwargs, {'photo_source': self.source if allowed else None, 'new_vehicle': True})

    def test_photos_of_a_lot(self):
        vehicle, size = make_vehicle(), VehicleImage._meta.get_field('source_url').max_length
        long = 'https://a.test/' + 'x' * (size - 15)
        importer._store_photos(vehicle, ['http://a.test/0', long + 'x', long, 'https://a.test/2'], self.source)
        self.assertEqual(sorted(vehicle.images.values_list('source_url', 'is_primary')), sorted([(long, True), ('https://a.test/2', False)]))

    def test_rows_of_a_file(self):
        head = 'external_id;vin;make;model;year;fuel_type;engine_cc;mileage_km;price;source_url;state'
        row = '{};WVWZZZ1JZXW00000{};VW;Golf;2020;petrol;1600;1000;5000;{};{}'
        limit = lot_sources_limit()
        links = ['https://a.test/' + 'x' * (limit - 15), 'https://a.test/' + 'x' * (limit - 14)]
        self.source.csv_data = '\n'.join([head, row.format('a', 1, links[0], ''), 'broken;row', row.format('b', 2, links[1], ''),
                                          row.format('c', 3, '', 'y' * 30)])
        self.source.adapter = 'csv'
        adapter = get_adapter(self.source)
        self.assertEqual([(lot.external_id, lot.source_url) for lot in adapter.inventory()], [('a', links[0]), ('b', ''), ('c', '')])
        self.assertFalse(adapter.complete)
        self.assertIn('y' * 20 + '»', adapter.rejected[1])


def lot_sources_limit():
    from integrations.lot_sources import SOURCE_URL_MAX_LENGTH
    return SOURCE_URL_MAX_LENGTH


class MvsEdgeTests(CleanCacheTestCase):
    def resources(self, *rows):
        body = httpx.Response(200, json={'result': {'resources': list(rows)}}).content
        with patch('integrations.mvs.download_limited', return_value=body):
            return mvs.fetch_resources(None)

    def test_which_file_of_a_year(self):
        def file(year, name, modified):
            return {'name': f'Реєстр {year}', 'url': f'https://a.test/{name}', 'last_modified': modified}
        for first, second, chosen in (('2026-01', '2026-02', 'b.zip'), ('2026-02', '2026-01', 'a.zip'), ('2026-01', '2026-01', 'a.zip')):
            with self.subTest(first=first, second=second):
                found = self.resources({'name': 'опис', 'url': 'https://a.test/x.zip'}, file(2025, 'c.csv', first), file(2025, 'a.zip', first), file(2025, 'b.zip', second))
                self.assertEqual(found, {2025: (f'https://a.test/{chosen}', max(first, second))})
        self.assertEqual(self.resources({'name': '', 'url': 'https://a.test/tz_z01012024.zip', 'created': '2026'}), {2024: ('https://a.test/tz_z01012024.zip', '2026')})

    def test_a_bad_answer(self):
        for body in (b'not json', b'{}', b'{"result": []}', b'[]'):
            with self.subTest(body=body), patch('integrations.mvs.download_limited', return_value=body), self.assertRaises(mvs.MvsImportError):
                mvs.fetch_resources(None)
        with patch('integrations.mvs.download_limited', side_effect=httpx.ConnectError('x')), self.assertRaises(mvs.MvsImportError):
            mvs.fetch_resources(None)

    def test_only_a_newer_file_replaces_the_data(self):
        def check(shift):
            batch = SimpleNamespace(slice_date=date(2026, 5, 5) + timedelta(days=shift), rows_bad=0, rows_read=9, rows_stored=9)
            mvs._check_against_active(batch, SimpleNamespace(slice_date=date(2026, 5, 5), rows_stored=9), False)
        check(0)
        check(1)
        with self.assertRaises(mvs.MvsImportError):
            check(-1)

    def test_every_row_is_stored_whatever_the_portion(self):
        for size in (1, 2, 3, 4):
            batch = mvs.MvsImport.objects.create(source_year=2000 + size, resource_url='x')
            fields = [{'vin': f'WVWZZZ1JZXW00000{n}', 'reg_date': date(2026, 1, n), 'operation': '100', 'make': 'BMW', 'model': 'X5'} for n in (1, 2, 3)]
            rows = iter([('store', row) for row in fields] + [('skip', None), ('bad', None)])
            with self.subTest(size=size), patch('integrations.mvs.BATCH_SIZE', size), patch('integrations.mvs._csv_rows', return_value=[(None, None)] * 5), \
                    patch('integrations.mvs.parse_row', side_effect=lambda *_: next(rows)):
                mvs.load_archive(batch, 'x')
                self.assertEqual((batch.rows_read, batch.rows_stored, batch.rows_skipped, batch.rows_bad, batch.slice_date), (5, 3, 1, 1, date(2026, 1, 3)))
            batch.status = mvs.MvsImportStatus.FAILED
            batch.save()

    def test_comparison_with_the_ad(self):
        def compare(year=2020, cc=2000, fuel='БЕНЗИН', ad_cc=2000):
            latest = SimpleNamespace(fuel=fuel, make_year=year, engine_cc=cc)
            return list(mvs_lookup._compare(SimpleNamespace(year=2020, engine_cc=ad_cc, fuel_type='petrol'), latest).values())
        edge = mvs_lookup.ENGINE_TOLERANCE_CC
        self.assertEqual(compare(), [True, True, True])
        self.assertEqual([compare(year=year)[0] for year in (2018, 2019, 2021, 2022, None)], [False, None, None, False, None])
        self.assertEqual([compare(cc=2000 + shift)[2] for shift in (edge, edge + 1, -edge, -edge - 1)], [True, False, True, False])
        self.assertEqual([compare(cc=None)[2], compare(ad_cc=None)[2], compare(fuel='')[1]], [None, None, None])
        for text, kinds in (('ЕЛЕКТРО', {'electric'}), ('ЕЛЕКТРО АБО БЕНЗИН', {'hybrid'}), ('ЕЛЕКТРО АБО ДИЗЕЛЬ', {'hybrid'}), ('ЕЛЕКТРО АБО ГАЗ', {'hybrid'})):
            with self.subTest(text=text):
                self.assertEqual(mvs_lookup._fuel_types(text), kinds)


class NhtsaTests(CleanCacheTestCase):
    def test_one_refused_car_does_not_stop_the_others(self):
        for status, down in ((399, True), (400, False), (404, False), (428, False), (429, True), (430, False), (499, False), (500, True), (503, True)):
            cache.clear()
            error = httpx.HTTPStatusError('x', request=MagicMock(), response=httpx.Response(status))
            with self.subTest(status=status), patch('integrations.services.NHTSARecallsProvider') as provider:
                provider.return_value.resolution.return_value.mode = 'real'
                provider.return_value.call.side_effect = error
                self.assertEqual(services.get_recalls('BMW', 'X5', 2020), {'count': 0, 'results': []})
                self.assertIs(bool(cache.get(services.RECALLS_DOWN_KEY)), down)

    def test_which_car_is_asked_about(self):
        def ask(make='BMW', model='X5', year='2020'):
            return _car_of(SimpleNamespace(query_params={'make': make, 'model': model, 'year': year}))
        self.assertEqual(ask(' BMW  M '), ('BMW M', 'X5', 2020))
        for kw, good in (({'make': 'x' * 64}, True), ({'make': 'x' * 65}, False), ({'model': 'x' * 64}, True), ({'model': 'x' * 65}, False),
                         ({'year': '1950'}, True), ({'year': '1949'}, False), ({'year': '2100'}, True), ({'year': '2101'}, False),
                         ({'make': ''}, False), ({'model': ''}, False), ({'year': 'x'}, False)):
            with self.subTest(kw=kw):
                self.assertIs(ask(**kw) is not None, good)

    def test_a_decoded_vin(self):
        def decode(**row):
            response = MagicMock()
            response.json.return_value = {'Results': [{'Make': 'BMW', 'ErrorCode': '0', **row}]}
            with patch('httpx.get', return_value=response):
                return NHTSAVinDecodeProvider().decode('X')
        good = decode(BodyClass='Sedan', FuelTypePrimary='Gasoline')
        self.assertEqual((good['body_class'], good['fuel_type_primary_raw'], 'error_code' in good), ('Sedan', 'Gasoline', False))
        self.assertIsNone(decode()['body_class'])
        bad = decode(ErrorCode='11', Make='', ErrorText='text')
        self.assertEqual((bad['error_code'], bad['error_text']), ('11', 'text'))
        self.assertEqual(decode(ErrorCode='11', Make='', ErrorText='text', AdditionalErrorText='more')['error_text'], 'more')

    def test_short_text(self):
        self.assertEqual([_short(text, 4) for text in ('abc', 'abcd', 'abcde', ' a  b ', None)], ['abc', 'abcd', 'abc…', 'a b', ''])


class FormTokenTests(CleanCacheTestCase):
    def test_age_of_the_form(self):
        with override_settings(CAPTCHA_MIN_FILL_SECONDS=3, CAPTCHA_FORM_TOKEN_MAX_AGE=100):
            for age, good in ((2, False), (3, True), (100, True), (101, False)):
                with self.subTest(age=age):
                    with patch('integrations.captcha.time.time', return_value=1_000_000):
                        token = captcha.issue_form_token('1.1.1.1')
                    with patch('integrations.captcha.time.time', return_value=1_000_000 + age):
                        self.assertIs(captcha.HoneypotVerifier().verify(token, '1.1.1.1'), good)

    def test_no_token_is_never_sent_to_the_service(self):
        with patch('integrations.captcha.httpx.post') as post:
            for token in ('', None, 5, ['x']):
                with self.subTest(token=token):
                    self.assertEqual(captcha.TurnstileVerifier('x').check(token, '').reason, 'missing')
        post.assert_not_called()


class SmallRulesTests(CleanCacheTestCase):
    def test_sender_of_letters(self):
        for value, good in (('Авто <a@site.com>', True), ('a@site.com', True), ('Авто <a@example.com>', False), ('a@localhost', False), ('x@y@localhost', False),
                            ('a@localhost@site.com', True), ('a@shop.local', False)):
            with self.subTest(value=value), override_settings(DEFAULT_FROM_EMAIL=value):
                self.assertIs(EmailProvider._from_ok(), good)

    def test_year_of_the_car(self):
        field = next(c for c in vars(integration_serializers).values() if hasattr(c, 'validate_year'))
        year = timezone.localdate().year
        self.assertEqual([field.validate_year(None, value) for value in (year, year + 1)], [year, year + 1])
        with self.assertRaises(serializers.ValidationError):
            field.validate_year(None, year + 2)

    def test_outbox_keeps_the_last_ones(self):
        for keep, left in ((3, 3), (1, 1), (0, 1)):
            with self.subTest(keep=keep), override_settings(DEMO_OUTBOX_KEEP=keep):
                rows = [write_outbox('x', 'я' * 300, 'т' * 300) for _ in range(4)]
                self.assertEqual(set(OutboxMessage.objects.all()), set(rows[-left:]))
        self.assertEqual((len(rows[0].recipient), len(rows[0].subject)), (255, 255))


class VinBodyTests(SimpleTestCase):
    def test_archive_columns(self):
        head = ('D_REG', 'BRAND', 'MODEL', 'VIN', 'MAKE_YEAR', 'KIND', 'FUEL', 'CAPACITY')
        self.assertEqual(mvs._header_index(("CD.OPER_CODE||'-'||X", *head))['OPER'], 0)
        for columns in (head, ("OPER_CODE||'a'", "OPER_CODE||'b'", *head)):
            with self.subTest(columns=columns), self.assertRaises(mvs.MvsImportError):
                mvs._header_index(columns)
