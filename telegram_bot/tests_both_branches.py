"""Both answers of the bot's conditions: what a screen shows, and what it shows when the condition is not met."""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from instagram import service as instagram
from integrations import lot_collect
from local_listings.models import LocalListing
from telegram_bot import (
    ad_editor,
    ad_form,
    ad_tasks,
    car_search,
    linking,
    master_menu,
    menu,
    moderation,
    my_ads,
    provider,
    search_handlers,
)
from telegram_bot.texts import get_text
from tests.base import CleanCacheTestCase
from tests.factories import make_local_listing, make_pro, make_user
from vehicles.models import VehicleMake, VehicleModel


def names(screen_or_rows):
    return [item.text for row in getattr(screen_or_rows, 'rows', screen_or_rows) for item in row]


class MenuTests(CleanCacheTestCase):
    def test_count_on_a_button(self):
        self.assertEqual([menu._go('btn_menu_find', 'find', count).text.count(' · ') for count in (0, 1, 7)], [0, 1, 1])

    def test_the_account(self):
        for phone in ('+380501234567', ''):
            with self.subTest(phone=phone), patch('telegram_bot.menu.linked_user', return_value=make_user()), patch('telegram_bot.menu.verified_phone', return_value=phone):
                screen = menu.account(1)
                self.assertIs(get_text('btn_menu_phone') in names(screen), not phone)
                self.assertIn(get_text('menu_phone_yes' if phone else 'menu_phone_no'), screen.text)

    def test_search_button_under_the_newest(self):
        make_local_listing(make_user())
        for opened in (True, False):
            with self.subTest(opened=opened), patch('telegram_bot.menu.c2c_enabled', return_value=opened):
                self.assertIs(get_text('btn_menu_find') in names(menu.fresh(1)), opened)

    def test_unlink(self):
        make_user(telegram_id=77)
        for chat, key in ((78, 'unlink_not_linked'), (77, 'unlink_ok'), (77, 'unlink_not_linked')):
            with self.subTest(chat=chat, key=key):
                self.assertEqual(menu.unlink(chat).text, get_text(key))

    def test_answer_to_a_link(self):
        for state in (linking.OK, linking.ALREADY, 'expired'):
            with self.subTest(state=state), patch('telegram_bot.linking.get_text', side_effect=str):
                screen = linking._answer(state)
                self.assertEqual((screen.ask_contact, screen.home), (state != 'expired', state == 'expired'))


class MasterTests(CleanCacheTestCase):
    def test_home(self):
        profile = make_pro()
        for feed in (True, False):
            for booking in (True, False):
                with self.subTest(feed=feed, booking=booking), patch('telegram_bot.master_menu._feed_open', return_value=feed), \
                        patch('telegram_bot.master_menu.module_enabled', return_value=booking), patch('telegram_bot.master_menu.link_rows', side_effect=lambda key, *_: [[SimpleNamespace(text=key)]]):
                    shown = names(master_menu.home(profile))
                    self.assertIs(any(text.startswith(get_text('btn_ms_feed')) for text in shown), feed)
                    self.assertIs('btn_ms_calendar' in shown, booking)
                    self.assertEqual(len(master_menu._feed_row(profile)), int(feed))

    def test_a_long_description_is_cut(self):
        limit = master_menu.TEXT_MAX
        for length, cut in ((limit, False), (limit + 1, True)):
            with self.subTest(length=length):
                shown = master_menu._about({'car_make': '', 'car_model': '', 'car_year': None, 'description': 'x' * length})
                self.assertEqual((len(shown), shown[0].endswith('…'), shown[0].count('x')), (1, cut, limit))


class AdTests(CleanCacheTestCase):
    def test_long_answers_are_cut(self):
        limit = ad_editor.PREVIEW_VALUE_MAX
        for length in (limit, limit + 1):
            with self.subTest(length=length), patch('telegram_bot.ad_editor.ad_form.shown', return_value='x' * length):
                self.assertEqual(ad_editor._shown(None, {'data': {}, 'photos': []}), 'x' * limit + '…' * (length - limit))

    def test_photo_question(self):
        for photos, note, count, tools in (([], '', False, False), (['a'], '', True, True), (['a'], 'added', False, True)):
            draft = {'data': {}, 'photos': photos, 'field': ad_form.PHOTOS, 'consents': [], 'quick': False}
            with self.subTest(photos=photos, note=note):
                screen = ad_editor._question(draft, note)
                self.assertIs(get_text('ad_current', value=ad_editor._shown(ad_editor.STEP_BY_FIELD[ad_form.PHOTOS], draft)) in screen.text, count)
                self.assertIs(get_text('btn_ad_photo_undo') in names(screen), tools)

    def test_no_way_back_from_the_first_question(self):
        steps = ad_form.asked_steps({})
        for step, back in ((steps[0], False), (steps[1], True)):
            with self.subTest(step=step.field):
                screen = ad_editor._question({'data': {}, 'photos': [], 'field': step.field, 'consents': [], 'quick': False})
                self.assertIs(get_text('btn_ad_back') in names(screen), back)

    def test_ticks_of_the_consents(self):
        every = list(ad_form.CONSENTS)
        for ticked in ([], every[:1], every):
            with self.subTest(ticked=ticked):
                shown = names(ad_editor._preview({'data': {}, 'photos': [], 'consents': ticked, 'quick': False}))
                self.assertEqual((sum(text.startswith('☑') for text in shown), sum(text.startswith('☐') for text in shown)), (len(ticked), len(every) - len(ticked)))

    def test_models_as_buttons(self):
        make, step = VehicleMake.objects.create(name='Zzz', slug='zzz'), ad_editor.STEP_BY_FIELD['model_id']
        for total in (ad_form.MAX_OPTIONS, ad_form.MAX_OPTIONS + 1):
            for number in range(VehicleModel.objects.filter(make=make).count(), total):
                VehicleModel.objects.create(make=make, name=f'M{number}', slug=f'm{number}')
            with self.subTest(total=total):
                self.assertEqual(len(ad_form.options(step, {'make_id': make.pk})), total if total == ad_form.MAX_OPTIONS else 0)

    def test_names_that_begin_so_come_first(self):
        for name in ('Azzq', 'Zzqa'):
            VehicleMake.objects.create(name=name, slug=name.lower())
        self.assertEqual([name for _, name in ad_form._find_make('zzq', {}).options], ['Zzqa', 'Azzq'])

    def test_mileage(self):
        for typed, saved in (('1,5 тис', '1500'), ('150000', '150000'), ('150 тис', '150000'), ('1,2345 тис', '1234.5000')):
            with self.subTest(typed=typed):
                self.assertEqual(ad_form._typed_mileage(typed), saved)

    def test_words_about_the_next_car(self):
        for more in (True, False):
            with self.subTest(more=more), patch('telegram_bot.ad_tasks._close_draft', return_value=more), patch('telegram_bot.ad_tasks._notify') as sent:
                ad_tasks._finish(1, 't', make_local_listing(make_user()))
                self.assertIs(get_text('ad_next') in sent.call_args.args[1], more)

    def test_last_day_on_the_card(self):
        until = timezone.now()
        for status in LocalListing.Status.values:
            for date in (until, None):
                ad = make_local_listing(make_user(), status=status)
                ad.expires_at = date
                with self.subTest(status=status, date=date):
                    shown = date is not None and status in ('active', 'hidden')
                    self.assertIs(get_text('my_until', date=f'{timezone.localtime(until):%d.%m.%Y}') in my_ads._card(ad).text, shown)

    def test_similar_cars_only_when_nothing_fits(self):
        for filters, found, similar in (({}, 0, False), ({'search': 'x'}, 1, False), ({'search': 'x'}, 0, True)):
            answer = SimpleNamespace(count=lambda found=found: found)
            with self.subTest(filters=filters, found=found), patch('telegram_bot.car_search.apply_local_listing_filters', return_value=answer) as search:
                car_search._found(filters)
                self.assertIs(any(call.kwargs.get('similar') for call in search.call_args_list), similar)


class ModeratorTests(CleanCacheTestCase):
    def test_next_only_when_someone_waits(self):
        for waiting in (True, False):
            with self.subTest(waiting=waiting), patch('telegram_bot.moderation.queue') as queue:
                queue.return_value.exists.return_value = waiting
                self.assertEqual(names(moderation._done('x')), [get_text('btn_md_more')] * waiting)

    def test_yes_and_no(self):
        self.assertEqual([moderation._shown(SimpleNamespace(flag=value), 'flag') for value in (True, False, None, '')], [get_text('btn_yes'), get_text('btn_no'), '', ''])


class SearchTests(SimpleTestCase):
    def test_list_and_card(self):
        self.assertEqual(search_handlers._list([]).text, get_text('ss_empty'))
        for notify, sign, key, action in ((True, '🔔', 'ss_card', 'btn_ss_pause'), (False, '⏸', 'ss_card_paused', 'btn_ss_resume')):
            search = SimpleNamespace(pk=1, name='x', notify=notify)
            with self.subTest(notify=notify):
                screen = search_handlers._list([search])
                self.assertEqual((names(screen), screen.text), ([f'{sign} x'], get_text('ss_list')))
                card = search_handlers._card(search)
                self.assertEqual((names(card)[0], card.text), (get_text(action), get_text(key, name='x')))


class SendTests(SimpleTestCase):
    def test_nobody_to_send_to(self):
        for sender, call in ((provider.RealTelegramProvider, '_call'), (provider.DemoTelegramProvider, '_record')):
            for method, payload in (('send_message', 'text'), ('send_photo', 'photo')):
                record = SimpleNamespace(ok=True)
                with self.subTest(sender=sender.__name__, method=method), patch.object(sender, call, return_value=record) as out:
                    bot = sender.__new__(sender)
                    self.assertEqual(getattr(bot, method)('', payload).reason, provider.NOT_CONFIGURED)
                    out.assert_not_called()
                    self.assertIs(getattr(bot, method)('@a', payload), record)


class OutsideTests(CleanCacheTestCase):
    def test_photos_of_a_lot_need_the_right_to_them(self):
        for allowed in (True, False):
            source = SimpleNamespace(photos_allowed=allowed)
            with self.subTest(allowed=allowed), patch('integrations.lot_collect.import_lot', return_value=(None, SimpleNamespace(pk=0), None)) as saved, \
                    patch('integrations.lot_collect.Listing'):
                lot_collect._create_lot(source, SimpleNamespace(seen_at=lambda: None, is_demo=False), SimpleNamespace(external_id='1', source_url=''), {}, None)
                self.assertIs(saved.call_args.kwargs['photo_source'], source if allowed else None)

    def test_states_of_an_instagram_container(self):
        S = instagram.S
        for state, result, called in (('FINISHED', 'published', '_publish'), ('IN_PROGRESS', 'waits', '_wait'), ('EXPIRED', 'again', '_retry'), ('PUBLISHED', S.UNKNOWN, '_move'),
                                      ('ERROR', 'failed', '_fail'), ('A', 'failed', '_fail'), ('Z', 'failed', '_fail')):
            post = SimpleNamespace(pk=1, fingerprint='f', details='', container_id='c', polls=0)
            answers = {'_publish': 'published', '_wait': 'waits', '_retry': 'again', '_move': True, '_fail': 'failed'}
            with self.subTest(state=state), patch('instagram.service.content.fingerprint', return_value='f'), \
                    patch.multiple('instagram.service', **{name: lambda *_, value=value, **__: value for name, value in answers.items() if name != called}), \
                    patch(f'instagram.service.{called}', return_value=answers[called]) as step:
                self.assertEqual(instagram._check_container(SimpleNamespace(container_status=lambda _, state=state: state), post, None), result)
                step.assert_called_once()
