"""4.3a (G2.4, G2.5, 05-C4): напоминания о сроке объявления, каналы in-app + Telegram + email."""
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from local_listings.models import LocalListing
from local_listings.tasks import expire_listings, warn_expiring_listings
from notifications.models import Notification, NotificationTemplate
from tests.factories import make_local_listing, make_user

S = LocalListing.Status
EMAIL = override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', EMAIL_HOST='smtp.test',
    DEFAULT_FROM_EMAIL='noreply@site.test', EMAIL_MODE='real', CELERY_TASK_ALWAYS_EAGER=True,
)


def _end_of_today():
    local = timezone.localtime()
    return local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)


def _later_today():
    """Момент в оставшейся части текущих суток (середина между сейчас и полуночью)."""
    now = timezone.now()
    return now + (_end_of_today() - now) / 2


@EMAIL
class ReminderBase(TestCase):
    def setUp(self):
        self.owner = make_user('rem_owner@test.com', phone='+380501112233')
        patcher = mock.patch('integrations.tasks.send_notification.delay')
        self.tg = patcher.start()
        self.addCleanup(patcher.stop)

    def _active(self, expires_at, owner=None, **kw):
        return make_local_listing(owner or self.owner, status=kw.pop('status', S.ACTIVE), expires_at=expires_at, **kw)

    def _notes(self, code):
        return Notification.objects.filter(user=self.owner, type=code)


class TestExpiresToday(ReminderBase):
    def test_creates_in_app_once(self):
        self._active(_later_today())
        warn_expiring_listings()
        self.assertEqual(self._notes('listing_expires_today').count(), 1)

    def test_sends_telegram(self):
        self._active(_later_today())
        warn_expiring_listings()
        self.assertEqual(self.tg.call_count, 1)

    def test_sends_email(self):
        self._active(_later_today())
        warn_expiring_listings()
        self.assertEqual(len(mail.outbox), 1)

    def test_rerun_no_new_notifications(self):
        self._active(_later_today())
        warn_expiring_listings()
        warn_expiring_listings()
        self.assertEqual(Notification.objects.filter(user=self.owner).count(), 1)

    def test_rerun_no_new_email(self):
        self._active(_later_today())
        warn_expiring_listings()
        warn_expiring_listings()
        self.assertEqual(len(mail.outbox), 1)

    def test_today_does_not_also_send_n_days(self):
        self._active(_later_today())
        warn_expiring_listings()
        self.assertEqual(self._notes('listing_expiring').count(), 0)

    def test_flag_set_after_send(self):
        listing = self._active(_later_today())
        warn_expiring_listings()
        listing.refresh_from_db()
        self.assertTrue(listing.expiry_final_warned)

    @override_settings(LISTING_EXPIRY_REMIND_ON_DAY=False)
    def test_disabled_setting_no_today_reminder(self):
        self._active(_later_today())
        warn_expiring_listings()
        self.assertEqual(self._notes('listing_expires_today').count(), 0)

    @override_settings(LISTING_EXPIRY_REMIND_ON_DAY=False)
    def test_disabled_setting_still_sends_n_days(self):
        self._active(_later_today())
        warn_expiring_listings()
        self.assertEqual(self._notes('listing_expiring').count(), 1)

    def test_tomorrow_is_not_today(self):
        self._active(_end_of_today() + timedelta(hours=1))
        warn_expiring_listings()
        self.assertEqual(self._notes('listing_expires_today').count(), 0)

    def test_already_expired_gets_nothing(self):
        self._active(timezone.now() - timedelta(minutes=5))
        warn_expiring_listings()
        self.assertEqual(Notification.objects.count(), 0)

    def test_hidden_gets_nothing(self):
        self._active(_later_today(), status=S.HIDDEN)
        warn_expiring_listings()
        self.assertEqual(Notification.objects.count(), 0)

    def test_blocked_gets_nothing(self):
        self._active(_later_today(), status=S.BLOCKED)
        warn_expiring_listings()
        self.assertEqual(Notification.objects.count(), 0)

    def test_hidden_gets_no_email(self):
        self._active(_later_today(), status=S.HIDDEN)
        warn_expiring_listings()
        self.assertEqual(len(mail.outbox), 0)


class TestNDaysThreshold(ReminderBase):
    def test_n_days_reminder_once(self):
        self._active(timezone.now() + timedelta(days=2, hours=1))
        warn_expiring_listings()
        warn_expiring_listings()
        self.assertEqual(self._notes('listing_expiring').count(), 1)

    def test_threshold_comes_from_settings_outside(self):
        self._active(timezone.now() + timedelta(days=5))
        warn_expiring_listings()
        self.assertEqual(self._notes('listing_expiring').count(), 0)

    @override_settings(LOCAL_LISTING_EXPIRY_WARN_DAYS=7)
    def test_threshold_comes_from_settings_inside(self):
        self._active(timezone.now() + timedelta(days=5))
        warn_expiring_listings()
        self.assertEqual(self._notes('listing_expiring').count(), 1)

    @override_settings(LOCAL_LISTING_EXPIRY_WARN_DAYS=1)
    def test_smaller_threshold_skips_two_days(self):
        self._active(timezone.now() + timedelta(days=2, hours=1))
        warn_expiring_listings()
        self.assertEqual(self._notes('listing_expiring').count(), 0)

    def test_n_days_sets_only_first_flag(self):
        listing = self._active(timezone.now() + timedelta(days=2, hours=1))
        warn_expiring_listings()
        listing.refresh_from_db()
        self.assertFalse(listing.expiry_final_warned)

    def test_both_reminders_in_sequence(self):
        listing = self._active(timezone.now() + timedelta(days=2, hours=1))
        warn_expiring_listings()
        listing.expires_at = _later_today()
        listing.save(update_fields=['expires_at'])
        warn_expiring_listings()
        self.assertEqual(Notification.objects.filter(user=self.owner).count(), 2)

    def test_hidden_gets_no_n_days(self):
        self._active(timezone.now() + timedelta(days=2), status=S.HIDDEN)
        warn_expiring_listings()
        self.assertEqual(Notification.objects.count(), 0)

    def test_renew_resets_expiry_warned(self):
        from local_listings.services import renew_listing_free
        listing = self._active(timezone.now() + timedelta(days=2), expiry_warned=True, expiry_final_warned=True)
        renew_listing_free(listing)
        listing.refresh_from_db()
        self.assertFalse(listing.expiry_warned)

    def test_renew_resets_expiry_final_warned(self):
        from local_listings.services import renew_listing_free
        listing = self._active(timezone.now() + timedelta(days=2), expiry_warned=True, expiry_final_warned=True)
        renew_listing_free(listing)
        listing.refresh_from_db()
        self.assertFalse(listing.expiry_final_warned)


class TestEmailChannel(ReminderBase):
    def test_unverified_email_no_letter(self):
        self.owner.is_email_verified = False
        self.owner.save(update_fields=['is_email_verified'])
        self._active(_later_today())
        warn_expiring_listings()
        self.assertEqual(len(mail.outbox), 0)

    def test_unverified_email_still_in_app(self):
        self.owner.is_email_verified = False
        self.owner.save(update_fields=['is_email_verified'])
        self._active(_later_today())
        warn_expiring_listings()
        self.assertEqual(self._notes('listing_expires_today').count(), 1)

    def test_empty_email_no_letter(self):
        type(self.owner).objects.filter(pk=self.owner.pk).update(email='')
        self._active(_later_today())
        warn_expiring_listings()
        self.assertEqual(len(mail.outbox), 0)

    def test_letter_has_cabinet_link_and_free_renew_text(self):
        self._active(_later_today())
        warn_expiring_listings()
        self.assertIn('/me/local-listings', mail.outbox[0].body)

    def test_letter_says_renew_free(self):
        self._active(_later_today())
        warn_expiring_listings()
        self.assertIn('Продовжте безкоштовно в кабінеті', mail.outbox[0].body)

    def test_no_phone_in_letter(self):
        self._active(_later_today())
        warn_expiring_listings()
        self.assertNotIn('380501112233', mail.outbox[0].subject + mail.outbox[0].body)

    def test_no_owner_email_in_letter_text(self):
        self._active(_later_today())
        warn_expiring_listings()
        self.assertNotIn('rem_owner@test.com', mail.outbox[0].subject + mail.outbox[0].body)

    def test_one_failure_does_not_stop_others(self):
        other = make_user('rem_other@test.com')
        failing = self._active(_later_today())
        fine = self._active(_later_today(), owner=other)

        def flaky(user, kind, subject, body):
            if user.pk == self.owner.pk:
                raise OSError('smtp down')
            return True

        with mock.patch('local_listings.notify.send_listing_email', side_effect=flaky), \
                self.assertLogs('local_listings.tasks', level='ERROR'):
            warn_expiring_listings()
        flags = dict(LocalListing.objects.values_list('pk', 'expiry_final_warned'))
        self.assertEqual(flags, {failing.pk: False, fine.pk: True})

    def test_failure_log_has_no_pii(self):
        self._active(_later_today())
        with mock.patch('local_listings.notify.send_listing_email', side_effect=OSError('rem_owner@test.com')), \
                self.assertLogs('local_listings.tasks', level='ERROR') as logs:
            warn_expiring_listings()
        self.assertNotIn('380501112233', logs.records[0].getMessage())

    def test_failed_listing_rolls_back_in_app(self):
        self._active(_later_today())
        with mock.patch('local_listings.notify.send_listing_email', side_effect=OSError('x')), \
                self.assertLogs('local_listings.tasks', level='ERROR'):
            warn_expiring_listings()
        self.assertEqual(Notification.objects.count(), 0)

    def test_retry_after_failure_delivers(self):
        listing = self._active(_later_today())
        with mock.patch('local_listings.notify.send_listing_email', side_effect=OSError('x')), \
                self.assertLogs('local_listings.tasks', level='ERROR'):
            warn_expiring_listings()
        warn_expiring_listings()
        listing.refresh_from_db()
        self.assertTrue(listing.expiry_final_warned)

    def test_telegram_failure_keeps_flag(self):
        listing = self._active(_later_today())
        self.tg.side_effect = RuntimeError('tg')
        with self.assertLogs('local_listings.tasks', level='ERROR'):
            warn_expiring_listings()
        listing.refresh_from_db()
        self.assertTrue(listing.expiry_final_warned)

    @override_settings(EMAIL_HOST='', EMAIL_MODE='auto')
    def test_smtp_not_configured_in_app_still_works(self):
        self._active(_later_today())
        with self.assertLogs('local_listings.notify', level='WARNING'):
            warn_expiring_listings()
        self.assertEqual(self._notes('listing_expires_today').count(), 1)

    @override_settings(EMAIL_HOST='', EMAIL_MODE='auto')
    def test_smtp_not_configured_warning_has_no_pii(self):
        self._active(_later_today())
        with self.assertLogs('local_listings.notify', level='WARNING') as logs:
            warn_expiring_listings()
        self.assertNotIn('rem_owner@test.com', logs.output[0])

    @override_settings(EMAIL_HOST='', EMAIL_MODE='auto')
    def test_smtp_not_configured_telegram_still_works(self):
        self._active(_later_today())
        with self.assertLogs('local_listings.notify', level='WARNING'):
            warn_expiring_listings()
        self.assertEqual(self.tg.call_count, 1)


class TestTemplates(ReminderBase):
    def test_text_comes_from_admin_template(self):
        NotificationTemplate.objects.update_or_create(
            code='listing_expires_today', defaults={'title': 'Свій заголовок {listing}', 'text': 'Свій текст'})
        self._active(_later_today())
        warn_expiring_listings()
        self.assertEqual(self._notes('listing_expires_today').get().title, 'Свій заголовок Toyota Camry 2020')

    def test_missing_template_uses_code_fallback(self):
        NotificationTemplate.objects.filter(code='listing_expires_today').delete()
        self._active(_later_today())
        warn_expiring_listings()
        self.assertIn('закінчується сьогодні', self._notes('listing_expires_today').get().title)

    def test_seeded_templates_exist(self):
        codes = set(NotificationTemplate.objects.filter(
            code__in=['listing_expiring', 'listing_expires_today', 'listing_expired']).values_list('code', flat=True))
        self.assertEqual(codes, {'listing_expiring', 'listing_expires_today', 'listing_expired'})

    def test_notification_links_to_cabinet(self):
        self._active(_later_today())
        warn_expiring_listings()
        self.assertEqual(self._notes('listing_expires_today').get().link, '/me/local-listings')


class TestExpireListings(ReminderBase):
    def test_active_becomes_expired(self):
        listing = self._active(timezone.now() - timedelta(hours=1))
        expire_listings()
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.EXPIRED)

    def test_expired_notification_type_and_text(self):
        self._active(timezone.now() - timedelta(hours=1))
        expire_listings()
        self.assertIn('Продовжте безкоштовно в кабінеті', self._notes('listing_expired').get().text)

    def test_expired_email_sent(self):
        self._active(timezone.now() - timedelta(hours=1))
        expire_listings()
        self.assertEqual(len(mail.outbox), 1)

    def test_blocked_past_expiry_stays_blocked(self):
        listing = self._active(timezone.now() - timedelta(days=1), status=S.BLOCKED)
        expire_listings()
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.BLOCKED)

    def test_hidden_past_expiry_stays_hidden(self):
        listing = self._active(timezone.now() - timedelta(days=1), status=S.HIDDEN)
        expire_listings()
        listing.refresh_from_db()
        self.assertEqual(listing.status, S.HIDDEN)

    def test_blocked_past_expiry_no_notification(self):
        self._active(timezone.now() - timedelta(days=1), status=S.BLOCKED)
        expire_listings()
        self.assertEqual(Notification.objects.count(), 0)
