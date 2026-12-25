"""Phone numbers people leave on the site: which countries are accepted and how a number is stored.

The list of countries is the owner's decision (2026-12-25): the most common ones of our visitors, without Russia.
The same table for the input field is `frontend/lib/phone-countries.json`; `core/tests_phones.py` compares them.
"""
import re
from typing import NamedTuple

from django.core.exceptions import ValidationError

PHONE_ERROR = 'Перевірте номер: потрібні код країни та всі цифри, наприклад +380 67 123 45 67.'
_JUNK = re.compile(r'[\s()\-]')


class Country(NamedTuple):
    min_digits: int  # without the country code
    max_digits: int
    trunk_zero: bool  # "0" is dialled only inside the country and is never part of the full number


UKRAINE = '380'
COUNTRIES = {
    UKRAINE: Country(9, 9, True),
    '48': Country(9, 9, False),  # Poland
    '49': Country(7, 11, True),  # Germany
    '420': Country(9, 9, False),  # Czechia
    '421': Country(9, 9, True),  # Slovakia
    '373': Country(8, 8, True),  # Moldova
    '40': Country(9, 9, True),  # Romania
    '370': Country(8, 8, True),  # Lithuania
    '371': Country(8, 8, False),  # Latvia
    '372': Country(7, 8, False),  # Estonia
    '36': Country(8, 9, True),  # Hungary
    '359': Country(8, 9, True),  # Bulgaria
    '43': Country(7, 13, True),  # Austria
    '39': Country(8, 11, False),  # Italy: the leading zero is a part of the number
    '34': Country(9, 9, False),  # Spain
    '351': Country(9, 9, False),  # Portugal
    '33': Country(9, 9, True),  # France
    '31': Country(9, 9, True),  # Netherlands
    '44': Country(9, 10, True),  # United Kingdom
    '995': Country(9, 9, True),  # Georgia
    '90': Country(10, 10, True),  # Turkey
    '972': Country(8, 9, True),  # Israel
    '1': Country(10, 10, False),  # USA and Canada
}


def normalize_phone(value) -> str:
    """Any usual spelling -> "+<code><number>". Without a code the number is Ukrainian: 380XXXXXXXXX, 0XXXXXXXXX."""
    raw = _JUNK.sub('', str(value or ''))
    if raw.startswith('+'):
        digits = raw[1:]
    elif raw.startswith(UKRAINE):
        digits = raw
    elif raw.startswith('0'):
        digits = UKRAINE + raw[1:]
    else:
        digits = ''
    if digits.isascii() and digits.isdigit():
        # No code is the beginning of another one, so at most one matches.
        for code, country in COUNTRIES.items():
            if digits.startswith(code):
                number = digits[len(code):]
                if (country.min_digits <= len(number) <= country.max_digits
                        and not (country.trunk_zero and number.startswith('0'))):
                    return f'+{digits}'
    raise ValidationError(PHONE_ERROR)
