"""Texts and searches of the bot: edges that the mutation run found untested."""
from django.test import SimpleTestCase

from telegram_bot.car_search import parse_query
from telegram_bot.formatting import format_price, split_text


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
