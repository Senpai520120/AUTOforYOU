"""Dialogues: exact limits of photos and pages, who may write, what a blocked person learns. Found untested by the mutation run."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.db import IntegrityError
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework import serializers as drf

from messaging import direct, safety, serializers, services
from messaging.models import Conversation, Message
from notifications.models import Notification
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_broker,
    make_listing,
    make_local_listing,
    make_photo,
    make_pro,
    make_user,
    make_vehicle,
)


class ContentTests(SimpleTestCase):
    def test_every_kind_of_contact(self):
        for text, found in (('Доброго дня, авто ще є?', False), ('+380501234567', True), ('пишіть на shop.top', True), ('10.0.0.1', True), ('t.me/abc', True),
                            ('ftp://x', True), ('@nickname', True)):
            with self.subTest(text=text):
                self.assertIs(safety.has_contact_or_address(text), found)

    def test_photos_of_one_message(self):
        field = next(c for c in vars(serializers).values() if hasattr(c, 'validate_images'))
        megabyte = 1024 * 1024
        with override_settings(MESSAGE_MAX_PHOTOS=2, MESSAGE_PHOTOS_MAX_TOTAL_MB=3):
            for sizes, good in (((1, 1), True), ((1, 1, 1), False), ((megabyte, 2 * megabyte), True), ((megabyte + 1, 2 * megabyte), False)):
                images = [SimpleNamespace(size=size) for size in sizes]
                with self.subTest(sizes=sizes):
                    if good:
                        self.assertEqual(field.validate_images(None, images), images)
                    else:
                        self.assertRaises(drf.ValidationError, field.validate_images, None, images)


class DialogueTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.buyer = make_user(), make_user()
        cls.ad = make_local_listing(cls.owner)
        cls.dialogue = Conversation.objects.create(initiator=cls.buyer, local_listing=cls.ad)
        cls.dialogue.participants.add(cls.owner, cls.buyer)
        cls.url = f'/api/v1/messages/conversations/{cls.dialogue.pk}/'

    def say(self, sender, text='x', **kw):
        return Message.objects.create(conversation=self.dialogue, sender=sender, text=text, **kw)

    def test_pages(self):
        for _ in range(3):
            self.say(self.owner)
        client = auth_client(self.buyer)
        for size, shown, earlier in ((2, 2, True), (3, 3, False), (4, 3, False)):
            with self.subTest(size=size), override_settings(MESSAGES_PAGE_SIZE=size):
                body = client.get(self.url).json()
                self.assertEqual((len(body['messages']), body['has_earlier']), (shown, earlier))
        for before, code in (('9' * 18, 200), ('9' * 19, 400), ('x', 400), ('-1', 400), ('٥', 400)):
            with self.subTest(before=before):
                self.assertEqual(client.get(self.url, {'before': before}).status_code, code)

    def test_unanswered_messages(self):
        self.dialogue.direct_key = 'x'
        for _ in range(2):
            self.say(self.buyer)
        for limit, left in ((0, None), (-1, None), (1, 0), (2, 0), (3, 1)):
            with self.subTest(limit=limit), override_settings(DIRECT_UNANSWERED_MESSAGES=limit):
                self.assertEqual(direct.messages_left(self.buyer, self.dialogue), left)

    def test_reading_after_a_block_stays_hidden(self):
        now = timezone.now()
        view = next(c for c in vars(serializers).values() if isinstance(c, type) and 'to_representation' in vars(c) and c.Meta.model is Message)
        for sender, shift, shown in ((self.buyer, -1, True), (self.buyer, 0, False), (self.buyer, 1, False), (self.owner, 1, True)):
            message = self.say(sender, read_at=now + timedelta(seconds=shift))
            context = {'request': SimpleNamespace(user=self.buyer), 'conversation': self.dialogue, 'hidden_reads_since': now}
            with self.subTest(shift=shift, own=sender == self.buyer):
                self.assertIs(view(context=context).to_representation(message)['read_at'] is not None, shown)

    def test_a_stranger_with_a_role_answers_only_about_imported_cars(self):
        with self.assertRaises(services.NotParticipant):
            services._counterpart_if_open(make_broker(), self.dialogue)

    def test_opened_twice_at_once(self):
        with patch.object(Conversation.objects, 'create', side_effect=IntegrityError):
            self.assertEqual(services._get_or_create(self.buyer, local_listing=self.ad), (self.dialogue, False))
            with self.assertRaises(IntegrityError):
                services._get_or_create(make_user(), local_listing=self.ad)

    def test_a_closed_section_hides_the_master(self):
        user = SimpleNamespace(pro_profile=SimpleNamespace(status='published'))
        for live, on, shown in ((True, True, True), (False, True, False), (True, False, False)):
            with self.subTest(live=live, on=on), patch('messaging.direct._is_live', return_value=live), patch('messaging.direct.module_enabled', return_value=on):
                self.assertIs(direct.published_master(user) is not None, shown)

    def test_the_recipient_changed_while_waiting(self):
        first, second = (SimpleNamespace(pk=pk) for pk in (5, 6))
        for answers in ([(first, 'x'), None], [(first, 'x'), (second, 'x')], [None]):
            with self.subTest(answers=len(answers)), patch('messaging.services.find_recipient', side_effect=answers), patch('messaging.services.lock_users'), \
                    self.assertRaises(services.RecipientUnavailable):
                services.start_direct_conversation(MagicMock(pk=9), 'x', master_id=1)


def incoming(conversation, sender):
    return Message.objects.create(conversation=conversation, sender=sender, text='Добрий день')


class UnreadCountScopeTests(CleanCacheTestCase):
    @override_settings(C2C_PUBLIC_POSTING_ENABLED=False)
    def test_with_ads_closed_only_direct_dialogs_are_counted(self):
        user, buyer = make_user(), make_user()
        direct = Conversation.objects.create(initiator=buyer, direct_key=f'{buyer.pk}:{user.pk}')
        ad = Conversation.objects.create(initiator=buyer, local_listing=make_local_listing(user))
        for conversation in (direct, ad):
            conversation.participants.set([user, buyer])
        incoming(direct, buyer)
        incoming(ad, buyer)
        incoming(ad, buyer)
        self.assertEqual(services.unread_count_for_user(user), 1)

    @override_settings(C2C_PUBLIC_POSTING_ENABLED=True)
    def test_a_broker_counts_imported_dialogs_without_being_in_them(self):
        broker, buyer = make_broker(), make_user()
        lot = make_listing(make_vehicle(), make_user())
        imported = Conversation.objects.create(initiator=buyer, imported_listing=lot)
        private = Conversation.objects.create(initiator=buyer, local_listing=make_local_listing(make_user()))
        incoming(imported, buyer)
        incoming(private, buyer)
        incoming(private, buyer)
        self.assertEqual(services.unread_count_for_user(broker), 1)


@override_settings(C2C_PUBLIC_POSTING_ENABLED=True)
class MessageRequestEdgeTests(CleanCacheTestCase):
    def test_the_notice_about_a_private_ad_names_the_car(self):
        seller, buyer = make_user(), make_user()
        services.get_or_create_conversation(buyer, 'local', make_local_listing(seller).pk, 'Привіт')
        notice = Notification.objects.get(user=seller, type='new_message')
        self.assertIn('Toyota Camry 2020', f'{notice.title} {notice.text}')

    def test_starting_a_dialog_with_bad_data_is_400(self):
        response = auth_client(make_user()).post('/api/v1/messages/start/', {}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_asking_about_a_dialog_without_a_target_is_400(self):
        self.assertEqual(auth_client(make_user()).get('/api/v1/messages/direct/').status_code, 400)

    def test_a_photo_refused_in_a_direct_dialog_is_not_processed(self):
        writer, master = make_user(), make_pro()
        conversation, *_ = services.start_direct_conversation(writer, 'Добрий день', master_id=master.pk)
        with patch('messaging.views.prepare_photo') as prepare:
            response = auth_client(writer).post(
                f'/api/v1/messages/conversations/{conversation.pk}/',
                {'text': '', 'images': [make_photo()]}, format='multipart')
        self.assertEqual(response.status_code, 400)
        prepare.assert_not_called()
