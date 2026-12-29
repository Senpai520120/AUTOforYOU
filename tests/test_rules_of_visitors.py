"""Rules a visitor, a seller or a broker would notice at once if they broke; the mutation run found them untested."""
import datetime
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from core.storage_settings import LOCAL_MEDIA, build_storage_settings
from core.throttles import InternalSsrUserRateThrottle
from core.uploads import PrivateMediaStorage, private_file_response
from landings import services as landings
from leads import commission, crm
from leads.models import LeadStatus, ReminderStatus
from leads.serializers import ReminderSerializer
from leads.services import AlreadyTaken, broker_change_status, set_partner_status
from local_listings.csv_import import _draft_limit_error
from local_listings.models import LocalListing
from local_listings.moderation_hints import _price_hints
from local_listings.phone import verified_phone
from local_listings.seller_stats import PRICE_SAMPLE_MIN, PRICE_YEAR_RANGE, _price_tip
from local_listings.validators import _public_host
from messaging.models import Conversation, Message
from messaging.safety import _passes_luhn
from messaging.serializers import MessageSerializer
from notifications.models import NotificationPreference
from notifications.preferences import KYIV, quiet_until
from payments.services import _taken_before
from pricing import services as pricing
from saved_searches.models import SavedSearch
from saved_searches.serializers import SavedSearchSerializer
from services.serializers import ClientRequestSerializer
from telegram_bot import moderation, phone_verify
from telegram_bot.handlers import router
from tests.factories import (
    make_admin_role,
    make_broker,
    make_dealer,
    make_lead,
    make_local_listing,
    make_staff,
    make_user,
)
from users.new_account import check_new_direct_dialog, is_restricted


class StorageTests(SimpleTestCase):
    def test_half_of_the_keys_does_not_switch_the_cloud_on(self):
        whole = {'S3_BUCKET_NAME': 'b', 'AWS_ACCESS_KEY_ID': 'k', 'AWS_SECRET_ACCESS_KEY': 's'}
        for missing in whole:
            with self.subTest(missing=missing):
                found = build_storage_settings({**whole, missing: ''}, '/srv')
                self.assertEqual((found['USE_S3'], found['STORAGES']['default']['BACKEND']), (False, LOCAL_MEDIA))
        self.assertTrue(build_storage_settings(whole, '/srv')['USE_S3'])

    def test_links_and_names_in_the_cloud(self):
        env = {'S3_BUCKET_NAME': 'b', 'AWS_ACCESS_KEY_ID': 'k', 'AWS_SECRET_ACCESS_KEY': 's'}
        private, public = build_storage_settings(env, '/srv'), build_storage_settings({**env, 'S3_CUSTOM_DOMAIN': 'cdn.test'}, '/srv')
        self.assertEqual((private['AWS_QUERYSTRING_AUTH'], public['AWS_QUERYSTRING_AUTH']), (True, False))
        self.assertIs(private['AWS_S3_FILE_OVERWRITE'], False)  # a second photo with the same name replaces nothing

    def test_only_a_picture_opens_in_the_browser(self):
        for name, start in (('a.jpg', 'inline;'), ('a.webp', 'inline;'), ('a.html', 'attachment;'), ('a.svg', 'attachment;')):
            with self.subTest(name=name), patch.object(PrivateMediaStorage, 'exists', return_value=True), \
                    patch.object(PrivateMediaStorage, 'open', return_value=ContentFile(b'x')):
                answer = private_file_response(SimpleNamespace(storage=PrivateMediaStorage(), name=name))
                self.assertTrue(answer['Content-Disposition'].startswith(start))


class ServerKeyTests(SimpleTestCase):
    def test_the_key_of_our_server_frees_only_guests(self):
        person = SimpleNamespace(is_authenticated=True, pk=1)
        for user, key, free in ((AnonymousUser(), True, True), (None, True, True), (person, True, False), (AnonymousUser(), False, False)):
            with self.subTest(user=user, key=key), patch('core.throttles.is_internal_ssr_request', return_value=key), \
                    patch('core.throttles.UserRateThrottle.allow_request', return_value='counted'):
                answer = InternalSsrUserRateThrottle().allow_request(SimpleNamespace(user=user), None)
                self.assertEqual(answer, True if free else 'counted')


class BrokerRightsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.other = make_broker(), make_broker()
        cls.lead = make_lead(assigned_to=cls.owner)

    def test_a_colleague_changes_nothing_unless_named_an_admin(self):
        later = timezone.now() + timedelta(days=1)
        for change in (
            lambda **kw: crm.set_reminder(self.lead, later, by=self.other, **kw),
            lambda **kw: crm.close_reminder(self.lead, ReminderStatus.DONE, by=self.other, **kw),
            lambda **kw: set_partner_status(self.lead, 'thinking', by=self.other, **kw),
            lambda **kw: broker_change_status(self.lead, LeadStatus.IN_PROGRESS, by=self.other, **kw),
            lambda **kw: crm.hand_over(self.lead, self.other.pk, by=self.other, **kw),
        ):
            with self.subTest(change=change):
                with self.assertRaises(AlreadyTaken):
                    change()
                change(is_admin=True)

    def test_a_reminder_is_due_at_its_minute(self):
        now = timezone.now()
        with patch('leads.serializers.timezone.now', return_value=now):
            for shift, due in ((-1, True), (0, True), (1, False)):
                reminder = SimpleNamespace(remind_at=now + timedelta(seconds=shift))
                self.assertIs(ReminderSerializer().get_is_due(reminder), due)

    def test_a_payment_date_typed_by_a_person_stays(self):
        day, new_day = date(2026, 5, 10), date(2026, 5, 20)
        with patch('leads.commission._due_date', side_effect=lambda terms, start: start + timedelta(days=5)):
            for typed, wanted in ((date(2026, 5, 15), date(2026, 5, 25)), (date(2026, 5, 14), None), (date(2026, 5, 16), None)):
                previous = SimpleNamespace(deal_date=day, due_date=typed, terms_snapshot={'a': 1})
                with self.subTest(typed=typed):
                    self.assertEqual(commission._resolve_due_date(typed, new_day, previous, {'a': 1}), wanted or typed)


class NewAccountTests(TestCase):
    @override_settings(NEW_ACCOUNT_DAYS=7)
    def test_who_is_never_a_newcomer(self):
        self.assertTrue(is_restricted(make_user()))
        for make in (make_staff, make_admin_role, make_broker, make_dealer):
            with self.subTest(make=make.__name__):
                self.assertFalse(is_restricted(make()))
        # Each reason is enough without the staff flag that usually comes with it.
        for name in ('is_staff', 'is_admin_role', 'is_broker', 'is_verified_dealer'):
            person = SimpleNamespace(is_staff=False, is_admin_role=False, is_broker=False, is_verified_dealer=False)
            setattr(person, name, True)
            self.assertFalse(is_restricted(person))
        with override_settings(NEW_ACCOUNT_DAYS=0):
            self.assertFalse(is_restricted(make_user()))

    def test_limit_of_direct_dialogs(self):
        for common, lower, wanted in ((5, 2, 2), (2, 5, 2), (0, 3, 3), (5, 0, 5), (0, 0, None), (5, 1, 1)):
            with self.subTest(common=common, lower=lower), \
                    override_settings(DIRECT_DIALOGS_PER_DAY=common, NEW_ACCOUNT_DIRECT_DIALOGS_PER_DAY=lower), \
                    patch('users.new_account.is_restricted', return_value=True), \
                    patch('users.new_account._refuse_if_full') as refuse:
                check_new_direct_dialog(make_user())
                self.assertEqual(refuse.call_args and refuse.call_args.args[1], wanted)


class MessageTests(TestCase):
    def test_numbers_of_real_cards(self):
        for digits, good in (('4242424242424242', True), ('5555555555554444', True), ('4000056655665556', True),
                             ('4242424242424241', False), ('4242424242424243', False), ('5555555555554445', False),
                             ('4111111111111111', True), ('4111111111111112', False)):
            with self.subTest(digits=digits):
                self.assertIs(_passes_luhn(digits), good)

    def test_whose_message_it_is(self):
        first, second, third = make_user(), make_user(), make_user()
        dialog = Conversation.objects.create(direct_key='a', initiator=first)
        message = Message.objects.create(conversation=dialog, sender=second, text='x')
        for viewer, mine in ((first, False), (second, True), (third, False)):
            context = {'conversation': dialog, 'request': SimpleNamespace(user=viewer)}
            with self.subTest(viewer=viewer.pk), patch.object(MessageSerializer, 'get_images', return_value=[]):
                self.assertIs(MessageSerializer(context=context).to_representation(message)['is_me'], mine)


class ListingRulesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = make_user()

    def test_a_phone_is_shown_only_while_verified(self):
        now, phone = timezone.now(), '+380501234567'
        for at, number, wanted in ((now, phone, phone), (None, phone, ''), (now, None, ''), (now, '', '')):
            with self.subTest(at=at, number=number):
                self.assertEqual(verified_phone(SimpleNamespace(phone_verified_at=at, verified_phone=number)), wanted)
        self.assertEqual(verified_phone(None), '')

    @override_settings(LOCAL_LISTING_MAX_DRAFTS=2)
    def test_limit_of_drafts(self):
        for drafts, full in ((1, False), (2, True), (3, True)):
            owner = make_user()
            for _ in range(drafts):
                make_local_listing(owner, status=LocalListing.Status.DRAFT)
            with self.subTest(drafts=drafts):
                self.assertIs(bool(_draft_limit_error(owner)), full)
        with override_settings(LOCAL_LISTING_MAX_DRAFTS=0):
            self.assertEqual(_draft_limit_error(owner), '')

    def test_price_hints_look_at_every_model_and_only_at_near_years(self):
        config = SimpleNamespace(price_below_percent=20, price_min_sample=3, price_year_range=2)
        for model in ('Camry', 'Corolla'):
            for _ in range(3):
                make_local_listing(make_user(), model=model, year=2020, price=Decimal(10000), currency='USD')
        cheap = [make_local_listing(self.seller, model=model, year=2020, price=Decimal(5000), currency='USD') for model in ('Camry', 'Corolla')]
        self.assertEqual({pk for pk, _ in _price_hints(cheap, config)}, {ad.pk for ad in cheap})
        config.price_min_sample = 4
        self.assertEqual(list(_price_hints(cheap, config)), [])

    def test_the_tip_about_the_price_compares_near_years(self):
        mine = make_local_listing(self.seller, year=2015, price=Decimal(9000), currency='USD')
        for _ in range(PRICE_SAMPLE_MIN):
            make_local_listing(make_user(), year=2015 + PRICE_YEAR_RANGE, price=Decimal(8000), currency='USD')
            make_local_listing(make_user(), year=2015 + PRICE_YEAR_RANGE + 1, price=Decimal(20000), currency='USD')
        self.assertIn(f'медіана {PRICE_SAMPLE_MIN} схожих', _price_tip(mine))

    def test_addresses_of_our_own_network_are_not_public(self):
        for url, host in (('https://a.site.ua/x', 'a.site.ua'), ('https://site.localhost/', ''), ('https://db.internal/', ''),
                          ('https://nas.local/', ''), ('https://127.0.0.1/', ''), ('https://127.1/', ''), ('https://localhost/', ''),
                          ('https://a.0x7f/', ''), ('https://1.site.ua/', '1.site.ua'), ('https://local.site.ua/', 'local.site.ua')):
            with self.subTest(url=url):
                self.assertEqual(_public_host(url), host)

    def test_a_search_switched_on_again_starts_from_now(self):
        old = timezone.now() - timedelta(days=9)
        for before, sent, moved in ((False, {'notify': True}, True), (True, {'notify': True}, False), (False, {'name': 'n'}, False),
                                    (True, {'name': 'n'}, False), (True, {'notify': False}, False)):
            search = SavedSearch.objects.create(user=self.seller, name='s', filters={}, notify=before, notify_since=old)
            with self.subTest(before=before, sent=sent):
                SavedSearchSerializer().update(search, dict(sent))
                search.refresh_from_db()
                self.assertIs(search.notify_since > old, moved)


class MoneyTests(SimpleTestCase):
    def test_a_table_is_demo_if_any_cell_is(self):
        def cell(demo):
            return SimpleNamespace(is_demo=demo, rates=SimpleNamespace(usd_to_uah=1, usd_to_uah_date=None), rates_updated_on=None,
                                   breakdown=SimpleNamespace(total_usd_full=1, customs_total_uah=1))
        for cells, demo in (((False, False), False), ((True, False), True), ((False, True), True)):
            with self.subTest(cells=cells), patch('pricing.services._calculate_or_none', side_effect=[cell(c) for c in cells]):
                table = pricing.build_price_table(None, {'fuel_type': 'petrol', 'auction_price_usd': 1}, [1], [1, 2], date(2026, 1, 1))
                self.assertIs(table['is_demo'], demo)

    def test_refunds_of_another_service_take_no_days(self):
        def order(kind, tariff=True):
            return SimpleNamespace(tariff=tariff, effect_snapshot={'taken_seconds': 60}, bought_terms=lambda: (kind, 1))
        with patch('payments.services.Payment.objects.filter') as found:
            found.return_value.exclude.return_value.select_related.return_value = [order('top'), order('urgent'), order('top', None)]
            payment = SimpleNamespace(local_listing_id=1, purpose='p', applied_at=None, pk=1)
            self.assertEqual(_taken_before(payment, 'top'), timedelta(seconds=60))


class NotificationTests(TestCase):
    def test_quiet_hours(self):
        user = make_user()
        row = NotificationPreference.objects.create(user=user, quiet_enabled=True)
        night, day = (datetime.time(22), datetime.time(8)), (datetime.time(13), datetime.time(15))
        for (start, end), hour, until in ((night, 22, (2, 8)), (night, 3, (1, 8)), (night, 8, None), (night, 21, None),
                                          (day, 13, (1, 15)), (day, 15, None), (day, 12, None)):
            row.quiet_start, row.quiet_end = start, end
            row.save()
            found = quiet_until(user.pk, datetime.datetime(2026, 3, 1, hour, tzinfo=KYIV))
            with self.subTest(start=start, hour=hour):
                self.assertEqual(found and (found.day, found.hour), until)


class BotTests(TestCase):
    def test_personal_screens_answer_only_in_a_private_chat(self):
        """In a group they would show the counters, the account or the phone of a person to everybody."""
        personal = {'cmd_start', 'cmd_menu', 'on_contact', 'on_link_answer'}
        seen = set()
        for handler in [*router.message.handlers, *router.callback_query.handlers]:
            if handler.callback.__name__ not in personal:
                continue
            seen.add(handler.callback.__name__)
            magic = [f.magic for f in handler.filters if f.magic is not None]
            for kind, fits in (('private', True), ('group', False), ('supergroup', False)):
                message = SimpleNamespace(chat=SimpleNamespace(type=kind), contact=True)
                event = SimpleNamespace(message=message, **vars(message))
                with self.subTest(handler=handler.callback.__name__, kind=kind):
                    self.assertIs(all(bool(m.resolve(event)) for m in magic), fits)
        self.assertEqual(seen, personal)

    def test_a_phone_is_not_verified_for_a_closed_account(self):
        now = timezone.now()
        for number, (state, wanted) in enumerate((
            ({}, phone_verify.OK), ({'is_active': False}, phone_verify.NOT_LINKED), ({'is_banned': True}, phone_verify.NOT_LINKED),
            ({'deleted_at': now}, phone_verify.NOT_LINKED), ({'deletion_scheduled_at': now}, phone_verify.NOT_LINKED),
        ), 1):
            make_user(telegram_id=number, **state)
            with self.subTest(state=state):
                self.assertEqual(phone_verify.TelegramContactVerifier().confirm(
                    telegram_id=number, contact_user_id=number, phone_number=f'+38050123456{number}'), wanted)

    def test_an_ad_that_left_the_queue_is_not_shown_again(self):
        waiting = make_local_listing(make_user(), status=LocalListing.Status.PENDING)
        active = make_local_listing(make_user())
        with patch('telegram_bot.moderation._card', return_value='card'):
            self.assertEqual(moderation.show_again(None, waiting.pk), 'card')
            self.assertNotEqual(moderation.show_again(None, active.pk), 'card')


class PageTests(SimpleTestCase):
    def test_one_unfinished_page_does_not_hide_the_next_ones(self):
        pages = [SimpleNamespace(pk=n, has_draft_marker=lambda n=n: n == 1) for n in (1, 2, 3)]
        with patch('landings.services.published_pages', return_value=pages), \
                patch('landings.services.cached_calculation', side_effect=lambda page: {'n': page.pk}):
            self.assertEqual([page.pk for page, _ in landings.published_with_calculation()], [2, 3])

    def test_a_link_only_to_a_published_master(self):
        for status, public in (('published', True), ('pending', False), ('hidden', False), ('draft', False)):
            with self.subTest(status=status):
                answer = ClientRequestSerializer().get_master_is_public(SimpleNamespace(master=SimpleNamespace(status=status)))
                self.assertIs(answer, public)
