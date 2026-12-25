"""Moderation of private ads in the bot, by real updates through the webhook. Only the Telegram API is replaced."""
from unittest import mock

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMediaGroup, SendMessage, SendPhoto
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile

from audit.models import AuditAction, AuditLog
from local_listings.models import LocalListing, LocalListingImage, RejectionTemplate
from local_listings.services import listing_version
from telegram_bot.models import ChannelPost, ChannelPublishingSettings
from telegram_bot.tests import TG_USER_ID
from telegram_bot.tests_ads import Status, jpeg
from telegram_bot.tests_menu import MenuCase
from tests.factories import make_local_listing, make_user
from users.services import assign_role


class ModerationCase(MenuCase):
    def setUp(self):
        super().setUp()
        assign_role(self.user, 'moderator')
        get_user_model().objects.filter(pk=self.user.pk).update(telegram_id=TG_USER_ID)  # linked after the appointment
        self.seller = make_user()
        self.ad = self.pending()

    def pending(self, photos=1, **kw):
        ad = make_local_listing(self.seller, status=Status.PENDING, city=self.city, region=self.region, **kw)
        for number in range(photos):
            LocalListingImage.objects.create(
                listing=ad, image=ContentFile(jpeg(), f'{number}.jpg'), is_primary=number == 0)
        return ad

    def fresh(self, ad=None):
        return LocalListing.objects.get(pk=(ad or self.ad).pk)

    def ok(self, ad=None) -> str:
        return f'md:ok:{(ad or self.ad).pk}:{listing_version(self.fresh(ad))}'

    def press(self, data, **kw):
        with mock.patch('telegram_bot.tasks.publish_to_channel.delay') as self.published, \
                mock.patch('integrations.tasks.send_notification.delay'), \
                self.captureOnCommitCallbacks(execute=True):
            return super().press(data, **kw)


class QueueTest(ModerationCase):
    def test_menu_shows_how_many_ads_wait(self):
        self.say('/start')
        self.assertIn('md:next:0:', self.buttons())
        self.assertIn('🛡 Перевірка оголошень · 1', self.labels())

    def test_card_has_the_photo_the_data_and_the_decisions(self):
        text = self.press('md:next:0:')
        self.assertIn('Toyota Camry 2020', text)
        self.assertIn('500 000 UAH', text)
        self.assertIn('Седан', text)
        self.assertEqual([type(m) for m in self.sent if isinstance(m, SendPhoto | SendMediaGroup)], [SendPhoto])
        self.assertIsInstance(self.shown()[-1], SendMessage)  # below the photo, not in the old message
        self.assertEqual(self.buttons()[:3], [
            self.ok(), f'md:no:{self.ad.pk}:', f'md:next:{self.ad.pk}:'])
        self.assertIn(f'https://site.test/admin/local_listings/pendinglocallistingproxy/{self.ad.pk}/change/',
                      self.urls())

    def test_eleven_photos_are_an_album_and_a_photo(self):
        ad = self.pending(photos=11)
        self.press(f'md:next:{self.ad.pk}:')
        album, single = [m for m in self.sent if isinstance(m, SendPhoto | SendMediaGroup)]
        self.assertEqual((len(album.media), type(single)), (10, SendPhoto))
        self.assertIn(f'md:no:{ad.pk}:', self.buttons())

    def test_hidden_numbers_and_the_phone_stay_out_of_the_chat(self):
        LocalListing.objects.filter(pk=self.ad.pk).update(
            vin='1HGCM82633A004352', plate_number='AA1234BB', contact_phone='+380501112233')
        text = self.press('md:next:0:')
        self.assertEqual(text.count('вказано, на сайті приховано'), 2)
        self.assertIn('Телефон +380*******33 не збігається', text)
        for secret in ('1HGCM82633A004352', 'AA1234BB', '380501112233'):
            self.assertNotIn(secret, text)
        LocalListing.objects.filter(pk=self.ad.pk).update(show_vin=True)
        self.assertIn('1HGCM82633A004352', self.press('md:next:0:'))

    def test_warnings_and_escaped_text(self):
        LocalListing.objects.filter(pk=self.ad.pk).update(
            description='<b>Дзвоніть</b> 050 111 22 33', vin='1HGCM82633A004352')
        self.pending(vin='1HGCM82633A004352')
        text = self.press('md:next:0:')
        self.assertIn('є контакти: телефон', text)
        self.assertIn('Той самий VIN в оголошенні на модерації', text)
        self.assertIn('&lt;b&gt;Дзвоніть&lt;/b&gt;', text)

    def test_long_description_with_emoji_fits_the_limit_of_telegram(self):
        description = 'a' + '🚗' * 4000
        LocalListing.objects.filter(pk=self.ad.pk).update(description=description)
        self.press('md:next:0:')
        parts = [m.text for m in self.sent if isinstance(m, SendMessage) and '🚗' in m.text]
        self.assertEqual(''.join(parts), description)
        for part in parts:
            self.assertLessEqual(len(part.encode('utf-16-le')) // 2, 4096)

    def test_skip_goes_round_the_queue(self):
        second = self.pending()
        self.press(f'md:next:{self.ad.pk}:')
        self.assertIn(f'md:no:{second.pk}:', self.buttons())
        self.press(f'md:next:{second.pk}:')
        self.assertIn(f'md:no:{self.ad.pk}:', self.buttons())

    def test_nothing_is_approved_without_all_the_photos(self):
        LocalListingImage.objects.update(image='missing.jpg')
        with self.assertLogs('telegram_bot.moderation', 'ERROR'):
            self.assertIn('Не вдалося показати фото: 1', self.press('md:next:0:'))
        self.assertEqual(self.buttons()[0], f'md:no:{self.ad.pk}:')

    def test_refusal_of_telegram_leaves_the_card_without_approval(self):
        error = TelegramBadRequest(method=mock.Mock(), message='PHOTO_INVALID')
        with mock.patch.object(Bot, 'send_photo', side_effect=error), \
                self.assertLogs('telegram_bot.moderation_handlers', 'WARNING'):
            self.assertIn('не прийняв фото', self.press('md:next:0:'))
        self.assertEqual(self.buttons()[:2], [f'md:no:{self.ad.pk}:', f'md:next:{self.ad.pk}:'])

    def test_empty_queue(self):
        LocalListing.objects.all().delete()
        self.assertIn('Усі оголошення перевірено', self.press('md:next:0:'))


class AccessTest(ModerationCase):
    def test_others_neither_see_nor_decide(self):
        self.user.groups.clear()
        self.say('/start')
        self.assertNotIn('md:next:0:', self.buttons())
        for data in ('md:next:0:', f'md:show:{self.ad.pk}:', self.ok(), f'md:no:{self.ad.pk}:',
                     f'md:why:{self.ad.pk}:0'):
            with self.subTest(data):
                self.assertEqual(self.press(data), '')
                self.assertIn('лише модератори', self.alert())
                self.assertEqual(self.fresh().status, Status.PENDING)

    def test_closed_access(self):
        users = get_user_model().objects.filter(pk=self.user.pk)
        for change in ({'is_staff': False}, {'is_banned': True}, {'telegram_id': None}):
            with self.subTest(change):
                before = {name: getattr(users.get(), name) for name in change}
                users.update(**change)
                self.press(self.ok())
                self.assertIn('лише модератори', self.alert())
                self.assertEqual(self.fresh().status, Status.PENDING)
                users.update(**before)

    def test_chat_linked_before_the_appointment_is_unlinked(self):
        user = make_user(telegram_id=TG_USER_ID + 1)
        assign_role(user, 'moderator')
        self.assertIsNone(get_user_model().objects.get(pk=user.pk).telegram_id)

    def test_group_chat_is_ignored(self):
        self.press(self.ok(), chat_type='group', chat_id=-100)
        self.assertEqual(self.fresh().status, Status.PENDING)

    def test_no_moderation_while_the_section_is_closed(self):
        with self.settings(C2C_ENABLED=False):
            self.press(self.ok())
        self.assertEqual(self.fresh().status, Status.PENDING)


class DecisionTest(ModerationCase):
    def test_approved_ad_goes_to_the_site_and_the_channel(self):
        ChannelPublishingSettings.objects.update_or_create(
            pk=1, defaults={'enabled': True, 'autopost_local_listings': True})
        with self.settings(TELEGRAM_CHANNEL_ID='@auto4u'):
            text = self.press(self.ok())
        self.assertIn('на сайті та надсилається в канал', text)
        ad = self.fresh()
        self.assertEqual((ad.status, ad.moderated_by), (Status.ACTIVE, self.user))
        self.published.assert_called_once_with(ChannelPost.objects.get(local_listing=ad).pk)
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.LISTING_APPROVE, actor=self.user).exists())

    def test_without_autopost_the_answer_says_so(self):
        self.assertIn('У канал не надсилається', self.press(self.ok()))
        self.assertEqual(self.fresh().status, Status.ACTIVE)
        self.published.assert_not_called()

    def test_ad_changed_after_the_card_is_shown_again(self):
        old = self.ok()
        LocalListing.objects.filter(pk=self.ad.pk).update(price='1')
        self.assertIn('Продавець змінив оголошення', self.press(old))
        self.assertEqual(self.fresh().status, Status.PENDING)
        self.assertEqual(self.buttons()[0], self.ok())

    def test_button_without_a_version_decides_nothing(self):
        self.press(f'md:ok:{self.ad.pk}:')
        self.assertEqual(self.fresh().status, Status.PENDING)

    def test_rejection_with_a_reason(self):
        reason = RejectionTemplate.objects.create(title='Чужі фото', text='Додайте власні фото авто.')
        self.press(f'md:no:{self.ad.pk}:')
        self.assertIn(f'md:why:{self.ad.pk}:{reason.pk}', self.buttons())
        self.assertIn('Додайте власні фото авто.', self.press(f'md:why:{self.ad.pk}:{reason.pk}'))
        ad = self.fresh()
        self.assertEqual((ad.status, ad.rejection_reason), (Status.REJECTED, 'Додайте власні фото авто.'))

    def test_unknown_reason_asks_again(self):
        for value in ('999999', 'abc'):
            with self.subTest(value):
                self.assertIn('Чому відхилити', self.press(f'md:why:{self.ad.pk}:{value}'))
                self.assertEqual(self.fresh().status, Status.PENDING)

    def test_decided_ad_is_not_decided_again(self):
        old = self.ok()
        LocalListing.objects.filter(pk=self.ad.pk).update(status=Status.REJECTED)
        for data in (old, f'md:why:{self.ad.pk}:0', f'md:no:{self.ad.pk}:'):
            with self.subTest(data):
                self.assertIn('вже не на перевірці', self.press(data))
                self.assertEqual(self.fresh().status, Status.REJECTED)
