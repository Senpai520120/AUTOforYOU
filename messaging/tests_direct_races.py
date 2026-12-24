"""9.71: two requests at once must not make a second dialog for a pair or pass the limit of messages."""
from unittest import skipUnless

from django.core.cache import cache
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings

from services.models import ServiceCategory
from tests.factories import make_pro, make_user
from tests.races import overtaken
from users.new_account import NewAccountLimit

from .exceptions import DirectRefused
from .models import Conversation, Message
from .services import send_message_to_conversation, start_direct_conversation


def _before_commit():
    """Called inside the first transaction, after its writes: the moment the other request arrives."""


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
class DirectRaceTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        # It comes from a data migration, and the flush of another transactional test may have removed it.
        ServiceCategory.objects.get_or_create(slug='avtoelektryk', defaults={'name': 'Автоелектрик'})
        self.writer = make_user('writer@test.com')
        self.master = make_pro(make_user('one@test.com'))
        self.second = make_pro(make_user('two@test.com'))

    def race(self, first_action, second_action):
        def held():
            with transaction.atomic():
                first_action()
                _before_commit()

        return overtaken(f'{__name__}._before_commit', held, second_action)

    def start(self, master):
        return start_direct_conversation(self.writer, 'Привіт', master_id=master.pk)

    def test_two_first_messages_to_one_page_at_once(self):
        self.race(lambda: self.start(self.master), lambda: self.start(self.master))
        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 2)

    @override_settings(NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY=1)
    def test_daily_limit(self):
        with self.assertRaises(NewAccountLimit):
            self.race(lambda: self.start(self.master), lambda: self.start(self.second))
        self.assertEqual(Conversation.objects.count(), 1)

    def test_limit_of_messages_before_an_answer(self):
        conv, _ = self.start(self.master)
        send_message_to_conversation(self.writer, conv, 'два')
        with self.assertRaises(DirectRefused):
            self.race(
                lambda: send_message_to_conversation(self.writer, conv, 'три'),
                lambda: send_message_to_conversation(self.writer, conv, 'чотири'))
        self.assertEqual(Message.objects.count(), 3)
