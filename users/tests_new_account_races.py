"""9.26: two requests at once must not both take the last free place of a new account's daily limit."""
from unittest import skipUnless

from django.core.cache import cache
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings

from local_listings.models import LocalListing
from local_listings.submission import submit_listing
from messaging.models import Conversation, Message
from messaging.services import get_or_create_conversation, send_message_to_conversation
from tests.factories import REQUIRED_SPECS, catalog_ids, make_local_listing, make_region_city, make_user
from tests.races import overtaken
from users.new_account import NewAccountLimit


def _before_commit():
    """Called inside the first transaction, after its write: the moment the other request arrives."""


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
@override_settings(
    NEW_ACCOUNT_DIALOGS_PER_DAY=1, NEW_ACCOUNT_SAME_TEXT_RECIPIENTS=1, NEW_ACCOUNT_ADS_PER_DAY=1,
    PHONE_VERIFICATION_REQUIRED=False,
)
class NewAccountRaceTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = make_user('new@test.com')

    def race(self, first, second):
        def held_open():
            with transaction.atomic():
                first()
                _before_commit()

        with self.assertRaises(NewAccountLimit):
            overtaken(f'{__name__}._before_commit', held_open, second)

    def test_two_new_dialogs(self):
        ads = [make_local_listing(make_user()) for _ in range(2)]
        self.race(
            lambda: get_or_create_conversation(self.user, 'local', ads[0].pk, 'Перше'),
            lambda: get_or_create_conversation(self.user, 'local', ads[1].pk, 'Друге'))
        self.assertEqual(Conversation.objects.count(), 1)

    def test_the_same_text_in_two_dialogs(self):
        dialogs = []
        for _ in range(2):
            seller = make_user()
            conversation = Conversation.objects.create(initiator=self.user, local_listing=make_local_listing(seller))
            conversation.participants.set([self.user, seller])
            dialogs.append(conversation)
        self.race(
            lambda: send_message_to_conversation(self.user, dialogs[0], 'Той самий текст'),
            lambda: send_message_to_conversation(self.user, dialogs[1], 'Той самий текст'))
        self.assertEqual(Message.objects.count(), 1)

    def test_two_ads(self):
        region, city = make_region_city()
        data = {
            **REQUIRED_SPECS, **catalog_ids(), 'year': 2020, 'mileage_km': 1000, 'fuel_type': 'petrol',
            'transmission': 'auto', 'body_type': 'sedan', 'price': '10000', 'currency': 'USD',
            'price_type': 'fixed', 'region': region.pk, 'city': city.pk, 'engine_cc': 2000,
            'agreed_to_rules': True, 'legal_confirmed': True, 'contact_phone': '+380501234567',
        }
        self.race(lambda: submit_listing(self.user, data), lambda: submit_listing(self.user, data))
        self.assertEqual(LocalListing.objects.count(), 1)
