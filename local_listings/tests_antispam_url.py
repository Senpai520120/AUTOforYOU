"""The link rule of the contact filter: what it finds, and that a long text does not slow it down."""
import timeit

from django.test import SimpleTestCase

from .antispam import _URL_RE

# (text, the part taken for a link)
CASES = (
    ('дивіться site.com тут', 'site.com'),
    ('(shop.ua)', '(shop.ua'),
    ('авто,site.net,тут', 'авто,site.net'),
    ('a.io/path?x=1', 'a.io'),
    ('see http://x і все', 'http://x'),
    ('www.abc', 'www.abc'),
    ('foo.company', None),
    ('.com', None),
    ('ціна .com', None),
)


class UrlRuleTests(SimpleTestCase):
    def test_finds_the_same_text(self):
        for text, expected in CASES:
            with self.subTest(text=text):
                found = _URL_RE.search(text)
                self.assertEqual(found and found.group(), expected)

    def test_time_grows_with_the_length_not_with_its_square(self):
        def best(length):
            text = '.' * length
            return min(timeit.repeat(lambda: _URL_RE.search(text), number=1, repeat=7))

        # 8 times the text: about 8 times the time when linear, 64 times when quadratic.
        self.assertLess(best(16_000) / best(2_000), 24)
