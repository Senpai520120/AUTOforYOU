"""Texts and searches of the bot: edges that the mutation run found untested."""
from django.test import SimpleTestCase

from telegram_bot.car_search import parse_query
from telegram_bot.formatting import format_price, split_text
from telegram_bot.text_registry import REGISTRY
from telegram_bot.texts import validate_text


class TextLimitTests(SimpleTestCase):
    def test_parts_are_counted_the_way_telegram_counts(self):
        for text, limit, parts in (
            ('', 3, []), ('abc', 3, ['abc']), ('abcd', 3, ['abc', 'd']), ('a😀b', 3, ['a😀', 'b']), ('ab😀', 3, ['ab', '😀']),
            ('\uffff\uffff', 2, ['\uffff\uffff']),
        ):
            with self.subTest(text=text):
                self.assertEqual(split_text(text, limit), parts)

    def test_price(self):
        for price, shown in (('500000', '500 000'), ('12500.5', '12 500.50'), ('0', '0'), ('999.00', '999')):
            with self.subTest(price=price):
                self.assertEqual(format_price(price), shown)


class TypedSearchTests(SimpleTestCase):
    def test_what_the_bounds_are_about(self):
        for text, expected in (
            ('bmw від 2015 до 2020', {'search': 'bmw', 'year_min': '2015', 'year_max': '2020'}),
            ('від 1900 до 2100', {'year_min': '1900', 'year_max': '2100'}),
            ('від 1899 до 2101', {'price_min': '1899', 'price_max': '2101', 'price_currency': 'USD'}),
            ('до 2000$', {'price_max': '2000', 'price_currency': 'USD'}),
            ('до 15 тис євро', {'price_max': '15000', 'price_currency': 'EUR'}),
            ('від 5к грн до 9000', {'price_min': '5000', 'price_max': '9000', 'price_currency': 'UAH'}),
            ('до 120 тис км', {'mileage_max': '120000'}),
            ('audi від 50000 км', {'search': 'audi'}),
            ('до 7000 доларів', {'price_max': '7000', 'price_currency': 'USD'}),
            ('', {}),
        ):
            with self.subTest(text=text):
                self.assertEqual(parse_query(text), expected)

    def test_a_price_as_people_write_it(self):
        usd = {'price_max': '20000', 'price_currency': 'USD'}
        for text in ('до 20.000$', 'до 20,000 $', 'до 20 000', 'до 20\u00a0000 $', 'до 20\u202f000$', 'до $20000',
                     'до $ 20 000', 'до 20к', 'до 20 тис', 'до 20 тис. $'):
            with self.subTest(text=text):
                self.assertEqual(parse_query(text), usd)
        for text, expected in (
            ('від €5.500', {'price_min': '5500', 'price_currency': 'EUR'}),
            ('до ₴600,000', {'price_max': '600000', 'price_currency': 'UAH'}),
            ('до 1,5 тис', {'price_max': '1500', 'price_currency': 'USD'}),
            ('до 2к', {'price_max': '2000', 'price_currency': 'USD'}),
            ('до 2.000', {'price_max': '2000', 'price_currency': 'USD'}),
            ('від 2016 100 000 км', {'year_min': '2016', 'search': '100 000 км'}),
        ):
            with self.subTest(text=text):
                self.assertEqual(parse_query(text), expected)

    def test_digits_of_a_model_are_not_a_price(self):
        for name in ('BMW X5', 'Audi 80', 'Mazda 3', 'ГАЗ 24'):
            with self.subTest(name=name):
                self.assertEqual(parse_query(name), {'search': name})
                self.assertEqual(parse_query(f'{name} до $10.000'),
                                 {'search': name, 'price_max': '10000', 'price_currency': 'USD'})


class AdminTextTests(SimpleTestCase):
    """A text the admin saved with a mistake is refused by Telegram: the bot would go silent."""

    def errors(self, text, key='channel_listing'):
        return validate_text(key, text)

    def test_markup_telegram_accepts(self):
        for text in (
            '<b>a</b> <a href="https://a.test/x">b</a>', '<b><i>a</i></b>', '<code class="language-python">x</code>',
            '&lt;&amp;&gt;&quot;', '&#1;&#xD7FF;&#xE000;&#x10FFFF;', '{title}',
        ):
            with self.subTest(text=text):
                self.assertEqual(self.errors(text), [])

    def test_markup_telegram_refuses(self):
        for text in (
            '<b>a', '</b>', '<b><i>a</b></i>', '<div>a</div>', '<br/>', '<a href="http://a.test">b</a>', '<a href="{url}">b</a>',
            '<a>b</a><a title="x">b</a>', '<b class="language-x">b</b>', '<code class="x">b</code>', '<code href="https://a.test">b</code>',
            '<a href="https://a.test"><a href="https://b.test">c</a></a>', 'a & b', '&nbsp;', '&#0;', '&#xD800;', '&#xDFFF;',
            '&#x110000;', '<!-- a -->', '{unknown}', '{title!r}', '{title:>5}', '{',
        ):
            with self.subTest(text=text):
                self.assertTrue(self.errors(text))

    def test_length_of_a_command_and_a_button(self):
        command = next(key for key in REGISTRY if key.startswith('cmd_'))
        button = next(key for key in REGISTRY if key.startswith('btn_'))
        for key, size, fits in (
            (command, 2, False), (command, 3, True), (command, 256, True), (command, 257, False), (button, 64, True), (button, 65, False),
            ('bot_about', 120, True), ('bot_about', 121, False),
        ):
            with self.subTest(key=key, size=size):
                self.assertIs(self.errors('я' * size, key) == [], fits)
