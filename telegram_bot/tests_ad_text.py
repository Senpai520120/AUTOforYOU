"""9.87: an ad in one message: what is read from the text, and the dialogue around it."""
import time
from itertools import permutations
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings

from local_listings.models import City, LocalListing, Region
from telegram_bot import ad_editor, ad_form, ad_text
from telegram_bot.tests_ads import AdsCase
from tests.factories import make_catalog, make_local_listing
from vehicles.models import VehicleMakeAlias, VehicleModel


def catalogue():
    region = Region.objects.create(name='Вінницька область', slug='vinnytska')
    kyiv = Region.objects.create(name='Київська область', slug='kyivska')
    cars = {name: make_catalog(*name.split('/')) for name in (
        'Skoda/Octavia', 'BMW/X5', 'BMW/3 Series', 'Volkswagen/Golf', 'Peugeot/2008', 'Peugeot/308', 'Mazda/6',
        'Mercedes-Benz/E-Class', 'Nissan/X-Trail', 'Nissan/Leaf', 'Toyota/Camry')}
    for make, alias in (('BMW/X5', 'бмв'), ('Skoda/Octavia', 'шкода'), ('Volkswagen/Golf', 'vw'),
                        ('Mercedes-Benz/E-Class', 'мерседес')):
        VehicleMakeAlias.objects.get_or_create(alias=alias, defaults={'make': cars[make][0]})
    cities = {name: City.objects.create(region=where, name=name, slug=slug, is_major=major) for name, where, slug, major in (
        ('Вінниця', region, 'vinnytsia', True), ('Київ', kyiv, 'kyiv', True), ('Бар', region, 'bar', True),
        ('Нове', region, 'nove', False), ('Біла Церква', kyiv, 'bila-tserkva', True))}
    return cars, cities


class ReadAdTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cars, cls.cities = catalogue()

    def check(self, text, car='', city='', **expected):
        """Exactly these facts, no more: a wrong guess is worse than a question."""
        found = ad_text.read(text)
        if car:
            make, model = self.cars[car]
            expected |= {'make_id': make.pk, 'model_id': model.pk}
        if city:
            expected['city'] = self.cities[city].pk
        self.assertEqual({name: found.data[name] for name in found.facts}, expected, text)
        return found

    def test_example_of_the_bot(self):
        found = self.check(
            'Skoda Octavia 2016, дизель 2.0, автомат, 185 тис. км, універсал, сірий, передній привід, розмитнена, '
            'не бита, Вінниця, 11500$, торг', 'Skoda/Octavia', 'Вінниця', year=2016, fuel_type='diesel', engine_cc=2000,
            transmission='auto', mileage_km=185000, body_type='wagon', color='gray', drive_type='front',
            customs_cleared=True, accident=False, price='11500.00', currency='USD', price_type='negotiable')
        self.assertNotIn('description', found.data)
        self.assertTrue(found.is_ad)

    def test_russian_and_lines(self):
        found = self.check(
            'Продам БМВ Х5 2013 г.в.\nПробег 210 000 км\nДвигатель 3.0 дизель\nКоробка автомат\nПолный привод\n'
            'Цвет: чёрный, салон чёрная кожа\nНе битая, без ДТП\nРастаможена\nКиев\nЦена 21 500 $\nТорг у капота\n'
            'Вложений не требует, сел и поехал\n+38 (067) 123-45-67 @dealer_ua', city='Київ',
            make_id=self.cars['BMW/X5'][0].pk, model_id=self.cars['BMW/X5'][1].pk, year=2013, mileage_km=210000,
            engine_cc=3000, fuel_type='diesel', transmission='auto', drive_type='awd', color='black', accident=False,
            customs_cleared=True, price='21500.00', currency='USD', price_type='negotiable')
        self.assertTrue(found.contacts)
        self.assertIn('Вложений не требует, сел и поехал', found.data['description'])
        for secret in ('067', '123', 'dealer', '21 500'):
            self.assertNotIn(secret, found.data['description'])

    def test_model_written_in_other_ways(self):
        for text, car in (('шкода октавія', 'Skoda/Octavia'), ('BMW 320d', 'BMW/3 Series'), ('BMW, X5', 'BMW/X5'),
                          ('nissan x trail', 'Nissan/X-Trail'), ('Nissan X-Trail', 'Nissan/X-Trail'),
                          ('Мерседес E220', 'Mercedes-Benz/E-Class'), ('Mazda 6', 'Mazda/6'), ('Гольф 7', 'Volkswagen/Golf'),
                          ('Продається Golf', 'Volkswagen/Golf')):
            with self.subTest(text=text):
                self.check(text, car)

    def test_model_by_its_sound(self):
        make, caddy = make_catalog('Volkswagen', 'Caddy')
        for text in ('VW Кадди', 'VW кадді'):
            self.check(text, make_id=make.pk, model_id=caddy.pk)
        self.check('VW кавун', make_id=make.pk)

    def test_number_in_the_name_is_not_a_year(self):
        self.check('Peugeot 2008 2015 1.6', 'Peugeot/2008', year=2015, engine_cc=1600)
        self.check('Peugeot 308 2015', 'Peugeot/308', year=2015)

    def test_number_far_from_the_make_is_not_a_model(self):
        self.check('Mazda седан 6 власників', make_id=self.cars['Mazda/6'][0].pk, body_type='sedan')

    def test_prices(self):
        for text, price, currency in (
                ('12500$', '12500.00', 'USD'), ('$ 12 500', '12500.00', 'USD'), ('12.500 $', '12500.00', 'USD'),
                ('12,5 тис. дол', '12500.00', 'USD'), ('12.5к$', '12500.00', 'USD'), ('9 900 євро', '9900.00', 'EUR'),
                ('560 000 грн', '560000.00', 'UAH'), ('12500 у.е.', '12500.00', 'USD'),
                ('12500$ / 560 000 грн', '12500.00', 'USD'), ('вклав 800$, ціна: 7500$', '7500.00', 'USD')):
            with self.subTest(text=text):
                self.check(text, price=price, currency=currency)
        self.check('ціна 7500', price='7500.00')

    def test_two_amounts_are_asked_about(self):
        self.check('7000$ або 7500$')

    def test_mileage(self):
        for text, km in (('пробіг 185', 185000), ('пробіг: 185 тис', 185000), ('185т.км пробіг 185 000 км', 185000),
                         ('пробег 95 тыс. км', 95000), ('120000 км', 120000), ('запас ходу 400 км, 60 тис км', 60000)):
            with self.subTest(text=text):
                self.check(text, mileage_km=km)
        self.check('110 000 км, після заміни 40 000 км')

    def test_engine(self):
        for text, cc in (('1.9 tdi', 1900), ('об\'єм 2,0 л', 2000), ('1598 см3', 1598), ('2 л', 2000)):
            with self.subTest(text=text):
                self.assertEqual(ad_text.read(text).data.get('engine_cc'), cc)
        self.assertNotIn('engine_cc', ad_text.read('витрата 7.5 л на 100 км').data)

    def test_words_that_only_look_like_facts(self):
        for text in ('електродзеркала, електро сидіння', 'автоматичний клімат-контроль', 'чорний салон', 'білі диски',
                     'перевірений механіком', 'сірі номери', 'нове'):
            with self.subTest(text=text):
                self.assertEqual(ad_text.read(text).facts, set())

    def test_opposite_words(self):
        self.check('не розмитнена', customs_cleared=False)
        self.check('нерозмитнений, на єврономерах', customs_cleared=False)
        self.check('бита, після ДТП', accident=True)
        self.check('без торгу', price_type='fixed')
        self.check('дизель або бензин')
        self.check('газ/бензин', fuel_type='gas')
        self.check('автомат DSG', transmission='robot')

    def test_towns(self):
        self.check('Біла Церква', city='Біла Церква')
        self.check('знаходиться в Києві', city='Київ')
        self.check('м. Бар', city='Бар')
        self.check('смт Нове', city='Нове')
        self.check('Київ або Вінниця')

    def test_vin_and_origin(self):
        self.check('vin WVWZZZ1KZAW000001, з США', vin='WVWZZZ1KZAW000001', import_origin='usa')

    def test_only_a_message_about_a_car_is_an_ad(self):
        for text, expected in (('Skoda', False), ('чорний, повний привід', False), ('Skoda Octavia', True),
                               ('2016, дизель, автомат', True), ('', False)):
            with self.subTest(text=text):
                self.assertIs(ad_text.read(text).is_ad, expected)

    def test_contacts_of_any_form_are_cut(self):
        for contact in ('0(67)123-45-67', '+38 (067) 123.45.67', '067-12-34-567', '+380 67 123 4567', 'olx.ua/car', 'a@b.com',
                        'viber: 0671234567', '@dealer_ua'):
            with self.subTest(contact=contact):
                found = ad_text.read(f'Сів і поїхав, {contact}')
                self.assertTrue(found.contacts)
                self.assertEqual(found.data['description'], 'Сів і поїхав')

    def test_absurd_number(self):
        self.check('9' * 400 + ' км')
        self.check('ціна ' + '9' * 400)

    def test_ordinary_words_that_are_makes(self):
        gaz, volga = make_catalog('ГАЗ', '3110')
        self.check('Golf 2008 газ', 'Volkswagen/Golf', year=2008, fuel_type='gas')
        self.check('ГАЗ 3110', make_id=gaz.pk, model_id=volga.pk)

    def test_thousands_without_kilometres(self):
        self.check('2700$, 180 тис', price='2700.00', currency='USD', mileage_km=180000)
        self.check('180 тис')

    def test_hostile_text_is_read_fast(self):
        for text in ('1 ' * 2048, '1' * 4096, 'витрата ' * 500, '1.1.' * 1000, 'м. ' + 'а' * 4000, '0 ' * 2000, 'a@' * 2000):
            with self.subTest(text=text[:10]):
                started = time.monotonic()
                ad_text.read(text)
                self.assertLess(time.monotonic() - started, 2)


@override_settings(LOCAL_LISTING_MIN_PHOTOS=2)
class QuickAdTest(AdsCase):
    TEXT = ('Skoda Fabia 2015, бензин 1.4, механіка, 100 тис. км, хетчбек, чорна, передній привід, розмитнена, не бита, '
            'Вінниця, 6500$')

    def setUp(self):
        super().setUp()
        self.city = City.objects.create(region=self.region, name='Вінниця', slug='vin', is_major=True)
        self.golf = make_catalog('Volkswagen', 'Golf')
        patcher = mock.patch('telegram_bot.ad_handlers.ALBUM_SECONDS', 0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def album(self, album, caption='', count=2, start=100):
        """The last answer of the bot and how many there were."""
        answers = []
        for n in range(count):
            text = {'caption': caption} if caption and n == 0 else {}
            self.push(message_id=start + n, media_group_id=album, photo=[
                {'file_id': f'{album}{n}', 'file_unique_id': f'{album}{n}', 'width': 9, 'height': 9, 'file_size': 9}], **text)
            answers += [m.text for m in self.shown()]
        return answers

    def draft(self):
        return self.state()['draft']

    def test_album_with_a_caption_becomes_an_ad(self):
        self.album('a', self.TEXT)
        self.assertEqual(self.draft()['field'], ad_editor.PREVIEW)
        self.assertEqual(self.draft()['photos'], ['a0', 'a1'])
        card = self.press('ad:resume::')
        for part in ('Skoda', 'Fabia', '100 000', '6 500', 'Вінниця', '1,4 л'):
            self.assertIn(part, card)
        self.send_ad()
        ad = LocalListing.objects.get()
        self.assertEqual((ad.model, ad.year, ad.price, ad.currency, ad.condition, ad.price_type, ad.images.count()),
                         ('Fabia', 2015, 6500, 'USD', 'used', 'fixed', 2))
        self.assertEqual(ad.status, LocalListing.Status.PENDING)

    def test_card_comes_once_and_photos_keep_their_order(self):
        self.push(message_id=12, media_group_id='a', photo=[
            {'file_id': 'late', 'file_unique_id': 'l', 'width': 9, 'height': 9, 'file_size': 9}])
        self.push(message_id=11, media_group_id='a', caption=self.TEXT, photo=[
            {'file_id': 'main', 'file_unique_id': 'm', 'width': 9, 'height': 9, 'file_size': 9}])
        self.assertEqual(len(self.shown()), 1)
        self.assertIn('Перевірте оголошення', self.text())
        self.assertEqual(self.draft()['photos'], ['main', 'late'])

    def test_text_and_photos_apart(self):
        self.say('/sell')
        answer = self.say(self.TEXT)
        self.assertIn('Фото', answer)
        self.assertEqual(self.draft()['field'], ad_editor.PHOTOS)
        self.album('a')
        self.press('ad:photos::done')
        self.assertEqual(self.draft()['field'], ad_editor.PREVIEW)

    def test_photos_first_then_text(self):
        answers = self.album('a')
        self.assertEqual(len(answers), 1)
        self.assertIn('Тепер напишіть', answers[0])
        self.assertIn('Перевірте оголошення', self.say(self.TEXT))

    def test_missing_answers_are_named_and_given_at_once(self):
        self.album('a', 'Skoda Fabia 2015, 100 тис. км, 6500$, Вінниця')
        question = self.press('ad:resume::')
        for label in ('Тип палива', 'Привід', 'Колір'):
            self.assertIn(label, question)
        self.assertNotIn('VIN', question)
        self.assertNotIn('Крок', question)
        self.say('бензин, механіка, хетчбек, передній, чорна')
        self.say('розмитнена, не бита')
        self.assertEqual(self.draft()['field'], ad_editor.PREVIEW)

    def test_correction_under_the_card(self):
        self.album('a', self.TEXT)
        self.assertIn('6 200', self.say('ціна 6200'))
        self.assertEqual(self.draft()['data']['currency'], 'USD')
        self.assertIn('обрати кнопкою', self.say('дякую'))

    def test_next_car_waits_for_its_turn(self):
        self.album('a', self.TEXT)
        answers = self.album('b', 'VW Golf 2012, 7000$', start=200)
        self.assertEqual(len(answers), 1)
        self.assertIn('у черзі', answers[0])
        self.assertEqual(self.draft()['photos'], ['a0', 'a1'])
        self.assertIn('Наступне авто', self.press('ad:drop::'))
        self.assertEqual((self.draft()['photos'], self.draft()['data']['model_id']), (['b0', 'b1'], self.golf[1].pk))
        self.assertIn('Залишилося уточнити', self.say('/sell'))

    def test_unfinished_car_gives_the_photos_of_the_next_one_back(self):
        self.album('a', 'Skoda Fabia 2015')
        self.push(message_id=201, media_group_id='b', photo=[
            {'file_id': 'b1', 'file_unique_id': 'b1', 'width': 9, 'height': 9, 'file_size': 9}])
        self.push(message_id=200, media_group_id='b', caption='VW Golf 2012', photo=[
            {'file_id': 'b0', 'file_unique_id': 'b0', 'width': 9, 'height': 9, 'file_size': 9}])
        self.assertEqual(self.draft()['photos'], ['a0', 'a1'])
        self.assertEqual([d['photos'] for d in self.state()['queue']], [['b0', 'b1']])

    def test_text_about_another_car_does_not_change_the_filled_one(self):
        self.album('a', self.TEXT)
        self.assertIn('у черзі', self.say('VW Golf 2012, 7000$'))
        self.assertEqual(self.draft()['data']['model_id'], self.model.pk)

    def push_photo(self, name, album='', message_id=1, caption=''):
        extra = {'media_group_id': album} if album else {}
        self.push(message_id=message_id, **extra, **({'caption': caption} if caption else {}), photo=[
            {'file_id': name, 'file_unique_id': name, 'width': 9, 'height': 9, 'file_size': 9}])
        return self.text()

    def test_second_car_of_the_same_model(self):
        self.album('a', self.TEXT)
        self.press('ad:agree:agreed_to_rules:')
        self.album('b', start=200)
        self.say('Skoda Fabia 2015, дизель, 9900$')
        self.assertEqual((self.draft()['data']['year'], self.draft()['data']['price']), (2015, '6500.00'))
        other = self.state()['queue'][0]
        self.assertEqual((other['data']['year'], other['photos']), (2015, ['b0', 'b1']))

    def test_two_albums_arrive_mixed(self):
        numbers = {'a0': 1, 'a1': 2, 'b0': 3, 'b1': 4}
        captions = {'a0': self.TEXT, 'b0': 'VW Golf 2012'}
        for names in permutations(numbers):
            with self.subTest(names=names):
                for name in names:
                    self.push_photo(name, name[0], numbers[name], captions.get(name, ''))
                photos = {d['data'].get('model_id'): d['photos'] for d in (self.draft(), *self.state()['queue'])}
                self.assertEqual(photos, {self.model.pk: ['a0', 'a1'], self.golf[1].pk: ['b0', 'b1']})
            cache.clear()

    def test_album_without_text_does_not_join_the_next_car(self):
        self.album('a')
        self.album('b', 'VW Golf 2012', start=200)
        self.assertEqual(self.draft()['photos'], ['a0', 'a1'])
        self.assertEqual(self.state()['queue'][0]['photos'], ['b0', 'b1'])

    def test_more_than_ten_photos_of_one_car(self):
        with self.settings(LOCAL_LISTING_MAX_PHOTOS=15):
            self.album('a', self.TEXT, count=10)
            self.album('b', count=3, start=200)
        self.assertEqual(len(self.draft()['photos']), 13)
        self.assertEqual(self.state()['queue'], [])

    def test_correction_takes_the_consents_back(self):
        self.album('a', self.TEXT)
        self.fill_consents()
        self.say('дизель')
        self.assertEqual(self.draft()['consents'], [])
        self.fill_consents()
        self.say('дизель')
        self.assertEqual(len(self.draft()['consents']), 2)

    def fill_consents(self):
        for name in ad_form.CONSENTS:
            self.press(f'ad:agree:{name}:')
        self.assertEqual(len(self.draft()['consents']), 2)

    def test_same_photo_twice(self):
        self.album('a', 'Skoda Fabia 2015')
        self.assertTrue(self.push_photo('a0', caption='VW Golf 2012', message_id=300))
        self.assertEqual((self.draft()['photos'], self.state()['queue'][0]['photos']), (['a1'], ['a0']))

    def test_late_photo_of_an_ad_being_sent(self):
        self.album('a', self.TEXT)
        self.fill_consents()
        with mock.patch('telegram_bot.ad_editor._enqueue', return_value=None):
            self.press('ad:send::')
            self.push_photo('a2', 'a', 102)
        self.assertEqual(self.draft()['photos'], ['a0', 'a1'])

    def test_removed_photos_are_forgotten(self):
        self.album('a')
        self.say('/sell')
        self.album('a', self.TEXT.replace('6500$', ''), start=300)
        self.press('ad:change:photos:')
        self.press('ad:photos::clear')
        self.assertEqual((self.draft()['photos'], self.draft()['order']), ([], {}))

    def test_queue_is_limited(self):
        self.album('a', self.TEXT)
        with mock.patch.object(ad_editor, 'QUEUE_MAX', 1):
            self.album('b', 'VW Golf 2012')
            self.assertIn('вже 1 авто', self.say('VW Golf 2013, дизель'))
        self.assertEqual(len(self.state()['queue']), 1)

    def test_contacts_leave_the_description(self):
        self.album('a', self.TEXT + '\nСів і поїхав, дзвоніть 067 123 45 67')
        self.assertEqual(self.draft()['data']['description'], 'Сів і поїхав')

    def test_usual_body_and_last_town_are_filled_in(self):
        VehicleModel.objects.filter(pk=self.golf[1].pk).update(usual_bodies=['hatchback'])
        make_local_listing(self.user, city=self.city, region=self.region)
        self.album('a', 'VW Golf 2012')
        self.assertEqual((self.draft()['data']['body_type'], self.draft()['data']['city']), ('hatchback', self.city.pk))

    def test_stranger_gets_one_refusal_for_an_album(self):
        self.user.telegram_id = None
        self.user.save()
        answers = self.album('a', self.TEXT, count=3)
        self.assertEqual(len(answers), 1)
        self.assertIn('прив\'яжіть', answers[0])
        self.assertEqual(self.state(), {})

    def test_step_by_step_still_reads_a_make(self):
        self.say('/sell')
        self.assertIn('Модель', self.say('Skoda'))
        self.assertFalse(self.draft()['quick'])
