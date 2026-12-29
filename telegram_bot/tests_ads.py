"""Partner ads in the bot, by real updates through the webhook. Only the Telegram API is replaced."""
import io
import json
from contextlib import contextmanager
from unittest import mock

from aiogram import Bot
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import EditMessageText, GetFile, SendMessage
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework import serializers
from rest_framework.throttling import SimpleRateThrottle

from local_listings.models import ListingPriceHistory, LocalListing, SoldWhereOption
from telegram_bot import ad_dialog, ad_editor, ad_form, ad_tasks
from telegram_bot.ad_dialog import claim_key, locked_state
from telegram_bot.ad_tasks import submit_ad
from telegram_bot.models import unlink_telegram
from telegram_bot.tests import BOT_TOKEN, TG_USER_ID, WEBHOOK_SECRET, BotRuntimeTestCase
from tests.factories import make_catalog, make_local_listing, make_region_city, make_staff, make_user
from users.services import anonymize_user

Status = LocalListing.Status


def jpeg() -> bytes:
    out = io.BytesIO()
    Image.new('RGB', (40, 30), 'red').save(out, 'JPEG')
    return out.getvalue()


def rates(**changes):
    return mock.patch.object(SimpleRateThrottle, 'THROTTLE_RATES', {**SimpleRateThrottle.THROTTLE_RATES, **changes})


class AdsCase(BotRuntimeTestCase):
    def setUp(self):
        super().setUp()
        self.region, self.city = make_region_city()
        self.make, self.model = make_catalog('Skoda', 'Fabia')
        self.user = make_user(telegram_id=TG_USER_ID)
        self.updates = 0
        self.download = mock.AsyncMock(side_effect=lambda file_id: io.BytesIO(jpeg()))
        # Every update builds a Bot, and its TLS context takes half a second: a form is thirty updates.
        for patcher in (mock.patch.object(Bot, 'download', self.download),
                        mock.patch('aiogram.client.session.aiohttp.ssl.create_default_context')):
            patcher.start()
            self.addCleanup(patcher.stop)

    def push(self, chat_type='private', chat_id=None, **update):
        self.updates += 1
        chat = {'id': chat_id or TG_USER_ID, 'type': chat_type}
        sender = {'id': TG_USER_ID, 'is_bot': False, 'first_name': 'Test'}
        message = {'message_id': self.updates, 'date': 1_700_000_000, 'chat': chat}
        if 'press' in update:
            body = {'callback_query': {'id': '1', 'from': sender, 'chat_instance': '1', 'data': update['press'],
                                       'message': {**message, 'text': 'x'}}}
        else:
            body = {'message': {**message, 'from': sender, **update}}
        self.sent.clear()
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET=WEBHOOK_SECRET,
                           SITE_URL='https://site.test'), self.assertNoLogs('telegram_bot.views', 'ERROR'):
            self.client.post(self.URL, data=json.dumps({'update_id': self.updates, **body}),
                             content_type='application/json', HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=WEBHOOK_SECRET)
        return self.text()

    def say(self, text, **kw):
        entities = [{'type': 'bot_command', 'offset': 0, 'length': len(text)}] if text.startswith('/') else []
        return self.push(text=text, entities=entities, **kw)

    def press(self, data, **kw):
        return self.push(press=data, **kw)

    def photo(self, file_id='f1', album=''):
        extra = {'media_group_id': album} if album else {}
        return self.push(photo=[{'file_id': file_id, 'file_unique_id': file_id, 'width': 9, 'height': 9,
                                 'file_size': 1000}], **extra)

    def shown(self):
        return [m for m in self.sent if isinstance(m, SendMessage | EditMessageText)]

    def text(self) -> str:
        return '\n'.join(m.text for m in self.shown())

    def alert(self) -> str:
        return next((m.text for m in self.sent if getattr(m, 'show_alert', None)), '')

    def buttons(self) -> list[str]:
        """callback_data of the buttons on the last screen"""
        markup = self.shown()[-1].reply_markup
        return [b.callback_data for row in markup.inline_keyboard for b in row if b.callback_data] if markup else []

    def state(self) -> dict:
        return cache.get(f'tg:ads:{TG_USER_ID}') or {}

    ANSWERS = (
        '2015', '100 000', 'ad:set:fuel_type:petrol', 'ad:skip:engine_cc:', 'ad:set:transmission:manual',
        'ad:set:body_type:hatchback', 'ad:set:drive_type:front', 'ad:set:color:black', 'ad:set:condition:used',
        'ad:set:customs_cleared:true', 'ad:set:accident:false', 'ad:skip:import_origin:', 'ad:skip:vin:',
        '12 500,50', 'ad:set:currency:USD', 'ad:set:price_type:fixed',
    )

    def fill(self, photos=1):
        """From /sell to the preview, without the two marks."""
        self.say('/sell')
        self.say('Skoda')
        self.press(f'ad:set:model_id:{self.model.pk}')
        for answer in self.ANSWERS:
            if answer.startswith('ad:'):
                self.press(answer)
            else:
                self.say(answer)
        self.press(f'ad:set:city:{self.city.pk}')
        self.say('Гарний <b>стан</b>')
        for n in range(photos):
            self.photo(f'f{n}')
        return self.press('ad:photos::done')

    def agree(self):
        self.press('ad:agree:agreed_to_rules:')
        self.press('ad:agree:legal_confirmed:')

    def send_ad(self):
        self.agree()
        return self.press('ad:send::')


class TypedMileageTest(SimpleTestCase):
    def test_thousands_and_fractions(self):
        step = ad_form.STEPS[[s.field for s in ad_form.STEPS].index('mileage_km')]
        for raw in ('85,000', '85.000 км', '85 000', '85 тис', '85,0 тис. км', '85000км'):
            with self.subTest(raw):
                self.assertEqual(ad_form.read_answer(step, raw), 85000)
        self.assertEqual(ad_form.read_answer(step, '1,500 тис'), 1500)


class CreateAdTest(AdsCase):
    @override_settings(LOCAL_LISTING_MIN_PHOTOS=1, LOCAL_LISTING_SALE_NOTICE='Податок <183>')
    def test_form_to_moderation(self):
        preview = self.fill(photos=2)
        self.assertIn('12 500.50', preview)
        self.assertIn('Гарний &lt;b&gt;стан&lt;/b&gt;', preview)
        self.assertIn('Податок &lt;183&gt;', preview)
        self.assertFalse(LocalListing.objects.exists())

        answer = self.send_ad()
        self.assertIn('надіслано на перевірку', answer)
        ad = LocalListing.objects.get()
        self.assertEqual((ad.owner, ad.status, ad.make, ad.model), (self.user, Status.PENDING, 'Skoda', 'Fabia'))
        self.assertEqual((ad.year, ad.mileage_km, str(ad.price), ad.currency), (2015, 100000, '12500.50', 'USD'))
        self.assertEqual((ad.city, ad.region, ad.description), (self.city, self.region, 'Гарний <b>стан</b>'))
        self.assertTrue(ad.agreed_to_rules and ad.legal_confirmed)
        self.assertEqual(ad.images.count(), 2)
        self.assertEqual([c.args for c in self.download.await_args_list], [('f0',), ('f1',)])
        self.assertEqual(self.state(), {})

    def test_marks_are_required(self):
        self.fill()
        self.press('ad:agree:agreed_to_rules:')
        self.press('ad:send::')
        self.assertIn('обидві позначки', self.alert())
        self.assertFalse(LocalListing.objects.exists())

    def test_wrong_answer_repeats_the_question(self):
        self.say('/sell')
        self.assertIn('нічого не знайшли', self.say('<Нема>'))
        self.assertIn('&lt;Нема&gt;', self.text())
        self.assertIn(f'ad:set:make_id:{self.make.pk}', self.say_and_buttons('Sko'))
        self.press(f'ad:set:make_id:{self.make.pk}')
        self.press(f'ad:set:model_id:{self.model.pk}')
        self.assertIn('Рік має бути між', self.say('1800'))
        self.assertEqual(self.state()['draft']['field'], 'year')

    def say_and_buttons(self, text):
        self.say(text)
        return self.buttons()

    def test_old_button_does_not_answer_another_question(self):
        self.say('/sell')
        self.press('ad:set:color:black')
        self.assertEqual(self.state()['draft']['data'], {})

    def test_usa_car_needs_a_vin(self):
        self.fill()
        self.press('ad:change:import_origin:')
        self.press('ad:set:import_origin:usa')
        self.assertNotIn('ad:skip:vin:', self.buttons())
        self.press('ad:skip:vin:')
        self.assertEqual(self.state()['draft']['field'], 'vin')
        self.say('1hgcm82633a004352')
        self.assertEqual(self.state()['draft']['field'], 'auction_history_url')
        self.press('ad:skip:auction_history_url:')
        self.send_ad()
        ad = LocalListing.objects.get()
        self.assertEqual((ad.import_origin, ad.vin), ('usa', '1HGCM82633A004352'))

    def test_unusual_body_is_asked_twice_but_accepted(self):
        self.model.usual_bodies = ['hatchback', 'wagon']
        self.model.save()
        self.fill()
        self.press('ad:change:body_type:')
        self.assertIn('Skoda Fabia</b> майже не буває з кузовом «Седан»', self.press('ad:set:body_type:sedan'))
        self.assertEqual(self.buttons(), ['ad:change:body_type:', 'ad:sure:body_type:sedan'])
        self.assertEqual(self.state()['draft']['data']['body_type'], 'hatchback')
        self.press('ad:sure:body_type:sedan')
        self.assertEqual(self.state()['draft']['data']['body_type'], 'sedan')

    def test_new_make_asks_for_the_model_again(self):
        other, _ = make_catalog('BMW', 'X5')
        self.fill()
        self.press('ad:change:make_id:')
        self.say('BMW')
        draft = self.state()['draft']
        self.assertEqual((draft['field'], draft['data']['make_id']), ('model_id', other.pk))
        self.assertNotIn('model_id', draft['data'])

    @override_settings(LOCAL_LISTING_MAX_PHOTOS=2, LOCAL_LISTING_MIN_PHOTOS=1)
    def test_photo_rules(self):
        self.fill(photos=0)
        self.assertIn('Недостатньо фото', self.text())
        self.photo('a', album='g')
        self.assertIn('Фото отримано', self.text())
        self.assertEqual(self.photo('b', album='g'), '')  # one answer for an album
        self.assertIn('Перевищено ліміт', self.photo('c', album='g'))
        self.assertEqual(self.state()['draft']['photos'], ['a', 'b'])
        document = {'file_id': 'd', 'file_unique_id': 'd', 'mime_type': 'application/pdf', 'file_size': 10}
        self.assertIn('не підходить', self.push(document=document))
        with self.settings(LOCAL_LISTING_PHOTO_MAX_SIZE_MB=1):
            self.assertIn('завеликий', self.push(document={**document, 'mime_type': 'image/png',
                                                           'file_size': 2 * 1024 * 1024}))
        self.press('ad:photos::undo')
        self.assertEqual(self.state()['draft']['photos'], ['a'])

    def test_file_that_is_not_a_picture_is_refused_and_the_draft_is_kept(self):
        self.download.side_effect = lambda file_id: io.BytesIO(b'%PDF')
        self.fill()
        self.assertIn('не надіслано', self.send_ad())
        self.assertFalse(LocalListing.objects.exists())
        draft = self.state()['draft']
        self.assertEqual((draft['sending'], draft['field']), ('', 'photos'))

    def test_contacts_in_the_description_are_refused_like_on_the_site(self):
        self.fill()
        self.press('ad:change:description:')
        self.say('Пишіть на ivan@mail.ua')
        with self.settings(ANTISPAM_MODE='hard'):
            self.assertIn('(email)', self.send_ad())
        self.assertFalse(LocalListing.objects.exists())
        self.assertEqual(self.state()['draft']['field'], 'description')

    @override_settings(RESILIENT_TASK_MAX_RETRIES=1)
    def test_network_failure_is_retried_then_opens_the_draft(self):
        self.fill()
        self.agree()
        with mock.patch.object(submit_ad, 'delay') as delay:
            self.press('ad:send::')
        self.sent.clear()
        self.download.side_effect = TelegramNetworkError(method=GetFile(file_id='f'), message='boom')
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN):
            with self.assertRaises(ConnectionError):  # apply() runs the retry as well
                submit_ad.apply(args=delay.call_args.args, throw=False)
        self.assertEqual(self.download.await_count, 2)
        self.assertEqual(self.text().count('технічна помилка'), 1)  # told once, after the last attempt
        self.assertEqual(self.state()['draft']['sending'], '')
        self.assertFalse(LocalListing.objects.exists())

    def test_broker_down_does_not_lock_the_draft(self):
        self.fill()
        self.agree()
        # the queue of the notices is the same one: the answer to the press is all the seller gets
        with mock.patch.object(submit_ad, 'delay', side_effect=OSError('broker')), \
                mock.patch('integrations.tasks.send_notification.delay', side_effect=OSError('broker')), \
                self.assertLogs('telegram_bot.ad_editor', 'ERROR'):
            answer = self.press('ad:send::')
        self.assertIn('технічна помилка', answer)
        self.assertNotIn('Надсилаємо', answer)
        self.assertIn('ad:send::', self.buttons())
        self.assertEqual(self.state()['draft']['sending'], '')

    def test_task_delivered_twice_creates_one_ad(self):
        self.fill()
        self.agree()
        with mock.patch.object(submit_ad, 'delay') as delay:
            self.press('ad:send::')
            self.assertIn('Надсилаємо', self.press('ad:send::'))  # the second press does not queue another task
        delay.assert_called_once()
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN):
            self.assertEqual(submit_ad.apply(args=delay.call_args.args).get(), 'sent')
            self.assertEqual(submit_ad.apply(args=delay.call_args.args).get(), 'stale')
        self.assertEqual(LocalListing.objects.count(), 1)

    def queued(self) -> tuple:
        """Arguments of the task after «send»; the task itself has not run."""
        self.fill()
        self.agree()
        with mock.patch.object(submit_ad, 'delay') as delay:
            self.press('ad:send::')
        self.sent.clear()
        return delay.call_args.args

    def run_task(self, args) -> str:
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN):
            return submit_ad.apply(args=args).get()

    def test_second_delivery_during_the_first_does_nothing(self):
        args = self.queued()
        cache.set(claim_key(args[1]), 0)
        self.assertEqual(self.run_task(args), 'duplicate')
        self.assertFalse(LocalListing.objects.exists())
        self.assertEqual(self.state()['draft']['sending'], args[1])
        self.assertEqual(self.sent, [])

    @override_settings(RESILIENT_TASK_MAX_RETRIES=1)
    def test_failed_download_of_a_second_delivery_keeps_the_mark_of_the_first(self):
        args = self.queued()
        cache.set(claim_key(args[1]), 0)
        self.download.side_effect = TelegramNetworkError(method=GetFile(file_id='f'), message='boom')
        with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN), self.assertRaises(ConnectionError):
            submit_ad.apply(args=args, throw=False)
        self.assertEqual(cache.get(claim_key(args[1])), 0)

    def test_retry_after_the_ad_was_created_closes_the_draft(self):
        args = self.queued()
        with mock.patch.object(ad_tasks, '_close_draft', side_effect=[TimeoutError('locked'), mock.DEFAULT],
                               wraps=ad_tasks._close_draft):
            with self.settings(TELEGRAM_BOT_TOKEN=BOT_TOKEN):
                submit_ad.apply(args=args, throw=False)  # runs the retry as well
        self.assertEqual(LocalListing.objects.count(), 1)
        self.assertEqual(self.download.await_count, 1)
        self.assertEqual(self.state(), {})
        self.assertEqual(self.text().count('надіслано на перевірку'), 1)

    def test_worker_died_after_the_ad_was_created(self):
        args = self.queued()
        with mock.patch.object(ad_tasks, '_finish'):
            self.run_task(args)
        with locked_state(TG_USER_ID) as state:
            state.draft['sending_until'] = 0
        self.assertIn('надіслано на перевірку', self.press('ad:send::'))
        self.assertEqual(self.state(), {})
        self.assertEqual(LocalListing.objects.count(), 1)

    def test_draft_started_meanwhile_is_kept(self):
        args = self.queued()

        def restart(file_id):
            with locked_state(TG_USER_ID) as state:
                state.draft['sending'] = ''
            return io.BytesIO(jpeg())

        self.download.side_effect = restart
        self.assertEqual(self.run_task(args), 'sent')
        self.assertIsNotNone(self.state()['draft'])

    def test_cancel_and_resume(self):
        self.say('/sell')
        self.say('Skoda')
        self.assertIn('незавершене', self.say('/sell'))
        self.assertIn('Модель', self.press('ad:resume::'))
        self.press('ad:cancel::')
        self.assertTrue(self.state())
        self.press('ad:drop::')
        self.assertEqual(self.state(), {})
        self.assertIn('немає', self.press('ad:send::'))

    def test_back_returns_to_the_previous_question(self):
        self.say('/sell')
        self.say('Skoda')
        self.assertIn('Марка', self.press('ad:back:model_id:'))
        self.assertIn('ad:next::', self.buttons())


class AccessTest(AdsCase):
    def test_unlinked_chat(self):
        unlink_telegram(self.user.pk)
        for text in (self.say('/sell'), self.say('/myads'), self.press('my:list:0:')):
            self.assertIn("прив'яжіть Telegram", text)

    def test_unlink_in_the_middle_stops_the_dialogue(self):
        self.say('/sell')
        unlink_telegram(self.user.pk)
        self.assertIn("прив'яжіть Telegram", self.say('Skoda'))
        self.assertEqual(self.state(), {})
        self.assertIn('«Skoda» нічого не знайдено', self.say('Skoda'))

    def test_ban_in_the_middle_stops_the_dialogue(self):
        self.fill()
        self.agree()
        type(self.user).objects.filter(pk=self.user.pk).update(is_banned=True)
        self.assertIn("прив'яжіть Telegram", self.press('ad:send::'))
        self.assertFalse(LocalListing.objects.exists())
        self.assertEqual(self.state(), {})

    def test_ban_after_sending_stops_the_task(self):
        self.fill()
        self.agree()
        with mock.patch.object(submit_ad, 'delay') as delay:
            self.press('ad:send::')
        type(self.user).objects.filter(pk=self.user.pk).update(is_banned=True)
        self.assertEqual(submit_ad.apply(args=delay.call_args.args).get(), 'no_access')
        self.assertFalse(LocalListing.objects.exists())

    def test_access_lost_during_the_download_stops_the_task(self):
        users = type(self.user).objects.filter(pk=self.user.pk)
        for change in ({'is_banned': True}, {'telegram_id': None}):
            with self.subTest(**change):
                cache.clear()
                users.update(is_banned=False, telegram_id=TG_USER_ID)
                self.fill()
                self.agree()
                with mock.patch.object(submit_ad, 'delay') as delay:
                    self.press('ad:send::')
                with mock.patch.object(ad_tasks, '_photos', side_effect=lambda ids: users.update(**change) and []):
                    self.assertEqual(submit_ad.apply(args=delay.call_args.args).get(), 'no_access')
                self.assertFalse(LocalListing.objects.exists())
                self.assertEqual(self.state(), {})

    def test_unlink_deletes_the_draft_after_the_commit(self):
        self.say('/sell')
        with self.captureOnCommitCallbacks() as callbacks:
            unlink_telegram(self.user.pk)
        self.assertTrue(self.state())
        for callback in callbacks:
            callback()
        self.assertEqual(self.state(), {})

    def test_step_that_waited_for_the_unlink_does_not_write_a_new_draft(self):
        real = ad_dialog.locked_state

        @contextmanager
        def unlinked_while_waiting(telegram_id):
            type(self.user).objects.filter(pk=self.user.pk).update(telegram_id=None)
            with real(telegram_id) as state:
                yield state

        with mock.patch.object(ad_dialog, 'locked_state', unlinked_while_waiting):
            self.assertIn("прив'яжіть Telegram", self.say('/sell'))
        self.assertEqual(self.state(), {})

    def test_anonymization_deletes_the_draft_after_the_commit(self):
        self.say('/sell')
        with self.captureOnCommitCallbacks() as callbacks:
            anonymize_user(self.user)
        self.assertTrue(self.state())
        for callback in callbacks:
            callback()
        self.assertEqual(self.state(), {})

    def test_cache_failure_does_not_break_the_unlink(self):
        with mock.patch.object(ad_dialog.cache, 'add', side_effect=OSError('redis')), \
                self.assertLogs('telegram_bot.ad_dialog', 'ERROR'), self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(unlink_telegram(self.user.pk))

    def test_draft_does_not_pass_to_another_account_of_the_chat(self):
        self.say('/sell')
        unlink_telegram(self.user.pk)
        make_user(telegram_id=TG_USER_ID)
        self.assertIn('немає', self.press('ad:resume::'))

    def test_section_off_for_staff_too(self):
        type(self.user).objects.filter(pk=self.user.pk).update(is_staff=True)
        ad = make_local_listing(self.user)
        with self.settings(C2C_ENABLED=False):
            self.press(f'my:delete_yes:{ad.pk}:')
            self.assertNotIn('/sell', self.say('/help'))
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.ACTIVE)

    def test_section_off(self):
        ad = make_local_listing(self.user)
        self.say('/sell')
        with self.settings(C2C_ENABLED=False):
            for text, answer in (('/sell', 'закритий'), ('/myads', 'закритий'), ('Skoda', 'Не зрозумів')):
                self.assertIn(answer, self.say(text))
            self.press(f'my:delete_yes:{ad.pk}:')
            self.assertIn('закритий', self.alert())
            self.assertNotIn('/sell', self.say('/help'))
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.ACTIVE)
        self.assertIn('/sell', self.say('/help'))

    @override_settings(C2C_PUBLIC_POSTING_ENABLED=False)
    def test_seeding_mode_is_for_staff(self):
        self.say('/sell')
        self.assertEqual(self.state(), {})
        self.assertIn('закритий', self.say('/myads'))
        self.assertNotIn('/sell', self.say('/help'))
        type(self.user).objects.filter(pk=self.user.pk).update(is_staff=True)
        self.assertIn('/sell', self.say('/help'))
        self.assertIn('Марка', self.say('/sell'))

    def test_groups_are_ignored(self):
        ad = make_local_listing(self.user)
        self.say('/sell')
        group = {'chat_type': 'supergroup', 'chat_id': -100500}
        for push, text in ((self.say, '/sell'), (self.say, '/myads'), (self.say, 'Skoda'),
                           (self.press, f'my:delete_yes:{ad.pk}:')):
            push(text, **group)
            self.assertEqual(self.sent, [])
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.ACTIVE)

    @override_settings(PHONE_VERIFICATION_REQUIRED=True)
    def test_phone_is_asked_for_and_then_the_form_opens(self):
        self.assertIn('Підтвердіть телефон', self.say('/sell'))
        self.assertTrue(self.shown()[-1].reply_markup.keyboard[0][0].request_contact)
        self.assertEqual(self.state(), {})
        type(self.user).objects.filter(pk=self.user.pk).update(
            verified_phone='+380501112233', phone_verified_at=timezone.now())
        self.assertIn('Марка', self.say('/sell'))

    @override_settings(EMAIL_VERIFICATION_REQUIRED=True)
    def test_email_must_be_verified(self):
        type(self.user).objects.filter(pk=self.user.pk).update(is_email_verified=False)
        self.assertIn('email', self.say('/sell'))
        self.assertEqual(self.state(), {})


class LoneLinkTest(AdsCase):
    """9.46: a link instead of the ad; the forwarded post itself is what the bot can read."""
    LINK = 'https://t.me/dealer_cars/123'

    def test_without_a_dialogue(self):
        for link in (self.LINK, 't.me/dealer_cars/123', 'https://cars.dealer.test/1'):
            with self.subTest(link=link):
                self.assertIn('Перешліть сюди свій допис', self.say(link))
        self.assertIn('ad:new::', self.buttons())

    def test_a_question_stays_open(self):
        self.say('/sell')
        self.assertIn('Перешліть сюди свій допис', self.say(self.LINK))
        self.assertEqual(self.state()['draft']['data'], {})
        self.assertNotIn('Перешліть', self.say('Skoda'))

    def test_a_link_with_words_is_not_a_lone_link(self):
        self.assertNotIn('Перешліть сюди свій допис', self.say(f'{self.LINK} що це'))


class LimitsTest(AdsCase):
    @override_settings(LOCAL_LISTING_MAX_ACTIVE=1)
    def test_limit_of_ads(self):
        self.fill()
        make_local_listing(self.user)
        self.assertIn('Досягнуто ліміт', self.send_ad())
        self.assertIn('Досягнуто ліміт', self.press('ad:restart::'))
        self.assertEqual(LocalListing.objects.count(), 1)

    def test_submission_rate(self):
        with rates(listing_create='1/hour'):
            self.fill()
            self.assertIn('на перевірку', self.send_ad())
            self.fill()
            self.assertIn('Забагато нових оголошень', self.send_ad())
        self.assertEqual(LocalListing.objects.count(), 1)

    def test_photo_rate_stops_before_the_download(self):
        self.fill()
        with rates(uploads='0/hour'):
            self.assertIn('Забагато завантажень', self.send_ad())
        self.download.assert_not_awaited()
        self.assertEqual(self.state()['draft']['sending'], '')

    def test_change_rate(self):
        ad = make_local_listing(self.user)
        with rates(user='1/hour'):
            self.press(f'my:hide:{ad.pk}:')
            self.assertIn('Забагато змін', self.press(f'my:show:{ad.pk}:'))
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.HIDDEN)


class MyAdsTest(AdsCase):
    def setUp(self):
        super().setUp()
        self.ad = make_local_listing(self.user, moderated_at=timezone.now())

    def status(self):
        self.ad.refresh_from_db()
        return self.ad.status

    def test_list_has_only_own_ads_with_status(self):
        make_local_listing(make_user())
        make_local_listing(self.user, status=Status.DELETED)
        self.assertIn('Ваші оголошення: 1', self.say('/myads'))
        self.assertEqual(self.buttons(), [f'my:open:{self.ad.pk}:', 'ad:new::', 'mn:home'])
        self.assertIn('Активне', self.shown()[-1].reply_markup.inline_keyboard[0][0].text)

    def test_pages(self):
        for _ in range(8):
            make_local_listing(self.user)
        self.say('/myads')
        self.assertIn('my:list:0:2', self.buttons())
        self.press('my:list:0:2')
        self.assertIn(f'my:open:{self.ad.pk}:', self.buttons())

    def test_foreign_ad_is_not_found_in_every_action(self):
        ad = make_local_listing(make_user(), price='500000')
        for action in ('open', 'price', 'description', 'hide', 'show', 'sold', 'sold_yes', 'delete', 'delete_yes'):
            with self.subTest(action):
                self.assertEqual(self.press(f'my:{action}:{ad.pk}:'), 'Оголошення не знайдено.')
                self.assertEqual(self.state(), {})
        ad.refresh_from_db()
        self.assertEqual((ad.status, str(ad.price)), (Status.ACTIVE, '500000.00'))

    def test_staff_do_not_reach_foreign_ads_either(self):
        unlink_telegram(self.user.pk)
        make_staff(superuser=True, telegram_id=TG_USER_ID)
        self.assertEqual(self.press(f'my:delete_yes:{self.ad.pk}:'), 'Оголошення не знайдено.')
        self.assertEqual(self.status(), Status.ACTIVE)

    def test_garbage_in_a_button(self):
        for data in ('my:open:abc:', 'my:nope:1:', 'ad:nope::', 'my:'):
            with self.subTest(data):
                self.press(data)
                self.assertEqual(self.alert(), 'Оголошення не знайдено.')
        self.assertEqual(self.press(f'my:open:{10 ** 30}:'), 'Оголошення не знайдено.')

    def test_new_price_goes_back_to_moderation(self):
        self.assertIn('знову піде на перевірку', self.press(f'my:price:{self.ad.pk}:'))
        self.assertIn('число', self.say('дорого').lower())
        self.assertEqual(self.status(), Status.ACTIVE)
        self.assertIn('Збережено', self.say('450 000'))
        self.assertEqual((self.status(), str(self.ad.price)), (Status.PENDING, '450000.00'))
        self.assertTrue(ListingPriceHistory.objects.filter(listing=self.ad, price='450000').exists())
        self.assertIn('нічого не знайдено', self.say('1'))  # the dialogue is over

    def test_new_description(self):
        self.press(f'my:description:{self.ad.pk}:')
        self.say('Новий опис')
        self.assertEqual((self.status(), self.ad.description), (Status.PENDING, 'Новий опис'))

    def test_hide_and_restore(self):
        self.press(f'my:hide:{self.ad.pk}:')
        self.assertEqual(self.status(), Status.HIDDEN)
        self.press(f'my:show:{self.ad.pk}:')
        self.assertEqual(self.status(), Status.ACTIVE)

    def test_restoring_an_ad_whose_vin_is_taken_sends_it_to_moderation(self):
        vin = '1HGCM82633A004352'
        LocalListing.objects.filter(pk=self.ad.pk).update(status=Status.HIDDEN, vin=vin)
        make_local_listing(make_user(), vin=vin)
        shown = self.press(f'my:show:{self.ad.pk}:')
        self.assertEqual(self.status(), Status.PENDING)
        self.assertIn(Status.PENDING.label, shown)

    def test_restoring_an_unapproved_ad_sends_it_to_moderation(self):
        ad = make_local_listing(self.user, status=Status.HIDDEN)
        self.press(f'my:show:{ad.pk}:')
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.PENDING)

    def test_sold(self):
        option = SoldWhereOption.objects.filter(is_active=True).first()
        self.press(f'my:sold:{self.ad.pk}:')
        self.assertEqual(self.status(), Status.ACTIVE)
        self.assertIn(f'my:sold_yes:{self.ad.pk}:{option.pk}', self.buttons())
        self.press(f'my:sold_yes:{self.ad.pk}:{option.pk}')
        self.assertEqual((self.status(), self.ad.sold_where), (Status.SOLD, option))
        self.assertNotIn(f'my:price:{self.ad.pk}:', self.buttons())

    def test_delete_needs_a_confirmation(self):
        self.assertIn('Видалити «Toyota Camry 2020»?', self.press(f'my:delete:{self.ad.pk}:'))
        self.assertEqual(self.status(), Status.ACTIVE)
        self.assertIn(f'my:delete_yes:{self.ad.pk}:', self.buttons())
        self.assertIn('видалено', self.press(f'my:delete_yes:{self.ad.pk}:'))
        self.assertEqual(self.status(), Status.DELETED)

    def test_ad_blocked_by_a_moderator(self):
        LocalListing.objects.filter(pk=self.ad.pk).update(status=Status.BLOCKED, blocked_reason='<скарга>')
        self.assertIn('&lt;скарга&gt;', self.press(f'my:open:{self.ad.pk}:'))
        self.assertEqual(self.buttons(), ['my:list:0:', 'mn:home'])
        for action in ('show', 'sold_yes', 'delete_yes'):
            self.press(f'my:{action}:{self.ad.pk}:')
            self.assertEqual(self.status(), Status.BLOCKED)
        self.press(f'my:price:{self.ad.pk}:')
        self.say('1')
        self.assertEqual((self.status(), str(self.ad.price)), (Status.BLOCKED, '500000.00'))


class StateTest(AdsCase):
    def test_lock_waits_and_gives_up(self):
        with mock.patch.object(ad_dialog, 'LOCK_WAIT_SECONDS', 0), locked_state(TG_USER_ID), \
                self.assertRaisesMessage(TimeoutError, 'locked'), locked_state(TG_USER_ID):
            self.fail('two writers at once')

    def test_forgotten_price_question_expires(self):
        ad = make_local_listing(self.user)
        with mock.patch('telegram_bot.my_ads.EDIT_SECONDS', -1):
            self.press(f'my:price:{ad.pk}:')
        self.assertIn('нічого не знайдено', self.say('1'))

    def test_draft_opens_again_if_the_worker_died(self):
        self.fill()
        self.agree()
        with mock.patch.object(submit_ad, 'delay'), mock.patch.object(ad_editor, 'SENDING_SECONDS', -1):
            self.press('ad:send::')
        self.assertIn('Перевірте оголошення', self.press('ad:resume::'))


class AdFormVolumeAndOriginTest(AdsCase):
    """9.65: the volume is asked in litres, the origin is one choice, the doors are not asked."""

    def test_litres_are_typed_and_shown_cc_is_stored(self):
        step = ad_form.STEP_BY_FIELD['engine_cc']
        for typed, cc in (('1,6', 1600), ('1598', 1598)):
            with self.subTest(typed=typed):
                self.assertEqual(ad_form.read_answer(step, typed), cc)
        self.assertEqual(ad_form.shown(step, {'engine_cc': 1598}), '1,6 л')
        with self.assertRaisesMessage(serializers.ValidationError, 'від 0,5 до 10'):
            ad_form.read_answer(step, '0,1')

    def test_the_volume_question_names_litres(self):
        self.say('/sell')
        self.say('Skoda')
        self.press(f'ad:set:model_id:{self.model.pk}')
        for answer in ('2015', '100 000'):
            self.say(answer)
        self.press('ad:set:fuel_type:petrol')
        self.assertIn('Об’єм двигуна, л', self.text())
        self.say('1,6')
        self.assertEqual(self.state()['draft']['data']['engine_cc'], 1600)

    def test_korea_asks_for_the_lot_and_leaves_the_vin_optional(self):
        self.fill()
        self.press('ad:change:import_origin:')
        self.press('ad:set:import_origin:korea')
        self.assertEqual(self.state()['draft']['field'], 'auction_history_url')
        self.press('ad:skip:auction_history_url:')
        self.send_ad()
        ad = LocalListing.objects.get()
        self.assertEqual((ad.import_origin, ad.vin, ad.doors), ('korea', '', None))

    def test_a_draft_begun_before_keeps_the_usa_mark(self):
        self.assertIs(ad_form.payload({'imported_from_usa': True})['imported_from_usa'], True)
        self.assertNotIn('imported_from_usa', ad_form.payload({'imported_from_usa': True, 'import_origin': 'korea'}))
        self.assertNotIn('doors', [step.field for step in ad_form.STEPS])
