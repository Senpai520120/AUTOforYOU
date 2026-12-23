"""9.6: warnings on suspicious messages. The message itself is never changed or blocked."""
import time

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient, APITestCase

from listings.models import Listing
from site_settings.models import SiteSettings
from tests.factories import auth_client, make_local_listing, make_user
from vehicles.models import Vehicle

from .models import Conversation, Message
from .safety import message_warnings, parse_phrases

PHRASES = parse_phrases('передоплат\nПереказ   на Карт')
CARD_PHRASES = parse_phrases('CVV\nкод із SMS')


def warnings_of(text):
    return message_warnings(text, PHRASES, CARD_PHRASES)


@override_settings(SITE_URL='https://autoforyou.example')
class TestMessageWarnings(SimpleTestCase):
    def test_phrase_matches_any_ending_and_case(self):
        self.assertEqual(warnings_of('Потрібна ПЕРЕДОПЛАТА'), ['prepayment'])

    def test_phrase_of_several_words_survives_extra_spaces(self):
        self.assertEqual(warnings_of('переказ\n  на картку'), ['prepayment'])

    def test_phrase_inside_another_word_is_ignored(self):
        self.assertEqual(warnings_of('безпередоплатний'), [])

    def test_invisible_character_does_not_hide_a_phrase(self):
        self.assertEqual(warnings_of('пере\u200bдоплата'), ['prepayment'])

    def test_request_of_card_data_is_its_own_kind(self):
        self.assertEqual(warnings_of('Назвіть cvv і Код із sms'), ['card_request'])

    def test_card_number(self):
        self.assertEqual(warnings_of('Ось 4111 1111 1111 1111'), ['card'])

    def test_sixteen_digits_that_are_not_a_card(self):
        self.assertEqual(warnings_of('Замовлення 1234 5678 9012 3456'), [])

    def test_messenger_link(self):
        self.assertEqual(warnings_of('пишіть https://t.me/seller_one'), ['messenger'])

    def test_messenger_name_with_a_number(self):
        self.assertEqual(warnings_of('мій viber +380501234567'), ['messenger'])

    def test_bare_domain(self):
        self.assertEqual(warnings_of('оплата тут olx-delivery.top/pay'), ['link'])

    def test_lookalike_of_the_site_is_a_link(self):
        self.assertEqual(warnings_of('https://autoforyou.example.pay.site/x'), ['link'])

    def test_own_link_is_not_warned(self):
        self.assertEqual(warnings_of('дивіться https://www.autoforyou.example/local/5'), [])

    def test_userinfo_does_not_hide_the_host_of_a_link(self):
        for text in (
            'https://autoforyou.example@evil.top/x', 'https://pay@evil.top/x', 'https://t.me@evil.top',
            'www.autoforyou.example@evil.top', r'https://evil.top\@autoforyou.example',
        ):
            with self.subTest(text=text):
                self.assertEqual(warnings_of(text), ['link'])

    def test_email_is_not_a_link(self):
        self.assertEqual(warnings_of('пишіть на john.pro@mail.com або bob@www.mail.com'), [])

    def test_ordinary_message(self):
        self.assertEqual(warnings_of('Пробіг 150000 км, двигун 2.0, ціна 9500$. Коли глянути?'), [])


@override_settings(SITE_URL='https://autoforyou.example')
class TestCheckTimeGrowsLinearly(SimpleTestCase):
    """50 messages are checked on every read, so a hostile text must not cost quadratic time."""

    SMALL, GROWTH = 2000, 8
    # Linear code takes about 8 times longer on the big text, quadratic about 64 times.
    LIMIT = 24

    def seconds(self, text):
        best = float('inf')
        for _ in range(3):  # the fastest run is the one the machine disturbed least
            started = time.perf_counter()
            warnings_of(text)
            best = min(best, time.perf_counter() - started)
        return best

    def test_hostile_texts(self):
        for unit in ('1', 'ß', '\ufb03', 'a.', 'a-', 'a', 'a+', 'a@', 'www.', '1 '):
            with self.subTest(unit=unit):
                text = unit * (self.SMALL // len(unit))
                # The floor keeps timer noise on a microsecond baseline from failing the test.
                small = max(self.seconds(text), 0.0005)
                self.assertLess(self.seconds(text * self.GROWTH), small * self.LIMIT)


SUSPICIOUS = 'Скиньте передоплату: <b>olx-pay.top</b>'


class TestWarningsInApi(APITestCase):
    def setUp(self):
        self.seller, self.buyer = make_user(), make_user()
        listing = make_local_listing(self.seller)
        self.conversation = Conversation.objects.create(initiator=self.buyer, local_listing=listing)
        self.conversation.participants.set([self.buyer, self.seller])
        Message.objects.create(conversation=self.conversation, sender=self.seller, text=SUSPICIOUS)
        self.url = f'/api/v1/messages/conversations/{self.conversation.pk}/'

    def message_for(self, user):
        return auth_client(user).get(self.url).json()['messages'][0]

    def test_reader_is_warned(self):
        self.assertEqual(self.message_for(self.buyer)['warnings'], ['prepayment', 'link'])

    def test_text_is_not_changed(self):
        self.assertEqual(self.message_for(self.buyer)['text'], SUSPICIOUS)

    def test_author_is_not_warned(self):
        self.assertEqual(self.message_for(self.seller)['warnings'], [])

    def test_phrases_come_from_the_settings(self):
        SiteSettings.objects.update_or_create(pk=1, defaults={'suspicious_phrases': 'інше'})
        self.assertEqual(self.message_for(self.buyer)['warnings'], ['link'])

    def test_default_phrases_ask_to_keep_the_sms_code(self):
        SiteSettings.objects.all().delete()
        for text in ('код із SMS', 'код із смс', 'код з SMS', 'CVV', 'номер картки'):
            with self.subTest(text=text):
                Message.objects.all().delete()
                Message.objects.create(conversation=self.conversation, sender=self.seller, text=text)
                self.assertEqual(self.message_for(self.buyer)['warnings'], ['card_request'])

    def import_dialog(self):
        car = Vehicle.objects.create(vin='1FADP3F20JL000001', make='Ford', model='Focus', year=2019, engine_cc=2000)
        lot = Listing.objects.create(vehicle=car, seller=self.seller, price=10000)
        conversation = Conversation.objects.create(initiator=self.buyer, imported_listing=lot)
        conversation.participants.set([self.buyer, self.seller])
        Message.objects.create(conversation=conversation, sender=self.seller, text=SUSPICIOUS)
        return lot, f'/api/v1/messages/conversations/{conversation.pk}/'

    def warnings_at(self, url):
        return auth_client(self.buyer).get(url).json()['messages'][0]['warnings']

    def test_import_dialog_is_not_checked(self):
        _, url = self.import_dialog()
        self.assertEqual(self.warnings_at(url), [])

    def test_import_dialog_stays_unchecked_after_the_lot_is_deleted(self):
        lot, url = self.import_dialog()
        lot.delete()
        self.assertEqual(self.warnings_at(url), [])

    def test_sending_is_not_blocked(self):
        response = auth_client(self.buyer).post(self.url, {'text': 'передоплата на 4111 1111 1111 1111'}, format='json')
        self.assertEqual(response.status_code, 201)

    def test_anonymous_cannot_read(self):
        self.assertEqual(APIClient().get(self.url).status_code, 401)

    def test_stranger_cannot_read(self):
        self.assertEqual(auth_client(make_user()).get(self.url).status_code, 404)

    def test_phrases_are_not_public_but_the_phone_note_is(self):
        data = APIClient().get('/api/v1/site-settings/').json()
        self.assertEqual(
            ('suspicious_phrases' in data, 'card_request_phrases' in data, data['phone_safety_note']),
            (False, False, SiteSettings.load().phone_safety_note),
        )
