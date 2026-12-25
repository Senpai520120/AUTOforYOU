"""9.62: import of the open MVS register and the lookup by VIN. No network: transport and DNS are replaced."""
import io
import tempfile
import zipfile
from datetime import date
from unittest import mock

import httpx
from django.core.management import CommandError, call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from integrations import mvs, mvs_lookup
from integrations.models import MvsImport, MvsImportStatus, MvsRegistration
from integrations.tasks import import_mvs_registry_task
from local_listings.models import LocalListing
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_local_listing, make_moderator, make_user

VIN = 'WVWZZZ1KZAW000001'
OTHER_VIN = 'WVWZZZ1KZAW000002'
HEADER = ['PERSON', 'OPER', 'D_REG', 'DEP', 'BRAND', 'MODEL', 'VIN', 'MAKE_YEAR', 'COLOR', 'KIND', 'PURPOSE',
          'BODY', 'FUEL', 'CAPACITY', 'POWER_KWT', 'OWN_WEIGHT', 'TOTAL_WEIGHT']
ZIP_URL = 'https://data.gov.ua/dataset/x/resource/y/download/tz_z01012026_po31082026.zip'


def row(vin=VIN, reg_date='14.05.2026', oper='315 - ПЕРЕРЕЄСТРАЦІЯ', kind='ЛЕГКОВИЙ', fuel='БЕНЗИН',
        capacity='1968', year='2015', brand='SKODA "OCTAVIA"'):
    values = {'PERSON': 'P', 'OPER': oper, 'D_REG': reg_date, 'DEP': 'ТСЦ 0541', 'BRAND': brand, 'MODEL': 'OCTAVIA',
              'VIN': vin, 'MAKE_YEAR': year, 'COLOR': 'СІРИЙ', 'KIND': kind, 'PURPOSE': 'ЗАГАЛЬНИЙ',
              'BODY': 'СЕДАН; 4', 'FUEL': fuel, 'CAPACITY': capacity, 'POWER_KWT': '', 'OWN_WEIGHT': '1300',
              'TOTAL_WEIGHT': '1900'}
    return [values[name] for name in HEADER]


def make_zip(rows, header=HEADER, encoding='utf-8-sig'):
    def line(values):
        return ';'.join('"' + value.replace('"', '""') + '"' for value in values)

    text = '\r\n'.join(line(values) for values in [header, *rows]) + '\r\n'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('tz.csv', text.encode(encoding))
    return buffer.getvalue()


class _Site:
    """data.gov.ua: the CKAN answer and the archive."""

    def __init__(self, archive, modified='2026-09-10T00:00:00', url=ZIP_URL):
        self.archive, self.modified, self.url = archive, modified, url
        self.downloads = 0

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, request):
        if request.url.path == '/api/3/action/package_show':
            return httpx.Response(200, json={'result': {'resources': [
                {'name': 'за 2026 рік', 'url': self.url, 'last_modified': self.modified},
            ]}})
        self.downloads += 1
        return httpx.Response(200, content=self.archive)


class ImportMixin:
    def load(self, rows=None, site=None, **kwargs):
        site = site or _Site(make_zip(rows if rows is not None else [row()]))
        with mock.patch.object(mvs, 'make_client', site.client), mock.patch(
                'core.safe_download._resolve', return_value=['93.184.216.34']):
            return mvs.run_import(**kwargs)


class ImportTests(ImportMixin, CleanCacheTestCase):
    def test_keeps_only_passenger_cars_with_vin_and_counts_the_rest(self):
        short = row()[:5]
        batch, = self.load([
            row(), row(reg_date='2026-06-01', oper='530', vin=VIN.lower()), row(kind='ВАНТАЖНИЙ', vin=OTHER_VIN),
            row(vin='123'), row(reg_date='31.02.2026'), short,
        ], force=True)

        self.assertEqual(
            (batch.rows_read, batch.rows_stored, batch.rows_skipped, batch.rows_bad), (6, 2, 2, 2))
        self.assertEqual(batch.status, MvsImportStatus.ACTIVE)
        self.assertEqual(batch.slice_date, date(2026, 6, 1))
        first = MvsRegistration.objects.order_by('reg_date').first()
        self.assertEqual(
            (first.vin, first.reg_date, first.operation, first.make, first.make_year, first.engine_cc, first.fuel),
            (VIN, date(2026, 5, 14), '315', 'SKODA "OCTAVIA"', 2015, 1968, 'БЕНЗИН'))

    def test_reads_cp1251(self):
        self.load(site=_Site(make_zip([row()], encoding='cp1251')))

        self.assertEqual(MvsRegistration.objects.get().fuel, 'БЕНЗИН')

    def test_owner_department_and_colour_have_no_column(self):
        names = {field.name for field in MvsRegistration._meta.get_fields()}

        self.assertEqual(names, {'id', 'batch', 'vin', 'reg_date', 'operation', 'make', 'model', 'make_year',
                                 'engine_cc', 'fuel'})

    def test_repeated_import_leaves_one_copy(self):
        self.load([row(), row()])
        self.load([row(), row()], force=True)

        self.assertEqual(MvsRegistration.objects.count(), 1)
        self.assertEqual(MvsImport.objects.filter(status=MvsImportStatus.ACTIVE).count(), 1)
        self.assertEqual(MvsImport.objects.filter(status=MvsImportStatus.REPLACED).count(), 1)

    def test_unchanged_file_is_not_downloaded_again(self):
        site = _Site(make_zip([row()]))
        self.load(site=site)

        self.assertEqual(self.load(site=site), [])
        self.assertEqual(site.downloads, 1)
        site.modified = '2026-10-10T00:00:00'
        self.assertEqual(len(self.load(site=site)), 1)

    def test_failure_in_the_middle_keeps_the_previous_data(self):
        self.load([row()])
        create = MvsRegistration.objects.bulk_create
        calls = []

        def broken(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise OSError('disk full')
            return create(*args, **kwargs)

        with mock.patch.object(mvs, 'BATCH_SIZE', 1), mock.patch.object(
                MvsRegistration.objects, 'bulk_create', broken):
            with self.assertRaisesMessage(OSError, 'disk full'):
                self.load([row(vin=OTHER_VIN), row(vin=OTHER_VIN, reg_date='15.05.2026')], force=True)

        self.assertEqual([r.vin for r in MvsRegistration.objects.all()], [VIN])
        self.assertEqual([r.vin for r in mvs_lookup.operations(VIN)], [VIN])
        failed = MvsImport.objects.get(status=MvsImportStatus.FAILED)
        self.assertIn('disk full', failed.error)

    def test_rows_of_an_unfinished_import_are_not_read(self):
        batch = MvsImport.objects.create(source_year=2026, resource_url=ZIP_URL)
        MvsRegistration.objects.create(batch=batch, vin=VIN, reg_date=date(2026, 1, 1), operation='1')

        self.assertEqual(list(mvs_lookup.operations(VIN)), [])

    def test_file_without_cars_does_not_replace_data(self):
        self.load([row()])

        with self.assertRaisesMessage(mvs.MvsImportError, 'попередні дані залишено'):
            self.load([row(kind='ВАНТАЖНИЙ')], force=True)

        self.assertEqual(MvsRegistration.objects.count(), 1)

    def test_file_of_2026_with_an_expression_column_and_short_years(self):
        header = ["CD.OPER_CODE||'-'||CD.OPERAS" if name == 'OPER' else name for name in HEADER]

        self.load(site=_Site(make_zip([row(reg_date='01.02.26', oper='308 - ПЕРЕРЕЄСТРАЦІЯ')], header=header)))

        record = MvsRegistration.objects.get()
        self.assertEqual((record.reg_date.isoformat(), record.operation), ('2026-02-01', '308'))

    def test_unknown_and_missing_columns_are_named(self):
        header = [*HEADER[:-1], 'SURPRISE']

        with self.assertRaisesMessage(mvs.MvsImportError, 'незнайомі колонки: SURPRISE'):
            self.load(site=_Site(make_zip([row()], header=header)))
        with self.assertRaisesMessage(mvs.MvsImportError, 'Немає колонок: VIN'):
            self.load(site=_Site(make_zip([row()], header=[n if n != 'VIN' else 'PERSON' for n in HEADER])))

    def test_unpacked_size_limit(self):
        with override_settings(MVS_REGISTRY_MAX_UNPACKED_MB=0):
            with self.assertRaisesMessage(mvs.MvsImportError, 'розпакований файл більший'):
                self.load()

    def test_archive_size_limit_and_temp_file_removed(self):
        created = []
        real = tempfile.NamedTemporaryFile

        def spy(*args, **kwargs):
            handle = real(*args, **kwargs)
            created.append(handle.name)
            return handle

        with override_settings(MVS_REGISTRY_MAX_ARCHIVE_MB=0), mock.patch.object(
                mvs.tempfile, 'NamedTemporaryFile', spy):
            with self.assertRaisesMessage(mvs.MvsImportError, 'файл більший за ліміт'):
                self.load()

        self.assertEqual(len(created), 1)
        self.assertFalse(mvs.os.path.exists(created[0]))

    def test_archive_from_another_host_or_plain_http_is_refused(self):
        for url in ('https://evil.example/2026.zip', 'http://data.gov.ua/2026.zip'):
            with self.subTest(url=url):
                site = _Site(make_zip([row()]), url=url)
                with self.assertRaisesMessage(mvs.MvsImportError, 'хост не дозволено'):
                    self.load(site=site, force=True)
                self.assertEqual(site.downloads, 0)

    def test_redirect_to_a_foreign_host_is_not_followed(self):
        requested = []

        class Redirecting(_Site):
            def handle(self, request):
                requested.append(request.url.host)
                if request.url.path.startswith('/api/'):
                    return super().handle(request)
                return httpx.Response(302, headers={'location': 'https://evil.example/2026.zip'})

        with self.assertRaisesMessage(mvs.MvsImportError, 'хост не дозволено'):
            self.load(site=Redirecting(make_zip([row()])))

        self.assertEqual(requested, ['data.gov.ua', 'data.gov.ua'])

    def test_many_bad_rows_need_force(self):
        rows = [row(), row(reg_date='31.02.2026')]

        with self.assertRaisesMessage(mvs.MvsImportError, 'зіпсованих рядків 1 з 2'):
            self.load(rows)
        self.assertEqual(MvsRegistration.objects.count(), 0)
        self.load(rows, force=True)

        self.assertEqual(MvsRegistration.objects.count(), 1)

    def test_much_fewer_rows_than_active_need_force(self):
        self.load([row(), row(vin=OTHER_VIN)])
        smaller = make_zip([row()])

        with self.assertRaisesMessage(mvs.MvsImportError, 'записів 1 проти 2'):
            self.load(site=_Site(smaller, modified='2026-10-10'))
        self.assertEqual(MvsRegistration.objects.count(), 2)
        self.load(site=_Site(smaller, modified='2026-10-10'), force=True)

        self.assertEqual(MvsRegistration.objects.count(), 1)

    def test_broken_archive_of_an_old_year_does_not_hold_back_the_new_one(self):
        resources = {2025: (f'{ZIP_URL}?2025', timezone.now()), 2026: (ZIP_URL, timezone.now())}

        def import_year(client, year, *args):
            if year == 2025:
                raise mvs.MvsImportError('змінилися колонки')
            imported.append(year)

        imported = []
        with mock.patch.object(mvs, 'fetch_resources', return_value=resources), \
                mock.patch.object(mvs, 'import_year', side_effect=import_year), \
                self.assertRaisesMessage(mvs.MvsImportError, '2025: змінилися колонки'):
            mvs.run_import(years=[2025, 2026])

        self.assertEqual(imported, [2026])

    def test_older_file_never_replaces_newer_data(self):
        self.load([row(reg_date='02.07.2026')])

        with self.assertRaisesMessage(mvs.MvsImportError, 'файл старіший за діючий'):
            self.load([row(reg_date='14.05.2026')], force=True)

        self.assertEqual(MvsRegistration.objects.get().reg_date, date(2026, 7, 2))

    def test_second_import_is_refused_while_one_runs(self):
        MvsImport.objects.create(source_year=2025, resource_url=ZIP_URL)

        with self.assertRaisesMessage(mvs.MvsImportError, 'інший імпорт ще виконується'):
            self.load()

        self.assertEqual(MvsRegistration.objects.count(), 0)

    def test_abandoned_import_does_not_lock_forever(self):
        dead = MvsImport.objects.create(source_year=2025, resource_url=ZIP_URL)
        MvsImport.objects.filter(pk=dead.pk).update(started_at=timezone.now() - mvs.STALE_AFTER * 2)

        self.load()

        dead.refresh_from_db()
        self.assertEqual(dead.status, MvsImportStatus.FAILED)
        self.assertEqual(MvsRegistration.objects.count(), 1)

    def test_import_taken_for_dead_is_not_switched_on(self):
        batch = MvsImport.objects.create(source_year=2026, resource_url=ZIP_URL, status=MvsImportStatus.FAILED,
                                         slice_date=date(2026, 1, 1))

        with self.assertRaisesMessage(mvs.MvsImportError, 'визнано перерваним'):
            mvs._activate(batch, False)

    def test_endless_line_is_cut_and_counted_as_bad(self):
        with mock.patch.object(mvs, 'MAX_LINE', 400):
            batch, = self.load([row(), row(brand='x' * 1000), row(vin=OTHER_VIN)], force=True)

        self.assertEqual((batch.rows_read, batch.rows_stored, batch.rows_bad), (3, 2, 1))

    def test_off_means_no_command_and_no_download(self):
        with override_settings(MVS_REGISTRY_ENABLED=False), mock.patch.object(mvs, 'run_import') as run:
            import_mvs_registry_task.delay()
            with self.assertRaisesMessage(CommandError, 'MVS_REGISTRY_ENABLED=false'):
                call_command('import_mvs_registry')

        run.assert_not_called()

    def test_enabled_task_runs_the_import(self):
        with mock.patch.object(mvs, 'run_import') as run:
            import_mvs_registry_task.delay()

        run.assert_called_once_with()


class LookupApiTests(ImportMixin, CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.listing = make_local_listing(
            self.owner, vin=VIN, year=2015, fuel_type='diesel', engine_cc=2000, show_vin=True)
        self.url = f'/api/v1/local/listings/{self.listing.pk}/registry/'
        self.full_url = f'{self.url}operations/'

    def load_history(self):
        self.load([row(reg_date='14.05.2026'), row(reg_date='02.07.2026', oper='530')])

    def test_public_summary_has_no_vin_and_no_dates_of_operations(self):
        self.load_history()

        response = APIClient().get(self.url)

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(
            (data['in_registry'], data['first_record_year'], data['operations_count'], data['year_matches'],
             data['fuel_matches'], data['engine_matches'], data['loaded_years'], data['can_see_operations'],
             data['license']),
            (True, 2026, 2, True, False, True, [2026], False, 'CC BY 4.0'))
        body = response.content.decode()
        self.assertNotIn(VIN, body)
        self.assertNotIn('2026-05-14', body)

    def test_hidden_vin_gives_buyers_a_verdict_only(self):
        self.load_history()
        LocalListing.objects.filter(pk=self.listing.pk).update(show_vin=False)

        data = APIClient().get(self.url).json()

        self.assertEqual(set(data), {'available', 'can_see_operations', 'verdict', 'loaded_years', 'slice_date',
                                     'source_url', 'license', 'license_url'})
        self.assertEqual(data['verdict'], 'differs')
        for user in (self.owner, make_moderator()):
            self.assertEqual(auth_client(user).get(self.url).json()['operations_count'], 2)

    def test_hidden_vin_verdicts_match_and_not_found(self):
        self.load([row(fuel='ДИЗЕЛЬНЕ ПАЛИВО')])
        LocalListing.objects.filter(pk=self.listing.pk).update(show_vin=False)
        self.assertEqual(APIClient().get(self.url).json()['verdict'], 'matches')
        LocalListing.objects.filter(pk=self.listing.pk).update(vin=OTHER_VIN)

        self.assertEqual(APIClient().get(self.url).json()['verdict'], 'not_found')

    def test_engine_volume_is_compared_as_typed_in_litres(self):
        for registry, advertised, expected in ((2143, 2200, True), (1248, 1300, True), (1598, 2000, False),
                                               (1899, 2000, False)):
            with self.subTest(registry=registry, advertised=advertised):
                listing = LocalListing(year=2015, fuel_type='diesel', engine_cc=advertised)
                latest = MvsRegistration(make_year=2015, engine_cc=registry, fuel='')
                self.assertIs(mvs_lookup._compare(listing, latest)['engine_matches'], expected)

    def test_one_year_apart_is_neither_match_nor_mismatch(self):
        for make_year, expected in ((2015, True), (2014, None), (2016, None), (2013, False), (2017, False)):
            with self.subTest(make_year=make_year):
                latest = MvsRegistration(make_year=make_year, fuel='')
                self.assertIs(mvs_lookup._compare(LocalListing(year=2015), latest)['year_matches'], expected)

    def test_coverage_lists_the_loaded_years_with_gaps(self):
        self.load_history()
        MvsImport.objects.create(source_year=2023, resource_url=ZIP_URL, status=MvsImportStatus.ACTIVE)

        self.assertEqual(APIClient().get(self.url).json()['loaded_years'], [2023, 2026])

    def test_operations_have_their_own_stricter_throttle(self):
        client = auth_client(self.owner)
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'mvs_registry_operations': '1/hour'}):
            self.assertEqual(client.get(self.full_url).status_code, 200)
            self.assertEqual(client.get(self.full_url).status_code, 429)
            self.assertEqual(client.get(self.url).status_code, 200)

    def test_vin_without_records(self):
        self.load([row(vin=OTHER_VIN)])

        data = APIClient().get(self.url).json()

        self.assertEqual((data['available'], data['in_registry'], data['operations_count'],
                          data['first_record_year'], data['year_matches']), (True, False, 0, None, None))

    def test_no_block_without_vin_or_without_loaded_data(self):
        self.assertEqual(APIClient().get(self.url).json(), {'available': False})
        self.load_history()
        LocalListing.objects.filter(pk=self.listing.pk).update(vin='')

        self.assertEqual(APIClient().get(self.url).json(), {'available': False})

    def test_full_list_for_owner_and_moderator(self):
        self.load_history()
        for user in (self.owner, make_moderator()):
            with self.subTest(user=user.email):
                response = auth_client(user).get(self.full_url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['vin'], VIN)
                self.assertEqual([r['date'] for r in response.json()['results']], ['2026-05-14', '2026-07-02'])

    def test_full_list_anonymous_401_foreign_404(self):
        self.assertEqual(APIClient().get(self.full_url).status_code, 401)
        self.assertEqual(auth_client(make_user()).get(self.full_url).status_code, 404)

    def test_hidden_ad_only_for_owner_and_moderator(self):
        self.load_history()
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.PENDING)

        self.assertEqual(APIClient().get(self.url).status_code, 404)
        self.assertEqual(auth_client(make_user()).get(self.url).status_code, 404)
        self.assertEqual(auth_client(self.owner).get(self.url).status_code, 200)
        self.assertEqual(auth_client(make_moderator()).get(self.url).status_code, 200)

    def test_owner_does_not_reach_a_deleted_ad(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.DELETED)

        self.assertEqual(auth_client(self.owner).get(self.full_url).status_code, 404)

    def test_off_means_404(self):
        with override_settings(MVS_REGISTRY_ENABLED=False):
            self.assertEqual(APIClient().get(self.url).status_code, 404)
            self.assertEqual(auth_client(self.owner).get(self.full_url).status_code, 404)

    def test_fuel_wording(self):
        cases = {
            'БЕНЗИН': {'petrol', 'hybrid'}, 'ДИЗЕЛЬНЕ ПАЛИВО': {'diesel', 'hybrid'}, 'ЕЛЕКТРО': {'electric'},
            'ЕЛЕКТРО АБО БЕНЗИН': {'hybrid'}, 'БЕНЗИН АБО ГАЗ': {'petrol', 'gas', 'hybrid'}, 'ГАЗ': {'gas'},
            'НЕ ВИЗНАЧЕНО': set(),
        }
        for wording, expected in cases.items():
            with self.subTest(wording=wording):
                self.assertEqual(mvs_lookup._fuel_types(wording), expected)
