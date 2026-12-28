"""Held messages, quiet hours and unsubscribe links: edges found untested by the mutation run."""
import datetime
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from celery.exceptions import SoftTimeLimitExceeded
from django.core import signing
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework import serializers

from notifications import deferred, preferences, services, settings_views, tokens
from notifications.models import DeferredMessage, DeliveryLog, Notification
from notifications.tasks import purge_old_notifications
from tests.factories import make_user


class HeldMessageTests(TestCase):
    def held(self, channel=preferences.EMAIL, **kw):
        kw.setdefault('user', make_user())
        return DeferredMessage.objects.create(channel=channel, kind='x', subject='s', text='t', send_after=timezone.now(), **kw)

    def test_who_still_gets_it(self):
        now = timezone.now()
        for change, wanted in (({}, True), ({'is_active': False}, False), ({'is_banned': True}, False), ({'deleted_at': now}, False), ({'deletion_scheduled_at': now}, False)):
            message = self.held(preferences.TELEGRAM, user=make_user(**change))
            with self.subTest(change=change):
                self.assertIs(deferred._still_wanted(message), wanted)

    def test_an_unwanted_one_is_dropped_and_not_counted(self):
        message = self.held(user=make_user(is_banned=True))
        self.assertEqual(deferred._send_one(message.pk), 0)
        self.assertFalse(DeferredMessage.objects.exists())

    def test_what_the_mail_answered(self):
        S = DeliveryLog.Status
        for configured, queued, sent, status in ((True, True, 1, S.QUEUED), (True, False, 0, None), (False, False, 1, S.FAILED)):
            DeliveryLog.objects.all().delete()
            message = self.held()
            with self.subTest(configured=configured, queued=queued), patch('notifications.deferred._still_wanted', return_value=True), \
                    patch('notifications.deferred.send_email', return_value={'configured': configured, 'queued': queued}):
                self.assertEqual(deferred._send_one(message.pk), sent)
                self.assertIs(DeferredMessage.objects.filter(pk=message.pk).exists(), not sent)
                self.assertEqual(DeliveryLog.objects.values_list('status', flat=True).first(), status)


class QuietHoursTests(TestCase):
    def test_both_kinds_of_window(self):
        user, time = make_user(), datetime.time
        for start, end, hour, minute, quiet in (
            (22, 8, 22, 0, True), (22, 8, 21, 59, False), (22, 8, 7, 59, True), (22, 8, 8, 0, False), (13, 15, 13, 0, True),
            (13, 15, 15, 0, False), (13, 15, 12, 59, False), (13, 15, 23, 0, False),
        ):
            row = SimpleNamespace(quiet_enabled=True, quiet_start=time(start), quiet_end=time(end))
            now = datetime.datetime(2026, 5, 5, hour, minute, tzinfo=preferences.KYIV)
            with self.subTest(start=start, hour=hour, minute=minute), patch('notifications.preferences._preference', return_value=row):
                until = preferences.quiet_until(user.pk, now)
                self.assertIs(until is not None, quiet)
                if quiet:
                    self.assertTrue(now < until <= now + timedelta(hours=10))
                    self.assertEqual(until.hour, end)

    def test_window_without_a_gap(self):
        field = next(c for c in vars(settings_views).values() if hasattr(c, 'validate_quiet_hours'))
        context, time = SimpleNamespace(context={'request': SimpleNamespace(user=make_user())}), datetime.time
        for start, end, good in ((22, 8, True), (8, 22, True), (8, 8, False), (8, 7, True)):
            with self.subTest(start=start, end=end):
                hours = {'start': time(start), 'end': time(end)}
                if good:
                    self.assertEqual(field.validate_quiet_hours(context, hours), hours)
                else:
                    self.assertRaises(serializers.ValidationError, field.validate_quiet_hours, context, hours)
        with self.assertRaises(serializers.ValidationError):
            field.validate_quiet_hours(context, {'start': time(8), 'end': time(7, 1)})


class LinkTests(SimpleTestCase):
    def test_how_long_a_link_lives(self):
        for days, seconds in ((0, None), (None, None), (-1, None), (1, 86400), (3, 259200)):
            with self.subTest(days=days), override_settings(UNSUBSCRIBE_TOKEN_MAX_AGE_DAYS=days):
                self.assertEqual(tokens._max_age(), seconds)

    def test_only_whole_numbers(self):
        self.assertEqual(tokens.parse_lead_token(tokens.make_lead_token(5)), 5)
        self.assertEqual(tokens.parse_search_token(tokens.make_search_token(5, 6)), (5, 6))
        for value in ('5', True, None, 5.0):
            with self.subTest(value=value):
                self.assertIsNone(tokens.parse_lead_token(signing.dumps({'l': value}, salt=tokens.LEAD_SALT)))
                self.assertIsNone(tokens.parse_search_token(signing.dumps({'s': 5, 'u': value}, salt=tokens.SEARCH_SALT)))


class FailureTests(TestCase):
    def test_a_broken_text_still_leaves_a_title(self):
        with patch('notifications.services._fill', side_effect=KeyError), self.assertLogs('notifications', 'ERROR'):
            title, text = services.render_template(Notification.Type.choices[0][0], {})
        self.assertTrue(title)
        self.assertEqual(text, '')

    def test_many_at_once(self):
        user = make_user()
        with patch.object(Notification.objects, 'bulk_create', side_effect=ValueError), self.assertLogs('notifications', 'ERROR'):
            services.notify_site_many([user.pk], Notification.Type.choices[0][0], {})
        with patch.object(Notification.objects, 'bulk_create', side_effect=SoftTimeLimitExceeded), self.assertRaises(SoftTimeLimitExceeded):
            services.notify_site_many([user.pk], Notification.Type.choices[0][0], {})

    def test_old_ones_are_kept_without_a_term(self):
        Notification.objects.create(user=make_user(), type=Notification.Type.choices[0][0], title='x')
        Notification.objects.update(created_at=timezone.now() - timedelta(days=9999))
        for days, deleted in ((0, 0), (None, 0), (1, 1)):
            with self.subTest(days=days), override_settings(NOTIFICATION_RETENTION_DAYS=days):
                self.assertEqual(purge_old_notifications(), deleted)
