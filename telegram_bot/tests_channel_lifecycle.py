"""Task 5.2b: a channel post follows the lot (sold mark, price, delete, republish)."""

from unittest import mock

from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from celery.exceptions import Retry
from django.contrib.auth import get_user_model
from django.test import override_settings

from core import switches
from integrations.models import OutboxMessage
from site_settings.models import SectionPause
from telegram_bot import channel
from telegram_bot.models import ChannelPost, ChannelPublishingSettings
from telegram_bot.models import ChannelPostStatus as S
from telegram_bot.provider import (
    CANT_DELETE,
    MESSAGE_NOT_FOUND,
    NO_TEXT,
    NOT_CONFIGURED,
    DemoTelegramProvider,
    DisabledTelegramProvider,
    RealTelegramProvider,
    SendResult,
)
from telegram_bot.tasks import delete_channel_post, update_channel_post
from telegram_bot.tests_channel import GET_PROVIDER, PUBLIC, ChannelTestCase, FakeProvider

UPDATE_DELAY = "telegram_bot.tasks.update_channel_post.delay"
DELETE_DELAY = "telegram_bot.tasks.delete_channel_post.delay"
SOLD_MARK = "ПРОДАНО"


def _retry_after():
    return TelegramRetryAfter(method=mock.Mock(), message="flood", retry_after=5)


class LifecycleTestCase(ChannelTestCase):
    def posted(self, **kw):
        lot = self.lot(**kw)
        post, _ = self.publish(lot)
        self.assertEqual((post.status, post.message_id), (S.POSTED, 22))
        return lot, post

    def run_tasks(self, action, provider=None):
        """Run `action()` and the update/delete tasks it queues after commit, with a fake provider."""
        provider = provider or FakeProvider()
        with mock.patch(GET_PROVIDER, return_value=provider), self.captureOnCommitCallbacks(execute=True):
            action()
        return provider

    @staticmethod
    def sell(lot):
        return lambda: (setattr(lot, "status", "sold"), lot.save())


class SoldTests(LifecycleTestCase):
    def test_sold_marks_post(self):
        lot, post = self.posted()
        provider = self.run_tasks(self.sell(lot))
        self.assertEqual(len(provider.calls), 1)
        kind, chat_id, message_id, text, buttons = provider.calls[0]
        self.assertEqual((kind, chat_id, message_id), ("edit", PUBLIC, 22))
        self.assertTrue(text.startswith("❌ <b>ПРОДАНО</b>"))
        self.assertEqual(buttons[0]["url"].rsplit("/", 1)[-1], str(lot.pk))
        post.refresh_from_db()
        self.assertEqual((post.status, post.message_id), (S.POSTED, 22))

    def test_sold_photo_post_edits_caption(self):
        lot, _ = self.posted()
        provider = self.run_tasks(self.sell(lot), FakeProvider(edit=SendResult(ok=False, reason=NO_TEXT)))
        self.assertEqual([c[0] for c in provider.calls], ["edit", "caption"])
        self.assertIn(SOLD_MARK, provider.calls[1][3])

    def test_sold_with_on_sold_delete_deletes_post(self):
        ChannelPublishingSettings.objects.update_or_create(pk=1, defaults={"on_sold": "delete"})
        lot, post = self.posted()
        provider = self.run_tasks(self.sell(lot))
        self.assertEqual(provider.calls, [("delete", PUBLIC, 22)])
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.DELETED, "sold"))

    def test_back_on_sale_removes_mark(self):
        lot, _ = self.posted()
        self.run_tasks(self.sell(lot))
        lot.status = "in_stock"
        provider = self.run_tasks(lot.save)
        self.assertEqual(provider.calls[0][0], "edit")
        self.assertNotIn(SOLD_MARK, provider.calls[0][3])

    def test_publishing_switch_off_still_marks_sold(self):
        lot, _ = self.posted()
        ChannelPublishingSettings.objects.filter(pk=1).update(enabled=False)
        provider = self.run_tasks(self.sell(lot))
        self.assertEqual(provider.calls[0][0], "edit")


class PriceTests(LifecycleTestCase):
    def test_price_change_edits_text(self):
        lot, _ = self.posted()
        lot.price = 12345
        provider = self.run_tasks(lot.save)
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(provider.calls[0][:3], ("edit", PUBLIC, 22))
        self.assertIn("12345", provider.calls[0][3])
        self.assertNotIn(SOLD_MARK, provider.calls[0][3])

    def test_currency_change_edits_text(self):
        lot, _ = self.posted()
        lot.currency = "EUR"
        provider = self.run_tasks(lot.save)
        self.assertIn("EUR", provider.calls[0][3])

    def test_save_without_changes_queues_nothing(self):
        lot, _ = self.posted()
        lot.refresh_from_db()  # price from the DB is Decimal('10000.00'): same value, not a change
        with mock.patch(UPDATE_DELAY) as update, self.captureOnCommitCallbacks(execute=True):
            lot.save()
        update.assert_not_called()

    def test_change_of_unpublished_lot_queues_nothing(self):
        lot = self.lot()
        lot.price = 1
        with mock.patch(UPDATE_DELAY) as update, self.captureOnCommitCallbacks(execute=True):
            lot.save()
        update.assert_not_called()

    def test_update_is_queued_only_after_commit(self):
        lot, post = self.posted()
        lot.price = 777
        with mock.patch(UPDATE_DELAY) as update:
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                lot.save()
            update.assert_not_called()
            for cb in callbacks:
                cb()
        update.assert_called_once_with(post.pk)

    def test_lot_that_became_wholesale_is_deleted_not_edited(self):
        lot, post = self.posted()
        lot.channel = "wholesale"
        lot.price = 9000
        provider = self.run_tasks(lot.save)
        self.assertEqual(provider.calls, [("delete", PUBLIC, 22)])
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.DELETED, "channel_changed"))


class DeleteTests(LifecycleTestCase):
    def test_deleting_lot_deletes_post_with_saved_ids(self):
        lot, post = self.posted()
        with mock.patch(DELETE_DELAY) as delete, self.captureOnCommitCallbacks(execute=True):
            lot.delete()
        delete.assert_called_once_with(post.pk, PUBLIC, 22, "object_deleted")

    def test_deleted_lot_post_is_removed_from_channel(self):
        lot, post = self.posted()
        provider = self.run_tasks(lot.delete)
        self.assertEqual(provider.calls, [("delete", PUBLIC, 22)])
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason, post.listing_id), (S.DELETED, "object_deleted", None))

    def test_message_already_gone_is_deleted_without_retry(self):
        lot, post = self.posted()
        provider = FakeProvider(delete=SendResult(ok=False, reason=MESSAGE_NOT_FOUND))
        with mock.patch.object(delete_channel_post, "retry") as retry:
            self.run_tasks(lot.delete, provider)
        retry.assert_not_called()
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.DELETED, MESSAGE_NOT_FOUND))

    def test_old_post_that_cannot_be_deleted_is_replaced_by_removed_text(self):
        lot, post = self.posted()
        provider = self.run_tasks(lot.delete, FakeProvider(delete=SendResult(ok=False, reason=CANT_DELETE)))
        self.assertEqual(provider.calls[0], ("delete", PUBLIC, 22))
        self.assertEqual(provider.calls[1], ("edit", PUBLIC, 22, "❌ <b>Оголошення знято з публікації</b>", None))
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.DELETED, "object_deleted:edited"))

    def test_failed_delete_keeps_post_and_shows_reason(self):
        lot, post = self.posted()
        self.run_tasks(lot.delete, FakeProvider(delete=SendResult(ok=False, reason="TelegramForbiddenError")))
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.POSTED, "delete:TelegramForbiddenError"))

    def test_update_of_vanished_message_marks_deleted(self):
        lot, post = self.posted()
        lot.price = 1
        self.run_tasks(lot.save, FakeProvider(edit=SendResult(ok=False, reason=MESSAGE_NOT_FOUND)))
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.DELETED, MESSAGE_NOT_FOUND))

    def test_update_of_deleted_post_does_nothing(self):
        _, post = self.posted()
        ChannelPost.objects.filter(pk=post.pk).update(status=S.DELETED)
        with mock.patch(GET_PROVIDER) as get:
            result = update_channel_post(post.pk)
        get.assert_not_called()
        self.assertEqual(result, {"status": "noop", "reason": "not_posted"})


class RepublishTests(LifecycleTestCase):
    def test_force_deletes_old_post_and_publishes_new(self):
        lot, post = self.posted()
        provider = FakeProvider(message=SendResult(ok=True, message_id=33))
        self.run_tasks(lambda: channel.request_publish(lot, force=True), provider)
        self.assertEqual(
            [c[:3] for c in provider.calls], [("delete", PUBLIC, 22), ("message", PUBLIC, provider.calls[1][2])]
        )
        post.refresh_from_db()
        self.assertEqual((post.status, post.message_id), (S.POSTED, 33))
        self.assertEqual(ChannelPost.objects.filter(listing=lot).count(), 1)

    def test_old_message_deleted_after_new_post_does_not_touch_new_one(self):
        # Tasks may run in any order: the late delete of message 22 must not mark the new post 33 deleted.
        lot, post = self.posted()
        ChannelPost.objects.filter(pk=post.pk).update(message_id=33)
        with mock.patch(GET_PROVIDER, return_value=FakeProvider()):
            delete_channel_post(post.pk, PUBLIC, 22, "republish")
        post.refresh_from_db()
        self.assertEqual((post.status, post.message_id), (S.POSTED, 33))

    def test_without_force_posted_lot_is_not_reposted(self):
        lot, _ = self.posted()
        provider = self.run_tasks(lambda: channel.request_publish(lot))
        self.assertEqual(provider.calls, [])

    def test_force_on_sold_lot_keeps_post(self):
        lot, post = self.posted()
        ChannelPost.objects.filter(pk=post.pk).update(status=S.POSTED)
        type(lot).objects.filter(pk=lot.pk).update(status="sold")  # no signals
        lot.refresh_from_db()
        provider = self.run_tasks(lambda: channel.request_publish(lot, force=True))
        self.assertEqual(provider.calls, [])
        post.refresh_from_db()
        self.assertEqual((post.status, post.message_id), (S.POSTED, 22))


class FrozenLotsTests(LifecycleTestCase):
    def test_lots_disabled_nothing_is_edited(self):
        lot, post = self.posted()
        with (
            override_settings(LOTS_ENABLED=False),
            mock.patch(UPDATE_DELAY) as update,
            self.captureOnCommitCallbacks(execute=True),
        ):
            lot.status = "sold"
            lot.save()
        update.assert_not_called()
        post.refresh_from_db()
        self.assertEqual(post.status, S.POSTED)

    def test_lots_disabled_takedown_still_removes_the_post(self):
        lot, post = self.posted()
        with override_settings(LOTS_ENABLED=False):
            provider = self.run_tasks(lot.delete)
        self.assertEqual(provider.calls, [("delete", PUBLIC, 22)])
        post.refresh_from_db()
        self.assertEqual(post.status, S.DELETED)


class PausedLotsTests(LifecycleTestCase):
    def test_lot_sold_during_a_pause_is_marked_sold(self):
        """9.36: a pause stops new posts only, a sold car does not stay «for sale» in the channel."""
        listing, _ = self.posted()
        self.enterContext(override_settings(SECTION_PAUSES_ACTIVE=True))
        self.addCleanup(switches.forget)
        SectionPause.objects.create(flag='LOTS_ENABLED', reason='incident')
        switches.refresh()
        listing.status = listing.ListingStatus.SOLD
        provider = self.run_tasks(listing.save)
        self.assertEqual(len(provider.calls), 1)


class ChangeRetryTests(LifecycleTestCase):
    def _update(self, post, exc, retries=0):
        with mock.patch(GET_PROVIDER, return_value=FakeProvider(edit=exc)):
            return update_channel_post.apply(args=(post.pk,), retries=retries, throw=False)

    def _delete(self, post, exc, retries=0):
        with mock.patch(GET_PROVIDER, return_value=FakeProvider(delete=exc)):
            return delete_channel_post.apply(args=(post.pk, PUBLIC, 22, "sold"), retries=retries, throw=False)

    def test_update_retry_after_really_retries(self):
        _, post = self.posted()
        with mock.patch.object(update_channel_post, "retry", side_effect=Retry("again")) as retry:
            result = self._update(post, _retry_after())
        retry.assert_called_once()
        self.assertEqual(retry.call_args.kwargs["countdown"], 6)
        self.assertEqual(result.state, "RETRY")

    def test_delete_retry_after_really_retries(self):
        _, post = self.posted()
        with mock.patch.object(delete_channel_post, "retry", side_effect=Retry("again")) as retry:
            result = self._delete(post, _retry_after())
        retry.assert_called_once()
        self.assertEqual(retry.call_args.kwargs["countdown"], 6)
        self.assertEqual(result.state, "RETRY")
        post.refresh_from_db()
        self.assertEqual(post.status, S.POSTED)

    def test_retry_after_on_last_attempt_is_shown(self):
        _, post = self.posted()
        with mock.patch.object(update_channel_post, "retry") as retry:
            self._update(post, _retry_after(), retries=update_channel_post.max_retries)
        retry.assert_not_called()
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.POSTED, "update:retry_after_exhausted"))

    def test_network_error_is_retried(self):
        _, post = self.posted()
        with mock.patch.object(delete_channel_post, "retry", side_effect=Retry("again")) as retry:
            result = self._delete(post, ConnectionError("boom"))
        retry.assert_called_once()
        self.assertEqual(result.state, "RETRY")

    def test_network_error_after_last_retry_is_shown(self):
        _, post = self.posted()
        result = self._delete(post, ConnectionError("boom"), retries=delete_channel_post.max_retries)
        self.assertEqual(result.state, "FAILURE")
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.POSTED, "delete:network:ConnectionError"))

    def test_task_options_match_publish(self):
        from telegram_bot.tasks import publish_to_channel

        for task in (update_channel_post, delete_channel_post):
            self.assertEqual(task.rate_limit, publish_to_channel.rate_limit)
            self.assertEqual(task.max_retries, publish_to_channel.max_retries)
            self.assertEqual(task.autoretry_for, publish_to_channel.autoretry_for)


class LifecycleAdminTests(LifecycleTestCase):
    URL = "/admin/listings/listing/"

    def _login_admin(self):
        self.client.force_login(get_user_model().objects.create_superuser(email="root@example.com", password="x"))

    def test_remove_action_deletes_post(self):
        self._login_admin()
        lot, post = self.posted()
        with mock.patch(DELETE_DELAY) as delete, self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(self.URL, {"action": "remove_from_telegram", "_selected_action": [lot.pk]})
        self.assertEqual(resp.status_code, 302)
        delete.assert_called_once_with(post.pk, PUBLIC, 22, "removed_by_admin")

    def test_republish_action_forces(self):
        self._login_admin()
        lot, post = self.posted()
        with (
            mock.patch(DELETE_DELAY) as delete,
            mock.patch("telegram_bot.tasks.publish_to_channel.delay") as publish,
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.client.post(self.URL, {"action": "republish_to_telegram", "_selected_action": [lot.pk]})
        delete.assert_called_once_with(post.pk, PUBLIC, 22, "republish")
        publish.assert_called_once_with(post.pk)

    def test_staff_without_publish_right_cannot_remove_or_republish(self):
        from django.contrib.auth.models import Permission

        broker = get_user_model().objects.create_user(email="broker@example.com", password="x", is_staff=True)
        broker.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="listings", codename__in=["view_listing", "change_listing"]
            )
        )
        self.client.force_login(broker)
        lot, post = self.posted()
        for action in ("remove_from_telegram", "republish_to_telegram"):
            with mock.patch(DELETE_DELAY) as delete, self.captureOnCommitCallbacks(execute=True):
                self.client.post(self.URL, {"action": action, "_selected_action": [lot.pk]})
            delete.assert_not_called()
        post.refresh_from_db()
        self.assertEqual(post.status, S.POSTED)


def _bad_request(text):
    return TelegramBadRequest(method=mock.Mock(), message=text)


class ProviderTests(ChannelTestCase):
    def _real(self, method, side_effect=None, returns=True):
        bot = mock.MagicMock()
        setattr(bot, method, mock.AsyncMock(return_value=returns, side_effect=side_effect))
        bot.session.close = mock.AsyncMock()
        return bot

    def _call(self, bot, fn):
        with mock.patch.object(RealTelegramProvider, "bot", return_value=bot):
            return fn(RealTelegramProvider())

    def test_real_delete_keeps_message_id(self):
        bot = self._real("delete_message")
        result = self._call(bot, lambda p: p.delete_message(PUBLIC, 5))
        self.assertEqual(result, SendResult(ok=True, message_id=5))
        bot.delete_message.assert_awaited_once_with(chat_id=PUBLIC, message_id=5)

    def test_real_edit_passes_keyboard_and_html(self):
        bot = self._real("edit_message_text")
        self._call(
            bot,
            lambda p: p.edit_message_text(
                PUBLIC, 5, "<b>x</b>", buttons=[{"text": "t", "url": "https://e.x"}], parse_mode="HTML"
            ),
        )
        kwargs = bot.edit_message_text.await_args.kwargs
        self.assertEqual(
            (kwargs["chat_id"], kwargs["message_id"], kwargs["text"], kwargs["parse_mode"]),
            (PUBLIC, 5, "<b>x</b>", "HTML"),
        )
        self.assertEqual(kwargs["reply_markup"].inline_keyboard[0][0].url, "https://e.x")

    def test_real_bad_request_reasons(self):
        cases = {
            "Bad Request: message to delete not found": MESSAGE_NOT_FOUND,
            "Bad Request: message to edit not found": MESSAGE_NOT_FOUND,
            "Bad Request: message can't be deleted": CANT_DELETE,
            "Bad Request: there is no text in the message to edit": NO_TEXT,
            "Bad Request: chat not found": "TelegramBadRequest",
        }
        for text, reason in cases.items():
            with self.subTest(text=text):
                bot = self._real("delete_message", side_effect=_bad_request(text))
                result = self._call(bot, lambda p: p.delete_message(PUBLIC, 5))
                self.assertEqual(result, SendResult(ok=False, reason=reason))

    def test_real_not_modified_is_success(self):
        bot = self._real(
            "edit_message_caption",
            side_effect=_bad_request("Bad Request: message is not modified: specified new message content is the same"),
        )
        result = self._call(bot, lambda p: p.edit_message_caption(PUBLIC, 5, "x"))
        self.assertEqual(result, SendResult(ok=True, message_id=5))

    def test_real_without_ids_is_not_configured(self):
        provider = RealTelegramProvider()
        self.assertEqual(provider.delete_message(PUBLIC, None).reason, NOT_CONFIGURED)
        self.assertEqual(provider.edit_message_text("", 5, "x").reason, NOT_CONFIGURED)
        self.assertEqual(provider.edit_message_caption(PUBLIC, 0, "x").reason, NOT_CONFIGURED)

    def test_demo_records_changes_in_outbox(self):
        provider = DemoTelegramProvider()
        self.assertEqual(provider.edit_message_text(PUBLIC, 7, "new"), SendResult(ok=True, message_id=7))
        self.assertEqual(provider.edit_message_caption(PUBLIC, 7, "cap"), SendResult(ok=True, message_id=7))
        self.assertEqual(provider.delete_message(PUBLIC, 7), SendResult(ok=True, message_id=7))
        bodies = list(OutboxMessage.objects.order_by("pk").values_list("body", flat=True))
        self.assertEqual(bodies, ["[edit #7]\nnew", "[edit caption #7]\ncap", "[delete #7]"])

    def test_disabled_skips_changes(self):
        provider = DisabledTelegramProvider()
        for result in (
            provider.edit_message_text(PUBLIC, 7, "x"),
            provider.edit_message_caption(PUBLIC, 7, "x"),
            provider.delete_message(PUBLIC, 7),
        ):
            self.assertEqual(result, SendResult(ok=False, reason=NOT_CONFIGURED))


class ReviewFixTests(LifecycleTestCase):
    """security-reviewer 5.2b: B2B data never edited into the public post; a cancelled send leaves nothing."""

    def test_sold_and_wholesale_in_one_save_is_deleted_not_edited(self):
        lot, post = self.posted()
        lot.status, lot.channel = 'sold', 'wholesale'
        provider = self.run_tasks(lot.save)
        self.assertEqual(provider.calls, [('delete', PUBLIC, 22)])
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.DELETED, 'channel_changed'))

    def test_only_channel_change_deletes_public_post(self):
        lot, post = self.posted()
        lot.channel = 'wholesale'
        provider = self.run_tasks(lot.save)
        self.assertEqual(provider.calls, [('delete', PUBLIC, 22)])

    def test_express_flag_change_deletes_public_post(self):
        lot, post = self.posted()
        lot.is_express_buyout = True
        provider = self.run_tasks(lot.save)
        self.assertEqual(provider.calls, [('delete', PUBLIC, 22)])

    def test_delete_while_sending_removes_fresh_message(self):
        lot = self.lot()
        test = self

        class CancellingProvider(FakeProvider):
            def send_message(self, *args, **kwargs):
                result = super().send_message(*args, **kwargs)
                test.assertEqual(ChannelPost.objects.get(listing=lot).status, S.SENDING)
                channel.request_delete(lot, channel.REASON_REMOVED_BY_ADMIN)
                return result

        post, provider = self.publish(lot, CancellingProvider())
        self.assertEqual([c[:3] for c in provider.calls], [('message', PUBLIC, provider.calls[0][2]),
                                                           ('delete', PUBLIC, 22)])
        self.assertEqual((post.status, post.reason, post.message_id), (S.SKIPPED, 'removed_by_admin', None))

    def test_deleted_post_is_not_deleted_again(self):
        lot, post = self.posted()
        ChannelPost.objects.filter(pk=post.pk).update(status=S.DELETED)
        provider = self.run_tasks(lot.delete)
        self.assertEqual(provider.calls, [])

    def test_expected_bad_request_is_not_an_integration_error(self):
        from integrations.models import IntegrationHealth
        bot = mock.MagicMock()
        bot.delete_message = mock.AsyncMock(side_effect=_bad_request('Bad Request: message to delete not found'))
        bot.session.close = mock.AsyncMock()
        with mock.patch.object(RealTelegramProvider, 'bot', return_value=bot):
            RealTelegramProvider().delete_message(PUBLIC, 5)
        self.assertFalse(IntegrationHealth.objects.filter(provider_key='telegram', error_count__gt=0).exists())
        bot.delete_message = mock.AsyncMock(side_effect=_bad_request('Bad Request: chat not found'))
        with mock.patch.object(RealTelegramProvider, 'bot', return_value=bot):
            RealTelegramProvider().delete_message(PUBLIC, 5)
        self.assertTrue(IntegrationHealth.objects.filter(provider_key='telegram', error_count=1).exists())

    def test_edit_rules_keep_sold_but_nothing_else(self):
        self.assertEqual(channel.pick_channel(self.lot(status='sold'), for_edit=True), (PUBLIC, ''))
        sold_wholesale = self.lot(status='sold', channel='wholesale')
        self.assertEqual(channel.pick_channel(sold_wholesale, for_edit=True), ('', 'wholesale_not_published'))


@override_settings(C2C_ENABLED=True, TELEGRAM_LOCAL_CHANNEL_ID='')
class LocalEditRuleTests(ChannelTestCase):
    def test_sold_ad_may_keep_post_hidden_may_not(self):
        from local_listings.models import LocalListing
        from tests.factories import make_local_listing
        status = LocalListing.Status
        self.assertEqual(channel.pick_channel(make_local_listing(self.seller, status=status.SOLD), for_edit=True),
                         (PUBLIC, ''))
        self.assertEqual(channel.pick_channel(make_local_listing(self.seller, status=status.SOLD)), ('', 'not_active'))
        self.assertEqual(channel.pick_channel(make_local_listing(self.seller, status=status.HIDDEN), for_edit=True),
                         ('', 'not_active'))
        sold_with_contact = make_local_listing(self.seller, status=status.SOLD, model='0671234567')
        self.assertEqual(channel.pick_channel(sold_with_contact, for_edit=True), ('', 'contact_in_text'))
