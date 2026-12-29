"""One failure of a periodic task or a critical letter reaches the owner; a stale exchange rate too."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from core import watchdog
from core.tasks import CRITICAL_LETTER_TASKS, alert_failed_task_growth
from integrations.email import send_email
from integrations.tasks import send_email_task, send_lead_code_email_task
from pricing.models import ExchangeRate
from task_ledger.models import FailedTask
from tests.base import CleanCacheTestCase
from users.tasks import send_password_reset_email_task

TG = 'telegram_bot.sender.send_message'


@override_settings(FAILED_TASK_ALERT_THRESHOLD=5, FAILED_TASK_ALERT_CHAT_ID='-100777', FAILED_TASK_ALERT_EMAIL='')
class FirstFailureTests(CleanCacheTestCase):
    def run_after_failure(self, name):
        FailedTask.objects.create(task_name=name)
        with mock.patch(TG, return_value=mock.Mock(ok=True)) as tg:
            alert_failed_task_growth()
        return tg.call_count

    def test_periodic_task_alerts_from_the_first_failure(self):
        self.assertEqual(self.run_after_failure('pricing.tasks.fetch_nbu_rates_task'), 1)

    def test_critical_letters_alert_from_the_first_failure(self):
        self.assertEqual(
            CRITICAL_LETTER_TASKS, (send_password_reset_email_task.name, send_lead_code_email_task.name))
        for name in CRITICAL_LETTER_TASKS:
            with self.subTest(name=name):
                self.assertEqual(self.run_after_failure(name), 1)

    def test_ordinary_task_waits_for_the_threshold(self):
        self.assertEqual(self.run_after_failure(send_email_task.name), 0)

    def test_the_same_failure_is_not_repeated_within_the_pause(self):
        self.run_after_failure('pricing.tasks.fetch_nbu_rates_task')
        with mock.patch(TG, return_value=mock.Mock(ok=True)) as tg:
            alert_failed_task_growth()
        self.assertEqual(tg.call_count, 0)


class CriticalLetterQueueTests(CleanCacheTestCase):
    def test_critical_letter_goes_to_its_own_task(self):
        with mock.patch.object(send_lead_code_email_task, 'delay') as critical, \
                mock.patch.object(send_email_task, 'delay') as ordinary:
            send_email('a@afy-mail.test', 's', 'b', critical=True)
        critical.assert_called_once_with('a@afy-mail.test', 's', 'b')
        ordinary.assert_not_called()

    def test_critical_task_sends_the_letter(self):
        send_lead_code_email_task.delay('a@afy-mail.test', 'code', 'b')
        self.assertEqual([m.subject for m in mail.outbox], ['code'])


@override_settings(EXCHANGE_RATE_MAX_AGE_DAYS=3)
class StaleRateTests(CleanCacheTestCase):
    def rate(self, currency, days_old):
        ExchangeRate.objects.create(from_currency=currency, to_currency='UAH', rate=Decimal('40'),
                                    date=timezone.localdate() - timedelta(days=days_old))

    def test_fresh_rates_are_fine(self):
        self.rate('USD', 3)
        self.assertIsNone(watchdog.check_exchange_rates())

    def test_one_stale_pair_is_a_problem(self):
        self.rate('USD', 0)
        self.rate('EUR', 4)
        self.assertEqual(watchdog.check_exchange_rates().code, 'rate_stale')

    def test_no_rates_at_all_is_left_to_launch_check(self):
        self.assertIsNone(watchdog.check_exchange_rates())

    def test_the_watchdog_runs_the_check(self):
        self.assertIs(watchdog.CHECKS['rates'], watchdog.check_exchange_rates)
