import json
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from content.personal_data import find_personal_data
from core.logging_filters import MASK, scrub
from core.phones import COUNTRIES, PHONE_ERROR, normalize_phone
from local_listings.antispam import detect_contacts

FIELD_TABLE = Path(settings.BASE_DIR) / 'frontend' / 'lib' / 'phone-countries.json'


class NormalizePhoneTests(SimpleTestCase):
    def test_ukrainian_number_in_any_usual_spelling(self):
        for raw in ('+380671234567', '380671234567', '0671234567', '+38 (067) 123-45-67', '+380 67 123 45 67'):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_phone(raw), '+380671234567')

    def test_numbers_of_other_countries(self):
        for raw, stored in (('+48 512 345 678', '+48512345678'), ('+49 151 2345 6789', '+4915123456789'),
                            ('+39 06 1234 5678', '+390612345678'), ('+1 (201) 555-0123', '+12015550123')):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_phone(raw), stored)

    def test_wrong_numbers(self):
        for raw in ('12345', '', None, '067123456', '06712345678', '+380abc1234567', '+380067123456',
                    '+380٦٧١٢٣٤٥٦٧', '+4851234567', '+485123456789', '+4901512345678', '48512345678', '+'):
            with self.subTest(raw=raw):
                with self.assertRaisesMessage(ValidationError, PHONE_ERROR):
                    normalize_phone(raw)

    def test_russian_numbers_are_not_accepted(self):
        for raw in ('+79161234567', '89161234567', '79161234567'):
            with self.subTest(raw=raw):
                with self.assertRaisesMessage(ValidationError, PHONE_ERROR):
                    normalize_phone(raw)


class ShortNumberTests(SimpleTestCase):
    """The shortest accepted number has nine digits with its code: it is personal data like any other."""
    def test_it_is_masked_in_logs(self):
        self.assertEqual(scrub('phone +49 123 4567 refused'), f'phone {MASK} refused')

    def test_neighbours_numbers_without_a_plus(self):
        for number in ('48512345678', '48 512 345 678', '4915112345678', '37061234567', '420 601 123 456'):
            with self.subTest(number):
                self.assertTrue(detect_contacts(f'Дзвоніть {number}'))
                self.assertEqual(scrub(f'phone {number} refused'), f'phone {MASK} refused')

    def test_prices_and_mileage_are_not_numbers(self):
        for text in ('пробіг 370 000 12 500 $', 'ціна 480 000 грн, пробіг 185 000', '490 000 / 12 000', 'код 1148512345678'):
            with self.subTest(text):
                self.assertFalse(detect_contacts(text))
                self.assertEqual(scrub(text), text)

    def test_it_is_found_in_public_texts(self):
        self.assertEqual(find_personal_data('Дзвоніть +49 123 4567'), 'телефон')


class CountryTableTests(SimpleTestCase):
    def test_the_field_and_the_server_know_the_same_countries(self):
        field = json.loads(FIELD_TABLE.read_text(encoding='utf-8'))
        self.assertEqual({c['code']: (c['min'], c['max'], c['trunkZero']) for c in field},
                         {code: tuple(country) for code, country in COUNTRIES.items()})
        self.assertEqual(len(field), len(COUNTRIES))

    def test_every_example_of_the_field_is_accepted(self):
        for country in json.loads(FIELD_TABLE.read_text(encoding='utf-8')):
            with self.subTest(country=country['iso']):
                digits = country['example'].replace(' ', '')
                self.assertEqual(normalize_phone(f"+{country['code']} {country['example']}"), f"+{country['code']}{digits}")
                self.assertGreaterEqual(sum(country['groups']), country['max'])

    def test_no_code_begins_another_one(self):
        self.assertEqual([(a, b) for a in COUNTRIES for b in COUNTRIES if a != b and b.startswith(a)], [])
