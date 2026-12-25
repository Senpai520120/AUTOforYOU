"""Texts that look like a fact but are not one, and the dialogue around such answers."""
import time

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from local_listings.models import City, Region
from telegram_bot import ad_editor, ad_form, ad_text, tests_ad_text
from vehicles.models import VehicleMake


class TrapsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        tests_ad_text.catalogue()
        for name, slug in (('Суми', 'sumy'), ('Рівне', 'rivne')):
            region = Region.objects.create(name=f'{name} область', slug=f'{slug}-region')
            City.objects.create(region=region, name=name, slug=slug, is_major=True)

    def check(self, cases):
        """Exactly these facts, no more."""
        for text, expected in cases:
            with self.subTest(text=text):
                found = ad_text.read(text)
                self.assertEqual({name: found.data[name] for name in found.facts}, expected)

    def test_sign_after_a_number_takes_nothing_after_it(self):
        usd = {'price': '11500.00', 'currency': 'USD'}
        self.check((
            ('11500$ 185 тис км', {**usd, 'mileage_km': 185000}),
            ('11500 $ 2016 рік', {**usd, 'year': 2016}),
            ('11500  $  2016 рік', {**usd, 'year': 2016}),
            ('11,5 тис $ 2016 рік', {**usd, 'year': 2016}),
            ('11500$\n2016 рік', {**usd, 'year': 2016}),
            ('2016 $11500', {**usd, 'year': 2016}),
            ('$\n2016', {'year': 2016}),
        ))

    def test_dollars_in_words(self):
        self.check((text, {'price': '9000.00', 'currency': 'USD'}) for text in ('9000 баксів', '9000 американських доларів'))

    def test_ordinary_words(self):
        self.check((text, {}) for text in ('біля ринку', 'сума 9000', 'рівно', 'рівна підвіска'))
        cities = dict(City.objects.values_list('name', 'pk'))
        self.check((('Суми', {'city': cities['Суми']}), ('в Ровно', {'city': cities['Рівне']})))

    def test_negations(self):
        self.check((
            ('не потребує ремонту', {}), ('не требует ремонта', {}),
            ('не була бита', {'accident': False}), ('бита не була', {'accident': False}),
            ('не был битый', {'accident': False}), ('битая не была', {'accident': False}),
            ('торгу нема', {'price_type': 'fixed'}), ('без торгів', {'price_type': 'fixed'}),
            ('торга нету', {'price_type': 'fixed'}), ('без торгов', {'price_type': 'fixed'}),
            ('без газу', {}), ('ГБО не ставили', {}), ('газ не ставили', {}), ('не ставили газ', {}), ('без ГБО', {}),
        ))

    def test_part_of_the_price_is_not_the_price(self):
        self.check((text, {}) for text in (
            'кредит від 1000$', 'доплата 2000$', 'перший внесок 3000$', '3000$ перший внесок', 'вклав в авто 800$',
            'вкладено 1500$', 'шини за 500$', 'комплект коліс R17 400$', 'доплата $2000'))
        price = {'price': '9500.00', 'currency': 'USD'}
        self.check((
            ('9500$, торг 300$', {**price, 'price_type': 'negotiable'}), ('вклав 800$ віддам за 9500$', price), ('шини нові, 9500$', price),
            ('доплата 500$. 9500$', price),
        ))

    def test_mileage(self):
        self.check((
            ('100 тис миль', {'mileage_km': 160934}), ('пробіг 100 тис. mi', {'mileage_km': 160934}),
            ('на заряді 300 км', {}), ('запас ходу: 400 км', {}), ('300 км на одному заряді', {}),
            ('пробіг по Україні 20 тис, загальний 150 тис', {'mileage_km': 150000}),
            ('пробіг 20 тис по Україні', {}), ('загальний стан 10', {}),
        ))

    def test_not_an_engine_volume(self):
        self.check((text, {}) for text in (
            '7.5 л на сотню', 'витрата 6,5', 'по трасі 6.5 л', 'масло 4,5 л', '4 л масла', '1.5 роки', 'диски 6.5J', '7.5J R17'))
        self.check((('масло замінено, 2.0', {'engine_cc': 2000}),))

    def test_not_the_year_of_the_car(self):
        self.check((text, {}) for text in ('в Україні з 2021', 'пригнаний у 2021', 'в Україні з 2021 року', 'двигун 2000'))
        self.check((
            ('в Україні з 2021, 2016', {'year': 2016}), ('пригнаний у 2021 р, 2016 р', {'year': 2016}),
            ('двигун 2000, 2015', {'year': 2015}),
        ))


class LongMessageTest(TestCase):
    """A message holds 4096 characters: none of them may hang the bot for everybody."""

    def test_spaces_after_the_mileage(self):
        typed = '1' + ' ' * 4000 + 'x'
        started = time.monotonic()
        self.assertEqual(ad_form._typed_mileage(typed), typed)
        self.assertLess(time.monotonic() - started, 1)

    def test_a_repeated_word_that_is_also_a_make(self):
        VehicleMake.objects.create(name='Rover')
        with CaptureQueriesContext(connection) as queries:
            ad_text.read('rover ' * 600)
        self.assertLess(len(queries), 30)


class AnswersTest(tests_ad_text.QuickAdTest):
    """The dialogue; the tests of the parent are not run twice."""

    def test_bare_number_answers_the_open_question(self):
        self.album('a', self.TEXT.replace('6500$', ''))
        self.press('ad:resume::')
        self.say('2000')
        self.assertEqual((self.draft()['data']['price'], self.draft()['data']['year']), ('2000.00', 2015))

    def test_thousands_answer_the_mileage_question(self):
        for answer, km in (('100 тис', 100000), ('12,5 тис. км', 12500), ('185 000 км', 185000)):
            with self.subTest(answer=answer):
                self.album('a', self.TEXT.replace('100 тис. км', ''))
                self.say(answer)
                self.assertEqual(self.draft()['data']['mileage_km'], km)
                self.press('ad:drop::')

    def test_price_changed_by_its_button_takes_the_consents_back(self):
        self.album('a', self.TEXT)
        self.fill_consents()
        self.press('ad:change:price:')
        self.say('6500')
        self.assertEqual(len(self.draft()['consents']), 2)  # the same price
        self.press('ad:change:price:')
        self.say('6000')
        self.assertEqual(self.draft()['consents'], [])

    def test_second_album_does_not_join_an_unfinished_car(self):
        self.album('a', 'Skoda Fabia 2015, 6500$')
        self.album('b', start=200)
        self.assertEqual(self.draft()['photos'], ['a0', 'a1'])
        self.assertEqual([d['photos'] for d in self.state()['queue']], [['b0', 'b1']])
        self.say('бензин, механіка, чорна')  # the answers to the questions of the first car
        self.assertEqual(self.draft()['data']['color'], 'black')
        self.assertEqual(self.state()['queue'][0]['data'], {})

    def test_album_under_the_photo_question_joins_the_car(self):
        with self.settings(LOCAL_LISTING_MIN_PHOTOS=3):
            self.album('a', self.TEXT)
            self.assertEqual(self.draft()['field'], ad_editor.PHOTOS)
            self.album('b', start=200)
        self.assertEqual(self.draft()['photos'], ['a0', 'a1', 'b0', 'b1'])


for _name in [name for name in vars(tests_ad_text.QuickAdTest) if name.startswith('test_')]:
    setattr(AnswersTest, _name, None)
