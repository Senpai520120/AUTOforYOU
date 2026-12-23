"""ROADMAP 9.14: blocking the other participant of a dialog."""
from importlib import import_module
from unittest.mock import patch

from django.apps import apps
from django.db import IntegrityError, transaction
from django.test import override_settings
from rest_framework.throttling import ScopedRateThrottle

from deals.models import Deal, Review
from deals.services import cancel_deal, cancel_open_deals, confirm_deal, create_review, propose_deal
from local_listings.models import LocalListing
from notifications.models import Notification
from services.models import ServiceCategory, ServiceRequest
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_broker,
    make_listing,
    make_local_listing,
    make_pro,
    make_user,
    make_vehicle,
)
from users.export import build_user_export
from users.services import anonymize_user

from .models import ContactBlock, Conversation, Message
from .services import BLOCKED, BLOCKED_BY_YOU, CANNOT_BLOCK, get_or_create_conversation, lock_contact


def _url(conv, tail=''):
    return f'/api/v1/messages/conversations/{conv.pk}/{tail}'


def _start(client, listing, kind='local'):
    return client.post('/api/v1/messages/start/', {'listing_type': kind, 'listing_id': listing.pk, 'text': 'Добрий день'})


class BlockTestCase(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = make_user('seller@test.com')
        cls.buyer = make_user('buyer@test.com')
        cls.listing = make_local_listing(cls.seller)
        cls.other_listing = make_local_listing(cls.seller)
        cls.conv, _, _ = get_or_create_conversation(cls.buyer, 'local', cls.listing.pk, 'Привіт')

    def setUp(self):
        super().setUp()
        self.as_seller = auth_client(self.seller)
        self.as_buyer = auth_client(self.buyer)

    def block(self, blocker=None, blocked=None):
        ContactBlock.objects.create(blocker=blocker or self.seller, blocked=blocked or self.buyer)


class BlockEndpointTests(BlockTestCase):
    def test_block_is_one_row_and_unblock_removes_it(self):
        for _ in range(2):
            resp = self.as_seller.post(_url(self.conv, 'block/'))
            self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, {'can_block': True, 'blocked_by_me': True})
        self.assertEqual(list(ContactBlock.objects.values_list('blocker', 'blocked')), [(self.seller.pk, self.buyer.pk)])

        resp = self.as_seller.delete(_url(self.conv, 'block/'))
        self.assertEqual(resp.data, {'can_block': True, 'blocked_by_me': False})
        self.assertFalse(ContactBlock.objects.exists())

    def test_buyer_can_block_the_seller(self):
        self.assertEqual(self.as_buyer.post(_url(self.conv, 'block/')).status_code, 200)
        self.assertEqual(list(ContactBlock.objects.values_list('blocker', 'blocked')), [(self.buyer.pk, self.seller.pk)])

    def test_unblock_leaves_the_other_direction(self):
        self.block()
        self.block(self.buyer, self.seller)
        self.as_seller.delete(_url(self.conv, 'block/'))
        self.assertEqual(list(ContactBlock.objects.values_list('blocker', flat=True)), [self.buyer.pk])

    def test_anonymous_401_and_stranger_404(self):
        from rest_framework.test import APIClient

        stranger = auth_client(make_user())
        for method in ('post', 'delete'):
            self.assertEqual(getattr(APIClient(), method)(_url(self.conv, 'block/')).status_code, 401)
            self.assertEqual(getattr(stranger, method)(_url(self.conv, 'block/')).status_code, 404)
        self.assertFalse(ContactBlock.objects.exists())

    def test_dialog_tells_only_the_blocker(self):
        self.block()
        self.assertEqual(self.as_seller.get(_url(self.conv)).data['block'], {'can_block': True, 'blocked_by_me': True})
        self.assertEqual(self.as_buyer.get(_url(self.conv)).data['block'], {'can_block': True, 'blocked_by_me': False})

    def test_database_refuses_a_duplicate_and_a_self_block(self):
        self.block()
        for blocked in (self.buyer, self.seller):
            with self.assertRaises(IntegrityError), transaction.atomic():
                self.block(self.seller, blocked)


class BlockedSendingTests(BlockTestCase):
    def assert_refused(self, send, detail):
        before = (Message.objects.count(), Conversation.objects.count(), Notification.objects.count())
        with patch('integrations.tasks.send_notification.delay') as telegram, \
                self.captureOnCommitCallbacks(execute=True):
            resp = send()
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data['detail'], detail)
        self.assertEqual(
            (Message.objects.count(), Conversation.objects.count(), Notification.objects.count()), before)
        telegram.assert_not_called()

    def test_blocked_cannot_reply_in_the_old_dialog(self):
        self.block()
        self.assert_refused(lambda: self.as_buyer.post(_url(self.conv), {'text': 'Ще раз'}), BLOCKED)

    def test_blocked_cannot_reach_the_old_dialog_through_start(self):
        self.block()
        self.assert_refused(lambda: _start(self.as_buyer, self.listing), BLOCKED)

    def test_blocked_cannot_start_under_another_ad(self):
        self.block()
        self.assert_refused(lambda: _start(self.as_buyer, self.other_listing), BLOCKED)

    def test_blocked_seller_cannot_reply_nor_write_about_the_blockers_ad(self):
        self.block(self.buyer, self.seller)
        self.assert_refused(lambda: self.as_seller.post(_url(self.conv), {'text': 'Відповідь'}), BLOCKED)
        buyers_ad = make_local_listing(self.buyer)
        self.assert_refused(lambda: _start(self.as_seller, buyers_ad), BLOCKED)

    def test_blocker_has_to_unblock_before_writing(self):
        self.block()
        self.assert_refused(lambda: self.as_seller.post(_url(self.conv), {'text': 'Відповідь'}), BLOCKED_BY_YOU)
        self.as_seller.delete(_url(self.conv, 'block/'))
        self.assertEqual(self.as_buyer.post(_url(self.conv), {'text': 'Дякую'}).status_code, 201)

    def test_history_stays_for_both(self):
        self.block()
        for client in (self.as_seller, self.as_buyer):
            self.assertEqual([m['text'] for m in client.get(_url(self.conv)).data['messages']], ['Привіт'])


class CompanyChannelTests(BlockTestCase):
    """Dialogs about imported lots are the company's service channel: a personal block does not reach them."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.broker = make_broker('first@test.com')
        cls.colleague = make_broker('second@test.com')
        cls.lot = make_listing(make_vehicle(), cls.broker)
        cls.lot_conv, _, _ = get_or_create_conversation(cls.buyer, 'imported', cls.lot.pk, 'Привіт')

    def assert_unblockable(self):
        for client in (self.as_buyer, auth_client(self.broker)):
            resp = client.post(_url(self.lot_conv, 'block/'))
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.data['detail'], CANNOT_BLOCK)
            self.assertEqual(client.get(_url(self.lot_conv)).data['block'], {'can_block': False, 'blocked_by_me': False})
        self.assertFalse(ContactBlock.objects.exists())

    def test_nobody_to_block(self):
        self.assert_unblockable()

    def test_nobody_to_block_after_the_lot_is_deleted(self):
        self.lot.delete()
        self.assert_unblockable()

    def test_private_dialog_stays_blockable_after_the_ad_is_deleted(self):
        LocalListing.objects.get(pk=self.listing.pk).delete()
        resp = self.as_seller.post(_url(self.conv, 'block/'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(list(ContactBlock.objects.values_list('blocked', flat=True)), [self.buyer.pk])

    def test_backfill_marks_only_dialogs_that_still_have_their_ad(self):
        Conversation.objects.update(is_private=False)
        import_module('messaging.migrations.0004_backfill_is_private').mark_private_dialogs(apps, None)
        self.assertEqual(
            list(Conversation.objects.filter(is_private=True).values_list('pk', flat=True)), [self.conv.pk])

    def test_broker_still_writes_to_a_buyer_who_blocked_them(self):
        self.block(self.buyer, self.broker)
        resp = auth_client(self.broker).post(_url(self.lot_conv), {'text': 'Відповідь'})
        self.assertEqual(resp.status_code, 201)

    def test_a_block_does_not_mute_the_company_channel(self):
        self.block(self.broker, self.buyer)
        Notification.objects.all().delete()
        self.assertEqual(self.as_buyer.post(_url(self.lot_conv), {'text': 'Ще питання'}).status_code, 201)
        self.assertEqual(
            set(Notification.objects.values_list('user', flat=True)), {self.broker.pk, self.colleague.pk})


class BlockedDealTests(BlockTestCase):
    def test_no_new_offer_in_either_direction(self):
        for blocker, blocked, text in (
            (self.buyer, self.seller, BLOCKED), (self.seller, self.buyer, BLOCKED_BY_YOU),
        ):
            ContactBlock.objects.all().delete()
            self.block(blocker, blocked)
            resp = self.as_seller.post('/api/v1/deals/', {'listing_id': self.listing.pk, 'buyer_id': self.buyer.pk})
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.data['detail'], text)
        self.assertFalse(Deal.objects.exists())

    def offered(self):
        deal = propose_deal(self.listing, self.seller, self.buyer.pk)
        Notification.objects.all().delete()
        return deal

    def assert_told(self, recipient, ntype):
        self.assertEqual(list(Notification.objects.filter(user=recipient).values_list('type', flat=True)), [ntype])

    def test_an_earlier_offer_can_still_be_confirmed(self):
        deal = self.offered()
        self.block()
        resp = self.as_buyer.post(f'/api/v1/deals/{deal.pk}/confirm/')
        self.assertEqual(resp.status_code, 200)
        self.assert_told(self.seller, 'deal_confirmed')

    def test_an_earlier_offer_can_still_be_declined_and_the_seller_hears_it(self):
        deal = self.offered()
        self.block()
        cancel_deal(deal, self.buyer)
        self.assert_told(self.seller, 'deal_cancelled')

    def test_sale_to_someone_else_is_still_told(self):
        self.offered()
        self.block(self.buyer, self.seller)
        cancel_open_deals(self.listing, 'sold_elsewhere')
        self.assert_told(self.buyer, 'deal_cancelled')

    def test_review_of_an_earlier_deal_is_still_told(self):
        deal = confirm_deal(self.offered(), self.buyer)
        Notification.objects.all().delete()
        self.block()
        create_review(deal, self.buyer, 1)
        self.assert_told(self.seller, 'review_received')
        self.assertTrue(Review.objects.exists())


class BlockedServiceRequestTests(CleanCacheTestCase):
    def test_no_request_to_a_master_who_blocked_the_client(self):
        master = make_pro()
        client_user = make_user()
        ContactBlock.objects.create(blocker=master.user, blocked=client_user)
        payload = {
            'master': master.pk, 'category': ServiceCategory.objects.get(slug='avtoelektryk').pk,
            'description': 'Не заводиться', 'contact_phone': '067 111 22 33', 'agreed_to_share': True,
        }
        with patch('services.views.require_captcha'):
            resp = auth_client(client_user).post('/api/v1/services/requests/', payload, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['non_field_errors'], [BLOCKED])
        self.assertFalse(ServiceRequest.objects.exists())
        self.assertFalse(Notification.objects.exists())


class ReadMarkTests(BlockTestCase):
    def setUp(self):
        super().setUp()
        self.message = Message.objects.get()

    def read_at_seen_by_buyer(self):
        return self.as_buyer.get(_url(self.conv)).data['messages'][0]['read_at']

    def test_a_read_after_the_block_is_not_told_to_the_blocked(self):
        self.block()
        self.as_seller.get(_url(self.conv))
        self.assertIsNone(self.read_at_seen_by_buyer())
        self.assertIsNone(build_user_export(self.buyer)['conversations'][0]['messages'][0]['read_at'])
        self.assertIsNotNone(self.as_seller.get(_url(self.conv)).data['messages'][0]['read_at'])

    def test_a_read_before_the_block_stays(self):
        self.as_seller.get(_url(self.conv))
        self.block()
        self.assertIsNotNone(self.read_at_seen_by_buyer())
        self.assertIsNotNone(build_user_export(self.buyer)['conversations'][0]['messages'][0]['read_at'])

    def test_the_blocked_still_sees_own_read_marks_on_incoming_messages(self):
        Message.objects.create(conversation=self.conv, sender=self.seller, text='Так')
        self.block()
        self.as_buyer.get(_url(self.conv))
        self.assertIsNotNone(self.as_buyer.get(_url(self.conv)).data['messages'][1]['read_at'])

    def test_the_blocker_still_sees_reads_of_own_messages(self):
        Message.objects.create(conversation=self.conv, sender=self.seller, text='Так')
        self.block()
        self.as_buyer.get(_url(self.conv))
        self.assertIsNotNone(self.as_seller.get(_url(self.conv)).data['messages'][1]['read_at'])


@override_settings(NEW_ACCOUNT_DAYS=0)  # 9.26: a new sender locks own row too (users/tests_new_account.py)
class BlockLockTests(BlockTestCase):
    """What gets locked. That the lock really serialises is tested on PostgreSQL in tests_blocking_races."""

    def locked_by(self, action):
        with patch('messaging.services.lock_contact', wraps=lock_contact) as lock:
            action()
        return [call.args[0] for call in lock.call_args_list]

    def test_each_new_contact_locks_the_would_be_blocker(self):
        for action, user in (
            (lambda: self.as_buyer.post(_url(self.conv), {'text': 'Ще'}), self.seller),
            (lambda: _start(self.as_buyer, self.other_listing), self.seller),
            (lambda: propose_deal(self.listing, self.seller, self.buyer.pk), self.buyer),
            (lambda: self.as_buyer.post(_url(self.conv, 'block/')), self.buyer),
        ):
            self.assertEqual(self.locked_by(action), [user.pk])


class BlockPersonalDataTests(BlockTestCase):
    def test_export_holds_own_blocks_only(self):
        self.block()
        self.assertEqual(len(build_user_export(self.seller)['blocked_users']), 1)
        self.assertEqual(build_user_export(self.buyer)['blocked_users'], [])

    def test_anonymisation_removes_blocks_in_both_directions(self):
        third = make_user()
        self.block()
        self.block(third, self.seller)
        self.block(third, self.buyer)
        anonymize_user(self.seller)
        self.assertEqual(list(ContactBlock.objects.values_list('blocker', 'blocked')), [(third.pk, self.buyer.pk)])


class BlockThrottleTests(BlockTestCase):
    def test_block_and_unblock_have_their_own_limit(self):
        with patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'blocks': '1/hour'}):
            self.assertEqual(self.as_seller.post(_url(self.conv, 'block/')).status_code, 200)
            self.assertEqual(self.as_seller.delete(_url(self.conv, 'block/')).status_code, 429)
            self.assertEqual(self.as_buyer.post(_url(self.conv), {'text': 'Ще'}).status_code, 403)
