"""Task 11.9: posts of imported lots carry the source and follow changes made with QuerySet.update()."""
from unittest import mock

from django.urls import reverse

from favorites.models import Favorite
from integrations.lot_cleanup import delete_source_lots
from integrations.models import LotSource
from listings.lifecycle import mark_unavailable
from listings.models import Listing
from telegram_bot import channel
from telegram_bot.models import ChannelPost, ChannelPublishingSettings
from telegram_bot.models import ChannelPostStatus as S
from telegram_bot.tests_channel import PUBLIC, TASK_DELAY
from telegram_bot.tests_channel_lifecycle import SOLD_MARK, LifecycleTestCase
from tests.factories import make_admin_role, make_user


class ImportedLotPostTests(LifecycleTestCase):
    def setUp(self):
        super().setUp()
        self.source = LotSource.objects.create(code='csv', title='Партнер <US>', adapter='csv')

    def imported(self):
        return self.posted(lot_source=self.source, external_id='A1')

    def lots(self, lot):
        return Listing.objects.filter(pk=lot.pk)

    def assert_deleted(self, provider, post, reason):
        self.assertEqual(provider.calls, [('delete', PUBLIC, 22)])
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.DELETED, reason))

    def test_post_names_the_source(self):
        lot = self.lot(lot_source=self.source, external_id='A1')
        _, provider = self.publish(lot)
        self.assertIn('Джерело: Партнер &lt;US&gt;', provider.calls[0][2])

    def test_hand_entered_lot_has_no_source_line(self):
        _, provider = self.publish(self.lot())
        self.assertNotIn('Джерело', provider.calls[0][2])

    def test_removed_at_the_source_deletes_the_post(self):
        lot, post = self.imported()
        provider = self.run_tasks(lambda: mark_unavailable(lot.pk, Listing.Availability.REMOVED))
        self.assert_deleted(provider, post, channel.REASON_SOURCE_REMOVED)

    def test_sold_at_the_source_marks_the_post(self):
        lot, _ = self.imported()
        provider = self.run_tasks(lambda: mark_unavailable(lot.pk, Listing.Availability.SOLD))
        self.assertEqual([c[0] for c in provider.calls], ['edit'])
        self.assertIn(SOLD_MARK, provider.calls[0][3])
        self.assertIn('Джерело', provider.calls[0][3])

    def test_sold_at_the_source_follows_on_sold_delete(self):
        ChannelPublishingSettings.objects.update_or_create(pk=1, defaults={'on_sold': 'delete'})
        lot, post = self.imported()
        provider = self.run_tasks(lambda: mark_unavailable(lot.pk, Listing.Availability.SOLD))
        self.assert_deleted(provider, post, channel.REASON_SOLD)

    def test_bulk_price_update_edits_the_post(self):
        lot, _ = self.imported()
        provider = self.run_tasks(lambda: self.lots(lot).update(price=12345))
        self.assertEqual([c[0] for c in provider.calls], ['edit'])
        self.assertIn('12345', provider.calls[0][3])

    def test_bulk_update_is_synced_even_if_the_filter_stops_matching(self):
        lot, _ = self.imported()
        provider = self.run_tasks(lambda: self.lots(lot).filter(status='in_stock').update(status='sold'))
        self.assertIn(SOLD_MARK, provider.calls[0][3])

    def test_admin_hide_deletes_the_post_once(self):
        lot, post = self.imported()
        self.client.force_login(make_admin_role(is_staff=True, is_superuser=True))
        provider = self.run_tasks(lambda: self.client.post(
            reverse('admin:listings_listing_changelist'), {'action': 'hide_lots', '_selected_action': [lot.pk]},
        ))
        self.assert_deleted(provider, post, channel.REASON_REMOVED_BY_ADMIN)

    def test_source_takedown_deletes_the_post_of_a_kept_lot(self):
        lot, post = self.imported()
        Favorite.objects.create(user=make_user(), imported_listing=lot)
        provider = self.run_tasks(lambda: delete_source_lots(self.source))
        self.assert_deleted(provider, post, channel.REASON_REMOVED_BY_ADMIN)

    def test_untracked_update_queues_nothing(self):
        lot, _ = self.imported()
        provider = self.run_tasks(lambda: self.lots(lot).update(external_id='A2'))
        self.assertEqual(provider.calls, [])

    def test_queued_post_of_a_removed_lot_is_never_sent(self):
        lot = self.lot(lot_source=self.source, external_id='A1')
        with mock.patch(TASK_DELAY), self.captureOnCommitCallbacks(execute=True):
            channel.request_publish(lot)
        self.run_tasks(lambda: mark_unavailable(lot.pk, Listing.Availability.REMOVED))
        post = ChannelPost.objects.get(listing=lot)
        self.assertEqual((post.status, post.reason), (S.SKIPPED, channel.REASON_SOURCE_REMOVED))

    def test_lots_that_are_no_offer_are_not_published(self):
        for fields, reason in (
            ({'is_hidden': True}, channel.REASON_REMOVED_BY_ADMIN),
            ({'is_demo': True}, channel.REASON_DEMO),
            ({'availability': 'removed'}, channel.REASON_SOURCE_REMOVED),
            ({'availability': 'sold'}, channel.REASON_SOLD),
        ):
            with self.subTest(fields=fields):
                self.assertEqual(channel.pick_channel(self.lot(**fields)), ('', reason))
