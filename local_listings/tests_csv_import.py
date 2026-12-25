"""9.22: CSV import of a verified dealer and the submission of its drafts."""
import csv
import io
import tracemalloc
from datetime import timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from local_listings.csv_import import read_table
from local_listings.models import ListingStatusChange, LocalListing, LocalListingImage
from local_listings.validators import plain_number
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    catalog_ids,
    make_dealer,
    make_local_listing,
    make_photo,
    make_region_city,
    make_user,
)
from tests.test_uploads import use_temp_media

CHECK_URL = '/api/v1/local/import/check/'
IMPORT_URL = '/api/v1/local/import/'
TEMPLATE_URL = '/api/v1/local/import/template/'
CONFIRMED = {'agreed_to_rules': 'true', 'legal_confirmed': 'true'}
VIN = '1HGCM82633A004352'


def submit_url(pk):
    return f'/api/v1/local/listings/{pk}/submit/'


def _row(**kw):
    row = {
        'make': 'Toyota', 'model': 'Camry', 'year': '2019', 'mileage_km': '85 000', 'fuel_type': 'Бензин',
        'transmission': 'auto', 'body_type': 'Седан', 'drive_type': 'Передній', 'color': 'Чорний',
        'customs_cleared': 'так', 'accident': 'ні', 'price': '15 500,50', 'currency': 'usd',
        'region': 'Тестова область', 'city': 'Тестове місто',
    }
    row.update(kw)
    return row


def _file(*rows, delimiter=';', encoding='utf-8-sig', extra=()):
    header = list(dict.fromkeys([*(name for row in (rows or [_row()]) for name in row), *extra]))
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=delimiter)
    writer.writerow(header)
    writer.writerows([row.get(name, '') for name in header] for row in rows)
    return _raw(buffer.getvalue().encode(encoding))


def _raw(data: bytes):
    return SimpleUploadedFile('cars.csv', data, content_type='text/csv')


class _Base(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.region, cls.city = make_region_city()
        cls.dealer = make_dealer()
        catalog_ids()

    def setUp(self):
        super().setUp()
        self.client = auth_client(self.dealer)

    def check(self, upload):
        return self.client.post(CHECK_URL, {'file': upload}, format='multipart')

    def create(self, upload, **data):
        return self.client.post(IMPORT_URL, {'file': upload, **(data or CONFIRMED)}, format='multipart')

    def errors(self, response, index=0):
        return {e['column']: e['message'] for e in response.json()['rows'][index]['errors']}


class PlainNumberTests(SimpleTestCase):
    def test_separator_before_three_digits_is_thousands(self):
        for raw, expected in (
            ('85,000', '85000'), ('85.000', '85000'), ('85 000', '85000'), ("1'250'000", '1250000'),
            ('1,250,000.50', '1250000.50'), ('85.000,5', '85000.5'), ('12 500,50', '12500.50'), ('85000', '85000'),
            ('1,6', '1.6'), ('0,500', '0.500'), ('1,250.000', '1.250.000'), ('85,0000', '85.0000'), ('дорого', 'дорого'),
        ):
            with self.subTest(raw):
                self.assertEqual(plain_number(raw), expected)


class AccessTests(_Base):
    def test_anonymous_gets_401(self):
        client = APIClient()
        self.assertEqual(client.get(TEMPLATE_URL).status_code, 401)
        self.assertEqual(client.post(CHECK_URL).status_code, 401)
        self.assertEqual(client.post(IMPORT_URL).status_code, 401)
        self.assertEqual(client.post(submit_url(1)).status_code, 401)

    def test_a_user_who_is_not_a_verified_dealer_gets_403(self):
        client = auth_client(make_user(role='dealer'))  # the role is only a label
        self.assertEqual(client.get(TEMPLATE_URL).status_code, 403)
        self.assertEqual(client.post(CHECK_URL, {'file': _file(_row())}).status_code, 403)
        self.assertEqual(client.post(IMPORT_URL, {'file': _file(_row()), **CONFIRMED}).status_code, 403)
        self.assertFalse(LocalListing.objects.exists())

    def test_seeding_mode_closes_the_import_for_a_dealer(self):
        with override_settings(C2C_PUBLIC_POSTING_ENABLED=False):
            self.assertEqual(self.create(_file(_row())).status_code, 403)

    def test_closed_section_answers_404(self):
        with override_settings(C2C_ENABLED=False):
            self.assertEqual(self.check(_file(_row())).status_code, 404)

    def test_unconfirmed_email_gets_403(self):
        self.client = auth_client(make_dealer(verified=False))
        self.assertEqual(self.check(_file(_row())).status_code, 403)

    def test_the_import_has_its_own_rate_limit(self):
        from rest_framework.throttling import ScopedRateThrottle
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'listing_import': '1/hour'}):
            self.assertEqual(self.check(_file(_row())).status_code, 200)
            self.assertEqual(self.check(_file(_row())).status_code, 429)


class CheckAndCreateTests(_Base):
    def test_check_reports_rows_and_writes_nothing(self):
        response = self.check(_file(_row(), _row(year='1800', fuel_type='дрова', city='Нема такого')))
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual((body['total'], body['ok']), (2, 1))
        self.assertEqual([(r['row'], r['status'], r['title']) for r in body['rows']],
                         [(2, 'ok', 'Toyota Camry 2019'), (3, 'error', 'Toyota Camry 1800')])
        self.assertEqual(set(self.errors(response, 1)), {'year', 'fuel_type', 'city'})
        self.assertFalse(LocalListing.objects.exists())

    def test_only_valid_rows_become_drafts(self):
        response = self.create(_file(_row(), _row(make='Невідома')))
        self.assertEqual(response.status_code, 200)
        listing = LocalListing.objects.get()
        self.assertEqual(listing.status, LocalListing.Status.DRAFT)
        self.assertEqual(listing.owner, self.dealer)
        self.assertEqual(listing.seller_type, LocalListing.SellerType.DEALER)
        self.assertEqual(str(listing.price), '15500.50')
        self.assertEqual(listing.currency, 'USD')
        self.assertEqual(listing.mileage_km, 85000)
        self.assertTrue(listing.legal_confirmed)
        self.assertIsNone(listing.pending_since)
        rows = response.json()['rows']
        self.assertEqual(rows[0]['listing_id'], listing.pk)
        self.assertEqual(rows[1]['errors'], [{'column': 'make', 'message': 'Марки «Невідома» немає в довіднику.'}])

    def test_both_declarations_are_required(self):
        response = self.create(_file(_row()), agreed_to_rules='true')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(response.json()), ['legal_confirmed'])
        self.assertFalse(LocalListing.objects.exists())

    def test_the_same_file_twice_creates_no_duplicates(self):
        rows = (_row(external_id='A-1'), _row(vin=VIN, year='2018'), _row(year='2017'))
        self.create(_file(*rows))
        response = self.create(_file(*rows))
        self.assertEqual([r['status'] for r in response.json()['rows']], ['duplicate'] * 3)
        self.assertEqual(LocalListing.objects.count(), 3)

    def test_repeated_rows_inside_one_file(self):
        rows = (_row(external_id='A-1'), _row(external_id='A-1', year='2010'), _row(external_id='A-2'))
        for response in (self.check(_file(*rows)), self.create(_file(*rows))):
            self.assertEqual([r['status'] for r in response.json()['rows']], ['ok', 'duplicate', 'ok'])
            self.assertEqual(self.errors(response, 1), {'external_id': 'Повтор рядка 2 (авто з таким external_id).'})

    def test_a_deleted_ad_may_be_imported_again(self):
        self.create(_file(_row(external_id='A-1')))
        LocalListing.objects.update(status=LocalListing.Status.DELETED)
        self.assertEqual(self.create(_file(_row(external_id='A-1'))).json()['ok'], 1)

    def test_ads_of_other_sellers_are_not_duplicates(self):
        make_local_listing(make_user(), vin=VIN, external_id='A-1')
        self.assertEqual(self.check(_file(_row(vin=VIN, external_id='A-1'))).json()['ok'], 1)

    def test_contacts_in_the_text_are_refused_already_at_the_check(self):
        with override_settings(ANTISPAM_MODE='hard'):
            response = self.check(_file(_row(description='Дзвоніть 067 123 45 67')))
        self.assertEqual(list(self.errors(response)), ['description'])

    def test_drafts_take_no_vin_lock(self):
        with mock.patch('local_listings.services.lock_vin') as lock:
            self.assertEqual(self.check(_file(_row(vin=VIN))).json()['ok'], 1)
            self.assertEqual(self.create(_file(_row(vin=VIN))).json()['ok'], 1)
        lock.assert_not_called()

    @override_settings(LOCAL_LISTING_MAX_DRAFTS=2)
    def test_the_number_of_drafts_is_limited_per_owner(self):
        make_local_listing(self.dealer, LocalListing.Status.DRAFT)
        make_local_listing(make_dealer(), LocalListing.Status.DRAFT)
        rows = (_row(year='2018'), _row(year='2017'))
        for response in (self.check(_file(*rows)), self.create(_file(*rows))):
            self.assertEqual([r['status'] for r in response.json()['rows']], ['ok', 'error'])
            self.assertIn('ліміт чернеток (2)', self.errors(response, 1)[''])
        self.assertEqual(LocalListing.objects.filter(owner=self.dealer).count(), 2)

    def test_the_active_limit_of_the_form_applies(self):
        make_local_listing(self.dealer)
        with override_settings(LOCAL_LISTING_MAX_ACTIVE=1):
            response = self.create(_file(_row()))
        self.assertIn('Досягнуто ліміт активних оголошень (1)', self.errors(response)[''])
        self.assertEqual(LocalListing.objects.count(), 1)

    def test_the_phone_rule_of_the_form_applies(self):
        with override_settings(PHONE_VERIFICATION_REQUIRED=True):
            self.assertEqual(self.check(_file(_row())).status_code, 403)
            self.dealer.verified_phone, self.dealer.phone_verified_at = '+380501112233', timezone.now()
            self.dealer.save()
            self.create(_file(_row(contact_phone='+380671234567')))
        self.assertEqual(LocalListing.objects.get().contact_phone, '+380501112233')

    def test_a_banned_dealer_is_refused(self):
        self.dealer.is_banned = True
        self.dealer.save()
        self.assertEqual(self.create(_file(_row())).status_code, 401)


class FileTests(_Base):
    def assert_file_error(self, upload, text):
        response = self.check(upload)
        self.assertEqual(response.status_code, 400)
        self.assertIn(text, response.json()['file'][0])

    def test_comma_and_cp1251(self):
        for upload in (_file(_row(), delimiter=','), _file(_row(), encoding='cp1251')):
            response = self.check(upload)
            self.assertEqual(response.json()['ok'], 1)

    def test_unknown_columns_are_reported(self):
        response = self.check(_file(_row(), extra=['salon']))
        self.assertEqual(response.json()['unknown_columns'], ['salon'])

    def test_extra_cells_fail_the_row(self):
        upload = _file(_row())
        response = self.check(_raw(upload.read().rstrip() + b';extra\r\n'))
        self.assertIn('', self.errors(response))

    def test_empty_and_binary_and_headerless_files(self):
        self.assert_file_error(_raw(b''), 'порожній')
        self.assert_file_error(_raw(b'PK\x03\x04\x00\x00'), 'не CSV')
        self.assert_file_error(_raw(b'make;model\r\nToyota;Camry\r\n'), 'немає колонок')
        self.assert_file_error(_file(extra=list(_row())), 'жодного рядка')

    @override_settings(LOCAL_LISTING_CSV_MAX_ROWS=1)
    def test_row_limit(self):
        self.assert_file_error(_file(_row(), _row(year='2018')), 'не більше 1 ')

    def test_nothing_is_read_after_the_row_limit(self):
        good = _file(_row(), _row(year='2018')).read()
        broken = b'"' + b'x' * (csv.field_size_limit() + 1) + b'"\r\n'
        with self.assertRaises(ValidationError) as caught:
            read_table(good + broken, 1)
        self.assertIn('не більше 1 ', str(caught.exception.detail['file'][0]))

    def test_blank_lines_take_no_memory(self):
        data = _file(_row()).read() + b'\n' * 300_000
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        rows, _ = read_table(data, 1)
        self.assertEqual(len(rows), 1)
        self.assertLess(tracemalloc.get_traced_memory()[1], 5 * 1024 * 1024)  # a list of them takes about 19 MB

    def test_a_very_wide_header_is_refused_before_it_is_searched_for_repeats(self):
        self.assert_file_error(_file(_row(), extra=[f'c{n}' for n in range(100)]), 'Забагато колонок')
        self.assert_file_error(_raw(b'make;' * 100_000 + b'\r\n'), 'Забагато колонок')

    def test_a_repeated_column_is_named(self):
        upload = _file(_row())
        head, body = upload.read().split(b'\r\n', 1)
        self.assert_file_error(_raw(head + b';make\r\n' + body), 'повторюються: make.')

    @override_settings(LOCAL_LISTING_CSV_MAX_SIZE_MB=1)
    def test_size_limit(self):
        self.assert_file_error(_raw(b'a' * (1024 * 1024 + 1)), 'не більше 1 МБ')


class TemplateTests(_Base):
    def test_the_template_passes_its_own_check(self):
        response = self.client.get(TEMPLATE_URL)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'\xef\xbb\xbf'))
        checked = self.check(_raw(response.content)).json()
        self.assertEqual((checked['ok'], checked['unknown_columns']), (1, []), checked['rows'])

    def test_formula_cells_are_neutralised(self):
        from vehicles.models import VehicleModel
        VehicleModel.objects.filter(make__slug='toyota', slug='camry').update(name='=HYPERLINK(1)')
        text = self.client.get(TEMPLATE_URL).content.decode('utf-8-sig')
        self.assertIn("'=HYPERLINK(1)", text)


@override_settings(LOCAL_LISTING_MIN_PHOTOS=1)
class SubmitDraftTests(_Base):
    def setUp(self):
        super().setUp()
        use_temp_media(self)

    def draft(self, photo=True, **kw):
        kw.setdefault('legal_confirmed', True)
        listing = make_local_listing(self.dealer, LocalListing.Status.DRAFT, **kw)
        if photo:
            LocalListingImage.objects.create(listing=listing, image=make_photo())
        return listing

    def assert_refused(self, listing, text):
        response = self.client.post(submit_url(listing.pk))
        self.assertEqual(response.status_code, 400)
        self.assertIn(text, response.json()['detail'])
        listing.refresh_from_db()
        self.assertNotEqual(listing.status, LocalListing.Status.PENDING)

    def test_a_draft_with_a_photo_goes_to_moderation(self):
        listing = self.draft()
        response = self.client.post(submit_url(listing.pk))
        self.assertEqual(response.status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.PENDING)
        self.assertIsNotNone(listing.pending_since)
        self.assertEqual(listing.status_changes.get().to_status, LocalListing.Status.PENDING)

    def test_someone_elses_draft_is_404(self):
        listing = self.draft()
        self.assertEqual(auth_client(make_user()).post(submit_url(listing.pk)).status_code, 404)

    def test_only_a_draft_is_submitted(self):
        self.assert_refused(make_local_listing(self.dealer, LocalListing.Status.REJECTED), 'лише чернетку')

    def test_a_photo_is_needed(self):
        self.assert_refused(self.draft(photo=False), 'Недостатньо фото')

    def test_the_declarations_are_needed(self):
        self.assert_refused(self.draft(legal_confirmed=False), 'згоди з правилами')

    def test_the_active_limit_applies(self):
        make_local_listing(self.dealer)
        with override_settings(LOCAL_LISTING_MAX_ACTIVE=1):
            self.assert_refused(self.draft(), 'ліміт активних')

    def test_a_second_ad_of_one_vin_is_refused(self):
        make_local_listing(self.dealer, vin=VIN)
        self.assert_refused(self.draft(vin=VIN), 'з цим VIN')

    @override_settings(NEW_ACCOUNT_ADS_PER_DAY=1, NEW_ACCOUNT_DAYS=7)
    def test_a_new_account_submits_no_more_drafts_a_day_than_new_ads(self):
        user = make_user()  # not a verified dealer any more: the limits of a new account apply
        self.client = auth_client(user)
        drafts = []
        for _ in range(3):
            listing = make_local_listing(user, LocalListing.Status.DRAFT, legal_confirmed=True)
            LocalListingImage.objects.create(listing=listing, image=make_photo())
            drafts.append(listing)
        # drafts older than the window: only the journal tells when they were submitted
        LocalListing.objects.filter(owner=user).update(created_at=timezone.now() - timedelta(days=2))
        self.assertEqual(self.client.post(submit_url(drafts[0].pk)).status_code, 200)
        self.assertEqual(self.client.post(submit_url(drafts[1].pk)).status_code, 429)
        ListingStatusChange.objects.update(created_at=timezone.now() - timedelta(days=2))
        self.assertEqual(self.client.post(submit_url(drafts[1].pk)).status_code, 200)

    def test_a_submitted_draft_claims_its_vin(self):
        listing = self.draft(vin=VIN)
        with mock.patch('local_listings.services.lock_vin') as lock:
            self.assertEqual(self.client.post(submit_url(listing.pk)).status_code, 200)
        lock.assert_called_once_with(VIN)

    def test_the_phone_rule_applies(self):
        listing = self.draft()
        with override_settings(PHONE_VERIFICATION_REQUIRED=True):
            self.assertEqual(self.client.post(submit_url(listing.pk)).status_code, 403)
