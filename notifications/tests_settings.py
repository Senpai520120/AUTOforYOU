"""9.20: notification settings, quiet hours, the delivery journal."""
import datetime
import threading
from decimal import Decimal
from unittest import skipUnless
from unittest.mock import patch

from django.core import mail
from django.db import DatabaseError, connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from integrations.tasks import send_notification
from local_listings.services import _notify_owner, publish_price
from notifications.deferred import send_due
from notifications.email import send_user_email
from notifications.models import (
    DeferredMessage,
    DeliveryLog,
    EmailUnsubscribe,
    Notification,
    NotificationPreference,
)
from notifications.preferences import KYIV, group_of, quiet_until
from notifications.services import notify
from notifications.tasks import purge_old_notifications
from tests.factories import auth_client, make_local_listing, make_user
from users.export import build_user_export

URL = '/api/v1/notifications/settings/'
DELAY = 'integrations.tasks.send_notification.delay'
NOW = 'django.utils.timezone.now'
PROVIDER = 'telegram_bot.provider.get_telegram_provider'


def kyiv(hour, minute=0, day=10):
    return datetime.datetime(2026, 6, day, hour, minute, tzinfo=KYIV)


def quiet(user, start=(22, 0), end=(8, 0)):
    NotificationPreference.objects.update_or_create(user=user, defaults={
        'quiet_enabled': True, 'quiet_start': datetime.time(*start), 'quiet_end': datetime.time(*end)})


class SettingsApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user()
        cls.other = make_user()

    def setUp(self):
        self.client = auth_client(self.user)

    def test_anonymous_gets_401(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(URL).status_code, 401)
        self.assertEqual(self.client.patch(URL, {}, format='json').status_code, 401)

    def test_defaults_are_everything_on_and_no_quiet_hours(self):
        data = self.client.get(URL).json()
        self.assertEqual(
            {value for channels in data['groups'].values() for value in channels.values()}, {True})
        self.assertEqual(data['quiet_hours'], {'enabled': False, 'start': '22:00', 'end': '08:00'})
        self.assertNotIn('email', data['groups']['messages'])

    def test_change_touches_only_own_settings_and_only_what_was_sent(self):
        body = {'groups': {'messages': {'telegram': False}}, 'quiet_hours': {'enabled': True, 'start': '23:30'}}
        data = self.client.patch(URL, body, format='json').json()
        self.assertEqual(data['groups']['messages'], {'site': True, 'telegram': False})
        self.assertEqual(data['quiet_hours'], {'enabled': True, 'start': '23:30', 'end': '08:00'})
        self.assertEqual(auth_client(self.other).get(URL).json()['groups']['messages']['telegram'], True)
        self.assertFalse(NotificationPreference.objects.filter(user=self.other).exists())
        again = self.client.patch(URL, {'groups': {'messages': {'telegram': True}}}, format='json').json()
        self.assertEqual(again['groups']['messages']['telegram'], True)
        self.assertEqual(again['quiet_hours']['enabled'], True)

    def test_email_switch_is_the_unsubscribe_of_the_letter(self):
        self.client.patch(URL, {'groups': {'my_ads': {'email': False}}}, format='json')
        self.assertEqual(
            list(EmailUnsubscribe.objects.values_list('user_id', 'kind')), [(self.user.pk, 'listing_expiring')])
        self.assertFalse(self.client.get(URL).json()['groups']['my_ads']['email'])
        self.client.patch(URL, {'groups': {'my_ads': {'email': True}}}, format='json')
        self.assertFalse(EmailUnsubscribe.objects.exists())

    def test_group_without_letters_rejects_email(self):
        response = self.client.patch(URL, {'groups': {'messages': {'email': False}}}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_window_must_leave_an_hour_open(self):
        for start, end, status in (('08:00', '07:59', 400), ('00:00', '23:01', 400), ('08:00', '07:00', 200)):
            with self.subTest(start=start, end=end):
                body = {'quiet_hours': {'start': start, 'end': end}}
                self.assertEqual(self.client.patch(URL, body, format='json').status_code, status)

    def test_equal_start_and_end_rejected(self):
        response = self.client.patch(URL, {'quiet_hours': {'start': '08:00'}}, format='json')
        self.assertEqual(response.status_code, 400)


class SwitchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user(telegram_id=555)

    def mute(self, *muted):
        NotificationPreference.objects.create(user=self.user, muted=list(muted))

    def test_site_switch_stops_the_notice_on_the_site_only(self):
        self.mute('messages:site')
        with patch(DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            notify(self.user.pk, 'new_message', {'sender': 'A', 'listing': 'B', 'preview': 'C'})
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(delay.call_args.kwargs, {'group': 'messages'})

    def test_security_and_legal_notices_cannot_be_muted(self):
        self.mute(*[f'{g}:{c}' for g in ('messages', 'my_ads', 'requests') for c in ('site', 'telegram')])
        with patch(DELAY) as delay, self.captureOnCommitCallbacks(execute=True):
            notify(self.user.pk, 'account_warning', {'reason': 'r'})
        self.assertEqual(Notification.objects.get().type, 'account_warning')
        self.assertEqual(delay.call_args.kwargs, {})

    def test_telegram_switch(self):
        self.mute('messages:telegram')
        with patch(PROVIDER) as provider:
            result = send_notification(self.user.pk, 'text', group='messages')
        self.assertEqual(result, {'sent': False, 'reason': 'switched off'})
        provider.return_value.send_message.assert_not_called()


class QuietHoursTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user(telegram_id=555)

    def test_window_over_midnight(self):
        quiet(self.user)
        self.assertIsNone(quiet_until(self.user.pk, kyiv(21, 59)))
        self.assertEqual(quiet_until(self.user.pk, kyiv(22)), kyiv(8, day=11))
        self.assertEqual(quiet_until(self.user.pk, kyiv(7, 59)), kyiv(8))
        self.assertIsNone(quiet_until(self.user.pk, kyiv(8)))

    def test_window_within_a_day(self):
        quiet(self.user, (13, 0), (15, 0))
        self.assertEqual(quiet_until(self.user.pk, kyiv(14)), kyiv(15))
        self.assertIsNone(quiet_until(self.user.pk, kyiv(12)))
        self.assertIsNone(quiet_until(self.user.pk, kyiv(16)))

    def test_telegram_waits_and_is_sent_once_after_the_quiet_hours(self):
        quiet(self.user)
        with patch(PROVIDER) as provider, patch(NOW, return_value=kyiv(23)):
            provider.return_value.send_message.return_value.ok = True
            send_notification(self.user.pk, 'text', group='messages')
            self.assertEqual(send_due(), 0)
            provider.return_value.send_message.assert_not_called()
        message = DeferredMessage.objects.get()
        self.assertEqual(message.send_after, kyiv(8, day=11))
        with patch(PROVIDER) as provider, patch(NOW, return_value=kyiv(8, 5, day=11)), patch(DELAY) as delay:
            self.assertEqual(send_due(), 1)
            self.assertEqual(send_due(), 0)
        delay.assert_called_once_with(self.user.pk, 'text', buttons=None, group='messages')
        self.assertFalse(DeferredMessage.objects.exists())

    def test_message_stays_when_the_queue_is_down(self):
        DeferredMessage.objects.create(
            user=self.user, channel='telegram', group='messages', text='t', send_after=timezone.now())
        with patch(DELAY, side_effect=ConnectionError), self.assertLogs('notifications.deferred', 'ERROR'):
            self.assertEqual(send_due(), 0)
        self.assertEqual(DeferredMessage.objects.count(), 1)

    def test_dropping_a_message_too_old_to_send_is_logged(self):
        message = DeferredMessage.objects.create(
            user=self.user, channel='telegram', group='messages', text='t', send_after=timezone.now())
        DeferredMessage.objects.filter(pk=message.pk).update(created_at=timezone.now() - datetime.timedelta(days=3))
        with self.assertLogs('notifications.deferred', 'WARNING') as logs:
            self.assertEqual(send_due(), 0)
        self.assertIn('1 deferred messages', logs.output[0])
        self.assertFalse(DeferredMessage.objects.exists())

    def test_notice_without_a_group_goes_at_once(self):
        quiet(self.user)
        with patch(PROVIDER) as provider, patch(NOW, return_value=kyiv(23)):
            provider.return_value.send_message.return_value.ok = True
            self.assertEqual(send_notification(self.user.pk, 'text'), {'sent': True})

    @override_settings(SITE_URL='https://site.test', EMAIL_MODE='real')
    def test_optional_letter_waits_and_keeps_the_unsubscribe_headers(self):
        quiet(self.user)
        with patch(NOW, return_value=kyiv(23)):
            self.assertTrue(send_user_email(self.user, 'listing_expiring', 'Тема', 'Текст'))
        self.assertEqual(len(mail.outbox), 0)
        with patch(NOW, return_value=kyiv(9, day=11)), self.captureOnCommitCallbacks(execute=True):
            send_due()
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        self.assertIn('List-Unsubscribe', mail.outbox[0].extra_headers)

    @override_settings(EMAIL_MODE='real')
    def test_security_letter_is_not_held(self):
        quiet(self.user)
        with patch(NOW, return_value=kyiv(23)):
            send_user_email(self.user, 'password_reset', 'Тема', 'Текст')
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(DeferredMessage.objects.exists())


class DeliveryLogTests(TestCase):
    def test_journal_has_the_result_without_the_text(self):
        user = make_user(telegram_id=555)
        with patch(PROVIDER) as provider:
            provider.return_value.send_message.return_value.ok = True
            send_notification(user.pk, 'secret text', group='requests')
        row = DeliveryLog.objects.values('user_id', 'channel', 'group', 'status').get()
        self.assertEqual(row, {'user_id': user.pk, 'channel': 'telegram', 'group': 'requests', 'status': 'sent'})
        self.assertNotIn('text', {f.name for f in DeliveryLog._meta.get_fields()})


class HeldMessageTests(TestCase):
    """What changed while a message waited for the end of the quiet hours."""

    def setUp(self):
        self.user = make_user(telegram_id=555)
        quiet(self.user)

    def change(self, **fields):
        type(self.user).objects.filter(pk=self.user.pk).update(**fields)

    def hold_letter(self):
        with patch(NOW, return_value=kyiv(23)):
            send_user_email(self.user, 'listing_expiring', 'Тема', 'Текст')

    def flush(self):
        with patch(NOW, return_value=kyiv(9, day=11)), self.captureOnCommitCallbacks(execute=True):
            send_due()

    @override_settings(SITE_URL='https://site.test', EMAIL_MODE='real')
    def test_letter_is_dropped_when_the_person_may_not_get_it_any_more(self):
        for fields in (
            {'is_banned': True}, {'is_active': False}, {'deleted_at': kyiv(1)},
            {'deletion_scheduled_at': kyiv(1)}, {'is_email_verified': False},
        ):
            with self.subTest(fields):
                self.hold_letter()
                self.change(**fields)
                self.flush()
                self.assertEqual(len(mail.outbox), 0)
                self.assertFalse(DeferredMessage.objects.exists())
                self.change(is_banned=False, is_active=True, deleted_at=None, deletion_scheduled_at=None,
                            is_email_verified=True)

    @override_settings(SITE_URL='https://site.test', EMAIL_MODE='real')
    def test_letter_is_dropped_after_unsubscribing(self):
        self.hold_letter()
        EmailUnsubscribe.objects.create(user=self.user, kind='listing_expiring')
        self.flush()
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(DeferredMessage.objects.exists())

    def test_telegram_is_dropped_after_the_group_is_switched_off(self):
        with patch(PROVIDER) as provider, patch(NOW, return_value=kyiv(23)):
            send_notification(self.user.pk, 'text', group='messages')
        NotificationPreference.objects.filter(user=self.user).update(muted=['messages:telegram'])
        with patch(PROVIDER) as provider:
            self.flush()
        provider.return_value.send_message.assert_not_called()
        self.assertFalse(DeferredMessage.objects.exists())

    def test_message_older_than_two_days_is_deleted_unsent(self):
        message = DeferredMessage.objects.create(
            user=self.user, channel='telegram', group='messages', text='t', send_after=timezone.now())
        DeferredMessage.objects.filter(pk=message.pk).update(
            created_at=timezone.now() - datetime.timedelta(days=2, minutes=1))
        with patch(DELAY) as delay:
            send_due()
        delay.assert_not_called()
        self.assertFalse(DeferredMessage.objects.exists())

    def test_notice_about_an_ad_is_dropped_once_the_ad_is_off_the_catalog(self):
        listing = make_local_listing(make_user())
        for fields, sent in (
            ({'status': 'active'}, 1), ({'status': 'sold'}, 0),
            ({'status': 'active', 'expires_at': kyiv(1)}, 0),
        ):
            with self.subTest(fields):
                with patch(PROVIDER), patch(NOW, return_value=kyiv(23)):
                    send_notification(self.user.pk, 'text', group='favorites', listing_id=listing.pk)
                type(listing).objects.filter(pk=listing.pk).update(**fields)
                with patch(DELAY) as delay:
                    self.flush()
                self.assertEqual(delay.call_count, sent)
                self.assertFalse(DeferredMessage.objects.exists())

    def test_nothing_waiting_goes_to_one_who_asked_to_delete_the_account(self):
        with patch(PROVIDER), patch(NOW, return_value=kyiv(23)):
            send_notification(self.user.pk, 'text', group='messages')
        type(self.user).objects.filter(pk=self.user.pk).update(deletion_scheduled_at=timezone.now())
        with patch(DELAY) as delay:
            self.flush()
        delay.assert_not_called()
        self.assertFalse(DeferredMessage.objects.exists())

    @override_settings(LOCAL_LISTING_PRICE_DROP_MIN_PERCENT=1)
    def test_waiting_price_drop_is_dropped_once_the_price_is_back(self):
        listing = make_local_listing(make_user(), price='500000')
        publish_price(listing, at=timezone.now() - datetime.timedelta(days=5))
        for price, sent in (('450000', 1), ('500000', 0)):
            with self.subTest(price):
                with patch(PROVIDER), patch(NOW, return_value=kyiv(23)), patch(DELAY) as delay:
                    delay.side_effect = lambda *args, **kwargs: send_notification(*args, **kwargs)
                    with self.captureOnCommitCallbacks(execute=True):
                        notify(self.user.pk, 'favorite_price_drop', {
                            'listing': 'a', 'old_price': '1', 'new_price': '2', 'currency': 'UAH',
                        }, listing_id=listing.pk)
                listing.price = Decimal(price)
                listing.save(update_fields=['price'])
                publish_price(listing)
                with patch(DELAY) as delay:
                    self.flush()
                self.assertEqual(delay.call_count, sent)

    @override_settings(EMAIL_MODE='real')
    def test_approval_waits_and_a_refusal_does_not(self):
        listing = make_local_listing(self.user)
        with patch(NOW, return_value=kyiv(23)), patch(PROVIDER), self.captureOnCommitCallbacks(execute=True):
            _notify_owner(listing, approved=True)
            self.assertEqual(len(mail.outbox), 0)
            _notify_owner(listing, approved=False, reason='фото')
        self.assertEqual([letter.subject.endswith('відхилено') for letter in mail.outbox], [True])

    def test_a_failing_letter_does_not_reach_the_moderator(self):
        listing = make_local_listing(self.user)
        with (
            patch('notifications.deferred.quiet_until', side_effect=RuntimeError),
            patch(PROVIDER),
            self.assertLogs('notifications.deferred', 'ERROR'),
        ):
            _notify_owner(listing, approved=True)

    def test_export_has_the_waiting_message(self):
        DeferredMessage.objects.create(user=self.user, channel='telegram', text='чекає', send_after=timezone.now())
        self.assertEqual([row['text'] for row in build_user_export(self.user)['deferred_messages']], ['чекає'])


@skipUnless(connection.vendor == 'postgresql', 'row locks need PostgreSQL')
class ParallelFlushTests(TransactionTestCase):
    def test_row_taken_by_another_run_is_skipped(self):
        DeferredMessage.objects.create(
            user=make_user(), channel='telegram', group='messages', text='t', send_after=timezone.now())
        locked, release = threading.Event(), threading.Event()

        def hold():
            try:
                with transaction.atomic():
                    list(DeferredMessage.objects.select_for_update())
                    locked.set()
                    release.wait(10)
            finally:
                connection.close()

        thread = threading.Thread(target=hold)
        thread.start()
        try:
            self.assertTrue(locked.wait(10))
            with patch(DELAY) as delay:
                self.assertEqual(send_due(), 0)
            delay.assert_not_called()
        finally:
            release.set()
            thread.join()


class JournalTests(TestCase):
    @override_settings(DELIVERY_LOG_RETENTION_DAYS=90, NOTIFICATION_RETENTION_DAYS=0)
    def test_journal_has_its_own_period(self):
        user = make_user()
        old, fresh = (DeliveryLog.objects.create(user=user, channel='telegram', status='sent') for _ in range(2))
        DeliveryLog.objects.filter(pk=old.pk).update(created_at=timezone.now() - datetime.timedelta(days=91))
        purge_old_notifications()
        self.assertEqual(list(DeliveryLog.objects.values_list('pk', flat=True)), [fresh.pk])

    def test_journal_failure_does_not_fail_the_sent_message(self):
        user = make_user(telegram_id=555)
        with (
            patch(PROVIDER) as provider,
            patch.object(DeliveryLog.objects, 'create', side_effect=DatabaseError),
            self.assertLogs('notifications.preferences', 'ERROR'),
        ):
            provider.return_value.send_message.return_value.ok = True
            self.assertEqual(send_notification(user.pk, 'text', group='requests'), {'sent': True})

    def test_only_these_types_cannot_be_switched_off(self):
        self.assertEqual(
            {value for value in Notification.Type.values if group_of(value) is None},
            {
                'listing_rejected', 'listing_hidden', 'account_warning', 'report_reviewed',
                'service_profile_status', 'open_request_hidden', 'new_lead', 'lead_undelivered',
                'contact_anomaly', 'moderation_pending', 'report_new', 'autohide_deferred', 'user_report_new',
                'service_moderation', 'dealer_decision',
            },
        )
