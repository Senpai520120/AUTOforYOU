"""What the bot's screens lead to, limits of its dialogues, and close variants of an ad written in one message."""
from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.http import Http404
from django.test import SimpleTestCase, override_settings
from rest_framework.exceptions import APIException

from local_listings.models import City, LocalListing, SoldWhereOption
from telegram_bot import ad_dialog, ad_editor, ad_form, ad_text, car_search, master_menu, my_ads
from telegram_bot.ad_dialog import Screen, State, Stop
from telegram_bot.tests_ad_text import catalogue
from telegram_bot.texts import get_text
from tests.base import CleanCacheTestCase
from tests.factories import make_catalog, make_local_listing, make_open_request, make_pro, make_user
from vehicles.models import VehicleMake, VehicleModel

PHOTOS, PREVIEW = ad_form.PHOTOS, ad_form.PREVIEW


def draft_with(**changes):
    return {**ad_editor.new_draft(), **changes}


def data_of(screen) -> list[str]:
    return [item.callback_data for row in screen.rows for item in row if item.callback_data]


class ScreenTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user(telegram_id=5)
        cls.ad = make_local_listing(cls.user)

    def test_an_ordinary_screen(self):
        screen = Screen('x')
        self.assertEqual((screen.alert, screen.home, screen.ask_contact, screen.rows), (False, True, False, []))

    def test_a_question_has_no_way_home_but_cancel(self):
        SoldWhereOption.objects.get_or_create(title='x')
        ready, waiting = draft_with(field=PREVIEW), draft_with(field=PHOTOS)
        for name, screen in {
            'question': ad_editor._question(draft_with()),
            'preview': ad_editor._preview(ready),
            'cancel': ad_editor.ask_cancel(self.user, State(draft=draft_with())),
            'change': ad_editor.change(self.user, State(draft=draft_with()), ''),
            'next car': ad_editor._answer_about(State(draft=ready, queue=[waiting]), waiting, 'x'),
            'price': my_ads._value_question(self.ad, 'price'),
            'sold': my_ads.ask_sold(self.user, State(), self.ad.pk),
            'delete': my_ads.ask_delete(self.user, State(), self.ad.pk),
        }.items():
            with self.subTest(name=name):
                self.assertIs(screen.home, False)
        for name, screen in {
            'list': my_ads.show_list(self.user, State()),
            'card': my_ads.show_card(self.user, State(), self.ad.pk),
            'search': car_search.ask(),
        }.items():
            with self.subTest(name=name):
                self.assertIs(screen.home, True)

    def test_a_closed_section_is_an_alert(self):
        with patch('telegram_bot.ad_dialog.c2c_enabled', return_value=False), patch('telegram_bot.car_search.c2c_enabled', return_value=False):
            for screen in (ad_dialog.run_step(5, None), car_search.start(5), car_search.turn(5, 1), car_search.save(5)):
                with self.subTest(text=screen.text):
                    self.assertIs(screen.alert, True)

    def test_a_refusal_during_a_search_to_save(self):
        with car_search.locked_request(5, car_search.SEARCH) as pending:
            pending.data = {'query': 'x'}
        with patch('telegram_bot.car_search.available_kinds', return_value=[]):
            self.assertEqual((car_search.save(5).text, car_search.save(5).alert), (get_text('ss_closed'), True))
        with patch('telegram_bot.car_search.normalize_saved_filters', return_value={}):
            self.assertEqual((car_search.save(5).text, car_search.save(5).alert), (get_text('menu_stale'), True))

    def test_number_of_the_question(self):
        steps = ad_form.asked_steps({})
        for position, step in enumerate(steps, 1):
            with self.subTest(step=step.field):
                self.assertEqual(ad_editor._progress(draft_with(), step, steps), get_text('ad_progress', step=position, total=len(steps)))

    def test_button_to_the_card_only_when_all_is_answered(self):
        step = ad_form.STEPS[2].field
        for following, answered, button in ((PREVIEW, True, 'btn_ad_review'), (PHOTOS, True, 'btn_ad_resume'), (PHOTOS, False, None)):
            with self.subTest(following=following, answered=answered), patch('telegram_bot.ad_editor.ad_form.next_field', return_value=following), \
                    patch('telegram_bot.ad_editor.ad_form.answered', return_value=answered):
                shown = [item.text for row in ad_editor._question(draft_with(field=step)).rows for item in row]
                self.assertEqual([key for key in ('btn_ad_review', 'btn_ad_resume') if get_text(key) in shown], [button] if button else [])

    def test_contacts_left_out_are_mentioned(self):
        for contacts in (True, False):
            with self.subTest(contacts=contacts):
                self.assertIs(get_text('ad_quick_contacts') in ad_editor._read_note(ad_text.Read(contacts=contacts)), contacts)
        self.assertIs(ad_text.Read().contacts, False)

    def test_note_about_a_photo_of_the_next_car(self):
        for quick in (True, False):
            draft = draft_with(quick=quick)
            with self.subTest(quick=quick):
                self.assertIs('PHOTO' in ad_editor._answer_about(State(draft=draft_with(), queue=[draft]), draft, 'PHOTO').text, not quick)

    def test_a_long_label_is_cut(self):
        limit = ad_dialog.BUTTON_TEXT_MAX
        for length, shown in ((limit - 1, 'x' * (limit - 1)), (limit, 'x' * limit), (limit + 1, 'x' * (limit - 1) + '…')):
            with self.subTest(length=length):
                self.assertEqual(ad_dialog._short('x' * length), shown)


class DraftTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user(telegram_id=5)

    def test_a_draft_being_sent_opens_again_after_the_wait(self):
        for until, opened in ((99, True), (100, True), (101, False)):
            state = State(draft=draft_with(sending='t', sending_until=until))
            with self.subTest(until=until), patch('telegram_bot.ad_editor.time.time', return_value=100):
                if opened:
                    self.assertEqual(ad_editor._draft(state)['sending'], '')
                else:
                    with self.assertRaises(Stop):
                        ad_editor._draft(state)

    def test_time_of_sending_and_of_a_change(self):
        draft = draft_with(field=PREVIEW, consents=list(ad_form.CONSENTS))
        with patch('telegram_bot.ad_editor.ad_form.next_field', return_value=PREVIEW), patch('telegram_bot.ad_editor.time.time', return_value=100), \
                patch('telegram_bot.ad_editor.check_can_submit'), patch('telegram_bot.ad_editor.check_photo_rate'):
            ad_editor.send(self.user, State(draft=draft))
        self.assertEqual(draft['sending_until'], 100 + ad_editor.SENDING_SECONDS)
        state = State()
        with patch('telegram_bot.my_ads.time.time', return_value=100):
            my_ads.ask_value(self.user, state, make_local_listing(self.user).pk, 'price')
        self.assertEqual(state.edit['until'], 100 + my_ads.EDIT_SECONDS)

    def test_both_marks_are_needed(self):
        every = list(ad_form.CONSENTS)
        for marks in ([], every[:1], every[1:], [*every, 'zzz']):
            with self.subTest(marks=marks), patch('telegram_bot.ad_editor.ad_form.next_field', return_value=PREVIEW):
                self.assertEqual(ad_editor.send(self.user, State(draft=draft_with(consents=list(marks)))).text, get_text('ad_need_consents'))

    def test_a_new_make_forgets_the_model(self):
        for value, model, consents in ((1, 7, ['x']), (2, None, [])):
            draft = draft_with(data={'make_id': 1, 'model_id': 7}, consents=['x'])
            with self.subTest(value=value):
                ad_editor._save_answer(draft, 'make_id', value)
                self.assertEqual((draft['data'].get('model_id'), draft['consents']), (model, consents))
        draft = draft_with(data={'year': 1, 'model_id': 7})
        ad_editor._save_answer(draft, 'year', 2)
        self.assertEqual(draft['data']['model_id'], 7)

    def test_only_optional_questions_are_skipped(self):
        for field, skipped in (('year', False), ('engine_cc', True)):
            draft = draft_with(field=field)
            with self.subTest(field=field):
                if skipped:
                    ad_editor.skip(self.user, State(draft=draft), field)
                else:
                    with self.assertRaises(Stop):
                        ad_editor.skip(self.user, State(draft=draft), field)
                self.assertIs(field in draft['data'], skipped)
        with self.assertRaises(Stop):
            ad_editor.skip(self.user, State(draft=draft_with(field=PREVIEW)), PREVIEW)

    def test_photos_are_marked_as_ready(self):
        draft = draft_with(field=PHOTOS, photos=['a'] * 20)
        ad_editor.photos(self.user, State(draft=draft), 'done')
        self.assertIs(draft['data'][PHOTOS], True)

    def test_photos_stand_in_the_order_of_messages(self):
        draft = draft_with(photos=['old'], order={})
        for name, number in (('c', 3), ('a', 1), ('b', 2), ('a', 9)):
            ad_editor._keep_photo(draft, name, number, 'g')
        self.assertEqual(draft['photos'], ['old', 'a', 'b', 'c'])
        self.assertEqual(ad_editor._album_photos(draft, 'g'), ['a', 'b', 'c'])
        self.assertEqual(ad_editor._album_photos(draft, ''), ['old'])

    def test_cars_that_wait(self):
        for waiting, taken in ((ad_editor.QUEUE_MAX - 1, True), (ad_editor.QUEUE_MAX, False), (ad_editor.QUEUE_MAX + 1, False)):
            state = State(draft=draft_with(), queue=[draft_with() for _ in range(waiting)])
            with self.subTest(waiting=waiting), patch('telegram_bot.ad_editor.check_can_submit'):
                if taken:
                    self.assertIs(ad_editor._next_draft(self.user, state), state.queue[-1])
                else:
                    with self.assertRaises(Stop):
                        ad_editor._next_draft(self.user, state)

    def test_photos_of_another_album(self):
        full = ad_editor.ALBUM_MAX
        for count, album, other in ((full - 1, 'new', True), (full, 'new', False), (full + 1, 'new', False), (1, '', False), (1, 'old', False)):
            photos = [f'p{number}' for number in range(count)]
            draft = draft_with(photos=photos, order={photo: [1, 'old'] for photo in photos})
            with self.subTest(count=count, album=album):
                self.assertIs(ad_editor._has_other_album(draft, album), other)

    def test_an_album_about_another_car(self):
        order = {'a': [1, 'old']}
        for changes, album, captioned, result in (
            ({}, 'new', False, True), ({}, '', False, False), ({}, 'new', True, False), ({'quick': False}, 'new', False, False),
            ({'field': PHOTOS}, 'new', False, False), ({'order': {'a': [1, '']}}, 'new', False, False),
        ):
            with self.subTest(changes=changes, album=album, captioned=captioned):
                self.assertIs(ad_editor._has_its_album(draft_with(**{'quick': True, 'field': 'year', 'order': order, **changes}), album, captioned), result)
        old = draft_with(field='year', order=order)
        del old['quick']
        self.assertIs(ad_editor._has_its_album(old, 'new', False), False)

    def photo(self, state, album='', caption='', size=1, mime='image/jpeg', name='p'):
        with patch('telegram_bot.ad_editor.check_can_submit'):
            return ad_editor.add_photo(self.user, state, name, size, mime, album, 1, caption)

    def test_answers_to_photos(self):
        state = State(draft=draft_with(field=PHOTOS))
        self.assertIn(get_text('ad_photo_added'), self.photo(state, 'g', name='a').text)
        self.assertIsNone(self.photo(state, 'g', name='b'))
        self.assertIn(get_text('ad_photo_added'), self.photo(state, 'h', name='c').text)
        self.assertIn(get_text('ad_photo_added'), self.photo(state, '', name='d').text)
        self.assertIn(get_text('ad_photo_added'), self.photo(state, '', name='e').text)
        self.assertEqual(state.draft['photos'], ['a', 'b', 'c', 'd', 'e'])

    def test_a_single_photo_under_the_card_starts_no_car(self):
        ready = draft_with(field=PREVIEW, data={'year': 2000})
        for album, captioned, stopped in (('', False, True), ('g', False, False), ('', True, False)):
            state = State(draft=dict(ready))
            with self.subTest(album=album, captioned=captioned), patch('telegram_bot.ad_editor.check_can_submit'):
                if stopped:
                    with self.assertRaises(Stop):
                        ad_editor._photo_draft(self.user, state, album, captioned)
                else:
                    self.assertIs(ad_editor._photo_draft(self.user, state, album, captioned), state.queue[0])

    def test_the_card_of_an_album_waits_for_all_photos(self):
        found = ad_text.Read({'make_id': 1, 'year': 2000, 'price': '1'})
        for album, mime, waits in (('g', 'image/jpeg', True), ('', 'image/jpeg', False), ('g', 'text/plain', False)):
            state = State(draft=draft_with())
            with self.subTest(album=album, mime=mime), patch('telegram_bot.ad_editor.ad_text.read', return_value=found):
                screen = self.photo(state, album, 'x', mime=mime)
                self.assertIs(screen is None, waits)
                if not waits:
                    self.assertIs(get_text('ad_quick_read') in screen.text, mime == 'image/jpeg')

    def test_an_answer_or_a_whole_ad(self):
        few, model, ad = ad_text.Read({'year': 2000}), ad_text.Read({'model_id': 1}), ad_text.Read({'make_id': 1, 'year': 2000})
        for name, draft, found, read in (
            ('one fact into an empty draft', draft_with(), few, False), ('a model into an empty draft', draft_with(), model, True), ('an ad into an empty draft', draft_with(), ad, True),
            ('a correction under the card', draft_with(field=PREVIEW, data={'color': 'red'}), few, True), ('a missing answer of a quick ad', draft_with(quick=True, field='price', data={'color': 'red'}), few, True),
            ('in the middle of the questions', draft_with(field='price', data={'color': 'red'}), few, False), ('nothing understood', draft_with(field=PREVIEW, data={'color': 'red'}), ad_text.Read(), False),
            ('a free text', draft_with(field='description'), ad, False),
        ):
            with self.subTest(name=name), patch('telegram_bot.ad_editor.ad_text.read', return_value=found):
                self.assertIs(ad_editor._quick_text(self.user, State(draft=draft), 'words') is not None, read)
        self.assertIsNone(ad_editor._quick_text(self.user, State(), 'words'))

    def test_how_long_a_draft_is_kept(self):
        with patch('telegram_bot.ad_dialog.cache.set') as saved, ad_dialog.locked_state(5) as state:
            state.draft = draft_with()
        self.assertEqual(saved.call_args.args[2], ad_dialog.DRAFT_DAYS * 24 * 60 * 60)

    def test_wait_for_the_lock(self):
        wait = ad_dialog.LOCK_WAIT_SECONDS
        for passed, given_up in ((wait - 1, False), (wait, False), (wait + 1, True)):
            with self.subTest(passed=passed), patch('telegram_bot.ad_dialog.time') as clock, patch('telegram_bot.ad_dialog.cache.add', side_effect=[False, True]):
                clock.monotonic.side_effect = [100, 100 + passed]
                clock.time.return_value = 0
                if given_up:
                    with self.assertRaises(TimeoutError), ad_dialog.locked_state(5):
                        pass
                else:
                    with ad_dialog.locked_state(5):
                        pass
                    self.assertEqual(clock.sleep.call_count, 1)


class FormTests(CleanCacheTestCase):
    def test_a_model_of_one_body(self):
        _, model = make_catalog('Zed', 'One')
        for bodies, only in ((['suv'], 'suv'), (['suv', 'sedan'], ''), ([], '')):
            VehicleModel.objects.filter(pk=model.pk).update(usual_bodies=bodies)
            with self.subTest(bodies=bodies):
                self.assertEqual(ad_form.only_body(model.pk), only)
        self.assertEqual(ad_form.only_body(0), '')

    def test_a_town_written_in_full_is_taken_at_once(self):
        _, cities = catalogue()
        town = cities['Біла Церква']
        self.assertEqual(ad_form._find_city('біла церква', {}), ad_form.Found(town.pk, []))
        part = ad_form._find_city('біла', {})
        self.assertEqual((part.exact, [value for value, _ in part.options]), (None, [str(town.pk)]))
        City.objects.create(region=cities['Бар'].region, name='Біла Церква', slug='bila-2')
        self.assertEqual((ad_form._find_city('біла церква', {}).exact, len(ad_form._find_city('біла церква', {}).options)), (None, 2))

    def test_yes_and_no_in_words(self):
        step = ad_form.STEP_BY_FIELD['accident']
        self.assertEqual([ad_form.shown(step, {'accident': value}) for value in (True, False, None)], [get_text('btn_yes'), get_text('btn_no'), '—'])

    def test_volume_that_is_not_a_number(self):
        with self.assertRaises(ad_form.serializers.ValidationError):
            ad_form._typed_volume('zzz')


class SearchPageTests(CleanCacheTestCase):
    def test_pages(self):
        size = car_search.PAGE_SIZE
        ads = [make_local_listing(make_user()) for _ in range(size * 2 + 1)]
        for page, count, turns in ((1, size, ['sr:page:2']), (2, size, ['sr:page:1', 'sr:page:3']), (3, 1, ['sr:page:2']), (9, 1, ['sr:page:2']), (0, size, ['sr:page:2'])):
            with self.subTest(page=page), patch('telegram_bot.car_search._found', return_value=type(ads[0]).objects.order_by('pk')), patch('telegram_bot.car_search._too_often', return_value=False), \
                    patch('telegram_bot.car_search.ad_line', side_effect=lambda ad: f'<{ad.pk}>'):
                screen = car_search._results(5, 'x', page)
                first = (min(max(page, 1), 3) - 1) * size
                self.assertEqual([ad.pk for ad in ads if f'<{ad.pk}>' in screen.text], [ad.pk for ad in ads][first:first + count])
                self.assertEqual([item for item in data_of(screen) if item.startswith('sr:page')], turns)

    def test_a_new_query_begins_from_the_first_page(self):
        with patch('telegram_bot.car_search._results') as results:
            car_search.find(5, 'x')
        self.assertEqual(results.call_args.args, (5, 'x', 1))

    def test_searches_in_a_minute(self):
        limit = car_search.SEARCHES_PER_MINUTE
        self.assertEqual([car_search._too_often(6) for _ in range(limit + 2)], [False] * limit + [True, True])
        with patch('telegram_bot.car_search.cache.incr', side_effect=ValueError):
            self.assertIs(car_search._too_often(6), False)


@override_settings(SERVICES_ENABLED=True)
class MasterScreenTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.profile = make_pro()

    def test_refusals_lead_to_the_first_page_of_requests(self):
        def refuse(error):
            def action(*_):
                raise error
            return action
        with patch('telegram_bot.master_menu.module_enabled', return_value=True), patch('telegram_bot.master_menu.linked_user', return_value=self.profile.user):
            for error in (Http404(), APIException('x')):
                with self.subTest(error=error):
                    self.assertEqual(data_of(master_menu.run_step(5, refuse(error))), ['ms:list:1'])

    def test_first_pages(self):
        with patch('telegram_bot.master_menu._feed_open', return_value=True), patch('telegram_bot.master_menu.module_enabled', return_value=False):
            home = master_menu.home(self.profile)
            self.assertEqual([item for item in data_of(home) if item.startswith('ms:')], ['ms:list:1', 'ms:feed:1'])
            self.assertIs(home.home, False)
            self.assertEqual([item.callback_data for row in master_menu._feed_row(self.profile) for item in row], ['ms:feed:1'])
        question = master_menu._question('x')
        self.assertEqual((data_of(question), question.home), (['ms:feed:1'], False))

    def test_phone_button(self):
        job = SimpleNamespace(category=SimpleNamespace(name='c'), get_status_display=lambda: 's', status='zzz', desired_date=None)
        about = {'car_make': '', 'car_model': '', 'car_year': None, 'description': ''}
        for phone in ('+380501234567', ''):
            with self.subTest(phone=phone), patch('telegram_bot.master_menu._job', return_value=job), \
                    patch('telegram_bot.master_menu.IncomingRequestSerializer', return_value=SimpleNamespace(data={**about, 'contact_phone': phone})):
                self.assertEqual(data_of(master_menu.show_card(5, self.profile, 8)), (['ms:phone:8'] if phone else []) + ['ms:list:1'])
                self.assertIs(master_menu.ask_decline(5, self.profile, 8).home, False)

    def test_one_request_at_a_time(self):
        jobs = [make_open_request() for _ in range(3)]
        with patch('telegram_bot.master_menu._feed_open', return_value=True), patch('telegram_bot.master_menu.feed.visible_to', return_value=type(jobs[0]).objects.all()), \
                patch('telegram_bot.master_menu.feed.in_city', side_effect=lambda requests, _: requests):
            for number, turns in ((1, ['ms:feed:2']), (2, ['ms:feed:1', 'ms:feed:3']), (3, ['ms:feed:2'])):
                with self.subTest(number=number):
                    self.assertEqual(data_of(master_menu.show_feed(5, self.profile, number)), [f'ms:offer:{jobs[-number].pk}', *turns])

    def test_after_an_offer(self):
        offer = {'pk': 8, 'price_uah': '5', 'price_type': 'fixed', 'text': 'x'}
        for error, key in ((None, 'ms_offer_sent'), (APIException('zzz'), None)):
            with master_menu.locked_request(5, master_menu.OFFER) as pending:
                pending.data = dict(offer)
            with self.subTest(error=error), patch('telegram_bot.master_menu._feed_open', return_value=True), patch('telegram_bot.master_menu.IsEmailVerified'), \
                    patch('telegram_bot.master_menu.master.send_offer', side_effect=error), patch('telegram_bot.master_menu.show_feed') as feed:
                master_menu.press_offer(5, self.profile, 'send', 8)
                self.assertEqual(feed.call_args.args[2:], (1, get_text(key) if key else 'zzz'))

    def test_an_old_button_is_an_alert(self):
        for data, action in ((None, 'send'), ({'pk': 9, 'price_uah': '5'}, 'send'), ({'pk': 8, 'price_uah': '5'}, 'send'), ({'pk': 8, 'price_uah': '5', 'text': 'x'}, 'zzz')):
            cache.clear()
            with master_menu.locked_request(5, master_menu.OFFER) as pending:
                pending.data = data
            with self.subTest(data=data, action=action):
                screen = master_menu.press_offer(5, self.profile, action, 8)
                self.assertEqual((screen.text, screen.alert), (get_text('menu_stale'), True))


class SmallReadingTests(SimpleTestCase):
    def read(self, function, text, *args):
        return function(ad_text._Text(text), *args)

    def test_place_of_a_cut(self):
        text = ad_text._Text('abcdef')
        text.cut(2, 4)
        self.assertEqual(text.text, 'ab\0\0ef')

    def test_prices(self):
        for text, price in (
            ('ціна 12500$', {'price': '12500', 'currency': 'USD'}), ('ціна 12500', {'price': '12500'}), ('12500$ / 560 000 грн', {'price': '12500', 'currency': 'USD'}),
            ('560 000 грн / 12500$', {'price': '560000', 'currency': 'UAH'}), ('12500$ 13000$', {}), ('12500$ 9000€ 12500$', {'price': '12500', 'currency': 'USD'}), ('', {}),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.read(ad_text._price, text), price)

    def test_short_mileage(self):
        for text, value in (('пробіг 185', '185000'), ('пробіг 999', '999000'), ('пробіг 1000', '1000'), ('пробіг 1001', '1001'), ('пробіг 185 тис', '185000'), ('185 км', '185'), ('100 миль', '161'), ('180 тис', None)):
            with self.subTest(text=text):
                self.assertEqual(self.read(ad_text._mileage, text, False).get('mileage_km'), value)
        self.assertEqual(self.read(ad_text._mileage, '180 тис', True), {'mileage_km': '180000'})

    def test_first_of_several(self):
        self.assertEqual(self.read(ad_text._year, '2016 рік, 2018 рік'), {'year': '2016'})
        self.assertEqual(self.read(ad_text._engine, '1598 куб, 1998 куб'), {'engine_cc': '1.598'})
        self.assertEqual(ad_text._only(['a', 'a']), 'a')
        self.assertIsNone(ad_text._only(['a', 'b']))

    def test_words_that_argue(self):
        for text, fuel in (('дизель', 'diesel'), ('дизель, бензин', None), ('газ/бензин', 'gas'), ('газ, дизель, бензин', None), ('гібрид, бензин', 'hybrid'), ('гібрид, газ', None)):
            with self.subTest(text=text):
                self.assertEqual(self.read(ad_text._words, text).get('fuel_type'), fuel)
        found = self.read(ad_text._words, 'дизель, бензин, автомат, не битий, розмитнений')
        self.assertEqual(found, {'transmission': 'auto', 'accident': 'false', 'customs_cleared': 'true'})

    def test_phrases_of_up_to_three_words(self):
        tokens = ad_text._tokens('a b c d')
        self.assertEqual(list(ad_text._phrases(tokens, range(2))), [('abc', 0, 2), ('ab', 0, 1), ('a', 0, 0), ('bcd', 1, 3), ('bc', 1, 2), ('b', 1, 1)])

    def test_words_that_say_something(self):
        for text, kept in (('ab', ''), ('abc', 'Abc'), ('abcd', 'Abcd'), ('Abc\0', ''), ('abc\0 def', 'Abc def')):
            with self.subTest(text=text):
                self.assertEqual(ad_text._description(text), kept)


class CatalogueReadingTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cars, cls.cities = catalogue()

    def town(self, text):
        found = ad_text._city(ad_text._Text(text)).get('city')
        return next((name for name, city in self.cities.items() if city.pk == found), None)

    def test_towns(self):
        for text, name in (('м. Нове', 'Нове'), ('місто Біла Церква', 'Біла Церква'), ('м. Бар центр', 'Бар'), ('Київ', 'Київ'), ('Київ, Вінниця', None), ('авто, Бар, торг', 'Бар'), ('Бар, Біла Церква', None), ('Нове', None)):
            with self.subTest(text=text):
                self.assertEqual(self.town(text), name)

    def test_two_towns_of_one_name(self):
        for name in ('Бар', 'Київ', 'Нове'):
            City.objects.create(region=self.cities['Вінниця' if name == 'Київ' else 'Київ'].region, name=name, slug=f'{name}-2', is_major=True)
        for text in ('м. Бар', 'авто, Бар, торг', 'Київ'):
            with self.subTest(text=text):
                self.assertIsNone(self.town(text))

    def test_length_of_a_town(self):
        for length, found in ((40, True), (41, False)):
            name = 'Щ' + 'о' * (length - 1)
            City.objects.create(region=self.cities['Бар'].region, name=name, slug=f'long-{length}', is_major=True)
            with self.subTest(length=length):
                self.assertIs('city' in ad_text._city(ad_text._Text(f'{name}, торг')), found)

    def models_of(self, text, make, after=0):
        found = ad_text._pick_model(ad_text._Text(text), self.cars[make][0].pk, after)
        return VehicleModel.objects.get(pk=found['model_id']).name if found else None

    def test_a_number_is_a_model_only_next_to_the_make(self):
        for text, name in (('6', '6'), ('продам 6', None)):
            with self.subTest(text=text):
                self.assertEqual(self.models_of(text, 'Mazda/6'), name)
        self.assertEqual(self.models_of('продам golf', 'Volkswagen/Golf'), 'Golf')

    def test_a_name_of_two_models_is_not_guessed(self):
        make = self.cars['Volkswagen/Golf'][0]
        VehicleModel.objects.create(make=make, name='Go-lf', slug='go-lf')
        self.assertIsNone(self.models_of('golf', 'Volkswagen/Golf'))

    def test_models_by_sound(self):
        make = VehicleMake.objects.create(name='Zed', slug='zed')
        for name in ('Kad', 'Kadi'):
            VehicleModel.objects.create(make=make, name=name, slug=name.lower())
        self.cars = {**self.cars, 'Zed': (make, None)}
        for text, name in (('кадді', 'Kadi'), ('кад', None), ('каді', 'Kadi'), ('caddi', None)):
            with self.subTest(text=text):
                self.assertEqual(self.models_of(text, 'Zed'), name)

    def test_a_model_without_its_make(self):
        make = VehicleMake.objects.create(name='Zed', slug='zed')
        for name in ('Abc', 'Abcd', '4321'):
            VehicleModel.objects.create(make=make, name=name, slug=name.lower())
        for text, found in (('abc', False), ('abcd', True), ('4321', False)):
            with self.subTest(text=text):
                self.assertIs(bool(ad_text._model_alone(ad_text._Text(text))), found)

    def test_the_make_known_from_the_answers(self):
        make, model = self.cars['Mazda/6']
        self.assertEqual(ad_text._car(ad_text._Text('6'), make.pk), {'model_id': model.pk})
        self.assertEqual(ad_text._car(ad_text._Text('6'), None), {})

    def test_the_first_vin(self):
        self.assertEqual(ad_text.read('WVWZZZ1JZXW000001 WVWZZZ1JZXW000002').data['vin'], 'WVWZZZ1JZXW000001')

    def test_one_wrong_answer_does_not_lose_the_others(self):
        self.assertEqual(set(ad_text._checked({'year': '1', 'price': '5000', 'currency': 'USD'})), {'price', 'currency'})


class StatusButtonTests(CleanCacheTestCase):
    def test_buttons_of_every_status(self):
        status = LocalListing.Status
        user = make_user()
        for value in status.values:
            shown = {item.split(':')[1] for item in data_of(my_ads._card(make_local_listing(user, status=value)))}
            with self.subTest(status=value):
                for target, action in ((status.HIDDEN, 'hide'), (status.ACTIVE, 'show'), (status.SOLD, 'sold')):
                    self.assertIs(action in shown, value in my_ads.OWNER_TRANSITIONS[target][0])
