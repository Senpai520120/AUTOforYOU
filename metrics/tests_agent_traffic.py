"""Agent traffic counters (12.6)."""
from django.test import override_settings
from django.utils import timezone

from metrics import reports
from metrics.models import DailyMetric, MetricKey
from tests.base import CleanCacheTestCase

URL = '/api/v1/metrics/agent/'
KEY = 'test-only-ssr-key-0123456789-abcdefghijklmnop'


@override_settings(INTERNAL_SSR_KEY=KEY)
class AgentVisitTests(CleanCacheTestCase):
    def post(self, data, secret=KEY):
        headers = {'HTTP_X_INTERNAL_SSR_KEY': secret} if secret else {}
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(URL, data, content_type='application/json', **headers)

    def test_counts_both_segments(self):
        for key in ('ai_bot_visit', 'ai_referral'):
            self.assertEqual(self.post({'key': key}).status_code, 204)
            self.assertEqual(DailyMetric.objects.get(date=timezone.localdate(), key=key).value, 1)

    def test_without_or_with_wrong_key_is_forbidden(self):
        for secret in ('', 'x' * len(KEY)):
            self.assertEqual(self.post({'key': 'ai_bot_visit'}, secret).status_code, 403)
        self.assertFalse(DailyMetric.objects.exists())

    def test_other_counters_and_extra_fields_are_rejected(self):
        for data in ({'key': 'lead'}, {'key': 'ai_bot_visit', 'user_agent': 'GPTBot'}):
            self.assertEqual(self.post(data).status_code, 400)
        self.assertFalse(DailyMetric.objects.exists())

    def test_public_event_endpoint_does_not_take_agent_keys(self):
        response = self.client.post('/api/v1/metrics/event/', {'key': 'ai_referral'}, content_type='application/json')
        self.assertEqual(response.status_code, 400)


class AgentReportTests(CleanCacheTestCase):
    def test_weekly_report_has_the_agent_line(self):
        today = timezone.localdate()
        DailyMetric.objects.create(date=today, key=MetricKey.AI_BOT_VISIT, value=12)
        DailyMetric.objects.create(date=today, key=MetricKey.AI_REFERRAL, value=3)
        text = reports.render_report(reports.collect_funnel(today, today))
        self.assertIn('Сторінки для ШІ-ботів: 12; переходи з ChatGPT/Perplexity: 3', text)
