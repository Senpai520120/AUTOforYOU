"""Personal screens of the bot answer in the private chat only: in a group everybody would read them."""
from telegram_bot.tests_ads import AdsCase
from tests.factories import make_user

PUBLIC_CHATS = ('group', 'supergroup', 'channel')
PERSONAL = {
    'typed': ('/start', '/menu', '/find', '/master', '/sell', '/myads', '/prigon'),
    'pressed': ('mn:home', 'mn:account', 'mn:phone', 'mn:find', 'mn:prigon'),
}


class PrivateOnlyTests(AdsCase):
    def test_a_group_gets_nothing_personal(self):
        for chat in PUBLIC_CHATS:
            for text in PERSONAL['typed']:
                self.say(text, chat_type='private')
                with self.subTest(chat=chat, text=text):
                    self.assertTrue(self.sent, 'the command itself works')
                    self.say(text, chat_type=chat, chat_id=-100)
                    self.assertEqual(self.text(), '')
            with self.subTest(chat=chat, contact=True):
                self.push(chat_type=chat, chat_id=-100, contact={'phone_number': '380501112233', 'first_name': 'x', 'user_id': make_user().pk})
                self.assertEqual(self.text(), '')

    def test_a_button_carried_to_a_group(self):
        for data in PERSONAL['pressed']:
            self.press(data)
            with self.subTest(data=data):
                self.assertTrue(self.shown(), 'the button itself works')
            for chat in PUBLIC_CHATS:
                with self.subTest(data=data, chat=chat):
                    self.press(data, chat_type=chat, chat_id=-100)
                    self.assertEqual(self.text(), '')
