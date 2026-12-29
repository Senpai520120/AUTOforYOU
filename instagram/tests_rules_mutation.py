"""Limits of the autoposting: a mistake here spams the account or gets it blocked."""
from datetime import timedelta

from django.test import override_settings
from django.utils import timezone

from instagram import service
from instagram.models import InstagramPost, InstagramSettings
from instagram.tests import InstagramTestCase


class PublishLimitTests(InstagramTestCase):
    def started(self, post, **ago):
        InstagramPost.objects.filter(pk=post.pk).update(publish_started_at=timezone.now() - timedelta(**ago))

    @override_settings(INSTAGRAM_DAILY_LIMIT=1)
    def test_daily_limit_counts_one_day(self):
        self.assertFalse(service._limit_reached())
        post = self.posted()
        self.assertTrue(service._limit_reached())
        self.started(post, hours=23)
        self.assertTrue(service._limit_reached())
        self.started(post, hours=25)
        self.assertFalse(service._limit_reached())

    @override_settings(INSTAGRAM_REPOST_COOLDOWN_HOURS=10)
    def test_same_ad_waits_for_its_cooldown(self):
        post = self.posted()
        self.started(post, hours=9)
        self.assertTrue(service._in_cooldown(post.local_listing))
        self.assertFalse(service._in_cooldown(self.ad()))
        self.started(post, hours=11)
        self.assertFalse(service._in_cooldown(post.local_listing))

    def test_ads_older_than_the_consent_and_a_pause(self):
        ad, now = self.ad(), timezone.now()

        def reason(**settings):
            InstagramSettings.objects.update(**{'consent_from': now - timedelta(days=1), 'paused_until': None, **settings})
            return service._global_blocker(ad)
        self.assertEqual(reason(), '')
        self.assertEqual(reason(consent_from=ad.created_at), '')
        self.assertEqual(reason(paused_until=now - timedelta(minutes=1)), '')
        self.assertEqual(reason(consent_from=None), service.REASON_BEFORE_CONSENT)
        self.assertEqual(reason(consent_from=ad.created_at + timedelta(seconds=1)), service.REASON_BEFORE_CONSENT)
        self.assertEqual(reason(paused_until=now + timedelta(minutes=5)), service.REASON_PAUSED)
