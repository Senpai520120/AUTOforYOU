"""Tasks 5.3/5.3b: C2C ads (LocalListing) in the Telegram channel: approval autopost, public data only,
channels, the post following the ad status (sold, hidden, expired, blocked, deleted, back to active)."""

from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from core import switches
from local_listings.models import LocalListing, LocalListingImage
from local_listings.services import approve_listing, reject_listing
from site_settings.models import SectionPause
from telegram_bot import channel
from telegram_bot.models import ChannelPost, ChannelPublishingSettings
from telegram_bot.models import ChannelPostStatus as S
from telegram_bot.provider import SendResult
from telegram_bot.tasks import publish_to_channel
from telegram_bot.tests_channel import GET_PROVIDER, PUBLIC, TASK_DELAY, FakeProvider, _png
from tests.base import CleanCacheTestCase
from tests.factories import make_local_listing, make_moderator, make_staff, make_user

LOCAL = "@local"
PHONE = "+380671234567"
DESCRIPTION = "Telegram @seller_contact, дзвоніть після 18:00"
Status = LocalListing.Status


@override_settings(
    TELEGRAM_MODE="demo",
    TELEGRAM_CHANNEL_ID=PUBLIC,
    TELEGRAM_LOCAL_CHANNEL_ID="",
    C2C_ENABLED=True,
    LOCAL_LISTING_MIN_PHOTOS=0,
)
class LocalChannelTestCase(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user(first_name="Тарас", last_name="Шевчук")
        self.moderator = make_moderator()
        # The owner's approval notification has its own tests; here only the channel is checked.
        patcher = mock.patch('local_listings.services._notify_owner')
        patcher.start()
        self.addCleanup(patcher.stop)

    def ad(self, status=Status.PENDING, **kw):
        kw.setdefault("contact_phone", PHONE)
        kw.setdefault("description", DESCRIPTION)
        return make_local_listing(self.owner, status=status, **kw)

    def autopost(self, on=True):
        ChannelPublishingSettings.objects.update_or_create(pk=1, defaults={"autopost_local_listings": on})

    def approve(self, ad, provider=None):
        """approve_listing + the queued task run (eager) with a fake provider."""
        provider = provider or FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider), self.captureOnCommitCallbacks(execute=True):
            approve_listing(ad, self.moderator)
        return provider

    def publish(self, ad, provider=None):
        provider = provider or FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider), self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(ad)
        post.refresh_from_db()
        return post, provider


class ApprovalAutopostTests(LocalChannelTestCase):
    def test_approval_with_autopost_posts_after_commit(self):
        self.autopost()
        ad = self.ad()
        provider = self.approve(ad)
        post = ChannelPost.objects.get(local_listing=ad)
        self.assertEqual((post.status, post.chat_id, post.message_id), (S.POSTED, PUBLIC, 22))
        self.assertEqual([c[0] for c in provider.calls], ["message"])

    def test_approval_queues_task_only_on_commit(self):
        self.autopost()
        ad = self.ad()
        with mock.patch(TASK_DELAY) as delay:
            with self.captureOnCommitCallbacks(execute=False) as callbacks:  # filled on exit
                approve_listing(ad, self.moderator)
            delay.assert_not_called()
            for callback in callbacks:
                callback()
        delay.assert_called_once_with(ChannelPost.objects.get(local_listing=ad).pk)

    def test_autopost_off_by_default(self):
        self.assertFalse(ChannelPublishingSettings.load().autopost_local_listings)
        ad = self.ad()
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            approve_listing(ad, self.moderator)
        delay.assert_not_called()
        self.assertFalse(ChannelPost.objects.exists())
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.ACTIVE)

    def test_lot_autopost_flag_does_not_post_c2c(self):
        ChannelPublishingSettings.objects.update_or_create(pk=1, defaults={"autopost_listings": True})
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            approve_listing(self.ad(), self.moderator)
        delay.assert_not_called()

    def test_creating_an_ad_never_publishes(self):
        self.autopost()
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            self.ad(status=Status.PENDING)
            self.ad(status=Status.DRAFT)
            self.ad(status=Status.ACTIVE)
        delay.assert_not_called()
        self.assertFalse(ChannelPost.objects.exists())

    def test_rejection_never_publishes(self):
        self.autopost()
        ad = self.ad()
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            reject_listing(ad, self.moderator, reason="Фото не того авто")
        delay.assert_not_called()
        self.assertFalse(ChannelPost.objects.exists())

    def test_approval_of_banned_owner_publishes_nothing(self):
        self.autopost()
        self.owner.is_banned = True
        self.owner.save(update_fields=["is_banned"])
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            approve_listing(self.ad(), self.moderator)
        delay.assert_not_called()

    def test_channel_failure_does_not_break_approval(self):
        self.autopost()
        ad = self.ad()
        with (
            mock.patch("telegram_bot.channel.request_publish", side_effect=RuntimeError("boom")),
            self.assertLogs("telegram_bot.channel", "ERROR"),
        ):
            approve_listing(ad, self.moderator)
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.ACTIVE)

    def test_reapproval_replaces_post_without_duplicate(self):
        self.autopost()
        ad = self.ad()
        provider = self.approve(ad)
        with mock.patch(GET_PROVIDER, return_value=provider), self.captureOnCommitCallbacks(execute=True):
            ad.status = Status.PENDING  # remoderation removes the post (5.3b)
            ad.save(update_fields=["status"])
        self.approve(ad, provider)
        self.assertEqual(ChannelPost.objects.filter(local_listing=ad).count(), 1)
        self.assertEqual([c[0] for c in provider.calls], ["message", "delete", "message"])


class C2CFlagTests(LocalChannelTestCase):
    @override_settings(C2C_ENABLED=False)
    def test_c2c_disabled_records_nothing_and_never_calls_bot_api(self):
        self.autopost()
        ad = self.ad()
        provider = FakeProvider()
        with (
            mock.patch(GET_PROVIDER, return_value=provider) as get_provider,
            mock.patch(TASK_DELAY) as delay,
            self.captureOnCommitCallbacks(execute=True),
        ):
            approve_listing(ad, self.moderator)
            self.assertIsNone(channel.request_publish(ad))
        delay.assert_not_called()
        get_provider.assert_not_called()
        self.assertFalse(ChannelPost.objects.exists())

    def test_c2c_switched_off_while_queued_is_not_sent(self):
        ad = self.ad(status=Status.ACTIVE)
        with mock.patch(TASK_DELAY), self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(ad)
        provider = FakeProvider()
        with override_settings(C2C_ENABLED=False), mock.patch(GET_PROVIDER, return_value=provider):
            result = publish_to_channel.apply(args=[post.pk]).get()
        self.assertEqual(result, {"status": S.SKIPPED, "reason": channel.REASON_C2C_DISABLED})
        self.assertEqual(provider.calls, [])

    def test_lots_flag_does_not_block_c2c(self):
        with override_settings(LOTS_ENABLED=False):
            post, _ = self.publish(self.ad(status=Status.ACTIVE))
        self.assertEqual(post.status, S.POSTED)


class ChannelChoiceTests(LocalChannelTestCase):
    @override_settings(TELEGRAM_LOCAL_CHANNEL_ID=LOCAL)
    def test_local_channel_when_set(self):
        post, provider = self.publish(self.ad(status=Status.ACTIVE))
        self.assertEqual((post.chat_id, provider.calls[0][1]), (LOCAL, LOCAL))

    def test_main_channel_when_local_is_empty(self):
        post, provider = self.publish(self.ad(status=Status.ACTIVE))
        self.assertEqual((post.chat_id, provider.calls[0][1]), (PUBLIC, PUBLIC))

    @override_settings(TELEGRAM_CHANNEL_ID="")
    def test_no_channel_is_skipped_and_approval_succeeds(self):
        self.autopost()
        ad = self.ad()
        provider = self.approve(ad)
        post = ChannelPost.objects.get(local_listing=ad)
        self.assertEqual((post.status, post.reason), (S.SKIPPED, channel.REASON_NO_CHANNEL))
        self.assertEqual(provider.calls, [])
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.ACTIVE)

    def test_not_active_ad_is_never_published(self):
        for status in (
            Status.DRAFT,
            Status.PENDING,
            Status.REJECTED,
            Status.HIDDEN,
            Status.SOLD,
            Status.EXPIRED,
            Status.BLOCKED,
            Status.DELETED,
        ):
            with self.subTest(status=status):
                post, provider = self.publish(self.ad(status=status))
                self.assertEqual((post.status, post.reason), (S.SKIPPED, channel.REASON_NOT_ACTIVE))
                self.assertEqual(provider.calls, [])

    def test_ad_hidden_while_queued_is_not_sent(self):
        ad = self.ad(status=Status.ACTIVE)
        with mock.patch(TASK_DELAY), self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(ad)
        LocalListing.objects.filter(pk=ad.pk).update(status=Status.HIDDEN)
        provider = FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider):
            result = publish_to_channel.apply(args=[post.pk]).get()
        self.assertEqual(result, {"status": S.SKIPPED, "reason": channel.REASON_NOT_ACTIVE})
        self.assertEqual(provider.calls, [])

    def test_deleted_ad_while_queued_is_skipped(self):
        ad = self.ad(status=Status.ACTIVE)
        with mock.patch(TASK_DELAY), self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(ad)
        ad.delete()  # 5.3b: pre_delete cancels the queued post
        provider = FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider):
            result = publish_to_channel.apply(args=[post.pk]).get()
        self.assertEqual(result["status"], "noop")
        self.assertEqual(provider.calls, [])
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.SKIPPED, channel.REASON_OBJECT_DELETED))

    def test_contact_in_make_or_model_is_never_published(self):
        for kw in ({'model': 'Octavia 067 123 45 67'}, {'make': 'Skoda @seller_nick'},
                   {'model': 'Octavia', 'has_contact_in_text': True}):
            with self.subTest(**kw):
                post, provider = self.publish(self.ad(status=Status.ACTIVE, **kw))
                self.assertEqual((post.status, post.reason), (S.SKIPPED, channel.REASON_CONTACT_IN_TEXT))
                self.assertEqual(provider.calls, [])

    def test_unique_ad_chat_in_db(self):
        from django.db import IntegrityError, transaction

        ad = self.ad(status=Status.ACTIVE)
        ChannelPost.objects.create(local_listing=ad, chat_id=PUBLIC)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ChannelPost.objects.create(local_listing=ad, chat_id=PUBLIC)


class PostContentTests(LocalChannelTestCase):
    def text_of(self, ad):
        _, provider = self.publish(ad)
        return provider.calls[0][2]

    def test_public_fields_and_link(self):
        ad = self.ad(
            status=Status.ACTIVE,
            make="Skoda",
            model="Octavia",
            year=2017,
            mileage_km=154000,
            price="12500",
            currency="USD",
            price_type="negotiable",
        )
        text = self.text_of(ad)
        for part in ("Skoda Octavia", "2017", "154 000", "12 500 USD", "Торг", ad.city.name, f"/local/{ad.pk}"):
            self.assertIn(part, text)

    def test_no_personal_data_of_the_seller(self):
        text = self.text_of(self.ad(status=Status.ACTIVE))
        for secret in (PHONE, "0671234567", self.owner.email, "Тарас", "Шевчук", DESCRIPTION, "@seller_contact"):
            self.assertNotIn(secret, text)

    def test_buttons_have_no_personal_data(self):
        ad = self.ad(status=Status.ACTIVE)
        _, buttons, _ = channel.local_listing_post_content(ad)
        self.assertEqual(len(buttons), 1)
        self.assertTrue(buttons[0]["url"].endswith(f"/local/{ad.pk}"))

    def test_values_are_escaped(self):
        text = self.text_of(self.ad(status=Status.ACTIVE, make="<b>A&B</b>", model='<a href="x">M</a>'))
        self.assertIn("&lt;b&gt;A&amp;B&lt;/b&gt;", text)
        self.assertNotIn('<a href="x">', text)

    def test_price_is_formatted_without_float(self):
        from telegram_bot.formatting import format_price

        self.assertEqual(format_price("500000.00"), "500 000")
        self.assertEqual(format_price("12500.50"), "12 500.50")
        self.assertEqual(format_price("0.10"), "0.10")

    def _photo(self, ad, primary=False, thumb_only=False, source_url=""):
        upload = SimpleUploadedFile("a.png", _png(), "image/png")
        if source_url:
            return LocalListingImage.objects.create(listing=ad, source_url=source_url, is_primary=primary)
        if thumb_only:
            return LocalListingImage.objects.create(listing=ad, thumbnail=upload, is_primary=primary)
        return LocalListingImage.objects.create(listing=ad, image=upload, is_primary=primary)

    def _sent_photo(self, ad):
        with mock.patch.object(
            FakeProvider, "send_photo", autospec=True, return_value=SendResult(ok=True, message_id=11)
        ) as send_photo:
            post, provider = self.publish(ad)
        self.assertEqual((post.message_id, provider.calls), (11, []))
        return send_photo.call_args.args[2]

    def test_uploaded_photo_is_sent_as_file(self):
        from aiogram.types import BufferedInputFile

        ad = self.ad(status=Status.ACTIVE)
        self._photo(ad)
        self.assertIsInstance(self._sent_photo(ad), BufferedInputFile)

    def test_primary_photo_is_chosen(self):
        ad = self.ad(status=Status.ACTIVE)
        self._photo(ad)
        primary = self._photo(ad, primary=True)
        sent = self._sent_photo(ad)
        self.assertEqual(sent.filename, primary.image.name.rsplit("/", 1)[-1])

    def test_thumbnail_is_used_when_only_it_exists(self):
        ad = self.ad(status=Status.ACTIVE)
        img = self._photo(ad, thumb_only=True)
        self.assertEqual(self._sent_photo(ad).filename, img.thumbnail.name.rsplit("/", 1)[-1])

    def test_no_photo_is_a_text_post(self):
        _, provider = self.publish(self.ad(status=Status.ACTIVE))
        self.assertEqual([c[0] for c in provider.calls], ["message"])

    def test_outside_photo_url_is_never_sent(self):
        ad = self.ad(status=Status.ACTIVE)
        self._photo(ad, primary=True, source_url="https://example.com/1.jpg")
        _, provider = self.publish(ad)
        self.assertEqual([c[0] for c in provider.calls], ["message"])

    def test_photo_lookup_does_not_grow_with_photos(self):
        ad = self.ad(status=Status.ACTIVE)
        for _ in range(3):
            self._photo(ad)
        with mock.patch(TASK_DELAY), self.captureOnCommitCallbacks(execute=True):
            post = channel.request_publish(ad)
        provider = FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider), self.assertNumQueries(7):
            publish_to_channel.apply(args=[post.pk]).get()


class AdminActionTests(LocalChannelTestCase):
    URL = "/admin/local_listings/locallisting/"

    def post_action(self, user, ad):
        self.client.force_login(user)
        with mock.patch(TASK_DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(self.URL, {"action": "publish_to_telegram", "_selected_action": [ad.pk]})
        return resp, delay

    def test_admin_publishes_active_ad(self):
        ad = self.ad(status=Status.ACTIVE)
        resp, delay = self.post_action(make_staff(superuser=True), ad)
        self.assertEqual(resp.status_code, 302)
        delay.assert_called_once_with(ChannelPost.objects.get(local_listing=ad).pk)
        self.assertContains(self.client.get(self.URL), "queued")

    def test_pending_ad_is_not_published_and_reported(self):
        ad = self.ad(status=Status.PENDING)
        resp, delay = self.post_action(make_staff(superuser=True), ad)
        delay.assert_not_called()
        post = ChannelPost.objects.get(local_listing=ad)
        self.assertEqual((post.status, post.reason), (S.SKIPPED, channel.REASON_NOT_ACTIVE))
        page = self.client.get(resp["Location"])
        self.assertContains(page, "skipped (not_active): 1")

    def test_moderator_without_publish_right_cannot_publish(self):
        ad = self.ad(status=Status.ACTIVE)
        _, delay = self.post_action(self.moderator, ad)
        page = self.client.get(self.URL)
        self.assertEqual(page.status_code, 200)  # sees the list, the action is just not there
        self.assertContains(page, 'approve_listings')
        self.assertNotContains(page, 'publish_to_telegram')
        delay.assert_not_called()
        self.assertFalse(ChannelPost.objects.exists())

    def test_admins_group_member_can_publish(self):
        from django.contrib.auth.models import Group
        admin = make_staff()
        admin.groups.add(Group.objects.get(name='Адміністратори'))
        ad = self.ad(status=Status.ACTIVE)
        resp, delay = self.post_action(admin, ad)
        self.assertEqual(resp.status_code, 302)
        delay.assert_called_once_with(ChannelPost.objects.get(local_listing=ad).pk)

    def test_too_large_photo_is_not_read_and_post_goes_as_text(self):
        ad = self.ad(status=Status.ACTIVE)
        LocalListingImage.objects.create(listing=ad, image=SimpleUploadedFile('a.png', _png(), 'image/png'))
        with mock.patch.object(channel, 'MAX_PHOTO_BYTES', 1):
            _, provider = self.publish(ad)
        self.assertEqual([c[0] for c in provider.calls], ['message'])


class LocalLifecycleTestCase(LocalChannelTestCase):
    """5.3b: a posted C2C ad follows its status (sold, hidden, expired, blocked, ...)."""

    def posted(self, **kw):
        ad = self.ad(status=Status.ACTIVE, **kw)
        post, _ = self.publish(ad)
        self.assertEqual((post.status, post.chat_id, post.message_id), (S.POSTED, PUBLIC, 22))
        return ad, post

    def run_tasks(self, action, provider=None):
        """Run `action()` and the tasks it queues after commit, with a fake provider."""
        provider = provider or FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider), self.captureOnCommitCallbacks(execute=True):
            action()
        return provider

    def save_status(self, ad, status):
        return lambda: (setattr(ad, "status", status), ad.save())

    def assert_deleted(self, post, provider, reason):
        self.assertEqual(provider.calls, [("delete", PUBLIC, 22)])
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.DELETED, reason))


class LocalSoldTests(LocalLifecycleTestCase):
    def test_sold_marks_post(self):
        from local_listings.services import mark_sold

        ad, post = self.posted()
        provider = self.run_tasks(lambda: mark_sold(ad).save())
        self.assertEqual(len(provider.calls), 1)
        kind, chat_id, message_id, text, buttons = provider.calls[0]
        self.assertEqual((kind, chat_id, message_id), ("edit", PUBLIC, 22))
        self.assertTrue(text.startswith("❌ <b>ПРОДАНО</b>"))
        self.assertNotIn(PHONE, text)
        self.assertNotIn("Тарас", text)
        self.assertEqual(buttons[0]["url"].rsplit("/", 1)[-1], str(ad.pk))
        post.refresh_from_db()
        self.assertEqual((post.status, post.message_id), (S.POSTED, 22))

    def test_sold_with_on_sold_delete_deletes_post(self):
        ChannelPublishingSettings.objects.update_or_create(pk=1, defaults={"on_sold": "delete"})
        ad, post = self.posted()
        provider = self.run_tasks(self.save_status(ad, Status.SOLD))
        self.assert_deleted(post, provider, channel.REASON_SOLD)

    def test_price_change_edits_post(self):
        from decimal import Decimal

        ad, post = self.posted(price=Decimal("10000"))
        old_text = channel.post_text(ad)[0]
        ad.price = Decimal("9500")
        provider = self.run_tasks(lambda: ad.save(update_fields=["price"]))
        self.assertEqual([c[:3] for c in provider.calls], [("edit", PUBLIC, 22)])
        self.assertEqual(provider.calls[0][3], channel.post_text(ad)[0])
        self.assertNotEqual(provider.calls[0][3], old_text)

    def test_antispam_flag_on_active_ad_deletes_post(self):
        ad, post = self.posted()
        ad.has_contact_in_text = True
        provider = self.run_tasks(lambda: ad.save(update_fields=["has_contact_in_text"]))
        self.assert_deleted(post, provider, channel.REASON_CHANNEL_CHANGED)

    def test_channel_failure_does_not_break_block(self):
        from local_listings.models import BlockedSource
        from local_listings.services import block_listing

        ad, post = self.posted()
        with (
            mock.patch("telegram_bot.channel.request_delete", side_effect=RuntimeError("boom")),
            self.assertLogs("telegram_bot.channel", "ERROR"),
        ):
            block_listing(ad, make_staff(superuser=True), "Шахрайство", BlockedSource.REPORT)
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.BLOCKED)

    def test_broker_failure_does_not_stop_other_commit_callbacks(self):
        from local_listings.services import soft_delete_listing

        ad, _ = self.posted()
        after = mock.Mock()
        with (
            mock.patch("telegram_bot.tasks.delete_channel_post.delay", side_effect=OSError("broker down")),
            self.captureOnCommitCallbacks(execute=True),
        ):
            soft_delete_listing(ad)
            from django.db import transaction
            transaction.on_commit(after)
        after.assert_called_once()

    def test_unrelated_save_touches_nothing(self):
        ad, post = self.posted()
        ad.expiry_warned = True
        provider = self.run_tasks(lambda: ad.save(update_fields=["expiry_warned"]))
        self.assertEqual(provider.calls, [])


class LocalRemovalTests(LocalLifecycleTestCase):
    def test_moving_out_of_active_deletes_post(self):
        from local_listings import services
        from local_listings.models import BlockedSource

        staff = make_staff(superuser=True)
        moves = {
            Status.HIDDEN: lambda ad: self.save_status(ad, Status.HIDDEN)(),
            Status.REJECTED: lambda ad: services.reject_listing(ad, self.moderator, reason="Фото не того авто"),
            Status.PENDING: lambda ad: services.send_back_to_moderation(ad),
            Status.BLOCKED: lambda ad: services.block_listing(ad, staff, "Шахрайство", BlockedSource.REPORT),
            Status.DELETED: lambda ad: services.soft_delete_listing(ad),
        }
        for status, move in moves.items():
            with self.subTest(status=status):
                ad, post = self.posted()
                provider = self.run_tasks(lambda: move(ad))
                ad.refresh_from_db()
                self.assertEqual(ad.status, status)
                self.assert_deleted(post, provider, f"status:{status}")

    def test_expiry_task_deletes_post(self):
        from datetime import timedelta

        from django.utils import timezone

        from local_listings.tasks import expire_listings

        ad, post = self.posted()
        LocalListing.objects.filter(pk=ad.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        provider = self.run_tasks(expire_listings)
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.EXPIRED)
        self.assert_deleted(post, provider, f"status:{Status.EXPIRED}")

    def test_user_ban_deletes_posts(self):
        from users.services import block_user

        ad, post = self.posted()
        provider = self.run_tasks(lambda: block_user(self.owner, make_staff(superuser=True), "Спам"))
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.BLOCKED)
        self.assert_deleted(post, provider, f"status:{Status.BLOCKED}")

    def test_account_deletion_request_deletes_posts(self):
        from users.services import schedule_account_deletion

        ad, post = self.posted()
        provider = self.run_tasks(lambda: schedule_account_deletion(self.owner))
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.HIDDEN)
        self.assert_deleted(post, provider, f"status:{Status.HIDDEN}")

    def test_anonymization_deletes_sold_post(self):
        from local_listings.services import mark_sold
        from users.services import anonymize_user

        ad, post = self.posted()
        self.run_tasks(lambda: mark_sold(ad).save())  # sold ad keeps its post with the mark
        provider = self.run_tasks(lambda: anonymize_user(self.owner))
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.HIDDEN)
        self.assert_deleted(post, provider, f"status:{Status.HIDDEN}")

    def test_row_deletion_deletes_post(self):
        ad, post = self.posted()
        provider = self.run_tasks(ad.delete)
        self.assert_deleted(post, provider, channel.REASON_OBJECT_DELETED)

    def test_c2c_disabled_calls_no_bot_api(self):
        from local_listings.services import mark_sold

        for move in ("hide", "sold", "delete"):
            with self.subTest(move=move):
                ad, post = self.posted()
                actions = {"hide": self.save_status(ad, Status.HIDDEN), "sold": lambda: mark_sold(ad).save(),
                           "delete": ad.delete}
                with override_settings(C2C_ENABLED=False):
                    provider = self.run_tasks(actions[move])
                self.assertEqual(provider.calls, [])
                post.refresh_from_db()
                self.assertEqual((post.status, post.message_id), (S.POSTED, 22))


class PausedSectionTests(LocalLifecycleTestCase):
    """9.36: a paused section posts nothing new, but an ad taken down meanwhile leaves the channel."""

    def setUp(self):
        super().setUp()
        self.enterContext(override_settings(SECTION_PAUSES_ACTIVE=True))
        self.addCleanup(switches.forget)

    def pause(self):
        SectionPause.objects.get_or_create(flag="C2C_ENABLED", defaults={"reason": "incident"})
        switches.refresh()

    def resume(self):
        SectionPause.objects.all().delete()
        switches.refresh()

    def test_ad_taken_down_during_a_pause_leaves_the_channel(self):
        moves = {
            "hide": (lambda ad: self.save_status(ad, Status.HIDDEN)(), f"status:{Status.HIDDEN}"),
            "delete": (lambda ad: ad.delete(), channel.REASON_OBJECT_DELETED),
        }
        for name, (move, reason) in moves.items():
            with self.subTest(name):
                self.resume()
                ad, post = self.posted()
                self.pause()
                provider = self.run_tasks(lambda ad=ad, move=move: move(ad))
                self.assert_deleted(post, provider, reason)

    def test_ad_approved_during_a_pause_is_not_posted(self):
        self.autopost()
        self.pause()
        ad = self.ad()
        provider = self.run_tasks(lambda: approve_listing(ad, self.moderator))
        self.assertEqual(provider.calls, [])
        self.assertFalse(ChannelPost.objects.exists())


class LocalReturnTests(LocalLifecycleTestCase):
    def assert_reposted(self, ad, provider):
        self.assertEqual([c[0] for c in provider.calls], ["message"])
        post = ChannelPost.objects.get(local_listing=ad)  # one row: unique (ad, chat)
        self.assertEqual((post.status, post.chat_id, post.message_id), (S.POSTED, PUBLIC, 22))

    def removed(self, status):
        self.autopost()
        ad, _ = self.posted()
        self.run_tasks(self.save_status(ad, status))
        self.assertEqual(ChannelPost.objects.get(local_listing=ad).status, S.DELETED)
        return ad

    def test_free_renewal_of_expired_ad_posts_again(self):
        from local_listings.services import renew_listing_free

        ad = self.removed(Status.EXPIRED)
        provider = self.run_tasks(lambda: renew_listing_free(ad))
        self.assert_reposted(ad, provider)

    def test_owner_unhides_ad_posts_again(self):
        ad = self.removed(Status.HIDDEN)
        provider = self.run_tasks(self.save_status(ad, Status.ACTIVE))
        self.assert_reposted(ad, provider)

    def test_moderator_unblock_posts_again(self):
        from django.utils import timezone

        from local_listings.models import BlockedSource
        from local_listings.services import block_listing, unblock_listing

        self.autopost()
        ad, _ = self.posted(moderated_at=timezone.now())  # approved content may return to the catalog
        staff = make_staff(superuser=True)
        self.run_tasks(lambda: block_listing(ad, staff, "Перевірка", BlockedSource.MODERATOR))
        provider = self.run_tasks(lambda: unblock_listing(ad, staff))
        ad.refresh_from_db()
        self.assertEqual(ad.status, Status.ACTIVE)
        self.assert_reposted(ad, provider)

    def test_return_without_autopost_posts_nothing(self):
        ad = self.removed(Status.HIDDEN)
        self.autopost(False)
        provider = self.run_tasks(self.save_status(ad, Status.ACTIVE))
        self.assertEqual(provider.calls, [])

    def test_return_of_banned_owner_posts_nothing(self):
        ad = self.removed(Status.HIDDEN)
        self.owner.is_banned = True
        self.owner.save(update_fields=["is_banned"])
        provider = self.run_tasks(self.save_status(ad, Status.ACTIVE))
        self.assertEqual(provider.calls, [])

    def test_same_status_from_bulk_path_touches_nothing(self):
        self.autopost()
        ad, post = self.posted()
        provider = self.run_tasks(lambda: channel.on_local_listings_bulk_status([ad], Status.ACTIVE))
        self.assertEqual(provider.calls, [])
        post.refresh_from_db()
        self.assertEqual((post.status, post.message_id), (S.POSTED, 22))

    def test_return_before_delete_task_ran_replaces_post(self):
        self.autopost()
        ad, post = self.posted()
        provider = FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider), self.captureOnCommitCallbacks(execute=True):
            ad.status = Status.HIDDEN
            ad.save()
            ad.status = Status.ACTIVE
            ad.save()
        # Both the hide and the forced republish delete the old message (a repeat gets MESSAGE_NOT_FOUND).
        self.assertEqual({c for c in provider.calls if c[0] == "delete"}, {("delete", PUBLIC, 22)})
        self.assertEqual([c[0] for c in provider.calls if c[0] != "delete"], ["message"])
        post.refresh_from_db()
        self.assertEqual((post.status, post.message_id), (S.POSTED, 22))


class LocalAdminLifecycleTests(LocalLifecycleTestCase):
    URL = "/admin/local_listings/locallisting/"

    def act(self, user, action, ad):
        self.client.force_login(user)
        return self.run_tasks(lambda: self.client.post(self.URL, {"action": action, "_selected_action": [ad.pk]}))

    def test_admin_removes_post(self):
        ad, post = self.posted()
        provider = self.act(make_staff(superuser=True), "remove_from_telegram", ad)
        self.assert_deleted(post, provider, channel.REASON_REMOVED_BY_ADMIN)

    def test_admin_republishes_post(self):
        ad, post = self.posted()
        provider = self.act(make_staff(superuser=True), "republish_to_telegram", ad)
        self.assertEqual(sorted(c[0] for c in provider.calls), ["delete", "message"])
        post.refresh_from_db()
        self.assertEqual((post.status, post.message_id), (S.POSTED, 22))
        self.assertEqual(ChannelPost.objects.filter(local_listing=ad).count(), 1)

    def test_moderator_has_no_channel_actions(self):
        ad, post = self.posted()
        for action in ("remove_from_telegram", "republish_to_telegram"):
            with self.subTest(action=action):
                provider = self.act(self.moderator, action, ad)
                self.assertEqual(provider.calls, [])
        page = self.client.get(self.URL)
        self.assertNotContains(page, "remove_from_telegram")
        self.assertNotContains(page, "republish_to_telegram")
        post.refresh_from_db()
        self.assertEqual(post.status, S.POSTED)
