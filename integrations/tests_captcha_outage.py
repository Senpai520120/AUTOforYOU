"""A dead or misconfigured Turnstile refuses real visitors: the owner hears about a series, not about bots."""
from unittest import mock

import httpx
from django.test import RequestFactory, override_settings

from integrations.captcha import (
    OUTAGE_THRESHOLD,
    TURNSTILE_TOKEN_MAX_LENGTH,
    CaptchaFailed,
    TurnstileVerifier,
    require_captcha,
)
from tests.base import CleanCacheTestCase

TG = 'telegram_bot.sender.send_message'
POST = 'integrations.captcha.httpx.post'


@override_settings(CAPTCHA_PROVIDER='turnstile', TURNSTILE_SECRET_KEY='test-only-secret',
                   FAILED_TASK_ALERT_CHAT_ID='-100777', FAILED_TASK_ALERT_EMAIL='')
class CaptchaOutageTests(CleanCacheTestCase):
    def refuse(self, times, **siteverify):
        request = RequestFactory().post('/')
        with mock.patch(POST, **siteverify), mock.patch(TG, return_value=mock.Mock(ok=True)) as tg:
            for _ in range(times):
                with self.assertRaises(CaptchaFailed):
                    require_captcha(request, {'captcha_token': 'x'}, point='broker_lead')
        return tg

    def answer(self, *codes):
        return {'return_value': mock.Mock(json=mock.Mock(return_value={'success': False, 'error-codes': list(codes)}))}

    def test_unreachable_service_alerts_from_the_threshold(self):
        down = {'side_effect': httpx.ConnectError('down')}
        self.assertEqual(self.refuse(OUTAGE_THRESHOLD - 1, **down).call_count, 0)
        tg = self.refuse(1, **down)
        tg.assert_called_once()
        self.assertIn('Turnstile', tg.call_args.args[1])

    def succeed(self):
        with mock.patch(POST, return_value=mock.Mock(json=mock.Mock(return_value={'success': True}))):
            require_captcha(RequestFactory().post('/'), {'captcha_token': 'x'}, point='broker_lead')

    def test_success_between_failures_starts_the_count_again(self):
        down = {'side_effect': httpx.ConnectError('down')}
        self.refuse(OUTAGE_THRESHOLD - 1, **down)
        self.succeed()
        self.assertEqual(self.refuse(OUTAGE_THRESHOLD - 1, **down).call_count, 0)

    def test_success_with_nothing_counted_writes_nothing(self):
        with mock.patch('integrations.captcha.cache.delete') as delete:
            self.succeed()
        delete.assert_not_called()

    def test_broken_cache_does_not_refuse_a_visitor(self):
        with mock.patch('integrations.captcha.cache.get', side_effect=ConnectionError), \
                self.assertLogs('integrations.captcha', 'WARNING'):
            self.succeed()

    def test_one_alert_for_a_long_series(self):
        self.assertEqual(self.refuse(OUTAGE_THRESHOLD + 5, side_effect=httpx.ConnectError('down')).call_count, 1)

    def test_wrong_secret_alerts(self):
        self.assertEqual(self.refuse(OUTAGE_THRESHOLD, **self.answer('invalid-input-secret')).call_count, 1)

    def test_cloudflare_internal_error_alerts(self):
        self.assertEqual(self.refuse(OUTAGE_THRESHOLD, **self.answer('internal-error')).call_count, 1)

    def test_junk_token_is_refused_without_asking_the_provider(self):
        for token in ('a' * (TURNSTILE_TOKEN_MAX_LENGTH + 1), 'токен'):
            with self.subTest(length=len(token)):
                with mock.patch(POST) as post:
                    self.assertEqual(TurnstileVerifier('test-only-secret').check(token, ''), (False, 'invalid'))
                post.assert_not_called()

    def test_longest_token_still_goes_to_the_provider(self):
        with mock.patch(POST, **self.answer('invalid-input-response')) as post:
            TurnstileVerifier('test-only-secret').check('a' * TURNSTILE_TOKEN_MAX_LENGTH, '')
        post.assert_called_once()

    def test_bots_with_wrong_tokens_stay_silent(self):
        for code in ('invalid-input-response', 'timeout-or-duplicate'):
            with self.subTest(code=code):
                self.assertEqual(self.refuse(OUTAGE_THRESHOLD + 2, **self.answer(code)).call_count, 0)
