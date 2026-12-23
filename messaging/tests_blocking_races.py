"""9.14: a message or an offer that arrives while the block is being written must not get through."""
from unittest import skipUnless
from unittest.mock import patch

from django.core.cache import cache
from django.db import connection, transaction
from django.test import TransactionTestCase

from deals.models import Deal
from deals.services import propose_deal
from services.models import ServiceCategory, ServiceRequest
from tests.factories import auth_client, make_local_listing, make_pro, make_user
from tests.races import overtaken

from .exceptions import MessagingBlocked
from .models import Message
from .services import BLOCKED, get_or_create_conversation, send_message_to_conversation, set_blocked


def _before_commit():
    """Called inside the blocking transaction, after its write: the moment the other request arrives."""


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
class BlockRaceTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.seller = make_user('seller@test.com')
        self.buyer = make_user('buyer@test.com')
        self.listing = make_local_listing(self.seller)
        self.other_listing = make_local_listing(self.seller)
        self.conv, _, _ = get_or_create_conversation(self.buyer, 'local', self.listing.pk, 'Привіт')

    def during_the_block(self, blocker, action):
        def block():
            with transaction.atomic():
                set_blocked(blocker, self.conv, True)
                _before_commit()

        overtaken(f'{__name__}._before_commit', block, action)

    def test_reply(self):
        with self.assertRaisesMessage(MessagingBlocked, BLOCKED):
            self.during_the_block(self.seller, lambda: send_message_to_conversation(self.buyer, self.conv, 'Ще'))
        self.assertEqual(Message.objects.count(), 1)

    def test_start_under_another_ad(self):
        with self.assertRaisesMessage(MessagingBlocked, BLOCKED):
            self.during_the_block(
                self.seller, lambda: get_or_create_conversation(self.buyer, 'local', self.other_listing.pk, 'Ще'))
        self.assertEqual(Message.objects.count(), 1)

    def test_offer(self):
        with self.assertRaisesMessage(ValueError, BLOCKED):
            self.during_the_block(self.buyer, lambda: propose_deal(self.listing, self.seller, self.buyer.pk))
        self.assertFalse(Deal.objects.exists())

    def test_request_to_a_master(self):
        category, _ = ServiceCategory.objects.get_or_create(slug='race', defaults={'name': 'Race'})
        payload = {
            'master': make_pro(self.seller, category='race').pk, 'category': category.pk,
            'description': 'Не заводиться', 'contact_phone': '067 111 22 33', 'agreed_to_share': True,
        }
        client = auth_client(self.buyer)
        responses = []
        with patch('services.views.require_captcha'):
            self.during_the_block(
                self.seller,
                lambda: responses.append(client.post('/api/v1/services/requests/', payload, format='json')))
        self.assertEqual(responses[0].status_code, 400)
        self.assertEqual(responses[0].data['non_field_errors'], [BLOCKED])
        self.assertFalse(ServiceRequest.objects.exists())
