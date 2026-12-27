"""9.46: the ad form filled from the dealer's own post, page or text. DNS and HTTP are replaced."""
import json
import logging
import time
from unittest import mock

import httpx
from django.core import signing
from django.test import SimpleTestCase, override_settings
from rest_framework.throttling import ScopedRateThrottle

from core.safe_download import make_client
from local_listings import link_import
from local_listings.models import LocalListing
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_catalog, make_dealer, make_photo, make_region_city, make_user

URL = '/api/v1/local/import/link/'
PHOTO_URL = '/api/v1/local/import/link/photo/'
POST = 'https://t.me/dealer_cars/123'
PAGE = 'https://cars.dealer.test/skoda-fabia'
AD = ('Skoda Fabia 2015 рік<br/>Пробіг 100 тис км, дизель, механіка, седан, передній привід, чорний, розмитнена, '
      'не бита<br/>Ціна 7500$<br/>м. Тестове місто<br/>Вкладень не потребує, сів і поїхав<br/>+380671234567')


def post_page(text=AD, photos=('https://cdn4.telesco.pe/file/a', 'https://cdn4.telesco.pe/file/b')):
    pictures = ''.join(
        f'<a class="tgme_widget_message_photo_wrap grouped" style="width:80px;background-image:url(\'{url}\')"></a>'
        for url in photos)
    return (f'<html><body><div class="tgme_widget_message_author">Audi A6 2020</div>{pictures}'
            f'<div class="tgme_widget_message_reply"><div class="js-message_reply_text">BMW X5</div></div>'
            f'<div class="tgme_widget_message_text js-message_text" dir="auto"><div>{text}</div></div>'
            f'<div class="tgme_widget_message_meta">5 views, 1999</div></body></html>')


def car_page(car=None, body='', head=''):
    data = f'<script type="application/ld+json">{json.dumps(car)}</script>' if car else ''
    return f'<html><head><title>Салон</title>{head}{data}</head><body>{body}</body></html>'


class Web:
    """Address -> answer; anything else is 404."""

    def __init__(self):
        self.pages, self.asked = {}, []

    def html(self, url, text, **headers):
        self.pages[url] = httpx.Response(200, headers={'content-type': 'text/html; charset=utf-8', **headers},
                                         content=text.encode())

    def handle(self, request):
        self.asked.append(str(request.url))
        answer = self.pages.get(str(request.url).split('?')[0])
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            return httpx.Response(404)
        return httpx.Response(answer.status_code, headers=answer.headers, content=answer.content)

    def client(self):
        client = make_client()
        client._transport = httpx.MockTransport(self.handle)
        return client


class _Case(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.region, cls.city = make_region_city()
        cls.make, cls.model = make_catalog('Skoda', 'Fabia')
        cls.dealer = make_dealer()

    def setUp(self):
        super().setUp()
        self.web, self.addresses = Web(), ['93.184.216.34']
        for patcher in (mock.patch.object(link_import, 'make_client', self.web.client),
                        mock.patch('core.safe_download._resolve', lambda host, port: self.addresses)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.api = auth_client(self.dealer)

    def read(self, url='', code=200, **data):
        response = self.api.post(URL, {'url': url, 'is_own': True, **data}, format='json')
        self.assertEqual(response.status_code, code, response.content[:300])
        return response.json()

    def refused(self, url, text):
        self.assertEqual(self.read(url, 400), {'url': [text]})


class TelegramPostTests(_Case):
    def test_a_post_fills_the_form_and_saves_nothing(self):
        self.web.html(POST, post_page())
        got = self.read(POST)
        self.assertEqual(got['answers'], {
            'make': 'Skoda', 'model': 'Fabia',
            'make_id': self.make.pk, 'model_id': self.model.pk, 'year': 2015, 'mileage_km': 100000,
            'fuel_type': 'diesel', 'transmission': 'manual', 'body_type': 'sedan', 'drive_type': 'front',
            'color': 'black', 'customs_cleared': True, 'accident': False, 'price': '7500.00', 'currency': 'USD',
            'condition': 'used', 'city': self.city.pk, 'city_name': self.city.name, 'region': self.region.pk,
            'region_name': self.region.name, 'description': 'Вкладень не потребує, сів і поїхав',
        })
        self.assertEqual((got['missing'], got['contacts_removed'], len(got['photos'])), ([], True, 2))
        self.assertFalse(LocalListing.objects.exists())

    def test_the_address_is_understood_as_people_copy_it(self):
        self.web.html(POST, post_page())
        for url in ('t.me/dealer_cars/123', 'http://t.me/dealer_cars/123', 'https://t.me/s/dealer_cars/123?single',
                    'https://telegram.me/dealer_cars/123/', ' https://T.me/dealer_cars/123 '):
            with self.subTest(url=url):
                self.assertEqual(self.read(url)['answers']['year'], 2015)
        self.assertEqual(set(self.web.asked), {f'{POST}?embed=1&mode=tme'})

    def test_closed_channels_and_bare_channels_are_explained(self):
        for url in ('https://t.me/c/1234567/12', 'https://t.me/+AbCdEf', 'https://t.me/dealer_cars'):
            with self.subTest(url=url):
                self.refused(url, link_import.TELEGRAM_CLOSED)
        self.assertEqual(self.web.asked, [])

    def test_a_missing_post(self):
        self.web.html(POST, '<div class="tgme_widget_message_error">Post not found</div>')
        self.refused(POST, link_import.TELEGRAM_EMPTY)

    def test_what_was_not_found_is_named(self):
        self.web.html(POST, post_page('Skoda Fabia 2015, 7500'))
        got = self.read(POST)
        self.assertEqual(got['missing'], [
            'Пробіг, км', 'Тип палива', 'КПП', 'Тип кузова', 'Привід', 'Колір', 'Розмитнений',
            'Після ДТП', 'Ціна', 'Валюта', 'Населений пункт'])
        self.assertFalse(got['contacts_removed'])

    @override_settings(LOCAL_LISTING_MAX_PHOTOS=3)
    def test_no_more_photos_than_an_ad_may_have(self):
        self.web.html(POST, post_page(photos=[f'https://cdn4.telesco.pe/file/{n}' for n in range(5)]))
        self.assertEqual(len(self.read(POST)['photos']), 3)


class DealerPageTests(_Case):
    CAR = {
        '@context': 'https://schema.org', '@graph': [
            {'@type': 'Product', 'name': 'Audi A6 2020'},
            {'@type': ['Car', 'Product'], 'name': 'Skoda Fabia 1.4 TDI', 'brand': {'@type': 'Brand', 'name': 'Skoda'},
             'model': 'Fabia', 'vehicleModelDate': 2015, 'fuelType': 'Diesel', 'vehicleTransmission': 'Automatic',
             'mileageFromOdometer': {'@type': 'QuantitativeValue', 'value': '100000', 'unitCode': 'KMT'},
             'driveWheelConfiguration': 'https://schema.org/FrontWheelDriveConfiguration', 'bodyType': 'Hatchback',
             'vehicleIdentificationNumber': 'TMBZZZ5JZF3000001', 'description': '<p>Сервісна книжка</p> тел. 0671234567',
             'offers': {'@type': 'Offer', 'price': 7500, 'priceCurrency': 'USD'},
             'image': ['/img/1.jpg', {'url': 'https://cdn.dealer.test/2.jpg'}, 'http://cdn.dealer.test/3.jpg']},
        ]}

    def test_the_data_for_search_engines(self):
        self.web.html(PAGE, car_page(self.CAR, '<main><h1>Skoda Fabia</h1><p>Audi A6 2020, 900 км, бензин</p></main>'))
        got = self.read(PAGE)
        answers = got['answers']
        self.assertEqual({name: answers.get(name) for name in (
            'make_id', 'model_id', 'year', 'mileage_km', 'fuel_type', 'transmission', 'drive_type', 'body_type', 'price',
            'currency', 'vin', 'engine_cc', 'description')}, {
            'make_id': self.make.pk, 'model_id': self.model.pk, 'year': 2015, 'mileage_km': 100000,
            'fuel_type': 'diesel', 'transmission': 'auto', 'drive_type': 'front', 'body_type': 'hatchback',
            'price': '7500.00', 'currency': 'USD', 'vin': 'TMBZZZ5JZF3000001', 'engine_cc': 1400,
            'description': 'Сервісна книжка'})
        self.assertTrue(got['contacts_removed'])
        links = [signing.loads(token, salt=link_import._PHOTO_SALT)[1] for token in got['photos']]
        self.assertEqual(links, ['https://cars.dealer.test/img/1.jpg', 'https://cdn.dealer.test/2.jpg'])  # no plain http

    def test_miles_are_turned_into_kilometres(self):
        car = {'@type': 'Vehicle', 'name': 'Skoda Fabia', 'mileageFromOdometer': {'value': 100000, 'unitCode': 'SMI'}}
        self.web.html(PAGE, car_page(car))
        self.assertEqual(self.read(PAGE)['answers']['mileage_km'], 160934)

    def test_a_page_without_such_data_is_read_as_text(self):
        make_catalog('Audi', 'A6')
        body = ('<nav>Audi A6 2020</nav><main><h1>Skoda Fabia, 2015</h1><img src="/a.jpg"><img data-src="/b.jpg" src="x.gif">'
                '<ul><li>Пробіг: 100 000 км</li><li>Паливо: дизель</li></ul><script>var a = "бензин";</script>'
                '<p>Ціна: 7500 $</p></main><footer>Audi A6, 0671234567</footer><img src="/logo.png">')
        head = '<meta property="og:description" content="Один власник"><meta property="og:image" content="/a.jpg">'
        self.web.html(PAGE, car_page(body=body, head=head))
        got = self.read(PAGE)
        self.assertEqual({name: got['answers'].get(name) for name in (
            'make_id', 'model_id', 'year', 'mileage_km', 'fuel_type', 'price', 'description')}, {
            'make_id': self.make.pk, 'model_id': self.model.pk, 'year': 2015, 'mileage_km': 100000,
            'fuel_type': 'diesel', 'price': '7500.00', 'description': 'Один власник'})
        self.assertFalse(got['contacts_removed'])
        self.assertEqual(len(got['photos']), 2)

    def test_another_car_lower_on_the_page_changes_nothing(self):
        make_catalog('Audi', 'A6')
        self.web.html(PAGE, car_page(body='<h1>Skoda, 2015, 7500$</h1><main><p>Audi A6 VIN TMBZZZ5JZF3000001</p></main>'))
        answers = self.read(PAGE)['answers']
        self.assertEqual((answers['make_id'], answers.get('model_id'), answers.get('vin')), (self.make.pk, None, None))

    def test_old_encodings(self):
        self.web.pages[PAGE] = httpx.Response(
            200, headers={'content-type': 'text/html'},
            content='<meta charset="windows-1251"><h1>Skoda Fabia, дизель, чорний</h1>'.encode('cp1251'))
        self.assertEqual(self.read(PAGE)['answers']['color'], 'black')

    def test_a_page_about_nothing(self):
        self.web.html(PAGE, car_page(body='<main><h1>Контакти</h1></main>'))
        self.refused(PAGE, link_import.NOT_AN_AD)

    def test_a_file_is_not_a_page(self):
        self.web.html(PAGE, 'Skoda Fabia 2015', **{'content-type': 'application/pdf'})
        self.refused(PAGE, link_import.NOT_A_PAGE)

    def test_broken_and_hostile_data_do_not_break_the_page(self):
        for block in ('{', '[' * 100_000, '{"@type": "Car", "offers": {"price": "1e999999"}, "name": [[]]}',
                      '{"@type": "Car", "offers": {"price": NaN}, "image": {"url": 5}, "brand": true}', '5', 'null'):
            with self.subTest(block=block[:40]):
                self.web.html(PAGE, f'<script type="application/ld+json">{block}</script><h1>Skoda Fabia</h1>')
                self.assertEqual(self.read(PAGE)['answers']['model_id'], self.model.pk)

    def test_markup_the_parser_gives_up_on(self):
        for broken in ('<![ x', '<![foo['):
            with self.subTest(broken=broken):
                self.web.html(PAGE, f'<h1>Skoda Fabia</h1>{broken}')
                self.assertEqual(self.read(PAGE)['answers']['model_id'], self.model.pk)

    def test_a_broken_address_of_a_photo_is_left_out(self):
        self.web.html(PAGE, '<h1>Skoda Fabia</h1><main><img src="http://["><img src="/1.jpg"></main>')
        links = [signing.loads(token, salt=link_import._PHOTO_SALT)[1] for token in self.read(PAGE)['photos']]
        self.assertEqual(links, [link_import.urljoin(PAGE, '/1.jpg')])

    def test_a_photo_with_an_endless_address_is_left_out(self):
        self.web.html(PAGE, f'<h1>Skoda Fabia</h1><main><img src="/{"a" * 4000}.jpg"><img src="/1.jpg"></main>')
        self.assertEqual(len(self.read(PAGE)['photos']), 1)

    def test_a_page_of_countless_photos_is_cut(self):
        self.web.html(PAGE, '<h1>Skoda Fabia</h1><main>' + '<img src=a>' * 1000 + '</main>')
        with mock.patch.object(link_import, 'urljoin', side_effect=link_import.urljoin) as joined:
            self.read(PAGE)
        self.assertEqual(joined.call_count, link_import.PHOTOS_READ_MAX)


class AddressTests(_Case):
    def test_other_marketplaces_and_social_networks_are_not_asked(self):
        for url, text in (
            ('https://auto.ria.com/uk/auto_1.html', link_import.MARKETPLACE_REFUSED),
            ('https://www.olx.ua/d/uk/obyavlenie/1', link_import.MARKETPLACE_REFUSED),
            ('https://www.autoscout24.de/1', link_import.MARKETPLACE_REFUSED),
            ('https://www.instagram.com/p/abc/', link_import.SOCIAL_REFUSED),
            ('https://m.facebook.com/1', link_import.SOCIAL_REFUSED),
            # Other dots of Unicode: the network turns them into the ordinary one.
            ('https://auto\u3002ria\u3002com/1', link_import.MARKETPLACE_REFUSED),
            ('https://auto\uff0eria\uff0ecom/1', link_import.MARKETPLACE_REFUSED),
            ('https://instagram\uff61com/p/1', link_import.SOCIAL_REFUSED),
        ):
            with self.subTest(url=url):
                self.refused(url, text)
        self.assertEqual(self.web.asked, [])

    def test_a_similar_name_is_not_a_marketplace(self):
        self.web.html('https://notolx.ua/1', '<h1>Skoda Fabia</h1>')
        self.assertEqual(self.read('https://notolx.ua/1')['answers']['model_id'], self.model.pk)

    def test_a_redirect_is_judged_like_the_address(self):
        self.web.pages[PAGE] = httpx.Response(302, headers={'location': 'https://auto.ria.com/1'})
        self.refused(PAGE, link_import.MARKETPLACE_REFUSED)
        self.assertEqual(self.web.asked, [PAGE])

    def test_the_internal_network_is_closed_and_looks_like_a_missing_site(self):
        self.web.html(PAGE, '<h1>Skoda Fabia</h1>')
        for address in ('127.0.0.1', '10.0.0.5', '169.254.169.254', '::1'):
            with self.subTest(address=address):
                self.addresses = [address]
                self.refused(PAGE, link_import.UNREACHABLE)
        self.assertEqual(self.web.asked, [])

    def test_strange_addresses(self):
        for url in ('https://user:pw@cars.dealer.test/', 'https://cars.dealer.test:8443/', 'https://', 'ftp://a.test/', '['):
            with self.subTest(url=url):
                self.assertEqual(self.api.post(URL, {'url': url, 'is_own': True}, format='json').status_code, 400)
        self.assertEqual(self.web.asked, [])

    def test_failures_of_the_site(self):
        self.refused(PAGE, link_import.UNREACHABLE)  # 404
        self.web.pages[PAGE] = httpx.ReadTimeout('https://cars.dealer.test timed out')
        self.refused(PAGE, link_import.UNREACHABLE)
        with mock.patch.object(link_import, 'PAGE_MAX_BYTES', 10):
            self.web.html(PAGE, '<h1>Skoda Fabia</h1>')
            self.refused(PAGE, link_import.UNREACHABLE)

    def test_the_address_and_the_text_do_not_get_into_logs(self):
        self.web.html(POST, post_page())
        with self.assertLogs(level='DEBUG') as logs:
            logging.getLogger('probe').debug('started')
            self.read(POST)
        written = '\n'.join(logs.output)
        self.assertNotIn('+380671234567', written)
        self.assertNotIn('dealer_cars', written)


class TextTests(_Case):
    def test_a_pasted_text(self):
        got = self.read(text='Skoda Fabia 2015, 7500$\nСів і поїхав @dealer')
        self.assertEqual((got['answers']['price'], got['answers']['description'], got['photos'], got['contacts_removed']),
                         ('7500.00', 'Сів і поїхав', [], True))
        self.assertEqual(self.web.asked, [])

    def test_a_text_about_nothing(self):
        self.assertEqual(self.read(text='Привіт', code=400), {'text': [link_import.TEXT_NOT_AN_AD]})

    def test_nothing_given_and_not_own(self):
        self.assertEqual(self.read(code=400), {'url': ['Вставте посилання або текст оголошення.']})
        self.assertEqual(self.read(POST, 400, is_own=False), {'is_own': ['Переносити можна лише свої оголошення.']})
        self.assertEqual(self.web.asked, [])


class PhotoTests(_Case):
    LINK = 'https://cdn4.telesco.pe/file/a'

    def token(self, user=None, url=LINK):
        return link_import._photo_token(user or self.dealer, url)

    def photo(self, token, code=200):
        response = self.api.post(PHOTO_URL, {'token': token}, format='json')
        self.assertEqual(response.status_code, code, response.content[:300])
        return response

    def lost(self, token):
        self.assertEqual(self.photo(token, 400).json(), {'detail': link_import.PHOTO_LOST})

    def test_a_photo_comes_as_a_clean_jpeg(self):
        self.web.pages[self.LINK] = httpx.Response(200, content=make_photo().read())
        response = self.photo(self.token())
        self.assertEqual((response['Content-Type'], response['Cache-Control']), ('image/jpeg', 'private, no-store'))
        self.assertTrue(response.content.startswith(b'\xff\xd8'))

    def test_only_a_picture_is_passed_on(self):
        self.web.pages[self.LINK] = httpx.Response(200, headers={'content-type': 'image/jpeg'}, content=b'<html>secret')
        self.lost(self.token())

    def test_only_own_fresh_tokens(self):
        self.web.pages[self.LINK] = httpx.Response(200, content=make_photo().read())
        self.lost(self.token(user=make_dealer()))
        self.lost(signing.dumps([self.dealer.pk, self.LINK]))
        self.lost('https://cdn4.telesco.pe/file/a')
        old = self.token()
        with mock.patch('django.core.signing.time.time', return_value=time.time() + link_import.PHOTO_TOKEN_SECONDS + 5):
            self.assertRaises(signing.SignatureExpired, signing.loads, old, salt=link_import._PHOTO_SALT,
                              max_age=link_import.PHOTO_TOKEN_SECONDS)
            with self.assertRaises(link_import.ValidationError):
                link_import.photo(self.dealer, old)
        self.assertEqual(self.web.asked, [])

    def test_a_photo_from_the_internal_network(self):
        self.addresses = ['10.0.0.5']
        self.lost(self.token())
        self.assertEqual(self.web.asked, [])


class SlotTests(_Case):
    """A slow foreign server must not take all workers of the site."""

    def codes_during_a_download(self, asker, downloads):
        """The answer to ``asker`` while ``downloads`` (by these dealers) are going on."""
        held = [link_import._slots(dealer) for dealer in downloads]
        for slot in held:
            slot.__enter__()
        try:
            return auth_client(asker).post(URL, {'url': PAGE, 'is_own': True}, format='json').status_code
        finally:
            for slot in held:
                slot.__exit__(None, None, None)

    def setUp(self):
        super().setUp()
        self.web.html(PAGE, '<h1>Skoda Fabia</h1>')

    def test_of_one_dealer(self):
        self.assertEqual(self.codes_during_a_download(self.dealer, [self.dealer]), 200)
        self.assertEqual(self.codes_during_a_download(self.dealer, [self.dealer] * 2), 429)
        self.assertEqual(self.codes_during_a_download(make_dealer(), [self.dealer] * 2), 200)

    def test_of_the_whole_site(self):
        others = [make_dealer() for _ in range(link_import.SLOTS_OF_SITE)]
        self.assertEqual(self.codes_during_a_download(self.dealer, others), 429)
        self.assertEqual(self.codes_during_a_download(self.dealer, others[1:]), 200)

    def test_a_refusal_keeps_no_slot(self):
        for _ in range(link_import.SLOTS_OF_SITE + 1):
            self.refused('https://dealer.example/none', link_import.UNREACHABLE)
        self.read(PAGE)

    def test_photos_count_too(self):
        with link_import._slots(self.dealer), link_import._slots(self.dealer):
            response = self.api.post(PHOTO_URL, {'token': link_import._photo_token(self.dealer, PAGE)}, format='json')
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.web.asked, [])


class AccessTests(_Case):
    def codes(self, client):
        return [client.post(url, {}, format='json').status_code for url in (URL, PHOTO_URL)]

    def test_only_a_verified_dealer(self):
        self.assertEqual(self.codes(self.client_class()), [401, 401])
        self.assertEqual(self.codes(auth_client(make_user())), [403, 403])
        self.assertEqual(self.codes(self.api), [400, 400])

    @override_settings(LINK_IMPORT_ENABLED=False)
    def test_switched_off(self):
        self.assertEqual(self.codes(self.api), [404, 404])

    @override_settings(C2C_ENABLED=False)
    def test_the_section_of_private_ads_is_closed(self):
        self.assertEqual(self.codes(self.api), [404, 404])

    def test_the_rates(self):
        rates = {**ScopedRateThrottle.THROTTLE_RATES, 'link_import': '1/hour', 'link_import_photo': '2/hour'}
        with mock.patch.object(ScopedRateThrottle, 'THROTTLE_RATES', rates):
            self.assertEqual([self.codes(self.api) for _ in range(3)], [[400, 400], [429, 400], [429, 429]])


class HostileHtmlTests(SimpleTestCase):
    def test_a_page_of_open_tags_is_read_in_time(self):
        for piece in ('<div>', '<!--', '<a ', '</', '&#1', "<p style='"):
            with self.subTest(piece=piece):
                started = time.monotonic()
                html = piece * (link_import.PAGE_MAX_BYTES // len(piece))
                link_import._parse(link_import._Reader(), html)
                link_import._parse(link_import._Post(), html)
                self.assertLess(time.monotonic() - started, 4 * link_import.PARSE_SECONDS)
