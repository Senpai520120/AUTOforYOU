"""Counters kept per address use one key for every spelling the database lookup treats as equal."""
import sys

from django.test import override_settings

from tests.base import CleanCacheTestCase
from tests.factories import make_user

from . import lockout
from .throttles import consume_email_slot

PLAIN = 'ivan@example.com'
SAME_FOR_DATABASE = (
    'IVAN@example.com',
    '  ivan@example.com  ',
    '\u0131van@example.com',  # UPPER() of this letter is the plain capital I
    '\uff49van@example.com',  # compatibility (full-width) form
)


class KeyTests(CleanCacheTestCase):
    def test_spellings_share_one_key(self):
        for spelling in SAME_FOR_DATABASE:
            with self.subTest(spelling=ascii(spelling)):
                self.assertEqual(lockout._digest(spelling), lockout._digest(PLAIN))

    def test_every_letter_has_the_key_of_its_capital(self):
        # The database compares UPPER() of both sides, one letter to one letter.
        apart = [
            hex(code) for code in range(sys.maxunicode + 1)
            if len(chr(code).upper()) == 1 and chr(code).upper() != chr(code)
            and lockout._digest(chr(code)) != lockout._digest(chr(code).upper())
        ]
        self.assertEqual(apart, [])

    def test_other_address_has_another_key(self):
        self.assertNotEqual(lockout._digest('ivan2@example.com'), lockout._digest(PLAIN))

    def test_reset_letter_limit_is_shared(self):
        limit = 3
        with override_settings(REST_FRAMEWORK={'DEFAULT_THROTTLE_RATES': {'password_reset_email': f'{limit}/h'}}):
            for _ in range(limit):
                self.assertTrue(consume_email_slot(PLAIN))
            self.assertFalse(consume_email_slot('\u0131van@example.com'))


@override_settings(LOGIN_MAX_FAILURES=2, CAPTCHA_LOGIN_AFTER_FAILURES=100)
class LoginCounterTests(CleanCacheTestCase):
    def test_other_spelling_does_not_get_new_attempts(self):
        make_user(PLAIN)
        for _ in range(2):
            response = self.client.post('/api/v1/auth/token/', {'email': PLAIN, 'password': 'wrong'},
                                        content_type='application/json')
            self.assertEqual(response.status_code, 401)
        response = self.client.post('/api/v1/auth/token/', {'email': '\u0131van@example.com', 'password': 'wrong'},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 429)
