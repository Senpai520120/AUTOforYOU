"""One failure of a periodic task or a critical letter reaches the owner; a stale exchange rate too."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from core import watchdog
from core.tasks import CRITICAL_LETTER_TASKS, alert_failed_task_growth
from integrations.email import EmailDeliveryError, EmailRecipientRefused, send_email
from integrations.tasks import send_email_task, send_lead_code_email_task
from pricing.models import ExchangeRate
from task_ledger.models import FailedTask
from tests.base import CleanCacheTestCase
from users.tasks import send_password_reset_email_task

TG = 'telegram_bot.sender.send_message'


@override_settings(FAILED_TASK_ALERT_THRESHOLD=5, FAILED_TASK_ALERT_CHAT_ID='-100777', FAILED_TASK_ALERT_EMAIL='')
class FirstFailureTests(CleanCacheTestCase):
    def run_after_failure(self, name, exception_class='EmailDeliveryError'):
        FailedTask.objects.create(task_name=name, exception_class=exception_class)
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

    def test_letter_refused_for_its_address_waits_for_the_threshold(self):
        for name in CRITICAL_LETTER_TASKS:
            with self.subTest(name=name):
                self.assertEqual(self.run_after_failure(name, EmailRecipientRefused.__name__), 0)

    def test_letter_lost_to_our_mail_outage_alerts_at_once(self):
        self.assertEqual(self.run_after_failure(send_lead_code_email_task.name, EmailDeliveryError.__name__), 1)

    def test_refused_letters_still_count_towards_the_threshold(self):
        for _ in range(4):
            FailedTask.objects.create(
                task_name=send_lead_code_email_task.name, exception_class=EmailRecipientRefused.__name__)
        self.assertEqual(
            self.run_after_failure(send_lead_code_email_task.name, EmailRecipientRefused.__name__), 1)

    def test_urgent_alert_does_not_swallow_the_threshold_one(self):
        # The same names and order of magnitude both times: only the reason for the alert differs.
        name = 'pricing.tasks.fetch_nbu_rates_task'
        self.assertEqual(self.run_after_failure(name), 1)
        for _ in range(3):
            FailedTask.objects.create(task_name=name)
        self.assertEqual(self.run_after_failure(name), 1)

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
    def rate(self, pair, days_old=0):
        source, target = pair.split('/')
        ExchangeRate.objects.create(from_currency=source, to_currency=target, rate=Decimal('40'),
                                    date=timezone.localdate() - timedelta(days=days_old))

    def rates(self, **days_old):
        for pair in ('USD/UAH', 'EUR/UAH', 'USD/EUR'):
            days = days_old.get(pair.replace('/', '_'), 0)
            if days is not None:
                self.rate(pair, days)

    def test_fresh_rates_are_fine(self):
        self.rates(USD_UAH=3, EUR_UAH=3, USD_EUR=3)
        self.assertIsNone(watchdog.check_exchange_rates())

    def test_each_used_pair_is_watched(self):
        for pair in ('USD_UAH', 'EUR_UAH', 'USD_EUR'):
            for days in (4, None):
                with self.subTest(pair=pair, days=days):
                    ExchangeRate.objects.all().delete()
                    self.rates(**{pair: days})
                    problem = watchdog.check_exchange_rates()
                    self.assertEqual(problem.code, 'rate_stale')
                    self.assertIn(pair.replace('_', '/'), problem.text)

    def test_stale_unused_pair_is_ignored(self):
        self.rates()
        self.rate('EUR/USD', 100)
        self.rate('PLN/UAH', 100)
        self.assertIsNone(watchdog.check_exchange_rates())

    def test_rate_dated_ahead_does_not_make_the_pair_fresh(self):
        self.rates(USD_UAH=4)
        self.rate('USD/UAH', -1)
        self.assertEqual(watchdog.check_exchange_rates().code, 'rate_stale')

    def test_no_rates_at_all_is_left_to_launch_check(self):
        self.assertIsNone(watchdog.check_exchange_rates())

    def test_the_watchdog_runs_the_check(self):
        self.assertIs(watchdog.CHECKS['rates'], watchdog.check_exchange_rates)
