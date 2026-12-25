"""The menu, the car search and the master's menu, by real updates through the webhook. No network."""
from datetime import timedelta
from unittest import mock

from aiogram.exceptions import TelegramBadRequest
from django.core.cache import cache
from django.db import connection
from django.test import SimpleTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from leads.models import LeadStatus
from local_listings.models import LocalListing
from notifications.services import notify
from saved_searches.models import SavedSearch
from services.models import ProProfile, RequestOffer, RequestStatus, ServiceCategory, ServiceRequest
from site_settings.models import SiteSettings
from telegram_bot import car_search
from telegram_bot.models import BotText, unlink_telegram
from telegram_bot.prigon_state import OFFER, PRIGON, SEARCH, locked_request, pending_kind
from telegram_bot.tests import TG_USER_ID
from telegram_bot.tests_ads import AdsCase, rates
from tests.factories import (
    make_broker,
    make_lead,
    make_local_listing,
    make_offer,
    make_open_request,
    make_pro,
    make_user,
)

Status = LocalListing.Status


class MenuCase(AdsCase):
    def urls(self) -> list[str]:
        return [b.url for row in self.shown()[-1].reply_markup.inline_keyboard for b in row if b.url]

    def labels(self) -> list[str]:
        return [b.text for row in self.shown()[-1].reply_markup.inline_keyboard for b in row]


class HomeTest(MenuCase):
    def test_user_menu(self):
        self.say('/start')
        self.assertEqual(self.buttons(), [
            'mn:prigon', 'mn:find', 'mn:fresh', 'ad:new::', 'my:list:0:', 'ss:list:0', 'mn:requests', 'mn:account',
            'mn:contacts'])

    def test_every_button_of_the_menu_answers(self):
        self.say('/start')
        for data in self.buttons():
            with self.subTest(data):
                self.say('/start')
                self.assertTrue(self.press(data))

    def test_guest_sees_the_channel_and_how_to_link(self):
        unlink_telegram(self.user.pk)
        site = SiteSettings.load()
        site.telegram_channel_url = 'https://t.me/autoforyou'
        site.save()
        self.assertIn("Прив'яжіть акаунт", self.say('/start'))
        self.assertNotIn('mn:account', self.buttons())
        self.assertEqual(self.urls(), ['https://t.me/autoforyou', 'https://site.test/me/telegram'])

    def test_personal_sections_need_a_link(self):
        unlink_telegram(self.user.pk)
        make_lead(user=self.user)
        for data in ('mn:requests', 'mn:account', 'ms:list:1'):
            with self.subTest(data):
                self.assertIn("прив'яжіть Telegram", self.press(data))

    @override_settings(C2C_ENABLED=False, LOTS_ENABLED=False)
    def test_closed_sections_are_not_offered(self):
        self.say('/start')
        self.assertEqual(self.buttons(), ['mn:prigon', 'mn:requests', 'mn:account', 'mn:contacts'])

    def test_start_leaves_the_menu_button_under_the_input(self):
        self.say('/start')
        welcome, menu = self.shown()
        keyboard = welcome.reply_markup
        self.assertEqual((keyboard.keyboard[0][0].text, keyboard.is_persistent), ('🏠 Меню', True))
        self.assertIn('Оберіть дію', menu.text)

    def test_menu_button_leaves_any_question(self):
        ad = make_local_listing(self.user)
        for step in (f'my:price:{ad.pk}:', 'mn:prigon', 'mn:find'):
            with self.subTest(step):
                self.press(step)
                self.assertIn('Оберіть дію', self.say('🏠 Меню'))
                self.assertIsNone(self.state().get('edit'))
                self.assertIsNone(cache.get(f'tg:prigon:{TG_USER_ID}'))

    def test_menu_button_works_inside_the_form_and_after_a_rename(self):
        self.say('/sell')
        BotText.objects.get(key='btn_menu').delete()
        BotText(key='btn_menu', text='Головна').save()
        for text in ('Головна', '🏠 Меню'):
            self.assertIn('Оберіть дію', self.say(text))
        self.assertEqual(self.state()['draft']['data'], {})

    def test_groups_get_no_menu(self):
        for text in ('/start', 'BMW', '/невідома'):
            self.assertEqual(self.say(text, chat_type='group', chat_id=-5), '')
        make_local_listing(self.user)
        self.assertIn('Toyota', self.say('/latest', chat_type='group', chat_id=-5))
        self.assertEqual(self.buttons(), [])

    def test_menu_abandons_a_price_question_and_keeps_the_draft(self):
        ad = make_local_listing(self.user)
        self.say('/sell')
        self.press(f'my:price:{ad.pk}:')
        self.press('mn:home')
        self.say('1')
        ad.refresh_from_db()
        self.assertEqual((str(ad.price), ad.status), ('500000.00', Status.ACTIVE))
        self.assertIn('draft', self.state())

    def test_another_section_abandons_a_price_question(self):
        ad = make_local_listing(self.user)
        make_pro(self.user, region=self.region, city=self.city)
        request = make_open_request(city=self.city)
        for steps in ((f'ms:offer:{request.pk}', 'ms:feed:1'), ('/find',), ('sr:page:1',)):
            with self.subTest(steps):
                self.press(f'my:price:{ad.pk}:')
                for step in steps:
                    self.say(step) if step.startswith('/') else self.press(step)
                cache.delete(f'tg:prigon:{TG_USER_ID}')  # the other dialogue has expired
                self.say('1200')
                ad.refresh_from_db()
                self.assertEqual((str(ad.price), ad.status), ('500000.00', Status.ACTIVE))

    def test_link_with_an_unknown_payload_in_a_group_has_no_dead_buttons(self):
        self.push(text='/start foo', entities=[{'type': 'bot_command', 'offset': 0, 'length': 6}],
                  chat_type='group', chat_id=-5)
        self.assertEqual(self.buttons(), [])

    def test_menu_abandons_an_import_request(self):
        self.press('mn:prigon')
        self.press('mn:home')
        self.assertIn('нічого не знайдено', self.say('Audi'))

    def test_broker_sees_how_many_leads_are_new(self):
        unlink_telegram(self.user.pk)
        broker = make_broker()
        broker.telegram_id = TG_USER_ID  # an appointment unlinks the chat, so it is linked after it
        broker.save()
        make_lead(name='Таємний Клієнт', public_id='LEAD01')
        make_lead(status=LeadStatus.SPAM, public_id='LEAD02')
        text = self.say('/start')
        self.assertIn('Нові заявки на пригін: 1', self.labels())
        self.assertNotIn('Таємний', text)

    def test_ordinary_user_has_no_broker_button(self):
        self.say('/start')
        self.assertNotIn('Нові заявки', ' '.join(self.labels()))


class AnyMessageTest(MenuCase):
    def test_everything_a_person_sends_is_answered(self):
        file = {'file_id': 'f', 'file_unique_id': 'f', 'duration': 1}
        for body in ({'voice': file}, {'location': {'latitude': 1, 'longitude': 1}},
                     {'sticker': {'file_id': 'f', 'file_unique_id': 'f', 'type': 'regular', 'width': 1, 'height': 1,
                                  'is_animated': False, 'is_video': False}}):
            with self.subTest(body):
                self.assertIn('Не зрозумів', self.push(**body))
                self.assertEqual(self.buttons(), ['mn:home'])
        self.assertIn('Не зрозумів', self.say('/nosuch'))
        self.assertIn('Не зрозумів', self.say('/'))

    def test_service_message_is_not_answered(self):
        self.assertEqual(self.push(message_auto_delete_timer_changed={'message_auto_delete_time': 60}), '')

    def test_album_gets_one_answer(self):
        video = {'file_id': 'v', 'file_unique_id': 'v', 'width': 9, 'height': 9, 'duration': 1}
        self.assertIn('Не зрозумів', self.push(video=video, media_group_id='7'))
        self.assertEqual(self.push(video=video, media_group_id='7'), '')

    def test_old_and_forged_buttons(self):
        for data in ('nosuch', 'mn:nosuch', 'ms:nosuch:1', 'sr:page:2', 'of:send:1'):
            with self.subTest(data):
                self.press(data)
                self.assertTrue(self.alert() or self.text())

    def test_voice_inside_the_form_asks_for_text(self):
        self.say('/sell')
        self.assertIn('відповідь текстом', self.push(voice={'file_id': 'f', 'file_unique_id': 'f', 'duration': 1}))


class AccountTest(MenuCase):
    def test_only_own_requests_with_the_public_status(self):
        make_lead(user=self.user, public_id='MINE01', status=LeadStatus.SPAM)
        make_lead(user=make_user(), public_id='THEIR1')
        text = self.press('mn:requests')
        self.assertIn('MINE01', text)
        self.assertNotIn('THEIR1', text)
        self.assertNotIn(LeadStatus.SPAM.label, text)

    def test_phone_can_be_confirmed_from_the_account(self):
        self.assertIn('не підтверджено', self.press('mn:account'))
        self.press('mn:phone')
        self.assertTrue(self.shown()[-1].reply_markup.keyboard[0][0].request_contact)

    def test_unlink_asks_first(self):
        self.press('mn:unlink')
        self.user.refresh_from_db()
        self.assertEqual(self.user.telegram_id, TG_USER_ID)
        self.assertEqual(self.buttons(), ['mn:unlink_yes', 'mn:account'])
        self.press('mn:unlink_yes')
        self.user.refresh_from_db()
        self.assertIsNone(self.user.telegram_id)

    def test_contacts_are_escaped(self):
        site = SiteSettings.load()
        site.manager_contact = '<b>Олег'
        site.save()
        self.assertIn('&lt;b&gt;Олег', self.press('mn:contacts'))

    def test_notice_has_a_button_to_its_page(self):
        for site, buttons in (('https://site.test', 'https://site.test/me/messages'), ('http://localhost', None)):
            with self.subTest(site), self.settings(SITE_URL=site), \
                    mock.patch('integrations.tasks.send_notification.delay') as send, \
                    self.captureOnCommitCallbacks(execute=True):
                notify(self.user.pk, 'message', {}, link='/me/messages')
            sent = send.call_args.kwargs.get('buttons')
            self.assertEqual(sent and sent[0]['url'], buttons)


class ParseQueryTest(SimpleTestCase):
    def test_bounds(self):
        for text, expected in (
            ('BMW X5', {'search': 'BMW X5'}),
            ('Skoda Octavia від 2016 до 15 000 $',
             {'search': 'Skoda Octavia', 'year_min': '2016', 'price_max': '15000', 'price_currency': 'USD'}),
            ('Toyota до 600000 грн', {'search': 'Toyota', 'price_max': '600000', 'price_currency': 'UAH'}),
            ('до 2010 року', {'year_max': '2010'}),
            ('до 2000$', {'price_max': '2000', 'price_currency': 'USD'}),
            ('Audi від 5000 до 9000 євро',
             {'search': 'Audi', 'price_min': '5000', 'price_max': '9000', 'price_currency': 'EUR'}),
            ('Mazda 3', {'search': 'Mazda 3'}),
            ('BMW до 15 тис', {'search': 'BMW', 'price_max': '15000', 'price_currency': 'USD'}),
            ('BMW від 10к до 600 тисяч грн',
             {'search': 'BMW', 'price_min': '10000', 'price_max': '600000', 'price_currency': 'UAH'}),
            ('Kia до 100000 км', {'search': 'Kia', 'mileage_max': '100000'}),
            ('Kia до 100 тис. км до 12000', {'search': 'Kia', 'mileage_max': '100000', 'price_max': '12000',
                                             'price_currency': 'USD'}),
            ('Kia від 5000 км', {'search': 'Kia'}),
            ('до 15 кросовер', {'search': 'кросовер', 'price_max': '15', 'price_currency': 'USD'}),
        ):
            with self.subTest(text):
                self.assertEqual(car_search.parse_query(text), expected)


class SearchTest(MenuCase):
    def setUp(self):
        super().setUp()
        self.seller = make_user()

    def test_only_published_ads_and_pages(self):
        ads = [make_local_listing(self.seller, city=self.city, region=self.region) for _ in range(6)]
        make_local_listing(self.seller, status=Status.PENDING, model='Hidden')
        self.press('mn:find')
        text = self.say('Toyota')
        self.assertIn('Знайдено: 6', text)
        self.assertNotIn('Hidden', text)
        self.assertEqual(self.urls()[0], f'https://site.test/local/{ads[-1].pk}')
        self.assertIn('sr:page:2', self.buttons())
        self.press('sr:page:2')
        self.assertEqual(self.urls(), [f'https://site.test/local/{ads[0].pk}'])
        self.assertIn('sr:page:1', self.buttons())

    def test_search_without_a_match_asks_for_the_count(self):  # 9.79: EXISTS leaves the text indexes of PostgreSQL
        with CaptureQueriesContext(connection) as queries:
            self.say('Тойёта')
        searches = [q['sql'] for q in queries if 'locallisting' in q['sql'] and 'description' in q['sql']]
        self.assertTrue(searches)
        self.assertEqual([sql for sql in searches if sql.startswith('SELECT 1 AS')], [])

    def test_filters_are_applied(self):
        make_local_listing(self.seller, year=2015)
        make_local_listing(self.seller, year=2021)
        self.assertIn('Знайдено: 1', self.say('Toyota від 2020'))

    def test_photo_of_an_ad_ends_the_other_question(self):
        for kind in (SEARCH, PRIGON, OFFER):
            with self.subTest(kind):
                with locked_request(TG_USER_ID, kind) as pending:
                    pending.data = {}
                self.photo()
                self.assertIsNone(pending_kind(TG_USER_ID))

    def test_photo_that_opens_no_form_keeps_the_question(self):
        unlink_telegram(self.user.pk)
        with locked_request(TG_USER_ID, SEARCH) as pending:
            pending.data = {}
        self.photo()
        self.assertEqual(pending_kind(TG_USER_ID), SEARCH)

    def test_search_wins_over_an_open_form(self):
        self.say('/sell')
        self.press('mn:find')
        self.assertIn('«Skoda» нічого', self.say('Skoda'))
        self.assertEqual(self.state()['draft']['field'], 'make_id')

    def test_query_is_escaped(self):
        self.assertIn('&lt;b&gt;', self.say('<b>'))

    def test_impossible_bound_is_nothing_found(self):
        self.assertIn('нічого не знайдено', self.say('BMW до ' + '9' * 40 + ' $'))

    def test_too_many_searches(self):
        with mock.patch.object(car_search, 'SEARCHES_PER_MINUTE', 1):
            self.say('Audi')
            self.assertIn('Забагато', self.say('Audi'))

    def test_save_once(self):
        self.say('Toyota до 20000 $')
        for _ in range(2):
            self.assertIn('збережено', self.press('sr:save:1'))
        search = SavedSearch.objects.get()
        self.assertEqual((search.user, search.kind), (self.user, 'local'))
        self.assertEqual(search.filters, {'search': 'Toyota', 'price_max': '20000.00', 'price_currency': 'USD'})

    def test_saved_search_writes_soon(self):
        self.say('Toyota')
        self.assertIn('протягом 10 хв', self.press('sr:save:1'))
        search = SavedSearch.objects.get()
        self.assertEqual(search.effective_frequency, 'instant')
        SavedSearch.objects.update(notify=False, frequency='daily')
        self.press('sr:save:1')
        search.refresh_from_db()
        self.assertEqual((search.notify, search.frequency), (True, 'instant'))

    def test_example_copied_with_its_bullet(self):
        self.say('• Skoda Octavia')
        self.press('sr:save:1')
        search = SavedSearch.objects.get()
        self.assertEqual((search.name, search.filters), ('Skoda Octavia', {'search': 'Skoda Octavia'}))

    def test_save_needs_an_account(self):
        unlink_telegram(self.user.pk)
        self.say('Toyota')
        self.assertIn("прив'яжіть", self.press('sr:save:1'))
        self.assertFalse(SavedSearch.objects.exists())

    @override_settings(SAVED_SEARCH_MAX_PER_USER=0)
    def test_limit_of_the_site_applies(self):
        self.say('Toyota')
        self.assertIn('не більше 0', self.press('sr:save:1'))

    @override_settings(C2C_PUBLIC_POSTING_ENABLED=False, LOTS_ENABLED=False)
    def test_saved_searches_closed_after_the_button_was_shown(self):
        self.say('Toyota')
        self.assertNotIn('sr:save:1', self.buttons())
        self.press('sr:save:1')
        self.assertIn('недоступні', self.alert())

    def test_rate_of_saving(self):
        self.say('Toyota')
        with rates(user='0/day'):
            self.assertIn('Забагато', self.press('sr:save:1'))
        self.assertFalse(SavedSearch.objects.exists())

    def test_closed_section_stops_an_open_search(self):
        make_local_listing(self.seller)
        self.say('Toyota')
        with self.settings(C2C_ENABLED=False):
            self.press('sr:page:1')
            self.assertEqual(self.text(), '')
            self.assertNotIn('Camry', self.say('Toyota'))


class RenewTest(MenuCase):
    def test_renew(self):
        soon = timezone.now() + timedelta(hours=5)
        ad = make_local_listing(self.user, expires_at=soon, moderated_at=timezone.now())
        self.press(f'my:open:{ad.pk}:')
        self.assertIn(f'my:renew:{ad.pk}:', self.buttons())
        self.assertIn(f'https://site.test/local/{ad.pk}/edit', self.urls())
        self.assertIn('продовжено', self.press(f'my:renew:{ad.pk}:'))
        ad.refresh_from_db()
        self.assertGreater(ad.expires_at, soon + timedelta(days=1))
        self.assertNotIn(f'my:renew:{ad.pk}:', self.buttons())

    def test_foreign_ad_is_not_renewed(self):
        soon = timezone.now() + timedelta(hours=5)
        ad = make_local_listing(make_user(), expires_at=soon)
        self.press(f'my:renew:{ad.pk}:')
        ad.refresh_from_db()
        self.assertEqual(ad.expires_at, soon)

    def test_too_early_is_refused_with_a_reason(self):
        late = timezone.now() + timedelta(days=25)
        ad = make_local_listing(self.user, expires_at=late)
        self.assertNotIn('продовжено', self.press(f'my:renew:{ad.pk}:'))
        ad.refresh_from_db()
        self.assertEqual(ad.expires_at, late)


class MasterCase(MenuCase):
    PHONE = '+380671112233'

    def setUp(self):
        super().setUp()
        self.profile = make_pro(self.user, region=self.region, city=self.city)
        self.job = self.make_job(self.profile)

    def make_job(self, master, **kw):
        return ServiceRequest.objects.create(
            author=make_user(), master=master, category=ServiceCategory.objects.get(slug='avtoelektryk'),
            description='Не <b>світить</b>', contact_phone=self.PHONE, consent_at=timezone.now(), **kw)

    def job_status(self):
        self.job.refresh_from_db()
        return self.job.status


class MasterRequestsTest(MasterCase):
    def test_master_opens_on_the_own_menu_and_can_switch(self):
        self.assertIn('Меню майстра', self.say('/start'))
        self.assertIn('📥 Заявки · 1', self.labels())
        self.press('mn:common')
        self.assertIn('mn:prigon', self.buttons())
        self.assertIn('ms:home:0', self.buttons())

    def test_blocked_master_has_no_menu(self):
        ProProfile.objects.update(status='blocked')
        self.assertNotIn('Меню майстра', self.say('/start'))
        for data in (f'ms:open:{self.job.pk}', f'ms:phone:{self.job.pk}', f'ms:accept:{self.job.pk}'):
            self.press(data)
            self.assertNotIn(self.PHONE, self.alert() + self.text())
        self.assertEqual(self.job_status(), RequestStatus.NEW)

    def test_banned_or_leaving_account_gets_nothing(self):
        make_lead(user=self.user, public_id='MINE01')
        for change in ({'is_banned': True}, {'is_banned': False, 'deletion_scheduled_at': timezone.now()}):
            type(self.user).objects.filter(pk=self.user.pk).update(**change)
            for data in (f'ms:phone:{self.job.pk}', f'ms:open:{self.job.pk}', f'ms:accept:{self.job.pk}',
                         'mn:requests', 'sr:save:1'):
                with self.subTest(change=change, data=data):
                    shown = self.press(data) + self.alert()
                    self.assertTrue(shown)
                    for private in (self.PHONE, 'світить', 'MINE01'):
                        self.assertNotIn(private, shown)
        self.assertEqual(self.job_status(), RequestStatus.NEW)

    def test_late_popup_does_not_put_the_phone_into_the_chat(self):
        too_old = TelegramBadRequest(method=mock.Mock(), message='query is too old')
        with mock.patch('aiogram.types.CallbackQuery.answer', side_effect=too_old):
            self.assertIn('вже не діє', self.press(f'ms:phone:{self.job.pk}'))
            self.assertNotIn(self.PHONE, self.text())
            self.assertIn('Збережено', self.press(f'ms:accept:{self.job.pk}'))

    def test_user_without_a_profile(self):
        self.job.delete()
        self.profile.delete()
        self.assertIn('профілем майстра', self.say('/master'))

    @override_settings(SERVICES_ENABLED=False)
    def test_closed_section(self):
        self.press(f'ms:accept:{self.job.pk}')
        self.assertIn('закритий', self.alert())
        self.assertEqual(self.job_status(), RequestStatus.NEW)
        self.assertNotIn('Меню майстра', self.say('/start'))

    def test_card_and_the_phone_only_in_a_popup(self):
        self.press('ms:list:1')
        self.assertIn(f'ms:open:{self.job.pk}', self.buttons())
        text = self.press(f'ms:open:{self.job.pk}')
        self.assertIn('&lt;b&gt;світить', text)
        self.assertNotIn(self.PHONE, text)
        self.press(f'ms:phone:{self.job.pk}')
        self.assertIn(self.PHONE, self.alert())
        self.assertEqual(self.text(), '')

    def test_foreign_request_is_not_found(self):
        foreign = self.make_job(make_pro())
        for action in ('open', 'phone', 'accept', 'decline', 'decline_yes', 'done'):
            with self.subTest(action):
                self.assertIn('Заявку не знайдено', self.press(f'ms:{action}:{foreign.pk}'))
                self.assertNotIn(self.PHONE, self.alert() + self.text())
                self.assertNotIn('світить', self.text())
        foreign.refresh_from_db()
        self.assertEqual(foreign.status, RequestStatus.NEW)

    def test_accept_then_done_and_the_client_is_told(self):
        with mock.patch('services.master.notify.status_changed_by_master') as told:
            self.assertIn('Збережено', self.press(f'ms:accept:{self.job.pk}'))
            self.assertEqual(self.job_status(), RequestStatus.ACCEPTED)
            self.press(f'ms:done:{self.job.pk}')
        self.assertEqual(self.job_status(), RequestStatus.DONE)
        self.assertEqual(told.call_count, 2)

    def test_decline_asks_first_and_closes_the_phone(self):
        self.press(f'ms:decline:{self.job.pk}')
        self.assertEqual(self.job_status(), RequestStatus.NEW)
        self.press(f'ms:decline_yes:{self.job.pk}')
        self.assertEqual(self.job_status(), RequestStatus.DECLINED)
        self.press(f'ms:phone:{self.job.pk}')
        self.assertNotIn(self.PHONE, self.alert())

    def test_impossible_step_is_refused(self):
        self.press(f'ms:done:{self.job.pk}')
        self.assertEqual(self.job_status(), RequestStatus.NEW)

    def test_rate_of_changes(self):
        with rates(user='0/day'):
            self.press(f'ms:accept:{self.job.pk}')
        self.assertEqual(self.job_status(), RequestStatus.NEW)


class MasterFeedTest(MasterCase):
    def setUp(self):
        super().setUp()
        self.open = make_open_request(city=self.city)

    def offer(self, price='1 200'):
        self.press(f'ms:offer:{self.open.pk}')
        self.say(price)
        self.press(f'of:from:{self.open.pk}')
        return self.say('Приїду завтра')

    def test_offer_from_the_feed(self):
        self.assertIn('Не заводиться', self.press('ms:feed:1'))
        self.assertIn(f'ms:offer:{self.open.pk}', self.buttons())
        self.assertIn('Приїду завтра', self.offer())
        self.assertFalse(RequestOffer.objects.exists())
        self.assertIn('надіслано', self.press(f'of:send:{self.open.pk}'))
        offer = RequestOffer.objects.get()
        self.assertEqual((offer.master, offer.request, str(offer.price_uah), offer.price_type, offer.text),
                         (self.profile, self.open, '1200.00', 'from', 'Приїду завтра'))
        self.assertNotIn(f'ms:offer:{self.open.pk}', self.buttons())
        self.press(f'of:send:{self.open.pk}')
        self.assertEqual(RequestOffer.objects.count(), 1)

    def test_wrong_price_and_contacts_are_refused(self):
        self.press(f'ms:offer:{self.open.pk}')
        self.assertIn('Яка ціна', self.say('дорого'))
        self.say('500')
        self.press(f'of:exact:{self.open.pk}')
        self.say('Дзвоніть 067 111 22 33')
        self.press(f'of:send:{self.open.pk}')
        self.assertFalse(RequestOffer.objects.exists())

    def test_button_of_another_request_does_not_send(self):
        other = make_open_request(city=self.city)
        self.offer()
        self.press(f'of:send:{other.pk}')
        self.assertFalse(RequestOffer.objects.exists())

    def test_leaving_for_the_menu_abandons_the_offer(self):
        self.offer()
        self.press('mn:home')
        self.press(f'of:send:{self.open.pk}')
        self.assertFalse(RequestOffer.objects.exists())

    def test_unpublished_master_has_no_feed(self):
        ProProfile.objects.update(status='moderation')
        self.assertNotIn('Не заводиться', self.press('ms:feed:1'))
        self.press(f'ms:offer:{self.open.pk}')
        self.assertIsNone(cache.get(f'tg:prigon:{TG_USER_ID}'))

    @override_settings(SERVICE_FEED_ENABLED=False)
    def test_closed_feed(self):
        self.assertNotIn('Не заводиться', self.press('ms:feed:1'))

    def test_closing_the_feed_stops_a_written_offer(self):
        self.offer()
        with self.settings(SERVICE_FEED_ENABLED=False):
            self.press(f'of:send:{self.open.pk}')
        self.assertFalse(RequestOffer.objects.exists())

    @override_settings(EMAIL_VERIFICATION_REQUIRED=True)
    def test_offer_needs_a_confirmed_email(self):
        type(self.user).objects.filter(pk=self.user.pk).update(is_email_verified=False)
        self.assertIn('Підтвердіть email', self.press(f'ms:offer:{self.open.pk}'))

    def test_rate_of_offers(self):
        self.offer()
        with rates(service_offer='0/hour'):
            self.assertIn('Забагато', self.press(f'of:send:{self.open.pk}'))
        self.assertFalse(RequestOffer.objects.exists())
        self.assertIn(f'of:send:{self.open.pk}', self.buttons())  # nothing written is lost

    def test_offers_of_others_are_only_counted(self):
        make_offer(self.open, text='Чужа пропозиція')
        text = self.press('ms:feed:1')
        self.assertIn('відгуків: 1', text)
        self.assertNotIn('Чужа', text)
