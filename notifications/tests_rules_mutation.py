"""Edges of the quiet hours."""
from datetime import datetime, time

from django.test import TestCase

from notifications.models import NotificationPreference
from notifications.preferences import KYIV, quiet_until
from tests.factories import make_user


class QuietHoursTests(TestCase):
    def ends(self, start, end, clock, enabled=True):
        user = make_user()
        NotificationPreference.objects.create(user=user, quiet_enabled=enabled, quiet_start=start, quiet_end=end)
        until = quiet_until(user.pk, now=datetime.combine(datetime(2026, 5, 10), clock, tzinfo=KYIV))
        return until and (until.day, until.hour)

    def test_over_midnight(self):
        for clock, expected in (
            (time(21, 59), None), (time(22), (11, 8)), (time(23, 59), (11, 8)), (time(0), (10, 8)), (time(7, 59), (10, 8)),
            (time(8), None),
        ):
            with self.subTest(clock=clock):
                self.assertEqual(self.ends(time(22), time(8), clock), expected)

    def test_within_a_day(self):
        for clock, expected in ((time(12, 59), None), (time(13), (10, 15)), (time(14, 59), (10, 15)), (time(15), None)):
            with self.subTest(clock=clock):
                self.assertEqual(self.ends(time(13), time(15), clock), expected)

    def test_switched_off(self):
        self.assertIsNone(self.ends(time(22), time(8), time(23), enabled=False))
        self.assertIsNone(self.ends(time(8), time(8), time(8)))
        self.assertIsNone(quiet_until(make_user().pk))
