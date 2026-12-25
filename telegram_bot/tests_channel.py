"""Task 5.2: publishing lots to the Telegram channel (ChannelPost, B2B rules, retries, autopost flag)."""
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from aiogram.exceptions import TelegramRetryAfter
from celery.exceptions import Retry
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import override_settings

from integrations.models import LotSource, OutboxMessage
from telegram_bot import channel
from telegram_bot.models import ChannelPost, ChannelPublishingSettings
from telegram_bot.models import ChannelPostStatus as S
from telegram_bot.provider import NotSentError, SendResult
from telegram_bot.tasks import publish_to_channel, release_stuck_channel_posts
from tests.base import CleanCacheTestCase
from tests.factories import make_listing, make_user, make_vehicle

PUBLIC = '@public'
B2B = '@b2b'
CONFIGURED = dict(TELEGRAM_MODE='demo', TELEGRAM_CHANNEL_ID=PUBLIC, TELEGRAM_B2B_CHANNEL_ID=B2B,
                  LOTS_ENABLED=True, B2B_ENABLED=True)
TASK_DELAY = 'telegram_bot.tasks.publish_to_channel.delay'
GET_PROVIDER = 'telegram_bot.provider.get_telegram_provider'


def _png() -> bytes:
    from io import BytesIO

    from PIL import Image
    buf = BytesIO()
    Image.new('RGB', (2, 2), 'red').save(buf, 'PNG')
    return buf.getvalue()


class FakeProvider:
    """Records calls; `photo`/`message` - SendResult or exception to raise."""

    def __init__(self, photo=None, message=None, mode='real', edit=None, caption=None, delete=None):
        self.photo_result = photo or SendResult(ok=True, message_id=11)
        self.message_result = message or SendResult(ok=True, message_id=22)
        self.edit_result = edit or SendResult(ok=True)  # 5.2b: edit/delete of a posted post
        self.caption_result = caption or SendResult(ok=True)
        self.delete_result = delete or SendResult(ok=True)
        self.calls = []
        self.mode = mode

    def _ret(self, value):
        if isinstance(value, BaseException):
            raise value
        return value

    def send_photo(self, chat_id, photo, caption='', buttons=None, parse_mode=None):
        self.calls.append(('photo', chat_id, caption))
        return self._ret(self.photo_result)

    def send_message(self, chat_id, text, buttons=None, parse_mode=None, demo_body=None):
        self.calls.append(('message', chat_id, text))
        return self._ret(self.message_result)

    def edit_message_text(self, chat_id, message_id, text, buttons=None, parse_mode=None):
        self.calls.append(('edit', chat_id, message_id, text, buttons))
        return self._ret(self.edit_result)

    def edit_message_caption(self, chat_id, message_id, caption, buttons=None, parse_mode=None):
        self.calls.append(('caption', chat_id, message_id, caption, buttons))
        return self._ret(self.caption_result)

    def delete_message(self, chat_id, message_id):
        self.calls.append(('delete', chat_id, message_id))
        return self._ret(self.delete_result)

    def resolution(self):
        return SimpleNamespace(mode=self.mode)


@override_settings(**CONFIGURED)
class ChannelTestCase(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.seller = make_user()

    def lot(self, **kw):
        return make_listing(make_vehicle(), self.seller, **kw)

    def publish(self, listing, provider=None):
        """request_publish + run the queued task (eager) with a fake provider."""
        provider = provider or FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider), self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(listing)
        post.refresh_from_db()
        return post, provider


class PickChannelTests(ChannelTestCase):
    def test_retail_goes_to_public_channel(self):
        self.assertEqual(channel.pick_channel(self.lot()), (PUBLIC, ''))

    def test_express_goes_only_to_b2b(self):
        self.assertEqual(channel.pick_channel(self.lot(is_express_buyout=True)), (B2B, ''))
        lot = self.lot(channel='wholesale', is_express_buyout=True)
        self.assertEqual(channel.pick_channel(lot), (B2B, ''))

    @override_settings(TELEGRAM_B2B_CHANNEL_ID='')
    def test_express_without_b2b_channel_is_not_public(self):
        self.assertEqual(channel.pick_channel(self.lot(is_express_buyout=True)), ('', 'no_b2b_channel'))

    @override_settings(B2B_ENABLED=False)
    def test_express_with_b2b_module_off_is_skipped(self):
        self.assertEqual(channel.pick_channel(self.lot(is_express_buyout=True)), ('', 'b2b_disabled'))

    def test_plain_wholesale_is_never_published(self):
        self.assertEqual(channel.pick_channel(self.lot(channel='wholesale')), ('', 'wholesale_not_published'))

    @override_settings(TELEGRAM_CHANNEL_ID='')
    def test_no_public_channel(self):
        self.assertEqual(channel.pick_channel(self.lot()), ('', 'no_channel'))

    def test_sold_lot_is_not_published(self):
        self.assertEqual(channel.pick_channel(self.lot(status='sold')), ('', 'sold'))


class PublishTests(ChannelTestCase):
    def test_posted_with_message_id(self):
        post, provider = self.publish(self.lot())
        self.assertEqual((post.status, post.chat_id, post.message_id), (S.POSTED, PUBLIC, 22))
        self.assertIsNotNone(post.posted_at)
        self.assertFalse(post.is_demo)
        self.assertEqual([c[:2] for c in provider.calls], [('message', PUBLIC)])

    def test_express_sent_to_b2b_only(self):
        post, provider = self.publish(self.lot(is_express_buyout=True))
        self.assertEqual(post.status, S.POSTED)
        self.assertEqual([c[1] for c in provider.calls], [B2B])

    @override_settings(TELEGRAM_B2B_CHANNEL_ID='')
    def test_express_without_b2b_is_skipped_and_not_sent(self):
        with mock.patch(TASK_DELAY) as delay:
            post, provider = self.publish(self.lot(is_express_buyout=True))
        self.assertEqual((post.status, post.reason, post.chat_id), (S.SKIPPED, 'no_b2b_channel', ''))
        self.assertEqual(provider.calls, [])
        delay.assert_not_called()

    def test_duplicate_request_sends_nothing(self):
        lot = self.lot()
        self.publish(lot)
        post, provider = self.publish(lot)
        self.assertEqual(provider.calls, [])
        self.assertEqual(ChannelPost.objects.filter(listing=lot).count(), 1)
        self.assertEqual(post.message_id, 22)

    def test_queued_request_is_not_queued_twice(self):
        lot = self.lot()
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            channel.request_publish(lot)
            channel.request_publish(lot)
        delay.assert_called_once()

    def test_failed_post_can_be_requested_again(self):
        lot = self.lot()
        post, _ = self.publish(lot, FakeProvider(message=SendResult(ok=False, reason='TelegramBadRequest')))
        self.assertEqual((post.status, post.reason), (S.FAILED, 'TelegramBadRequest'))
        post, provider = self.publish(lot)
        self.assertEqual((post.status, post.reason, post.message_id), (S.POSTED, '', 22))
        self.assertEqual(len(provider.calls), 1)

    def test_unique_listing_chat_in_db(self):
        lot = self.lot()
        ChannelPost.objects.create(listing=lot, chat_id=PUBLIC)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ChannelPost.objects.create(listing=lot, chat_id=PUBLIC)

    def test_post_cannot_point_to_two_objects(self):
        from tests.factories import make_local_listing
        with self.assertRaises(IntegrityError), transaction.atomic():
            ChannelPost.objects.create(listing=self.lot(), local_listing=make_local_listing(self.seller))

    @override_settings(TELEGRAM_MODE='auto', TELEGRAM_BOT_TOKEN='')
    def test_not_configured_is_skipped_without_error(self):
        lot = self.lot()
        post, provider = self.publish(lot)
        self.assertEqual((post.status, post.reason), (S.SKIPPED, 'not_configured'))
        self.assertEqual(provider.calls, [])

    @override_settings(LOTS_ENABLED=False)
    def test_lots_disabled_is_skipped(self):
        with mock.patch(TASK_DELAY) as delay:
            post, _ = self.publish(self.lot())
        self.assertEqual((post.status, post.reason), (S.SKIPPED, 'lots_disabled'))
        delay.assert_not_called()

    def test_publishing_switched_off_in_admin_settings(self):
        ChannelPublishingSettings.objects.update_or_create(pk=1, defaults={'enabled': False})
        post, provider = self.publish(self.lot())
        self.assertEqual((post.status, post.reason), (S.SKIPPED, 'publishing_disabled'))
        self.assertEqual(provider.calls, [])

    def test_lot_that_became_wholesale_after_queueing_is_not_sent(self):
        lot = self.lot()
        with mock.patch(TASK_DELAY), self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(lot)
        lot.channel = 'wholesale'
        lot.save()
        provider = FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider):
            publish_to_channel(post.pk)
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.SKIPPED, 'wholesale_not_published'))
        self.assertEqual(provider.calls, [])

    def test_deleted_lot_while_queued_is_skipped(self):
        # 5.2b: deleting the lot cancels the queued row at once; the task then has nothing to send.
        lot = self.lot()
        with mock.patch(TASK_DELAY), self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(lot)
        lot.delete()
        with mock.patch(GET_PROVIDER, return_value=FakeProvider()) as get:
            result = publish_to_channel(post.pk)
        get.assert_not_called()
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason, post.listing_id), (S.SKIPPED, 'object_deleted', None))
        self.assertEqual(result, {'status': 'noop', 'reason': 'not_queued'})

    def test_task_skips_queued_row_of_deleted_object(self):
        # The task's own guard: a row left queued although the object is gone (cancelling it failed).
        lot = self.lot()
        with mock.patch(TASK_DELAY), self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(lot)
        with mock.patch.object(channel, 'request_delete'):
            lot.delete()
        with mock.patch(GET_PROVIDER, return_value=FakeProvider()) as get:
            result = publish_to_channel(post.pk)
        get.assert_not_called()
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.SKIPPED, 'object_deleted'))
        self.assertEqual(result, {'status': 'skipped', 'reason': 'object_deleted'})

    def test_stale_queued_row_is_queued_again(self):
        from django.utils import timezone
        lot = self.lot()
        post = ChannelPost.objects.create(listing=lot, chat_id=PUBLIC, status=S.SENDING)
        ChannelPost.objects.filter(pk=post.pk).update(updated_at=timezone.now() - channel.STALE_AFTER * 2)
        post, provider = self.publish(lot)
        self.assertEqual((post.status, post.message_id), (S.POSTED, 22))
        self.assertEqual(len(provider.calls), 1)

    def test_posts_of_a_dead_worker_become_failed(self):
        from django.utils import timezone
        ages = {'sending_old': (S.SENDING, 1), 'sending_new': (S.SENDING, 0), 'queued_waiting': (S.QUEUED, 5),
                'queued_lost': (S.QUEUED, 7), 'posted': (S.POSTED, 99)}
        posts = {}
        for name, (status, hours) in ages.items():
            posts[name] = ChannelPost.objects.create(listing=self.lot(), chat_id=PUBLIC, status=status)
            ChannelPost.objects.filter(pk=posts[name].pk).update(
                updated_at=timezone.now() - timedelta(hours=hours))
        with self.assertLogs('telegram_bot.channel', 'WARNING'):
            release_stuck_channel_posts()
        failed = ChannelPost.objects.filter(status=S.FAILED, reason='stuck')
        self.assertCountEqual(failed, [posts['sending_old'], posts['queued_lost']])

    def test_old_posted_row_is_never_reposted(self):
        from django.utils import timezone
        lot = self.lot()
        post = ChannelPost.objects.create(listing=lot, chat_id=PUBLIC, status=S.POSTED, message_id=5)
        ChannelPost.objects.filter(pk=post.pk).update(updated_at=timezone.now() - channel.STALE_AFTER * 2)
        post, provider = self.publish(lot)
        self.assertEqual((post.status, post.message_id), (S.POSTED, 5))
        self.assertEqual(provider.calls, [])

    def test_fresh_queued_row_is_not_queued_again(self):
        lot = self.lot()
        ChannelPost.objects.create(listing=lot, chat_id=PUBLIC, status=S.QUEUED)
        post, provider = self.publish(lot)
        self.assertEqual(post.status, S.QUEUED)
        self.assertEqual(provider.calls, [])

    def test_retail_lot_that_became_express_is_not_sent_to_old_chat(self):
        lot = self.lot()
        with mock.patch(TASK_DELAY), self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(lot)
        lot.is_express_buyout = True
        lot.save()
        provider = FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider):
            publish_to_channel(post.pk)
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.SKIPPED, 'channel_changed'))
        self.assertEqual(provider.calls, [])

    def test_second_run_of_same_task_sends_nothing(self):
        lot = self.lot()
        with mock.patch(TASK_DELAY), self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(lot)
        ChannelPost.objects.filter(pk=post.pk).update(status=S.SENDING)  # first run is sending
        provider = FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider):
            self.assertEqual(publish_to_channel(post.pk), {'status': 'noop', 'reason': 'not_queued'})
        self.assertEqual(provider.calls, [])

    def test_task_ignores_rows_that_are_not_queued(self):
        post = ChannelPost.objects.create(listing=self.lot(), chat_id=PUBLIC, status=S.POSTED, message_id=5)
        with mock.patch(GET_PROVIDER, return_value=FakeProvider()) as get:
            self.assertEqual(publish_to_channel(post.pk), {'status': 'noop', 'reason': 'not_queued'})
            self.assertEqual(publish_to_channel(999999), {'status': 'noop', 'reason': 'not_queued'})
        get.assert_not_called()

    def test_demo_mode_writes_outbox_and_marks_demo(self):
        with self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(self.lot())
        post.refresh_from_db()
        self.assertEqual(post.status, S.POSTED)
        self.assertTrue(post.is_demo)
        row = OutboxMessage.objects.get()
        self.assertEqual((row.provider, row.recipient, row.pk), ('telegram', PUBLIC, post.message_id))

    def test_text_is_escaped_and_has_no_hardcoded_site(self):
        lot = make_listing(make_vehicle(make='<i>X & Y'), self.seller)
        with override_settings(SITE_URL='https://example.test/'):
            post, provider = self.publish(lot)
        [(_, _, text)] = provider.calls
        self.assertIn('&lt;i&gt;X &amp; Y', text)
        self.assertNotIn('<i>X', text)
        self.assertIn(f'https://example.test/listings/{lot.pk}', text)


class PhotoTests(ChannelTestCase):
    def _lot_with_images(self, uploaded=True):
        from vehicles.models import VehicleImage
        lot = self.lot()
        VehicleImage.objects.create(vehicle=lot.vehicle, source_url='https://copart.example/1.jpg',
                                    is_primary=True)
        if uploaded:
            VehicleImage.objects.create(
                vehicle=lot.vehicle,
                image=SimpleUploadedFile('a.png', _png(), 'image/png'))
        return lot

    def test_auction_photo_is_never_sent(self):
        post, provider = self.publish(self._lot_with_images(uploaded=False))
        self.assertEqual([c[0] for c in provider.calls], ['message'])
        self.assertEqual(post.status, S.POSTED)

    def test_photo_of_a_lot_source_is_never_sent(self):
        lot = self._lot_with_images()
        source = LotSource.objects.create(code='demo-src', title='Demo', adapter='csv')
        lot.vehicle.images.update(lot_source=source)
        _, provider = self.publish(lot)
        self.assertEqual([c[0] for c in provider.calls], ['message'])

    def test_uploaded_photo_is_sent_as_file(self):
        lot = self._lot_with_images()
        with mock.patch.object(FakeProvider, 'send_photo', autospec=True,
                               return_value=SendResult(ok=True, message_id=11)) as send_photo:
            post, provider = self.publish(lot)
        photo = send_photo.call_args.args[2]
        from aiogram.types import BufferedInputFile
        self.assertIsInstance(photo, BufferedInputFile)
        self.assertEqual(post.message_id, 11)
        self.assertEqual(provider.calls, [])

    def test_photo_failure_is_logged_and_falls_back_to_text(self):
        lot = self._lot_with_images()
        provider = FakeProvider(photo=ValueError('bad photo'))
        with self.assertLogs('telegram_bot.tasks', 'WARNING') as logs:
            post, _ = self.publish(lot, provider)
        self.assertIn('ValueError', logs.output[0])
        self.assertEqual([c[0] for c in provider.calls], ['photo', 'message'])
        self.assertEqual((post.status, post.message_id), (S.POSTED, 22))

    def test_rejected_photo_falls_back_to_text(self):
        provider = FakeProvider(photo=SendResult(ok=False, reason='TelegramBadRequest'))
        with self.assertLogs('telegram_bot.tasks', 'WARNING'):
            post, _ = self.publish(self._lot_with_images(), provider)
        self.assertEqual([c[0] for c in provider.calls], ['photo', 'message'])
        self.assertEqual(post.status, S.POSTED)

    def test_too_large_photo_is_not_read(self):
        lot = self._lot_with_images()
        with mock.patch.object(channel, 'MAX_PHOTO_BYTES', 10), self.assertLogs('telegram_bot.channel', 'WARNING'):
            post, provider = self.publish(lot)
        self.assertEqual([c[0] for c in provider.calls], ['message'])

    def test_images_are_prefetched(self):
        lot = self._lot_with_images()
        with mock.patch(TASK_DELAY), self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(lot)
        with mock.patch(GET_PROVIDER, return_value=FakeProvider()), self.assertNumQueries(7):
            publish_to_channel(post.pk)


class RetryTests(ChannelTestCase):
    def _queued(self):
        with mock.patch(TASK_DELAY), self.captureOnCommitCallbacks(execute=True):
            return channel.request_publish(self.lot())

    def _apply(self, post, exc, retries=0):
        provider = FakeProvider(message=exc)
        with mock.patch(GET_PROVIDER, return_value=provider):
            return publish_to_channel.apply(args=(post.pk,), retries=retries, throw=False)

    def test_retry_after_really_retries(self):
        post = self._queued()
        exc = TelegramRetryAfter(method=mock.Mock(), message='flood', retry_after=5)
        with mock.patch.object(publish_to_channel, 'retry', side_effect=Retry('again')) as retry:
            result = self._apply(post, exc)
        retry.assert_called_once()
        self.assertEqual(retry.call_args.kwargs['countdown'], 6)
        self.assertEqual(result.state, 'RETRY')
        post.refresh_from_db()
        self.assertEqual(post.status, S.QUEUED)

    def test_retry_after_on_last_attempt_marks_failed(self):
        post = self._queued()
        exc = TelegramRetryAfter(method=mock.Mock(), message='flood', retry_after=5)
        with mock.patch.object(publish_to_channel, 'retry') as retry:
            self._apply(post, exc, retries=publish_to_channel.max_retries)
        retry.assert_not_called()
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.FAILED, 'retry_after_exhausted'))

    def test_unsent_post_is_retried(self):
        post = self._queued()
        with mock.patch.object(publish_to_channel, 'retry', side_effect=Retry('again')) as retry:
            result = self._apply(post, NotSentError('boom'))
        retry.assert_called_once()
        self.assertEqual(result.state, 'RETRY')
        post.refresh_from_db()
        self.assertEqual(post.status, S.QUEUED)

    def test_post_that_may_be_in_the_channel_is_never_sent_again(self):
        for error in (ConnectionError('boom'), TimeoutError()):  # a 5xx or a timeout after the request was sent
            with self.subTest(error):
                post = self._queued()
                with mock.patch.object(publish_to_channel, 'retry') as retry:
                    result = self._apply(post, error)
                retry.assert_not_called()
                self.assertEqual(result.state, 'SUCCESS')
                post.refresh_from_db()
                self.assertEqual((post.status, post.reason),
                                 (S.FAILED, 'невідомо, чи опубліковано: перевірте канал'))

    def test_unsent_post_after_last_retry_marks_failed(self):
        post = self._queued()
        result = self._apply(post, NotSentError('boom'), retries=publish_to_channel.max_retries)
        self.assertEqual(result.state, 'FAILURE')
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.FAILED, 'network:NotSentError'))

    def test_task_options_come_from_settings(self):
        from django.conf import settings
        self.assertEqual(publish_to_channel.rate_limit, settings.TELEGRAM_CHANNEL_RATE_LIMIT)
        self.assertEqual(settings.TELEGRAM_CHANNEL_RATE_LIMIT, '20/m')
        self.assertEqual(publish_to_channel.max_retries, settings.TELEGRAM_CHANNEL_MAX_RETRIES)
        self.assertIn(ConnectionError, publish_to_channel.autoretry_for)

    def test_no_sleep_in_task(self):
        with mock.patch('time.sleep') as sleep:
            self.publish(self.lot())
        sleep.assert_not_called()


class AutopostSignalTests(ChannelTestCase):
    def _enable_autopost(self):
        ChannelPublishingSettings.objects.update_or_create(pk=1, defaults={'autopost_listings': True})

    def test_autopost_off_by_default_nothing_queued(self):
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            self.lot()
        delay.assert_not_called()
        self.assertFalse(ChannelPost.objects.exists())
        self.assertFalse(ChannelPublishingSettings.load().autopost_listings)

    def test_autopost_on_queues_only_after_commit(self):
        self._enable_autopost()
        with mock.patch(TASK_DELAY) as delay:
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                lot = self.lot()
            delay.assert_not_called()
            for cb in callbacks:
                cb()
        post = ChannelPost.objects.get(listing=lot)
        delay.assert_called_once_with(post.pk)

    def test_update_does_not_queue(self):
        self._enable_autopost()
        lot = self.lot(is_express_buyout=True, channel='wholesale')
        ChannelPost.objects.all().delete()
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            lot.save()
        delay.assert_not_called()

    def test_import_is_never_autoposted(self):
        from integrations.importer import import_lot
        self._enable_autopost()
        lot_data = {'vin': '1HGBH41JXMN109999', 'make': 'Honda', 'model': 'Fit', 'year': 2018,
                    'engine_cc': 1500, 'fuel_type': 'petrol', 'mileage_km': 1000, 'final_bid': '5000'}
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            _, listing, created = import_lot(lot_data, seller=self.seller)
        self.assertTrue(created)
        delay.assert_not_called()
        self.assertFalse(ChannelPost.objects.filter(listing=listing).exists())
        self.assertFalse(channel.autopost_suppressed())

    @override_settings(LOTS_ENABLED=False)
    def test_lots_disabled_nothing_queued_even_with_autopost(self):
        self._enable_autopost()
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            self.lot()
        delay.assert_not_called()
        self.assertFalse(ChannelPost.objects.exists())

    def test_saving_listing_does_not_wait_for_telegram(self):
        """Eager mode + autopost: creation runs the task inline but never sleeps."""
        self._enable_autopost()
        with mock.patch('time.sleep') as sleep, self.captureOnCommitCallbacks(execute=True):
            lot = self.lot()
        sleep.assert_not_called()
        self.assertEqual(ChannelPost.objects.get(listing=lot).status, S.POSTED)


class AdminTests(ChannelTestCase):
    URL = '/admin/listings/listing/'

    def test_staff_action_queues_publication(self):
        admin = get_user_model().objects.create_superuser(email='root@example.com', password='x')
        self.client.force_login(admin)
        lot = self.lot()
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(self.URL, {'action': 'publish_to_telegram', '_selected_action': [lot.pk]})
        self.assertEqual(resp.status_code, 302)
        post = ChannelPost.objects.get(listing=lot)
        delay.assert_called_once_with(post.pk)
        listing_page = self.client.get(self.URL)
        self.assertContains(listing_page, 'queued')

    def test_staff_without_publish_right_cannot_publish(self):
        from django.contrib.auth.models import Permission
        broker = get_user_model().objects.create_user(email='broker@example.com', password='x', is_staff=True)
        broker.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='listings', codename__in=['view_listing', 'change_listing']))
        self.client.force_login(broker)
        lot = self.lot()
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.URL, {'action': 'publish_to_telegram', '_selected_action': [lot.pk]})
        delay.assert_not_called()
        self.assertFalse(ChannelPost.objects.exists())

    def test_admins_group_gets_publish_right(self):
        from django.contrib.auth.models import Group
        user = make_user()
        user.groups.add(Group.objects.get(name='Адміністратори'))
        user = get_user_model().objects.get(pk=user.pk)
        self.assertTrue(user.has_perm('telegram_bot.publish_channelpost'))

    def test_non_staff_is_redirected_to_login(self):
        self.client.force_login(make_user())
        resp = self.client.post(self.URL, {'action': 'publish_to_telegram', '_selected_action': [self.lot().pk]})
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/admin/login/', resp['Location'])
        self.assertFalse(ChannelPost.objects.exists())

    def test_channel_post_admin_is_read_only(self):
        admin = get_user_model().objects.create_superuser(email='root2@example.com', password='x')
        self.client.force_login(admin)
        post = ChannelPost.objects.create(listing=self.lot(), chat_id=PUBLIC)
        self.assertEqual(self.client.get('/admin/telegram_bot/channelpost/add/').status_code, 403)
        page = self.client.get(f'/admin/telegram_bot/channelpost/{post.pk}/change/')
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'name="_save"')

    def test_settings_singleton(self):
        ChannelPublishingSettings.load()
        ChannelPublishingSettings(autopost_listings=True).save()
        self.assertEqual(ChannelPublishingSettings.objects.count(), 1)
        admin = get_user_model().objects.create_superuser(email='root3@example.com', password='x')
        self.client.force_login(admin)
        url = '/admin/telegram_bot/channelpublishingsettings/add/'
        self.assertEqual(self.client.get(url).status_code, 403)
