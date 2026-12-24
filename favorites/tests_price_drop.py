"""9.20: the savers of an ad hear about a lower public price."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from celery.exceptions import SoftTimeLimitExceeded
from django.test import TestCase, override_settings
from django.utils import timezone

from favorites.models import Favorite, PriceDropAlert, PriceDropNotice
from favorites.services import _send_notice, send_price_drop_notices
from favorites.tasks import send_price_drop_notices as send_task
from local_listings.models import ListingPriceHistory
from local_listings.services import publish_price, record_price_change
from notifications.models import Notification, NotificationPreference
from tests.factories import make_local_listing, make_user


@override_settings(C2C_ENABLED=True, LOCAL_LISTING_PRICE_DROP_MIN_PERCENT=1)
class PriceDropNoticeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user()
        cls.saver = make_user()

    def setUp(self):
        self.listing = make_local_listing(self.owner, price='500000')
        publish_price(self.listing, at=timezone.now() - timedelta(days=5))
        self.save_for(self.saver)

    def save_for(self, user):
        favorite = Favorite.objects.create(user=user, local_listing=self.listing)
        Favorite.objects.filter(pk=favorite.pk).update(created_at=timezone.now() - timedelta(days=2))

    def change(self, price):
        self.listing.price = Decimal(price)
        self.listing.save(update_fields=['price'])
        with self.captureOnCommitCallbacks(execute=True):
            record_price_change(self.listing)

    def notices(self):
        return Notification.objects.filter(type='favorite_price_drop')

    def test_saver_is_told_the_old_and_the_new_price(self):
        self.change('450000')
        notice = self.notices().get()
        self.assertEqual(notice.user, self.saver)
        self.assertEqual(notice.link, f'/local/{self.listing.pk}')
        self.assertIn('500000.00 → 450000.00 UAH', notice.text)

    def test_the_old_price_is_the_lowest_it_had_not_the_raised_one(self):
        self.change('900000')
        self.change('450000')
        self.assertIn('500000.00 → 450000.00 UAH', self.notices().get().text)

    def test_many_savers_are_told_in_batches(self):
        second = make_user()
        self.save_for(second)
        with patch('favorites.services.BATCH_SIZE', 1), patch(
            'favorites.tasks.send_price_drop_notices.delay', wraps=send_task.delay,
        ) as batch:
            self.change('450000')
        self.assertEqual(batch.call_count, 3)  # the drop, then one more while a portion comes back full
        self.assertEqual({n.user for n in self.notices()}, {self.saver, second})

    def test_time_limit_is_not_swallowed(self):
        self.drop_with_the_queue_down()
        with patch('notifications.services.create_notification', side_effect=SoftTimeLimitExceeded):
            with self.assertRaises(SoftTimeLimitExceeded):
                send_price_drop_notices()

    def drop_with_the_queue_down(self, price='450000'):
        with patch('favorites.tasks.send_price_drop_notices.delay', side_effect=ConnectionError), \
                self.assertLogs('django.test', 'ERROR'):
            self.change(price)

    def test_the_next_run_sends_what_the_queue_lost(self):
        self.drop_with_the_queue_down()
        self.assertFalse(self.notices().exists())
        send_price_drop_notices()
        send_price_drop_notices()
        self.assertEqual(self.notices().count(), 1)

    def test_a_redelivery_in_the_middle_tells_nobody_twice(self):
        second = make_user()
        self.save_for(second)
        self.drop_with_the_queue_down()
        create = Notification.objects.create
        calls = []

        def die_on_the_second(**fields):
            calls.append(fields)
            if len(calls) == 2:
                raise SoftTimeLimitExceeded
            return create(**fields)

        with patch.object(Notification.objects, 'create', side_effect=die_on_the_second):
            with self.assertRaises(SoftTimeLimitExceeded):
                send_price_drop_notices()
        send_price_drop_notices()
        self.assertEqual(sorted(n.user_id for n in self.notices()), sorted([self.saver.pk, second.pk]))

    def test_a_second_copy_of_the_task_skips_a_sent_row(self):
        self.drop_with_the_queue_down()
        pk = PriceDropNotice.objects.get().pk  # both copies have read it as waiting
        self.assertEqual((_send_notice(pk), _send_notice(pk)), (1, 0))
        self.assertEqual(self.notices().count(), 1)

    def test_a_waiting_notice_of_an_old_price_is_not_sent(self):
        self.drop_with_the_queue_down()
        self.change('480000')
        send_price_drop_notices()
        self.assertFalse(self.notices().exists())

    def test_a_saver_who_left_meanwhile_is_not_told(self):
        self.drop_with_the_queue_down()
        Favorite.objects.all().delete()
        send_price_drop_notices()
        self.assertFalse(self.notices().exists())

    def test_old_rows_are_purged_unsent(self):
        self.drop_with_the_queue_down()
        PriceDropNotice.objects.update(created_at=timezone.now() - timedelta(days=2, minutes=1))
        send_price_drop_notices()
        self.assertFalse(PriceDropNotice.objects.exists())
        self.assertFalse(self.notices().exists())

    def test_once_a_day_per_ad(self):
        self.change('450000')
        self.change('400000')
        self.assertEqual(self.notices().count(), 1)
        PriceDropAlert.objects.update(notified_at=timezone.now() - timedelta(days=1, minutes=1))
        self.change('350000')
        self.assertEqual(self.notices().count(), 2)

    def test_owner_banned_and_leaving_users_are_not_told(self):
        for user in (
            self.owner, make_user(is_banned=True), make_user(is_active=False),
            make_user(deletion_scheduled_at=timezone.now()), make_user(deleted_at=timezone.now()),
        ):
            self.save_for(user)
        self.change('450000')
        self.assertEqual([n.user for n in self.notices()], [self.saver])

    def test_a_waiting_notice_tells_the_price_lowered_once_more(self):
        self.drop_with_the_queue_down()
        self.change('400000')
        send_price_drop_notices()
        self.assertIn('500000.00 → 400000.00 UAH', self.notices().get().text)

    def test_price_raised_and_taken_back_is_not_a_drop(self):
        self.change('600000')
        self.change('550000')
        self.assertFalse(self.notices().exists())

    def test_ad_off_the_catalog_is_silent(self):
        for fields in ({'status': 'hidden'}, {'expires_at': timezone.now() - timedelta(minutes=1)}):
            ListingPriceHistory.objects.all().delete()
            publish_price(self.listing, at=timezone.now() - timedelta(days=5))
            type(self.listing).objects.filter(pk=self.listing.pk).update(**fields)
            self.listing.refresh_from_db()
            self.listing.price = Decimal('400000')
            with self.captureOnCommitCallbacks(execute=True):
                publish_price(self.listing)
            self.assertFalse(self.notices().exists(), fields)

    def test_switched_off_on_the_site(self):
        NotificationPreference.objects.create(user=self.saver, muted=['favorites:site'])
        with patch('integrations.tasks.send_notification.delay') as delay:
            self.change('450000')
        self.assertFalse(self.notices().exists())
        delay.assert_called_once()
