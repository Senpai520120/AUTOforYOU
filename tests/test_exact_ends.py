"""The exact ends of limits in functions that need no request: one step before, the limit, one step after."""
import io
import itertools
import zipfile
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.exceptions import ValidationError

from core import safe_download, uploads
from core.secret_key import MIN_PROD_KEY_LENGTH, resolve_secret_key
from instagram import content
from integrations import mvs
from leads import funnel
from leads import notify as lead_notify
from local_listings import csv_import, photo_hash, search, throttles, validators
from messaging import safety
from pricing import calculator
from task_ledger.models import FailedTask
from task_ledger.sanitize import safe_kwargs
from task_ledger.signals import record_failed_task
from telegram_bot import texts
from telegram_bot.formatting import format_price
from tests.base import CleanCacheTestCase
from tests.factories import make_local_listing, make_user
from users import new_account
from vehicles import catalog, registry_names
from vehicles.models import VehicleMake, VehicleModel


class CsvTests(SimpleTestCase):
    header = ','.join(csv_import.REQUIRED_COLUMNS)

    def rows(self, text, limit=2):
        return csv_import.read_table(text.encode(), limit)

    def refused(self, *args, **kw):
        with self.assertRaises(ValidationError) as error:
            self.rows(*args, **kw)
        return str(error.exception.detail)

    def test_rows(self):
        self.assertEqual([row[0] for row in self.rows(f'{self.header}\n\na\n,,\nb\n')[0]], [3, 5])
        self.assertIn('не більше 2', self.refused(f'{self.header}\na\nb\nc\n'))

    def test_columns(self):
        spare = csv_import._MAX_COLUMNS - len(csv_import.REQUIRED_COLUMNS)
        wide = ','.join([self.header, *(f'x{number}' for number in range(spare))])
        self.assertEqual(len(self.rows(f'{wide}\na\n')[1]), spare)
        self.assertIn('Забагато колонок', self.refused(f'{wide},y\na\n'))
        self.assertIn('повторюються: z.', self.refused(f'{self.header},z,z,q\na\n'))
        self.assertIn('повторюються: z.', self.refused(f'{self.header},z,z,z\na\n'))

    def test_separator_is_taken_from_the_first_line(self):
        for mark, other in ((';', ','), (',', ';')):
            with self.subTest(mark=mark):
                rows, _ = self.rows(f'{self.header.replace(",", mark)}\n1{other}5{mark}2{other * 40}\n')
                self.assertEqual(rows[0][1][csv_import.REQUIRED_COLUMNS[0]], f'1{other}5')

    @override_settings(LOCAL_LISTING_CSV_MAX_SIZE_MB=1)
    def test_size(self):
        for extra, read in ((0, True), (1, False)):
            upload = SimpleNamespace(size=1024 * 1024 + extra, read=lambda: b'')
            with self.subTest(extra=extra), patch('local_listings.csv_import.read_table', return_value='rows') as table:
                if read:
                    self.assertEqual(csv_import.read_file(upload), 'rows')
                else:
                    with self.assertRaises(ValidationError):
                        csv_import.read_file(upload)
                self.assertIs(table.called, read)

    def test_yes_and_no(self):
        self.assertEqual(csv_import._YES_NO, {'так': True, 'ні': False})


class SearchTests(CleanCacheTestCase):
    def test_words_of_a_name(self):
        for name, key in (('CX-5', {'ks', '5', 'ks5'}), ('RAV4', {'rav4', 'rav', '4'}), ('Golf', {'golf'}), ('', set())):
            with self.subTest(name=name):
                self.assertEqual(set(search.build_search_key(name).split()), key)

    def test_only_changed_keys_are_written(self):
        ads = [make_local_listing(make_user(), make=make) for make in ('Audi', 'Zaz')]
        model = type(ads[0])
        for broken in ('', 'zzzz', '!'):
            model.objects.filter(pk=ads[0].pk).update(search_key=broken)
            with self.subTest(broken=broken), patch.object(model.objects, 'bulk_update', wraps=model.objects.bulk_update) as write:
                search.refresh_search_keys(model.objects.all())
                self.assertEqual([ad.pk for ad in write.call_args.args[0]], [ads[0].pk])

    def test_one_letter_words(self):
        self.assertEqual(search.query_words('з а в х5 a 5 на 2,5'), ['х5', 'a', '5', 'на', '2.5'])

    def test_start_of_a_word_in_the_description(self):
        for word, start in (('ab', False), ('abc', True), ('abcd', True)):
            with self.subTest(word=word):
                self.assertIs(':*' in str(search._description_match(word)), start)

    def test_engine_volume(self):
        ads = {cc: make_local_listing(make_user(), engine_cc=cc).pk for cc in (2449, 2450, 2500, 2549, 2550)}
        match = search._structured_match('2.5', '25', {})
        self.assertEqual(set(type(make_local_listing(make_user(), engine_cc=1)).objects.filter(match).values_list('pk', flat=True)), {ads[2450], ads[2500], ads[2549]})

    def test_long_labels_also_start_a_word(self):
        words = {'long1': ('color', 'a'), 'four': ('color', 'b')}
        for key, found in (('long1', True), ('long1xx', True), ('four', True), ('fourxx', False), ('lon', False)):
            with self.subTest(key=key):
                self.assertIs(search._structured_match('x', key, words) is not None, found)


class AddressTests(SimpleTestCase):
    def test_hosts_of_a_link(self):
        for url, host in (
            ('https://a.test', 'a.test'), ('https://a.b.test/x', 'a.b.test'), ('https://test', ''), ('https://a..test', ''), ('https://a.12', ''), ('https://a.0x1', ''),
            ('https://a.local', ''), ('https://a.internal', ''), ('https://a.localhost', ''), ('https://local.test', 'local.test'), ('https://12.test', '12.test'),
            ('https://a.te st', ''), ('https://a.test/\x1f', ''), ('https://a.test/!', 'a.test'), ('https://a.test/\\', ''), ('http://a.test', ''), ('https://u@a.test', ''),
        ):
            with self.subTest(url=url):
                self.assertEqual(validators._public_host(url), host)

    def test_only_listed_hosts(self):
        for host, allowed in (('a.test', True), ('A.test.', True), ('b.test', False), ('0.test', False), ('x.b.test', True), ('xb.test', False)):
            with self.subTest(host=host):
                self.assertIs(safe_download.host_allowed(f'https://{host}/', ['a.test', '*.b.test']), allowed)

    def test_inner_network(self):
        for address, public in (
            ('8.8.8.8', True), ('2606:4700::1', True), ('10.0.0.1', False), ('127.0.0.1', False), ('169.254.1.1', False), ('fe80::1%eth0', False), ('fec0::1', False),
            ('224.0.0.1', False), ('ff0e::1', False), ('0.0.0.0', False), ('::ffff:10.0.0.1', False), ('::ffff:8.8.8.8', True), ('240.0.0.1', False),
        ):
            with self.subTest(address=address):
                self.assertIs(safe_download._is_public(address), public)

    def test_time_of_a_download(self):
        for left, timeout, result in ((5, None, 5), (5, 3, 3), (5, 9, 5), (0, 3, None), (-1, 3, None)):
            token = safe_download._deadline.set(100 + left)
            try:
                with self.subTest(left=left, timeout=timeout), patch('core.safe_download.time.monotonic', return_value=100):
                    if result is None:
                        with self.assertRaises(safe_download.DownloadRejected):
                            safe_download._time_left(timeout)
                    else:
                        self.assertEqual(safe_download._time_left(timeout), result)
            finally:
                safe_download._deadline.reset(token)


class SecretKeyTests(SimpleTestCase):
    def test_length(self):
        for length, good in ((MIN_PROD_KEY_LENGTH - 1, False), (MIN_PROD_KEY_LENGTH, True), (MIN_PROD_KEY_LENGTH + 1, True)):
            key = ('qW7' * 40)[:length]
            with self.subTest(length=length):
                if good:
                    self.assertEqual(resolve_secret_key({'SECRET_KEY': key}, debug=False, testing=False, base_dir=''), key)
                else:
                    with self.assertRaises(ImproperlyConfigured):
                        resolve_secret_key({'SECRET_KEY': key}, debug=False, testing=False, base_dir='')

    def test_a_key_for_one_run(self):
        self.assertEqual(len(resolve_secret_key({}, debug=False, testing=True, base_dir='')), 50)


class TextTests(SimpleTestCase):
    def test_money(self):
        for price, text in (('500000', '500 000'), ('12500.5', '12 500.50'), ('0.01', '0.01'), ('999', '999')):
            with self.subTest(price=price):
                self.assertEqual(format_price(price), text)

    def test_caption(self):
        listing = SimpleNamespace(pk=1, price=Decimal('12500.50'), mileage_km=185000, currency='USD', city=SimpleNamespace(name='Київ'), make='A', model='B', year=2020)
        self.assertIn('Ціна: 12 500.50 USD', content.caption(listing))
        listing.price = Decimal('12500.00')
        self.assertIn('Ціна: 12 500 USD', content.caption(listing))
        listing.city.name = 'x' * content.CAPTION_MAX
        self.assertEqual(len(content.caption(listing)), content.CAPTION_MAX)
        self.assertTrue(content.caption(listing).endswith(content.listing_url(1)))

    def test_guest_fields_are_cut_only_as_far_as_needed(self):
        fields = lead_notify._GUEST_FIELDS
        for length, kept in ((0, 0), (40, 0), (41, 20), (100, 50)):
            raw = dict.fromkeys(fields, '') | {fields[0]: 'x' * length}
            with self.subTest(length=length), patch('leads.notify.raw_context', return_value=raw), patch('leads.notify.duplicate_note', return_value=''), patch('leads.notify.client_wishes', return_value=[]), \
                    patch('leads.notify.TELEGRAM_LIMIT', max(length - 1, 0)):
                self.assertEqual(
                    lead_notify.render_new_lead_text(SimpleNamespace(city=''), '{%s}' % fields[0]), 'x' * kept)

    def test_number_of_a_character(self):
        for code, errors in (('0', 1), ('1', 0), ('65', 0), ('x41', 0), ('xD7FF', 0), ('xD800', 1), ('xDFFF', 1), ('xE000', 0), ('x10FFFF', 0), ('x110000', 1), ('xZZ', 1)):
            checker = texts._TagChecker()
            checker.handle_charref(code)
            with self.subTest(code=code):
                self.assertEqual(len(checker.errors), errors)

    def test_card_number(self):
        found = [''.join(digits) for digits in (('4', '1' * 15), ('4', '0' * 14, '2'), ('4', '1' * 14, '2'), ('5', '5' * 11, '4444'))]
        self.assertEqual([safety._passes_luhn(number) for number in found], [True, True, False, True])


class TaskLedgerTests(CleanCacheTestCase):
    def test_long_values_fit_the_columns(self):
        sender = SimpleNamespace(name='n' * 300, request=SimpleNamespace(retries=3, delivery_info={'routing_key': 'q' * 300}))
        with patch('task_ledger.signals.capture_message'):
            record_failed_task(sender=sender, task_id='i' * 100, exception=type('E' * 300, (Exception,), {})('x'), args=(), kwargs={})
        row = FailedTask.objects.get()
        self.assertEqual([len(value) for value in (row.task_name, row.task_id, row.exception_class, row.queue)], [200, 64, 200, 100])
        self.assertEqual(row.retries, 3)

    def test_a_task_without_a_request(self):
        with patch('task_ledger.signals.capture_message'):
            record_failed_task(sender='name', exception=ValueError('x'))
        row = FailedTask.objects.get()
        self.assertEqual((row.task_name, row.task_id, row.retries, row.queue), ('name', '', 0, ''))

    def test_names_of_arguments(self):
        self.assertEqual([len(name) for name in safe_kwargs({'k' * 60: None})], [50])


class PictureTests(SimpleTestCase):
    def picture(self, size, **kw):
        out = io.BytesIO()
        Image.new('RGB', size, 'red').save(out, format='PNG', **kw)
        out.seek(0)
        return out

    def test_hash_needs_something_to_compare(self):
        def file(pixels):
            out = io.BytesIO()
            Image.frombytes('L', (9, 8), bytes(pixels)).save(out, format='PNG')
            return out
        rising, falling = list(range(0, 90, 10)) * 8, list(range(90, 0, -10)) * 8
        self.assertEqual([photo_hash.photo_hash(file(pixels)) for pixels in (rising, falling)], ['', ''])
        one = rising.copy()
        one[70], one[71] = 80, 70
        self.assertEqual(photo_hash.photo_hash(file(one)), '0000000000000001')
        file_object = file(one)
        file_object.seek(5)
        self.assertTrue(photo_hash.photo_hash(file_object))
        self.assertEqual(file_object.tell(), 0)

    def test_a_picture_is_never_made_larger(self):
        for side, size in ((10, (10, 5)), (20, (20, 10)), (21, (20, 10)), (40, (20, 10))):
            image = Image.new('RGB', (20, 10))
            with self.subTest(side=side):
                uploads._shrink(image, side)
                self.assertEqual(image.size, size)

    def test_margins_of_a_picture_are_equal(self):
        for size in ((400, 1000), (3000, 500)):
            out = io.BytesIO()
            Image.new('RGB', size, 'black').save(out, format='PNG')
            out.seek(0)
            with self.subTest(size=size):
                ready = Image.open(io.BytesIO(content.instagram_jpeg(out))).convert('L')
                box = ready.point(lambda value: 255 if value < 128 else 0).getbbox()
                self.assertLessEqual(abs(box[0] - (ready.width - box[2])), 1)
                self.assertLessEqual(abs(box[1] - (ready.height - box[3])), 1)
                self.assertGreater(ready.width - (box[2] - box[0]) + ready.height - (box[3] - box[1]), 100)


class RegisterTests(SimpleTestCase):
    head = [*mvs.REQUIRED_COLUMNS, *sorted(set(mvs.KNOWN_COLUMNS) - set(mvs.REQUIRED_COLUMNS))]

    def test_year_of_a_file(self):
        for name, url, year in (('z01012026', '', 2026), ('Реєстр 2024', '', 2024), ('x', 'https://a.test/2020/tz2023.zip', 2023), ('x', 'https://a.test/2020/a.zip', None), (None, None, None)):
            with self.subTest(name=name, url=url):
                self.assertEqual(mvs._resource_year({'name': name, 'url': url}), year)

    def test_unpacked_size(self):
        for allowed, passes in ((9, False), (10, True), (11, True)):
            reader = io.BufferedReader(mvs._LimitedReader(io.BytesIO(b'x' * 10), [allowed]))
            with self.subTest(allowed=allowed):
                if passes:
                    self.assertEqual(reader.read(), b'x' * 10)
                else:
                    with self.assertRaises(mvs.MvsImportError):
                        reader.read()

    def test_long_values_and_ends_of_numbers(self):
        index = {name: position for position, name in enumerate(self.head)}

        def parsed(**values):
            cells = dict.fromkeys(self.head, '') | {'KIND': mvs.PASSENGER_KIND, 'VIN': 'WVWZZZ1JZXW000001', 'D_REG': '01.02.2020', 'OPER': '100 x'} | values
            return mvs.parse_row(index, [cells[name] for name in self.head])[1]
        row = parsed(OPER='o' * 200, BRAND='b' * 200, MODEL='m' * 200, FUEL='f' * 200)
        self.assertEqual([len(row[name]) for name in ('operation', 'make', 'model', 'fuel')], [120, 60, 80, 60])
        for column, field, low, high in (('MAKE_YEAR', 'make_year', 1900, 2100), ('CAPACITY', 'engine_cc', 1, 30000)):
            for value, kept in ((low - 1, None), (low, low), (high, high), (high + 1, None)):
                with self.subTest(column=column, value=value):
                    self.assertEqual(parsed(**{column: str(value)})[field], kept)

    def test_renamed_column_of_the_operation(self):
        head = [name if name != 'OPER' else "CD.OPER_CODE||'-'" for name in reversed(mvs.REQUIRED_COLUMNS)]
        self.assertEqual(mvs._header_index(head)['OPER'], len(head) - 1)
        for extra in ([*head, 'OPER_CODE'], ['OPER_CODE', *head]):
            with self.subTest(extra=extra[0]), self.assertRaises(mvs.MvsImportError):
                mvs._header_index(extra)

    def test_a_broken_line_does_not_stop_the_file(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as archive:
            archive.writestr('a.csv', ';'.join(self.head) + '\na\n' + 'x' * (mvs.MAX_LINE + 5) + '\nb\n')
        rows = [row for _, row in mvs._csv_rows(out)]
        self.assertEqual((rows[0], rows[-1], len(rows)), (['a'], ['b'], 3))

    def test_first_words_of_a_model(self):
        cars = registry_names.Counter({'ZZQ LONG': 1, 'ZZQ': registry_names.MIN_MODEL_CARS, 'YYQ': registry_names.MIN_MODEL_CARS - 1, 'YYQ A': 1})
        found = registry_names._models_of_make('NOSUCH', cars)
        self.assertEqual(sorted(sorted(spellings) for spellings in found.values()), [['YYQ'], ['YYQ A'], ['ZZQ', 'ZZQ LONG']])


class CatalogueTests(CleanCacheTestCase):
    def test_long_names_fit(self):
        make = catalog.get_or_create_make('q' * 150, VehicleMake)
        again = catalog.get_or_create_make('q' * 99 + 'z' * 60, VehicleMake)
        model = catalog.get_or_create_model(make, 'w' * 150, VehicleModel)
        self.assertEqual([len(value) for value in (make.name, make.slug, make.search_key, model.name, model.slug, model.search_key)], [100, 90, 100, 100, 90, 100])
        self.assertEqual(again.slug, 'q' * 90 + '-2')


class CountTests(CleanCacheTestCase):
    def test_wait_of_a_limit(self):
        for wait, shown in ((None, None), (0.4, 1), (1.9, 1), (7.9, 7)):
            with self.subTest(wait=wait):
                self.assertEqual(throttles.throttled_error(SimpleNamespace(message='x', wait=lambda wait=wait: wait)).wait, shown)

    def test_new_accounts(self):
        now = timezone.now()
        for days, age, restricted in ((0, 0, False), (1, 0, True), (1, 2, False), (2, 1, True)):
            user = make_user()
            user.created_at = now - timedelta(days=age)
            with self.subTest(days=days, age=age), override_settings(NEW_ACCOUNT_DAYS=days), patch('users.new_account._has_earned_trust', return_value=False):
                self.assertIs(new_account.is_restricted(user), restricted)

    def test_daily_number_of_direct_dialogs(self):
        for general, new, restricted, limit in ((0, 0, True, None), (5, 0, True, 5), (5, 1, True, 1), (5, 9, True, 5), (0, 1, True, 1), (0, 1, False, None), (5, 1, False, 5), (1, 0, False, 1)):
            with self.subTest(general=general, new=new, restricted=restricted), patch('users.new_account.is_restricted', return_value=restricted), \
                    patch('users.new_account._refuse_if_full') as check, override_settings(DIRECT_DIALOGS_PER_DAY=general, NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY=new):
                new_account.check_new_direct_dialog(make_user())
                self.assertEqual(check.call_args and check.call_args.args[1], limit)

    def test_months(self):
        for month, end in ((1, (2026, 2)), (11, (2026, 12)), (12, (2027, 1))):
            with self.subTest(month=month):
                first, last = funnel.month_bounds(2026, month)
                self.assertEqual(((first.year, first.month, first.day), (last.year, last.month, last.day)), ((2026, month, 1), (*end, 1)))

    def test_sources_with_equal_numbers_go_by_name(self):
        rows = MagicMock()
        rows.values.return_value.annotate.return_value = [{'utm__source': source, 'n': n} for source, n in (('b', 2), ('a', 2), ('c', 5), ('', 1), (None, 1), (7, 1))]
        self.assertEqual(funnel.source_counts(rows), [('c', 5), (funnel.DIRECT, 3), ('a', 2), ('b', 2)])


class ChosenRateTests(SimpleTestCase):
    def test_the_newest_record_wins_a_tie(self):
        day = date(2026, 1, 1)
        for order in itertools.permutations([SimpleNamespace(valid_from=day, pk=pk, date=day, valid_to=None) for pk in (1, 5, None)]):
            with self.subTest(order=[row.pk for row in order]):
                self.assertEqual(calculator._latest(list(order)).pk, 5)


class ArchiveTests(SimpleTestCase):
    def test_the_newest_file_of_a_year(self):
        resources = [{'name': '2024', 'url': f'https://a.test/{name}.zip', 'last_modified': modified} for name, modified in (('a', '2'), ('b', '3'), ('c', '1'), ('d', '3'))]
        resources.append({'name': '2023', 'url': 'https://a.test/x.ZIP', 'last_modified': '9' * 60})
        with patch('integrations.mvs.download_limited', return_value=mvs.json.dumps({'result': {'resources': resources}}).encode()):
            found = mvs.fetch_resources(None)
        self.assertEqual((found[2024], len(found[2023][1])), (('https://a.test/b.zip', '3'), 40))
