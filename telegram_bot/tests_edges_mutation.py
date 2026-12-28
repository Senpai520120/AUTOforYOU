"""The bot: the form of an ad, photos of several cars, terms of the channel and the digest, buttons of the menus.
Edges found untested by the mutation run."""
import time
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.db import IntegrityError
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from telegram_bot import (
    ad_dialog,
    ad_editor,
    ad_form,
    ad_tasks,
    ad_text,
    car_search,
    channel,
    digest,
    formatting,
    linking,
    master_menu,
    menu,
    moderation,
    my_ads,
    phone_verify,
    prigon,
    search_handlers,
    signals,
    tasks,
    texts,
)
from telegram_bot.ad_dialog import State
from telegram_bot.ad_form import PHOTOS, PREVIEW
from telegram_bot.models import ChannelPost, ChannelPublishingSettings, DailyDigest, TelegramLinkToken
from telegram_bot.models import ChannelPostStatus as S
from tests.base import CleanCacheTestCase
from tests.factories import make_catalog, make_listing, make_local_listing, make_moderator, make_user, make_vehicle


def pressed(screen):
    """callback_data of every button of a screen"""
    return [button.callback_data for row in screen.rows for button in row if button.callback_data]


def draft(**kw):
    return {**ad_editor.new_draft(), **kw}


class DialogueStateTests(CleanCacheTestCase):
    def test_a_question_lives_until_its_term(self):
        now = time.time()
        for shift, alive in ((-1, False), (0, True), (1, True)):
            cache.set('tg:ads:5', {'edit': {'pk': 1, 'field': 'price', 'until': now + shift}})
            with self.subTest(shift=shift), patch('telegram_bot.ad_dialog.time.time', return_value=now):
                self.assertIs(ad_dialog.has_dialog(5), alive)

    def test_the_next_car_in_the_order_of_sending(self):
        with ad_dialog.locked_state(5) as state:
            state.queue = [draft(group='a'), draft(group='b')]
        self.assertEqual([cache.get('tg:ads:5')['draft']['group'], len(cache.get('tg:ads:5')['queue'])], ['a', 1])

    def test_a_busy_lock_is_waited_for(self):
        cache.set('tg:ads:5:lock', 1)
        with patch('telegram_bot.ad_dialog.LOCK_WAIT_SECONDS', 0.2), self.assertRaises(TimeoutError), ad_dialog.locked_state(5):
            pass
        with patch('telegram_bot.ad_dialog.time.sleep', side_effect=lambda _: cache.delete('tg:ads:5:lock')), ad_dialog.locked_state(5) as state:
            self.assertIsNone(state.draft)

    def test_an_edit_that_cannot_be_dropped(self):
        with patch('telegram_bot.ad_dialog._load', side_effect=TimeoutError), self.assertLogs('telegram_bot', 'ERROR'):
            ad_dialog.forget_edit(5)

    def test_text_of_a_button(self):
        most = ad_dialog.BUTTON_TEXT_MAX
        self.assertEqual([len(ad_dialog._short('x' * size)) for size in (most - 1, most, most + 1)], [most - 1, most, most])
        self.assertEqual(ad_dialog._short('x' * (most + 1))[-2:], 'x…')

    def test_one_submission(self):
        for token, opened in (('mine', True), ('other', False)):
            with ad_dialog.locked_state(5) as state:
                state.draft = draft(sending='mine')
            ad_tasks.submission_failed(5, token, 'x')
            with self.subTest(token=token):
                self.assertIs(cache.get('tg:ads:5')['draft']['sending'] == '', opened)
        cache.clear()
        ad_tasks.submission_failed(5, 'mine', 'x')
        self.assertIs(ad_tasks._close_draft(5, 'mine'), False)

    def test_the_account_of_a_draft(self):
        user = SimpleNamespace(pk=5)
        for found, opened, good in ((user, True, True), (None, True, False), (SimpleNamespace(pk=6), True, False), (user, False, False)):
            with self.subTest(opened=opened, found=found), patch('telegram_bot.ad_tasks.linked_user', return_value=found), \
                    patch('telegram_bot.ad_tasks.c2c_enabled', return_value=opened):
                self.assertIs(ad_tasks._account(1, 5) is not None, good)


class PhotosOfCarsTests(SimpleTestCase):
    """Which car a photo belongs to: a mistake puts somebody's car into another ad."""

    def with_photos(self, count, album='a', **kw):
        names = [f'{album}{number}' for number in range(count)]
        return draft(photos=names, order={name: [number, album] for number, name in enumerate(names)}, group=album, **kw)

    def test_more_than_ten_photos_of_one_car(self):
        full = ad_editor.ALBUM_MAX
        for count, album, captioned, sending, same in (
            (full, 'b', False, '', True), (full - 1, 'b', False, '', False), (full, 'b', True, '', False), (full, 'b', False, 'x', False), (full, '', False, '', False),
        ):
            with self.subTest(count=count, album=album, captioned=captioned, sending=sending):
                self.assertIs(ad_editor._continues(self.with_photos(count, sending=sending), album, captioned), same)
        self.assertIs(ad_editor._continues(draft(group=''), 'b', False), False)

    def test_photos_that_wait_for_their_text(self):
        full = ad_editor.ALBUM_MAX
        for count, album, waits in ((1, 'b', True), (full - 1, 'b', True), (full, 'b', False), (1, 'a', False), (1, '', False)):
            with self.subTest(count=count, album=album):
                self.assertIs(ad_editor._has_other_album(self.with_photos(count), album), waits)

    def test_a_car_that_has_its_album(self):
        for album, captioned, kw, own in (
            ('b', False, {'quick': True, 'field': PREVIEW}, True), ('', False, {'quick': True, 'field': PREVIEW}, False), ('b', True, {'quick': True, 'field': PREVIEW}, False),
            ('b', False, {'quick': False, 'field': PREVIEW}, False), ('b', False, {'quick': True, 'field': PHOTOS}, False),
        ):
            with self.subTest(album=album, captioned=captioned, kw=kw):
                self.assertIs(ad_editor._has_its_album(self.with_photos(1, **kw), album, captioned), own)
        self.assertIs(ad_editor._has_its_album(draft(quick=True, field=PREVIEW), 'b', False), False)

    def test_a_card_of_an_album(self):
        for state, shown in ((None, False), (draft(quick=False, group='a'), False), (draft(quick=True, group='b'), False), (draft(quick=True, group='a'), True)):
            with self.subTest(state=state), patch('telegram_bot.ad_editor._current', return_value='card'), patch('telegram_bot.ad_editor.get_text'):
                self.assertEqual(ad_editor.album_card(None, State(draft=state), 'a'), 'card' if shown else None)

    def test_order_of_the_photos(self):
        row = draft()
        for name, message in (('c', 3), ('a', 1), ('b', 2), ('a', 9)):
            ad_editor._keep_photo(row, name, message, 'x')
        self.assertEqual((row['photos'], row['order']['a']), (['a', 'b', 'c'], [1, 'x']))

    def test_an_ad_being_sent_makes_the_state_busy(self):
        for row, busy in ((draft(field=PREVIEW), True), (draft(field=PHOTOS), False), (draft(sending='x', sending_until=time.time() + 99), True)):
            with self.subTest(field=row['field']), patch('telegram_bot.ad_editor.get_text', return_value='x'):
                self.assertIs(ad_editor._busy(State(draft=row)), busy)

    def test_another_car(self):
        known = draft(data={'make_id': 5, 'model_id': 5, 'year': 2015, 'vin': 'M'})
        for found, other in (({}, False), ({'make_id': 5}, False), ({'make_id': 4}, True), ({'make_id': 6}, True), ({'model_id': 4}, True), ({'model_id': 6}, True),
                             ({'year': 2014}, True), ({'year': 2016}, True), ({'vin': 'A'}, True), ({'vin': 'Z'}, True)):
            with self.subTest(found=found):
                self.assertIs(ad_editor._another_car(known, SimpleNamespace(data=found)), other)
        self.assertIs(ad_editor._another_car(draft(), SimpleNamespace(data={'year': 2016})), False)

    def test_a_photo_that_is_refused(self):
        with patch('telegram_bot.ad_editor.max_bytes_from_setting', return_value=2 * 1024 * 1024), patch('telegram_bot.ad_editor.check_photo_limit'), \
                patch('telegram_bot.ad_editor.get_text', side_effect=lambda key, **kw: f'{key} {kw}'):
            self.assertEqual([ad_editor._photo_refusal(draft(), 2 * 1024 * 1024 + extra, 'image/jpeg') for extra in (0, 1)], ['', "ad_photo_too_big {'mb': 2}"])

    def test_photos_are_taken_back(self):
        for action, left in (('undo', ['a0', 'a1']), ('clear', [])):
            row = self.with_photos(3, field=PHOTOS)
            row['data'][PHOTOS] = True
            with self.subTest(action=action), patch('telegram_bot.ad_editor._question'):
                ad_editor.photos(None, State(draft=row), action)
                self.assertEqual((row['photos'], list(row['order']), row['data']), (left, left, {}))


class FormTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.make, self.model = make_catalog('Skoda', 'Fabia')

    def step(self, name):
        return ad_form.STEP_BY_FIELD[name]

    def test_a_message_under_a_question(self):
        self.assertEqual([ad_form.typed(self.step(name)) for name in ('make_id', 'year', 'price', PHOTOS, 'currency')], [True, True, True, False, False])

    def test_number_of_models_on_buttons(self):
        data = {'make_id': self.make.pk}
        make_catalog('Skoda', 'Octavia')
        for limit, shown in ((1, 0), (2, 2), (3, 2)):
            with self.subTest(limit=limit), patch('telegram_bot.ad_form.MAX_OPTIONS', limit):
                self.assertEqual(len(ad_form.options(self.step('model_id'), data)), shown)

    def test_the_best_match_first(self):
        for name in ('Superb Fabian', 'Fabian Long'):
            make_catalog('Skoda', name)
        found = ad_form._catalog(self.model.make.models.all() if hasattr(self.make, 'models') else type(self.model).objects.all(), None, 'fabia')
        self.assertEqual(found.options[-1][1], 'Superb Fabian')

    def test_the_only_body_type(self):
        for bodies, only in (([], ''), (['suv'], 'suv'), (['suv', 'sedan'], '')):
            type(self.model).objects.filter(pk=self.model.pk).update(usual_bodies=bodies)
            with self.subTest(bodies=bodies):
                self.assertEqual(ad_form.only_body(self.model.pk), only)

    def test_mileage(self):
        for raw, value in (('85 тис', '85000'), ('1,5 тис', '1500'), ('100', '100')):
            with self.subTest(raw=raw):
                self.assertEqual(ad_form._typed_mileage(raw), value)

    def test_the_way_back(self):
        fields = [step.field for step in ad_form.asked_steps({})]
        self.assertEqual([ad_form.previous_field(fields[index], {}) for index in (0, 1, 2)], [fields[0], fields[0], fields[1]])

    def test_buttons_of_a_question(self):
        def ask(**kw):
            return ad_editor._question(draft(**kw))
        first, second = [step.field for step in ad_form.STEPS[:2]]
        self.assertFalse(any('back' in name for name in pressed(ask(field=first))))
        self.assertTrue(any('back' in name for name in pressed(ask(field=second, data={first: self.make.pk}))))
        for photos, undo in ((['a'], True), ([], False)):
            buttons = pressed(ask(field=PHOTOS, photos=photos))
            with self.subTest(photos=photos):
                self.assertEqual((any('undo' in name for name in buttons), any('done' in name for name in buttons)), (undo, True))
        self.assertFalse(any('done' in name for name in pressed(ask(field=first))))

    def test_the_answer_given_before(self):
        given = ad_editor._question(draft(field='year', data={'year': 2015})).text
        self.assertIn('2015', given)
        for photos, note, counted in ((['a'], '', True), ([], '', False), (['a'], 'додано', False)):
            with self.subTest(photos=photos, note=note), patch('telegram_bot.ad_editor._shown', return_value='SHOWN'):
                self.assertIs('SHOWN' in ad_editor._question(draft(field=PHOTOS, photos=photos), note).text, counted)

    def test_long_values_of_the_card(self):
        most = ad_editor.PREVIEW_VALUE_MAX
        for size, shown in ((most - 1, most - 1), (most, most), (most + 1, most + 1), (most + 9, most + 1)):
            with self.subTest(size=size), patch('telegram_bot.ad_editor.ad_form.shown', return_value='x' * size):
                self.assertEqual(len(ad_editor._shown(None, draft())), shown)

    def test_marks_of_the_consents(self):
        name = next(iter(ad_form.CONSENTS))
        for consents, marked in (([], 0), ([name], 1), (list(ad_form.CONSENTS), len(ad_form.CONSENTS))):
            screen = ad_editor._preview(draft(field=PREVIEW, consents=consents))
            with self.subTest(consents=consents):
                self.assertEqual(sum(button.text.startswith('☑') for row in screen.rows for button in row), marked)

    def test_a_new_make_drops_the_model(self):
        for make, kept in ((5, True), (4, False), (6, False)):
            row = draft(data={'make_id': 5, 'model_id': 7})
            with self.subTest(make=make), patch('telegram_bot.ad_editor._settle'):
                ad_editor._correct(row, SimpleNamespace(data={'make_id': make}, facts=['make_id']))
                self.assertIs('model_id' in row['data'], kept)

    def test_an_ad_from_a_message_needs_its_photos(self):
        for least, photos, ready in ((0, 0, False), (0, 1, True), (2, 1, False), (2, 2, True), (2, 3, True)):
            row = draft(quick=True, photos=['a'] * photos)
            with self.subTest(least=least, photos=photos), patch('telegram_bot.ad_editor.min_photos', return_value=least):
                ad_editor._settle(row)
                self.assertIs(row['data'].get(PHOTOS, False), ready)

    def test_a_button_of_an_old_message(self):
        for field, stale in (('make_id', True), ('year', False), ('zzz', True)):
            with self.subTest(field=field), patch('telegram_bot.ad_editor._current'):
                if stale:
                    self.assertRaises(ad_dialog.Stop, ad_editor._asked_now, draft(field=field), 'year')
                else:
                    ad_editor._asked_now(draft(field=field), 'year')


class ReadTextTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        for name in ('Skoda/Octavia', 'Peugeot/2008', 'Mazda/6'):
            make_catalog(*name.split('/'))

    def test_facts(self):
        for text, name, value in (
            ('Skoda Octavia, 12500$ / 560 000 грн', 'price', Decimal(12500)), ('Skoda Octavia, ціна 9000$, була 9500$', 'price', Decimal(9000)), ('Skoda Octavia 9000$ 9500$', 'price', None),
            ('Skoda Octavia, пробіг 185', 'mileage_km', 185000), ('Skoda Octavia, пробіг 185000', 'mileage_km', 185000), ('Skoda Octavia, 1998 куб', 'engine_cc', 1998),
            ('Skoda Octavia 2016, продаю у 2022', 'year', 2016), ('Skoda Octavia, рік 2015', 'year', 2015),
        ):
            with self.subTest(text=text):
                found = ad_text.read(text).data.get(name)
                self.assertEqual(None if found is None else type(value)(found) if value is not None else found, value)

    def test_the_model_alone(self):
        self.assertIn('make_id', ad_text.read('Octavia, 2015').data)
        make_catalog('Seat', 'Octavia')
        self.assertNotIn('make_id', ad_text.read('Octavia, 2015').data)

    def test_words_that_say_something(self):
        self.assertEqual(ad_text._description('Гарний стан\nab\nдві фари'), 'Гарний стан\nДві фари')


class SearchTests(CleanCacheTestCase):
    def test_pages(self):
        size, owner = car_search.PAGE_SIZE, make_user()
        for _ in range(size):
            make_local_listing(owner)

        def turns(page):
            with patch('telegram_bot.car_search._too_often', return_value=False):
                return [int(name.rsplit(':', 1)[1]) for name in pressed(car_search._results(5, 'Toyota', page)) if ':page:' in name]
        self.assertEqual(turns(1), [])
        make_local_listing(owner)
        self.assertEqual((turns(1), turns(2), turns(9), turns(0)), ([2], [1], [1], [2]))
        for _ in range(size):
            make_local_listing(owner)
        self.assertEqual(turns(2), [1, 3])

    def test_too_often(self):
        most = car_search.SEARCHES_PER_MINUTE
        self.assertEqual([car_search._too_often(5) for _ in range(most + 1)], [False] * most + [True])

    def test_a_similar_word_only_when_there_is_no_exact_one(self):
        ad = make_local_listing(make_user())
        with patch('telegram_bot.car_search.apply_local_listing_filters', side_effect=lambda ads, *_, **kw: ads.none() if not kw else ads) as run:
            self.assertEqual(list(car_search._found({'search': 'x'})), [ad])
            self.assertIs(run.call_args.kwargs['similar'], True)
            self.assertEqual(list(car_search._found({'year_min': '1'})), [])

    def test_saved_searches(self):
        for notify, bell, action in ((True, '🔔', 'pause'), (False, '⏸', 'resume')):
            row = SimpleNamespace(notify=notify, name='x', pk=7)
            with self.subTest(notify=notify):
                self.assertTrue(search_handlers._list([row]).rows[0][0].text.startswith(bell))
                self.assertTrue(any(action in name for name in pressed(search_handlers._card(row))))
        self.assertEqual(search_handlers._list([]).text, texts.get_text('ss_empty'))
        self.assertNotEqual(search_handlers._card(SimpleNamespace(notify=True, name='x', pk=7)).text, search_handlers._card(SimpleNamespace(notify=False, name='x', pk=7)).text)


class PrigonTests(CleanCacheTestCase):
    def request(self, *consents, partner='P'):
        data = {'step': prigon.STEP_CONSENTS, 'token': 't', 'consents': list(consents), 'partner': 'P', 'comment': 'x'}

        @contextmanager
        def pending(_):
            yield SimpleNamespace(data=data)
        self.enterContext(patch('telegram_bot.prigon.locked_request', pending))
        self.enterContext(patch('telegram_bot.prigon._partner', return_value=partner))
        return data

    def test_what_follows_a_mark(self):
        first, second = prigon.CONSENTS
        for before, name, on, answers in (((), first, True, 1), ((first,), second, True, 2), ((first, second), first, False, 2), ((first,), first, True, 1),
                                          ((first, second), first, True, 1), ((first,), first, False, 1)):
            data = self.request(*before)
            with self.subTest(before=before, name=name, on=on):
                self.assertEqual(len(prigon.set_consent(5, 't', name, on)), answers)
                self.assertEqual(set(data['consents']), set(before) | {name} if on else set(before) - {name})

    def test_another_partner_needs_new_consents(self):
        first, second = prigon.CONSENTS
        for partner in ('A', 'Z'):
            data = self.request(first, second, partner=partner)
            with self.subTest(partner=partner):
                prigon.set_consent(5, 't', first, True)
                self.assertEqual((data['partner'], data['consents']), (partner, []))

    def test_buttons_show_the_opposite(self):
        first = prigon.CONSENTS[0]
        for consents, mark, on in (((), '☐', '1'), ((first,), '☑', '0')):
            button = prigon._consent_screen({'partner': 'P', 'token': 't', 'consents': consents}).markup.inline_keyboard[0][0]
            with self.subTest(consents=consents):
                self.assertEqual((button.text[0], button.callback_data[-1]), (mark, on))

    def test_somebody_elses_contact(self):
        for consents, keyboard in ((prigon.CONSENTS, 'keyboard'), (prigon.CONSENTS[:1], 'inline_keyboard')):
            self.request(*consents)
            with self.subTest(consents=consents):
                self.assertTrue(hasattr(prigon.take_contact(5, 6, '1', 'x')[1].markup, keyboard))

    def test_requests_of_a_day(self):
        with override_settings(LEAD_TELEGRAM_DAILY_LIMIT=2):
            answers = []
            for _ in range(4):
                answers.append(prigon._over_limit(5))
                prigon._count_lead(5)
        self.assertEqual(answers, [False, False, True, True])


class ChannelTests(CleanCacheTestCase):
    def test_two_posts_at_once(self):
        ad = make_local_listing(make_user())
        with patch('telegram_bot.channel.pick_local_channel', return_value=('@a', '')), patch('telegram_bot.channel._publish_blocker', return_value=''), \
                patch.object(ChannelPost.objects, 'create', side_effect=IntegrityError):
            with self.assertRaises(ChannelPost.DoesNotExist):
                channel.request_publish(ad)

    def test_a_stuck_post(self):
        now = timezone.now()
        with patch('django.utils.timezone.now', return_value=now):
            for status, shift, stale in ((S.QUEUED, 0, False), (S.QUEUED, 1, True), (S.QUEUED, -1, False), (S.POSTED, 1, False)):
                with self.subTest(status=status, shift=shift):
                    self.assertIs(channel._is_stale(ChannelPost(status=status, updated_at=now - channel.STALE_AFTER - timedelta(seconds=shift))), stale)

    def test_photo_of_a_post(self):
        for size, taken in ((channel.MAX_PHOTO_BYTES, True), (channel.MAX_PHOTO_BYTES + 1, False)):
            field = MagicMock(size=size)
            field.name = 'local/2026/a.jpg'
            field.open.return_value.__enter__.return_value.read.return_value = b'x'
            with self.subTest(size=size):
                photo = channel._read_photo(field, 1)
                self.assertEqual(photo and photo.filename, 'a.jpg' if taken else None)
        field.size = 1
        field.open.side_effect = OSError
        self.assertIsNone(channel._read_photo(field, 1))
        self.assertEqual(channel.MAX_PHOTO_BYTES, 10485760)

    def test_a_broken_channel_does_not_break_the_ad(self):
        ad = make_local_listing(make_user())
        with patch('telegram_bot.channel.ChannelPublishingSettings.load', side_effect=ValueError), self.assertLogs('telegram_bot', 'ERROR'):
            self.assertIsNone(channel.autopost_local_listing(ad))

    def test_saves_that_change_no_post(self):
        lot = make_listing(make_vehicle(), make_user())
        for created, raw, told in ((False, False, True), (True, False, False), (False, True, False)):
            lot._channel_prev = {'status': 'x'}
            with self.subTest(created=created, raw=raw), patch('telegram_bot.channel.on_object_changed') as changed:
                signals.on_listing_changed(type(lot), lot, created=created, raw=raw)
                self.assertIs(changed.called, told)
            ad = make_local_listing(lot.seller)
            ad._channel_prev = {'status': 'x'}
            with patch('telegram_bot.channel.on_local_listing_changed') as changed:
                signals.on_local_listing_saved(type(ad), ad, created=created, raw=raw)
                self.assertIs(changed.called, told)
        with patch('telegram_bot.channel.on_object_changed') as changed:
            signals.on_listing_changed(type(lot), lot, created=False)
            changed.assert_not_called()

    def test_attempts_of_a_change(self):
        from aiogram.exceptions import TelegramRetryAfter
        error = TelegramRetryAfter(method=MagicMock(), message='x', retry_after=5)
        for retries, again in ((0, True), (2, True), (3, False), (4, False)):
            task = SimpleNamespace(request=SimpleNamespace(retries=retries), max_retries=3, retry=MagicMock(side_effect=KeyError))
            with self.subTest(retries=retries):
                try:
                    tasks._run_change(task, 1, 1, 'update', MagicMock(side_effect=error))
                except KeyError:
                    pass
                self.assertIs(task.retry.called, again)


class DigestTests(CleanCacheTestCase):
    def test_number_of_lots(self):
        lots = MagicMock()
        for name in ('filter', 'exclude', 'select_related', 'order_by'):
            getattr(lots, name).return_value = lots
        lots.iterator.side_effect = lambda **_: iter('abcd')
        with patch('saved_searches.lot_alerts.alertable_lots', return_value=lots), patch('saved_searches.lot_alerts._turnkey_total_usd', return_value='5'), \
                override_settings(TELEGRAM_CHANNEL_ID='@m'):
            for chat, limit, taken in (('@m', 2, 2), ('@m', 0, 0), ('@m', 9, 4), ('@z', 9, 0), ('@a', 9, 0), ('', 9, 0)):
                with self.subTest(chat=chat, limit=limit), patch('telegram_bot.digest.channel.pick_channel', return_value=(chat, '')):
                    self.assertEqual(len(digest.pick_lots(limit)), taken)

    def test_from_which_minute(self):
        local = timezone.localtime().replace(hour=12, minute=0, second=0, microsecond=0)
        config = ChannelPublishingSettings(digest_enabled=True, digest_time=local.time())
        for shift, due in ((-1, False), (0, True), (1, True)):
            with self.subTest(shift=shift), patch('telegram_bot.digest.ChannelPublishingSettings.load', return_value=config), \
                    patch('telegram_bot.digest.timezone.localtime', return_value=local + timedelta(seconds=shift)), \
                    patch('telegram_bot.digest.channel._publish_blocker', return_value='closed'):
                self.assertEqual(digest.run_digest()['reason'], 'closed' if due else 'not_due')

    def test_when_telegram_asks_to_wait(self):
        from aiogram.exceptions import TelegramRetryAfter
        now, row = timezone.now(), DailyDigest.objects.create(date=timezone.localdate(), attempts=1)
        with patch('django.utils.timezone.now', return_value=now), patch('telegram_bot.provider.get_telegram_provider') as provider:
            provider.return_value.send_message.side_effect = TelegramRetryAfter(method=MagicMock(), message='x', retry_after=30)
            digest._send(row, '@m', 'x')
        row.refresh_from_db()
        self.assertEqual((row.status, row.retry_at), (digest.S.QUEUED, now + timedelta(seconds=31)))


class MenuTests(CleanCacheTestCase):
    def test_counters(self):
        for count, tail in ((0, ''), (1, ' · 1'), (5, ' · 5')):
            with self.subTest(count=count):
                self.assertEqual(menu._go('btn_menu_find', 'find', count).text, texts.get_text('btn_menu_find') + tail)
                self.assertEqual(master_menu.go('btn_ms_feed', 'feed', 1, count).text, texts.get_text('btn_ms_feed') + tail)

    def test_an_unknown_message(self):
        with patch('telegram_bot.menu.c2c_enabled', return_value=False):
            for text, key in (('/sell', 'ad_closed'), ('/myads@bot 5', 'ad_closed'), ('/zzz', 'menu_unknown'), ('/', 'menu_unknown'), ('/ ', 'menu_unknown'), ('привіт', 'menu_unknown')):
                with self.subTest(text=text):
                    self.assertEqual(menu.unknown(5, text).text, texts.get_text(key))

    def test_account(self):
        make_user(telegram_id=5)
        for phone in ('+380501234567', ''):
            with self.subTest(phone=phone), patch('telegram_bot.menu.verified_phone', return_value=phone):
                self.assertIs(any('phone' in name for name in pressed(menu.account(5))), not phone)

    def test_newest_first(self):
        owner = make_user()
        ads = [make_local_listing(owner, price=1000 + number) for number in range(menu.LIST_SIZE + 1)]
        shown = menu.fresh(5).text
        self.assertNotIn(formatting.format_price(ads[0].price), shown)
        self.assertLess(shown.index(formatting.format_price(ads[-1].price)), shown.index(formatting.format_price(ads[1].price)))

    def test_text_of_a_request(self):
        most, data = master_menu.TEXT_MAX, {'car_make': '', 'car_model': '', 'car_year': None}
        for size, cut in ((most, False), (most + 1, True)):
            with self.subTest(size=size):
                self.assertIs('…' in master_menu._about({**data, 'description': 'x' * size})[0], cut)

    def test_until_which_day(self):
        ad = make_local_listing(make_user(), expires_at=timezone.now())
        for status, expires, shown in (('active', True, True), ('hidden', True, True), ('sold', True, False), ('active', False, False)):
            ad.status, ad.expires_at = status, timezone.now() if expires else None
            with self.subTest(status=status, expires=expires):
                self.assertIs(f'{timezone.localtime():%d.%m.%Y}' in my_ads._card(ad).text, shown)

    def test_linking(self):
        for state, linked in ((linking.OK, True), (linking.ALREADY, True), (linking.INVALID, False)):
            screen = linking._answer(state)
            with self.subTest(state=state):
                self.assertEqual((screen.home, screen.ask_contact), (not linked, linked))
        for user, token in ((None, None), (None, 'x'), (SimpleNamespace(telegram_id=None), None)):
            self.assertEqual(linking._state(user, token, 5), linking.INVALID)

    def test_a_link_ends_at_its_minute(self):
        now = timezone.now()
        with patch('django.utils.timezone.now', return_value=now):
            for used, shift, good in ((False, 1, True), (False, 0, False), (True, 1, False)):
                with self.subTest(used=used, shift=shift):
                    self.assertIs(TelegramLinkToken(used=used, expires_at=now + timedelta(seconds=shift)).is_valid(), good)

    def test_sms_is_off(self):
        for enabled in (False, True):
            with self.subTest(enabled=enabled), override_settings(SMS_VERIFY_ENABLED=enabled), self.assertRaises(phone_verify.NotConfigured) as refused:
                next(c for c in vars(phone_verify).values() if isinstance(c, type) and '_check' in vars(c))()._check()
            self.assertIs('SMS_VERIFY_ENABLED' in str(refused.exception), not enabled)


class ModerationTests(CleanCacheTestCase):
    def test_a_phone_that_is_not_the_account_one(self):
        ad = make_local_listing(make_user())
        for phone, confirmed, warned in (('+380501111111', '+380501111111', False), ('+380501111112', '+380501111111', True), ('+380501111110', '+380501111111', True),
                                         ('+380501111111', '', True), ('', '+380501111111', False)):
            ad.contact_phone = phone
            with self.subTest(phone=phone, confirmed=confirmed), patch('telegram_bot.moderation.verified_phone', return_value=confirmed), \
                    patch('telegram_bot.moderation.collect_hints', return_value={ad.pk: []}):
                self.assertEqual(len(moderation._warnings(ad)), int(warned))

    def test_an_answer_when_the_ad_changed(self):
        ad, moderator = make_local_listing(make_user(), status='pending'), make_moderator()
        self.assertTrue(pressed(moderation._done('x')))
        with patch('telegram_bot.moderation.approve_listing', side_effect=moderation.ListingNotReadyError('не готово')):
            self.assertIn('не готово', moderation.approve(moderator, ad.pk, 'x').text)
        type(ad).objects.all().delete()
        self.assertEqual(pressed(moderation._done('x')), [])


class AdminTextTests(CleanCacheTestCase):
    def test_a_stored_text_wins(self):
        from telegram_bot.models import BotText
        BotText.objects.update_or_create(key='search_ask', defaults={'text': 'ВЛАСНИЙ'})
        cache.clear()
        for _ in range(2):
            self.assertEqual(texts.get_text('search_ask'), 'ВЛАСНИЙ')
        with patch('telegram_bot.texts._stored', side_effect=OSError), self.assertLogs('telegram_bot', 'WARNING'):
            self.assertNotEqual(texts.get_text('search_ask'), 'ВЛАСНИЙ')

    def test_price_and_card(self):
        self.assertEqual([formatting.format_price(value) for value in (Decimal('12.50'), Decimal('12.00'), Decimal('-0.50'))], ['12.50', '12', '-0.50'])
