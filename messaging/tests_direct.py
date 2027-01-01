"""9.71: direct dialogs from a public page: who can be written to, one per pair, limits and privacy."""
from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditAction, AuditLog
from deals.models import Deal, Review
from notifications.models import Notification
from reports.models import Report
from services.models import ProProfile
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_dealer,
    make_local_listing,
    make_moderator,
    make_photo,
    make_pro,
    make_staff,
    make_user,
)
from users.export import build_user_export
from users.services import anonymize_user

from .direct import NO_CONTACTS_YET, NO_PHOTOS_YET, SWITCHED_OFF, WAIT_FOR_REPLY
from .exceptions import DirectRefused, RecipientUnavailable
from .models import ContactBlock, Conversation, Message, MessageImage, MessagingPreference
from .services import get_or_create_conversation, send_message_to_conversation, start_direct_conversation

DIRECT = '/api/v1/messages/direct/'
SETTINGS = '/api/v1/messages/settings/'
UNAVAILABLE = {'detail': RecipientUnavailable.message}
OLD = timedelta(days=60)


def dialog_url(pk):
    return f'/api/v1/messages/conversations/{pk}/'


class DirectBase(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.client_user = make_user(
            'client@test.com', first_name='Олена', last_name='Кравченко', phone='+380671234567')
        self.master_user = make_user('master@test.com', first_name='Петро', last_name='Мельниченко')
        self.master = make_pro(self.master_user, display_name='Петро Електрик')

    def start(self, user=None, text='Добрий день', **target):
        target = target or {'master': self.master.pk}
        return auth_client(user or self.client_user).post(DIRECT, {**target, 'text': text}, format='json')

    def reply(self, user, pk, text='Так'):
        return auth_client(user).post(dialog_url(pk), {'text': text}, format='json')

    def detail(self, user, pk):
        return auth_client(user).get(dialog_url(pk))


class StartTests(DirectBase):
    def test_client_writes_to_a_master(self):
        response = self.start()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data['created'])
        data = self.detail(self.client_user, response.data['conversation_id']).data
        self.assertEqual(data['kind'], 'direct')
        self.assertEqual(data['subject_url'], f'/services/pro/{self.master.pk}')
        self.assertEqual(sorted(data['participants'], key=lambda p: p['is_me']), [
            {'is_me': False, 'display_name': 'Петро Електрик', 'role': 'master', 'avatar_url': None},
            {'is_me': True, 'display_name': 'Олена К.', 'role': 'user', 'avatar_url': None},
        ])
        self.assertEqual(data['messages'][0]['is_me'], True)
        self.assertNotIn('sender', data['messages'][0])
        self.assertEqual(data['block']['can_block'], True)

    def test_neither_side_sees_phone_email_or_surname(self):
        pk = self.start().data['conversation_id']
        self.reply(self.master_user, pk)
        for user in (self.client_user, self.master_user):
            body = self.detail(user, pk).content.decode()
            body += auth_client(user).get('/api/v1/messages/conversations/').content.decode()
            for private in ('@test.com', '380671234567', 'Кравченко', 'Мельниченко', '380501234567'):
                self.assertNotIn(private, body)

    def test_a_repeated_start_from_the_same_page_opens_the_same_dialog(self):
        first = self.start().data['conversation_id']
        again = self.start(text='Ще раз')
        self.assertEqual((again.status_code, again.data['conversation_id']), (200, first))
        self.assertEqual(Message.objects.filter(conversation_id=first).count(), 2)

    def test_two_pages_of_one_person_are_not_linked(self):
        make_local_listing(self.master_user)
        MessagingPreference.objects.create(user=self.master_user, direct_messages='everyone')
        by_master = self.start().data['conversation_id']
        client = auth_client(self.client_user)
        seller_page = {'seller': self.master_user.pk}
        self.assertEqual(client.get(DIRECT, seller_page).data, {'conversation_id': None})
        by_seller = self.start(**seller_page)
        self.assertEqual(by_seller.status_code, 201)
        self.assertNotEqual(by_seller.data['conversation_id'], by_master)
        self.assertEqual(client.get(DIRECT, {'master': self.master.pk}).data, {'conversation_id': by_master})
        self.assertEqual(client.get(DIRECT, seller_page).data, {'conversation_id': by_seller.data['conversation_id']})
        rows = client.get('/api/v1/messages/conversations/').data['results']
        others = {row['id']: row['other_participant'] for row in rows}
        self.assertEqual(others[by_master], {'is_me': False, 'display_name': 'Петро Електрик', 'role': 'master', 'avatar_url': None})
        self.assertEqual(others[by_seller.data['conversation_id']],
                         {'is_me': False, 'display_name': 'Петро М.', 'role': 'seller', 'avatar_url': None})
        self.assertNotIn('Мельниченко', self.detail(self.client_user, by_master).content.decode())
        self.assertNotIn('Петро М.', self.detail(self.client_user, by_master).content.decode())

    def test_answers_of_the_api_carry_no_account_id(self):
        pk = self.start().data['conversation_id']
        sent = self.reply(self.master_user, pk).data
        self.assertIs(sent['is_me'], True)
        self.assertNotIn('sender', sent)

        def keys(value):
            if isinstance(value, dict):
                if 'display_name' in value:
                    yield from value
                for item in value.values():
                    yield from keys(item)
            elif isinstance(value, list):
                for item in value:
                    yield from keys(item)

        data = self.detail(self.client_user, pk).json()
        self.assertEqual(set(keys(data)), {'is_me', 'display_name', 'role', 'avatar_url'})
        self.assertFalse([m for m in data['messages'] if 'sender' in m])

    def test_get_finds_the_dialog(self):
        client = auth_client(self.client_user)
        self.assertEqual(client.get(DIRECT, {'master': self.master.pk}).data, {'conversation_id': None})
        pk = self.start().data['conversation_id']
        self.assertEqual(client.get(DIRECT, {'master': self.master.pk}).data, {'conversation_id': pk})

    def test_master_to_master_shows_both_as_masters(self):
        other = make_pro(display_name='Автосервіс Схід')
        pk = self.start(other.user).data['conversation_id']
        data = self.detail(self.master_user, pk).data
        self.assertIn({'is_me': False, 'display_name': 'Автосервіс Схід', 'role': 'master', 'avatar_url': None}, data['participants'])
        self.assertEqual(data['subject_url'], f'/services/pro/{other.pk}')

    def test_an_unpublished_master_is_never_named_by_the_account(self):
        other = make_pro(make_user(first_name='Семен', last_name='Ткач'), display_name='Автосервіс Схід')
        pk = self.start(other.user).data['conversation_id']
        for profile in (self.master, other):
            profile.status = 'draft'
            profile.save(update_fields=['status'])
        for reader in (self.master_user, other.user):
            data = self.detail(reader, pk).data
            self.assertEqual({p['display_name'] for p in data['participants']}, {'Майстер'})
            self.assertEqual(data['subject_url'], '')

    def test_own_blocks_and_complaints_name_the_master_as_the_dialog_did(self):
        pk = self.start().data['conversation_id']
        ContactBlock.objects.create(blocker=self.client_user, blocked=self.master_user)
        auth_client(self.client_user).post(
            '/api/v1/reports/users/', {'conversation': pk, 'reason': 'spam'}, format='json')
        data = build_user_export(self.client_user)
        self.assertEqual(data['blocked_users'][0]['user'], 'Петро Електрик')
        self.assertEqual(data['reports_filed'][0]['about_user'], 'Петро Електрик')

    def test_buyer_who_is_a_master_is_not_named_so_to_a_seller(self):
        seller = make_user('seller@test.com')
        make_local_listing(seller)
        MessagingPreference.objects.create(user=seller, direct_messages='everyone')
        pk = self.start(self.master_user, seller=seller.pk).data['conversation_id']
        row = auth_client(seller).get('/api/v1/messages/conversations/').data['results'][0]
        self.assertEqual(row['other_participant'], {'is_me': False, 'display_name': 'Петро М.', 'role': 'user', 'avatar_url': None})
        self.assertEqual(row['subject_url'], '')
        mine = self.detail(self.master_user, pk).data
        self.assertEqual(mine['subject_url'], f'/sellers/{seller.pk}')

    def test_dealer_with_reviews_only_is_reachable(self):
        dealer = make_dealer('dealer@test.com')
        deal = Deal.objects.create(
            listing=make_local_listing(dealer, status='sold'), seller=dealer, buyer=self.client_user,
            status=Deal.Status.CONFIRMED)
        Review.objects.create(deal=deal, author=self.client_user, target=dealer, rating=5)
        response = self.start(seller=dealer.pk)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Conversation.objects.get().recipient_role, 'dealer')

    def test_self_is_refused(self):
        response = self.start(self.master_user)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Conversation.objects.exists())

    def test_both_or_neither_target_is_refused(self):
        self.assertEqual(self.start(master=self.master.pk, seller=1).status_code, 400)
        response = auth_client(self.client_user).post(DIRECT, {'text': 'Привіт'}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_guest_and_unverified(self):
        self.assertEqual(self.client.get(DIRECT, {'master': self.master.pk}).status_code, 401)
        self.assertEqual(self.client.post(DIRECT, {'master': self.master.pk, 'text': 'x'}).status_code, 401)
        self.assertEqual(self.client.get(SETTINGS).status_code, 401)
        self.assertEqual(self.start(make_user(verified=False)).status_code, 403)


class UnavailableTests(DirectBase):
    """One answer for every reason, so nothing about an account can be learnt by trying ids."""

    def assert_unavailable(self, **target):
        target = target or {'master': self.master.pk}
        get = auth_client(self.client_user).get(DIRECT, target)
        post = self.start(**target)
        for response in (get, post):
            self.assertEqual((response.status_code, response.data), (404, UNAVAILABLE))
        self.assertFalse(Conversation.objects.exists())

    def test_no_such_master(self):
        self.assert_unavailable(master=999999)

    def test_no_such_user(self):
        self.assert_unavailable(seller=999999)

    def test_user_without_a_public_page(self):
        self.assert_unavailable(seller=self.master_user.pk)

    def test_unpublished_master(self):
        self.master.status = 'draft'
        self.master.save(update_fields=['status'])
        self.assert_unavailable()

    def test_deletion_scheduled(self):
        self.master_user.deletion_scheduled_at = timezone.now()
        self.master_user.save(update_fields=['deletion_scheduled_at'])
        self.assert_unavailable()

    def test_blocked_by_them(self):
        ContactBlock.objects.create(blocker=self.master_user, blocked=self.client_user)
        self.assert_unavailable()

    def test_blocked_by_me(self):
        ContactBlock.objects.create(blocker=self.client_user, blocked=self.master_user)
        self.assert_unavailable()

    def test_master_who_takes_only_requests(self):
        MessagingPreference.objects.create(user=self.master_user, direct_messages='related')
        self.assert_unavailable()

    def test_private_seller_by_default(self):
        seller = make_user('seller@test.com')
        make_local_listing(seller)
        self.assert_unavailable(seller=seller.pk)


class LimitTests(DirectBase):
    def masters(self, count):
        return [make_pro(display_name=f'Майстер {n}') for n in range(count)]

    @override_settings(NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY=2)
    def test_new_account_daily_limit(self):
        one, two, three = self.masters(3)
        for master in (one, two):
            self.assertEqual(self.start(master=master.pk).status_code, 201)
        response = self.start(master=three.pk)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.data['code'], 'new_account_limit')
        self.assertEqual(Conversation.objects.count(), 2)
        self.assertEqual(self.start(master=one.pk, text='Ще').status_code, 200)

    @override_settings(DIRECT_DIALOGS_PER_DAY=2, NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY=1)
    def test_older_account_has_its_own_limit(self):
        self.client_user.created_at = timezone.now() - OLD
        self.client_user.save(update_fields=['created_at'])
        codes = [self.start(master=master.pk).status_code for master in self.masters(3)]
        self.assertEqual(codes, [201, 201, 429])

    def test_three_messages_before_an_answer(self):
        pk = self.start().data['conversation_id']
        self.assertEqual(self.detail(self.client_user, pk).data['messages_left'], 2)
        self.assertEqual(self.reply(self.client_user, pk, 'два').status_code, 201)
        self.assertEqual(self.reply(self.client_user, pk, 'три').status_code, 201)
        fourth = self.reply(self.client_user, pk, 'чотири')
        self.assertEqual((fourth.status_code, fourth.data), (403, {'detail': WAIT_FOR_REPLY.format(limit=3)}))
        self.assertEqual(self.start().status_code, 403)
        self.assertIsNone(self.detail(self.master_user, pk).data['messages_left'])
        self.assertEqual(self.reply(self.master_user, pk).status_code, 201)
        self.assertIsNone(self.detail(self.client_user, pk).data['messages_left'])
        self.assertEqual(self.reply(self.client_user, pk, 'www.example.com').status_code, 201)

    def test_no_link_in_the_first_message(self):
        response = self.start(text='Гляньте https://example.com/x')
        self.assertEqual((response.status_code, response.data), (400, {'text': [NO_CONTACTS_YET]}))
        self.assertFalse(Conversation.objects.exists())

    def test_no_link_or_photo_before_an_answer(self):
        pk = self.start().data['conversation_id']
        link = self.reply(self.client_user, pk, 't.me/somebody')
        self.assertEqual((link.status_code, link.data), (400, {'text': [NO_CONTACTS_YET]}))
        photo = auth_client(self.client_user).post(dialog_url(pk), {'images': [make_photo()]}, format='multipart')
        self.assertEqual((photo.status_code, photo.data), (400, {'images': [NO_PHOTOS_YET]}))
        self.assertEqual(Message.objects.count(), 1)

    def test_the_person_written_to_is_not_limited(self):
        pk = self.start().data['conversation_id']
        codes = [self.reply(self.master_user, pk, f'{n} www.example.com').status_code for n in range(5)]
        self.assertEqual(codes, [201] * 5)


class ExistingDialogTests(DirectBase):
    def setUp(self):
        super().setUp()
        self.pk = self.start().data['conversation_id']

    def test_foreign_dialog_is_404(self):
        stranger = make_user()
        self.assertEqual(self.detail(stranger, self.pk).status_code, 404)
        self.assertEqual(self.reply(stranger, self.pk).status_code, 404)

    def test_block_from_the_dialog_stops_it(self):
        response = auth_client(self.master_user).post(f'{dialog_url(self.pk)}block/')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.reply(self.client_user, self.pk).status_code, 403)
        self.assertEqual(self.start().status_code, 403)

    def test_complaint_about_the_other_side(self):
        response = auth_client(self.master_user).post(
            '/api/v1/reports/users/', {'conversation': self.pk, 'reason': 'spam'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(Report.objects.get().reported_user, self.client_user)

    def test_scam_warning_for_the_reader(self):
        self.reply(self.master_user, self.pk, 'Скиньте на карту 4111 1111 1111 1111')
        message = self.detail(self.client_user, self.pk).data['messages'][-1]
        self.assertIn('card', message['warnings'])

    @override_settings(DIRECT_MESSAGES_ENABLED=False)
    def test_flag_off(self):
        self.assertEqual(self.start().status_code, 404)
        self.assertEqual(auth_client(self.client_user).get(SETTINGS).status_code, 404)
        reply = self.reply(self.master_user, self.pk)
        self.assertEqual((reply.status_code, reply.data), (403, {'detail': SWITCHED_OFF}))
        self.assertEqual(self.detail(self.master_user, self.pk).status_code, 200)

    def test_anonymised_side(self):
        MessagingPreference.objects.create(user=self.master_user, direct_messages='everyone')
        anonymize_user(self.master_user)
        self.assertFalse(MessagingPreference.objects.exists())
        data = self.detail(self.client_user, self.pk).data
        self.assertIn({'is_me': False, 'display_name': 'Користувач видалений', 'role': '', 'avatar_url': None}, data['participants'])
        self.assertEqual(data['subject_url'], '')
        self.assertEqual(self.reply(self.client_user, self.pk).status_code, 400)

    def test_export(self):
        MessagingPreference.objects.create(user=self.client_user, direct_messages='related')
        data = build_user_export(self.client_user)
        self.assertEqual(data['direct_messages_choice'], 'related')
        conversation = data['conversations'][0]
        self.assertEqual(
            (conversation['subject'], conversation['with']), ('Особисте повідомлення', ['Петро Електрик']))

    def test_list_queries_do_not_grow_with_dialogs(self):
        client = auth_client(self.master_user)

        def queries():
            with self.assertNumQueries(self.list_queries):
                client.get('/api/v1/messages/conversations/')

        self.list_queries = 5
        queries()
        for _ in range(3):
            self.start(make_user(), master=self.master.pk)
        queries()


class SettingsAndPagesTests(DirectBase):
    def test_nothing_chosen_until_the_user_chooses(self):
        buyer = auth_client(self.client_user)
        self.assertEqual(buyer.get(SETTINGS).data, {'direct_messages': None})
        response = buyer.put(SETTINGS, {'direct_messages': 'everyone'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(buyer.get(SETTINGS).data, {'direct_messages': 'everyone'})
        self.assertEqual(auth_client(self.master_user).get(SETTINGS).data, {'direct_messages': None})
        self.assertEqual(buyer.put(SETTINGS, {'direct_messages': 'x'}, format='json').status_code, 400)

    def test_public_pages_say_whether_to_show_the_button(self):
        url = f'/api/v1/services/pros/{self.master.pk}/'
        self.assertIs(self.client.get(url).data['accepts_messages'], True)
        MessagingPreference.objects.create(user=self.master_user, direct_messages='related')
        self.assertIs(self.client.get(url).data['accepts_messages'], False)
        make_local_listing(self.client_user)
        seller_url = f'/api/v1/local/sellers/{self.client_user.pk}/'
        self.assertIs(self.client.get(seller_url).data['accepts_messages'], False)
        MessagingPreference.objects.create(user=self.client_user, direct_messages='everyone')
        self.assertIs(self.client.get(seller_url).data['accepts_messages'], True)
        with override_settings(DIRECT_MESSAGES_ENABLED=False):
            self.assertIs(self.client.get(seller_url).data['accepts_messages'], False)

    def assert_seller_page_closed(self, user):
        self.assertIs(self.client.get(f'/api/v1/local/sellers/{user.pk}/').data['accepts_messages'], False)
        response = self.start(seller=user.pk)
        self.assertEqual((response.status_code, response.data), (404, UNAVAILABLE))

    def test_master_who_sells_privately_is_closed_on_the_seller_page_by_default(self):
        make_local_listing(self.master_user)
        self.assert_seller_page_closed(self.master_user)
        self.assertEqual(self.start().status_code, 201)

    def test_dealer_waiting_for_deletion(self):
        dealer = make_dealer(deletion_scheduled_at=timezone.now())
        make_local_listing(dealer)
        self.assert_seller_page_closed(dealer)

    def test_seller_with_reviews_only(self):
        seller = make_user()
        MessagingPreference.objects.create(user=seller, direct_messages='everyone')
        deal = Deal.objects.create(
            listing=make_local_listing(seller, status='sold'), seller=seller, buyer=self.client_user,
            status=Deal.Status.CONFIRMED)
        Review.objects.create(deal=deal, author=self.client_user, target=seller, rating=5)
        self.assert_seller_page_closed(seller)


@override_settings(ANTISPAM_MODE='off')
class FirstMessageFilterTests(DirectBase):
    """Before an answer no address or contact passes, whatever the site's anti-spam mode is."""

    def test_refused(self):
        for text in (
            'сайт example.shop', 'bit.ly/abc', 'goo.su/x?y', 'пошта name@mail.org', 'дзвоніть 067 123 45 67',
            'пиши @vasya', 'https://10.0.0.1/pay', '192.168.10.1', 'магазин.укр', 'viber://chat', 'evil\u200b.com',
            'ｅvil．com',
        ):
            with self.subTest(text=text):
                response = self.start(text=text)
                self.assertEqual((response.status_code, response.data), (400, {'text': [NO_CONTACTS_YET]}))
        self.assertFalse(Conversation.objects.exists())

    def test_ordinary_text_passes(self):
        text = 'Я з м.Київ, вул.Шевченка. Авто 2.0 TDI, 2015 р., пробіг 180000 км, бюджет 9000 грн.'
        self.assertEqual(self.start(text=text).status_code, 201)

    def test_ordinary_rules_after_the_answer(self):
        pk = self.start().data['conversation_id']
        self.reply(self.master_user, pk)
        self.assertEqual(self.reply(self.client_user, pk, 'example.shop 067 123 45 67').status_code, 201)


class NotificationTests(DirectBase):
    def last(self, user):
        row = Notification.objects.filter(user=user).latest('pk')
        return row.title, row.text

    def test_no_text_and_no_name_before_the_answer(self):
        self.client_user.first_name = 'spam.example'
        self.client_user.save(update_fields=['first_name'])
        pk = self.start(text='Секретний текст').data['conversation_id']
        self.assertEqual(
            self.last(self.master_user), ('Нове особисте повідомлення', 'Відкрийте кабінет, щоб прочитати.'))
        self.reply(self.master_user, pk, 'Інший секрет')
        self.assertEqual(
            self.last(self.client_user),
            ('Нове повідомлення від Петро Електрик', 'Особисте повідомлення. Відкрийте кабінет, щоб прочитати.'))
        self.reply(self.client_user, pk, 'Ще секрет')
        self.assertNotIn('секрет', ' '.join(self.last(self.master_user)).lower())


class AdminTests(DirectBase):
    TEXT = 'Приватний рядок переписки'

    def setUp(self):
        super().setUp()
        self.pk = self.start(text=self.TEXT).data['conversation_id']
        self.client.force_login(make_staff(superuser=True))

    def test_direct_messages_are_not_shown(self):
        message = Message.objects.get()
        for url in (
            f'/admin/messaging/conversation/{self.pk}/change/', '/admin/messaging/message/',
            f'/admin/messaging/message/?q={self.TEXT.split()[0]}',
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, self.TEXT)
        self.assertEqual(self.client.get(f'/admin/messaging/message/{message.pk}/change/').status_code, 302)

    def test_photo_of_a_direct_dialog_is_not_served_to_staff(self):
        image = MessageImage.objects.create(
            message=Message.objects.get(), image=make_photo(), thumbnail=make_photo(seed=2))
        self.assertEqual(self.client.get(f'/api/v1/messages/photos/{image.pk}/').status_code, 404)

    def test_moderator_reads_through_a_complaint_with_an_audit_row(self):
        auth_client(self.master_user).post(
            '/api/v1/reports/users/', {'conversation': self.pk, 'reason': 'spam'}, format='json')
        self.client.force_login(make_moderator())
        report = Report.objects.get()
        response = self.client.get(reverse('admin:reports_report_dialogue', args=[report.pk]))
        self.assertContains(response, self.TEXT)
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.REPORT_DIALOGUE_VIEW).count(), 1)


@override_settings(C2C_PUBLIC_POSTING_ENABLED=False)
class PostingClosedTests(DirectBase):
    """Decision C: masters stay reachable while the C2C section or posting is closed, nothing else does."""

    def setUp(self):
        super().setUp()
        with override_settings(C2C_PUBLIC_POSTING_ENABLED=True):
            seller = make_user('seller@test.com')
            listing = make_local_listing(seller)
            MessagingPreference.objects.create(user=seller, direct_messages='everyone')
            self.ad_conv, _, _ = get_or_create_conversation(self.client_user, 'local', listing.pk, 'Про авто')
            self.seller_conv, _ = start_direct_conversation(self.client_user, 'Привіт', seller_id=seller.pk)
            send_message_to_conversation(seller, self.ad_conv, 'Відповідь про авто')
        self.seller = seller

    def test_ad_dialog_404_direct_200(self):
        response = self.start()
        self.assertEqual(response.status_code, 201, response.data)
        pk = response.data['conversation_id']
        client = auth_client(self.client_user)
        self.assertEqual(self.detail(self.client_user, pk).status_code, 200)
        self.assertEqual(self.reply(self.master_user, pk).status_code, 201)
        self.assertEqual(self.detail(self.client_user, self.ad_conv.pk).status_code, 404)
        self.assertEqual(self.reply(self.client_user, self.ad_conv.pk).status_code, 404)
        rows = client.get('/api/v1/messages/conversations/').data['results']
        self.assertEqual({row['id'] for row in rows}, {pk, self.seller_conv.pk})
        self.assertEqual(client.get('/api/v1/messages/unread-count/').data, {'unread_count': 1})
        self.assertEqual(client.get(SETTINGS).status_code, 200)
        start = client.post('/api/v1/messages/start/', {}, format='json')
        self.assertEqual(start.status_code, 404)

    def test_sellers_stay_unreachable(self):
        self.assertEqual(self.start(seller=self.seller.pk).status_code, 404)
        self.assertEqual(self.reply(self.client_user, self.seller_conv.pk).status_code, 403)

    @override_settings(C2C_ENABLED=False)
    def test_also_with_the_whole_section_off(self):
        self.assertEqual(self.start().status_code, 201)

    @override_settings(SERVICES_ENABLED=False)
    def test_closed_without_masters(self):
        self.assertEqual(auth_client(self.client_user).get('/api/v1/messages/conversations/').status_code, 404)


class InsideTheFunctionsTests(DirectBase):
    """The services refuse by themselves: a caller that skips the middleware gets nothing through."""

    @override_settings(DIRECT_MESSAGES_ENABLED=False)
    def test_no_start_with_the_flag_off(self):
        with self.assertRaises(RecipientUnavailable):
            start_direct_conversation(self.client_user, 'Привіт', master_id=self.master.pk)
        self.assertFalse(Conversation.objects.exists())

    def test_no_reply_with_the_flag_off(self):
        conv, _ = start_direct_conversation(self.client_user, 'Привіт', master_id=self.master.pk)
        with override_settings(DIRECT_MESSAGES_ENABLED=False), self.assertRaisesMessage(DirectRefused, SWITCHED_OFF):
            send_message_to_conversation(self.master_user, conv, 'Так')

    def test_the_page_is_read_again_after_the_lock(self):
        def unpublish(*ids):
            ProProfile.objects.filter(pk=self.master.pk).update(status='draft')

        with mock.patch('messaging.services.lock_users', unpublish), self.assertRaises(RecipientUnavailable):
            start_direct_conversation(self.client_user, 'Привіт', master_id=self.master.pk)
        self.assertFalse(Conversation.objects.exists())

    def test_inactive_and_deleted_accounts(self):
        for field, value in (('is_active', False), ('deleted_at', timezone.now())):
            with self.subTest(field):
                master = make_pro()
                setattr(master.user, field, value)
                master.user.save(update_fields=[field])
                response = self.start(master=master.pk)
                self.assertEqual((response.status_code, response.data), (404, UNAVAILABLE))

    @override_settings(NEW_ACCOUNT_DIALOGS_PER_DAY=1, NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY=1)
    def test_the_limits_of_ad_and_direct_dialogs_are_apart(self):
        def ad():
            listing = make_local_listing(make_user())
            return auth_client(self.client_user).post(
                '/api/v1/messages/start/', {'listing_type': 'local', 'listing_id': listing.pk, 'text': 'Авто'},
                format='json').status_code

        self.assertEqual(self.start().status_code, 201)
        self.assertEqual(ad(), 201)
        self.assertEqual(ad(), 429)
        self.assertEqual(self.start(master=make_pro().pk).status_code, 429)
