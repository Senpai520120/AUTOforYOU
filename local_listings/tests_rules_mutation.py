"""Rules of the ads that the mutation run found untested: safe addresses, photo hash, end of a block, hidden VIN."""
import io
import json
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from PIL import Image

from local_listings.link_import import _ld_cars, _ld_text, _whole
from local_listings.models import BlockedSource, ContactView, DealerPlan, LocalListing
from local_listings.photo_hash import photo_hash
from local_listings.registry_views import _manages
from local_listings.services import block_listing, is_price_reduced, record_contact_view, unblock_listing
from local_listings.validators import _public_host, engine_volume_to_cc
from tests.base import CleanCacheTestCase
from tests.factories import make_catalog, make_local_listing, make_moderator, make_staff, make_user

Status = LocalListing.Status


class PublicAddressTests(SimpleTestCase):
    def test_only_a_name_of_a_public_site(self):
        for url in ('https://copart.com/lot/1', 'https://www.copart.com', 'https://site.test.'):
            with self.subTest(url=url):
                self.assertTrue(_public_host(url))
        for url in (
            'http://copart.com', 'https://localhost', 'https://app.localhost', 'https://db.internal', 'https://nas.local',
            'https://127.0.0.1', 'https://127.1', 'https://2130706433', 'https://127.0x1', 'https://[::1]', 'https://a..com',
            'https://user@copart.com', 'https://copart.com\\@evil.test', 'https://copart.com/a b', 'https://copart.com/\x1f',
            'https://[broken', '',
        ):
            with self.subTest(url=url):
                self.assertEqual(_public_host(url), '')

    def test_engine_volume(self):
        for raw, cc in (('1,6', 1600), ('1.6 л', 1600), ('500', 500), ('10000', 10000), ('0.0005', 1)):
            with self.subTest(raw=raw):
                self.assertEqual(engine_volume_to_cc(raw), cc)
        for raw in ('0', '-1', '10001', 'NaN', 'Infinity', 'x'):
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                engine_volume_to_cc(raw)


class PhotoHashTests(SimpleTestCase):
    def picture(self, pixels):
        out = io.BytesIO()
        Image.frombytes('L', (9, 8), bytes(pixels)).save(out, format='PNG')
        return out

    def test_bits_say_where_the_picture_gets_darker(self):
        rows = [[90, 80, 70, 60, 50, 40, 30, 20, 10], [10, 20, 30, 40, 50, 60, 70, 80, 90], [9, 1, 9, 1, 9, 1, 9, 1, 9]]
        pixels = sum(rows + [[5] * 9] * 5, [])
        self.assertEqual(photo_hash(self.picture(pixels)), 'ff00aa0000000000')

    def test_nothing_to_compare_by(self):
        for pixels in ([7] * 72, list(range(9, 0, -1)) * 8, list(range(9)) * 8):
            self.assertEqual(photo_hash(self.picture(pixels)), '')
        self.assertEqual(photo_hash(io.BytesIO(b'not a picture')), '')

    def test_file_is_left_at_its_beginning(self):
        file = self.picture(range(72))
        file.seek(5)
        photo_hash(file)
        self.assertEqual(file.tell(), 0)


class EndOfBlockTests(TestCase):
    """What an ad becomes when a moderator lifts its block."""
    VIN = 'WVWZZZ1JZXW000001'

    @classmethod
    def setUpTestData(cls):
        cls.moderator, cls.owner = make_moderator(), make_user()

    def after_block(self, **later):
        now = timezone.now()
        ad = make_local_listing(self.owner, moderated_at=now, expires_at=now + timedelta(days=5), vin=self.VIN)
        block_listing(ad, self.moderator, 'check', BlockedSource.MODERATOR)
        LocalListing.objects.filter(pk=ad.pk).update(**later)
        unblock_listing(ad, self.moderator)
        ad.refresh_from_db()
        return ad.status

    def test_returns_to_the_catalogue(self):
        self.assertEqual(self.after_block(), Status.ACTIVE)

    def test_term_that_ran_out_goes_to_the_archive(self):
        self.assertEqual(self.after_block(expires_at=timezone.now() - timedelta(minutes=1)), Status.EXPIRED)
        self.assertEqual(self.after_block(expires_at=None, vin=''), Status.ACTIVE)

    def test_car_that_is_on_sale_in_another_ad_waits_for_a_moderator(self):
        make_local_listing(make_user(), vin=self.VIN)
        self.assertEqual(self.after_block(), Status.PENDING)


class PriceReducedTests(SimpleTestCase):
    @override_settings(LOCAL_LISTING_PRICE_DROP_DAYS=14, LOCAL_LISTING_PRICE_DROP_MIN_PERCENT=3)
    def test_edges(self):
        now = timezone.now()

        def reduced(new=97, old=(100,), age=0, listing_price=None, currency='USD', old_currency='USD', status=Status.ACTIVE):
            rows = [SimpleNamespace(price=Decimal(new), currency='USD', published_at=now - timedelta(days=age))]
            rows += [SimpleNamespace(price=Decimal(p), currency=old_currency, published_at=now) for p in old]
            ad = SimpleNamespace(status=status, price=Decimal(listing_price or new), currency=currency)
            return is_price_reduced(ad, rows, now=now)
        self.assertTrue(reduced())
        self.assertTrue(reduced(age=14))
        for name, options in {
            'too small': {'new': 98}, 'too old': {'age': 15}, 'the same price before': {'old': (100, 97)},
            'cheaper before': {'old': (100, 90)}, 'raised': {'old': (90,)}, 'no history': {'old': ()},
            'written around, dearer': {'listing_price': 99}, 'written around, cheaper': {'listing_price': 95},
            'other currency': {'currency': 'UAH'}, 'other currency before': {'old_currency': 'UAH'}, 'closed': {'status': Status.SOLD},
        }.items():
            with self.subTest(name):
                self.assertFalse(reduced(**options))


class RegistryAccessTests(TestCase):
    """The VIN a seller hid and the dates of the operations are for the seller and moderators only."""

    def test_who_manages_the_ad(self):
        owner = make_user()
        ad = make_local_listing(owner)
        guest = SimpleNamespace(is_authenticated=False, pk=owner.pk, has_perm=lambda perm: True)
        for user, expected in ((owner, True), (make_moderator(), True), (make_user(), False), (guest, False)):
            with self.subTest(user=user):
                self.assertIs(bool(_manages(user, ad)), expected)


class ContactWarningTests(CleanCacheTestCase):
    @override_settings(CONTACT_VIEW_ALERT_THRESHOLD=2)
    def test_moderators_are_told_at_the_limit_of_one_day(self):
        owner, reader = make_user(), make_user()
        ads = [make_local_listing(owner) for _ in range(3)]
        with patch('local_listings.services.alert_contact_anomaly') as alert:
            record_contact_view(ads[0], user=reader)
            record_contact_view(ads[0], user=reader)  # the same ad again within an hour is not written down
            self.assertEqual(ContactView.objects.count(), 1)
            ContactView.objects.update(created_at=timezone.now() - timedelta(hours=25))
            record_contact_view(ads[1], user=reader)
            alert.assert_not_called()  # yesterday does not count
            record_contact_view(ads[2], user=reader)
            alert.assert_called_once_with(user=reader, ip_hash='', count=2)

    @override_settings(CONTACT_VIEW_ALERT_THRESHOLD=0)
    def test_zero_switches_the_warning_off(self):
        with patch('local_listings.services.alert_contact_anomaly') as alert:
            record_contact_view(make_local_listing(make_user()), ip_hash='x')
        alert.assert_not_called()


class AdminFormRulesTests(TestCase):
    def test_tariff_of_one_day_is_allowed(self):
        today = timezone.localdate()

        def tariff(end):
            return DealerPlan(name='x', active=False, valid_from=today, valid_to=end)
        tariff(today).clean()
        tariff(None).clean()
        with self.assertRaises(ValidationError):
            tariff(today - timedelta(days=1)).clean()

    def test_car_from_the_usa_needs_a_vin_and_the_model_its_make(self):
        make, model = make_catalog()
        other, _ = make_catalog('Audi', 'A4')

        def ad(**kw):
            return LocalListing(**{'make_ref': make, 'model_ref': model, 'import_origin': 'usa', 'vin': EndOfBlockTests.VIN, **kw})
        ad().clean()
        with self.assertRaises(ValidationError) as no_vin:
            ad(vin='').clean()
        self.assertEqual(list(no_vin.exception.message_dict), ['vin'])
        with self.assertRaises(ValidationError) as wrong_make:
            ad(make_ref=other).clean()
        self.assertEqual(list(wrong_make.exception.message_dict), ['model_ref'])

    def test_staff_without_the_right_cannot_block(self):
        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):
            block_listing(make_local_listing(make_user()), make_staff(), 'check', BlockedSource.MODERATOR)


class CarOfAnotherSiteTests(SimpleTestCase):
    """The description of a car for search engines, read when an ad is filled in by a link."""

    def test_numbers(self):
        for value, expected in (
            ('1', '1'), (12500, '12500'), ({'value': '90000'}, '90000'), (['7', '8'], '7'), ('999999999', '999999999'),
            ('1000000000', ''), ('0', ''), ('-5', ''), ('1e999999', ''), ('x', ''), (True, ''), (None, ''), ([], ''),
        ):
            with self.subTest(value=value):
                self.assertEqual(_whole(value), expected)

    def test_facts(self):
        text = _ld_text({
            '@type': 'Car', 'name': 'BMW X5 M', 'brand': {'name': 'BMW'}, 'model': 'X5', 'productionDate': '2019-05-01',
            'mileageFromOdometer': {'value': 90000, 'unitCode': 'SMI'}, 'offers': [{'price': 25000, 'priceCurrency': 'USD'}],
            'vehicleIdentificationNumber': EndOfBlockTests.VIN,
        })
        self.assertEqual(text.split('\n'), [
            'BMW X5', '2019 рік', 'пробіг 90000 миль', 'ціна 25000 USD', f'vin {EndOfBlockTests.VIN}', 'BMW X5 M'])
        self.assertEqual(_ld_text({'name': 'Audi', 'mileageFromOdometer': {'value': 5, 'unitText': 'km'}, 'offers': []}),
                         'Audi\nпробіг 5 км\nAudi')

    def test_a_car_goes_before_a_product(self):
        product, car = {'@type': 'Product', 'name': 'p'}, {'@type': ['Product', 'https://schema.org/Car'], 'name': 'c'}
        found = _ld_cars(['not json', json.dumps({'@graph': [product, {'x': [car]}]})])
        self.assertEqual([node['name'] for node in found], ['c', 'p'])
