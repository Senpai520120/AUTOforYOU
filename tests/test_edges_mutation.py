"""Small apps: exact edges found untested by the mutation run (journal, feedback, metrics, tracking, failed tasks)."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from aiogram.exceptions import TelegramRetryAfter
from celery.exceptions import Retry
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from audit.models import AuditLog
from audit.tasks import purge_audit_log
from feedback.models import ContactMessage
from feedback.tasks import _alert_text
from listings.serializers import ListingSerializer
from metrics.services import record_metric
from metrics.tasks import send_funnel_report_telegram
from shipments.models import TrackingEvent
from site_settings.models import SiteSettings
from task_ledger.sanitize import safe_error
from task_ledger.signals import _param_names, record_failed_task


class JournalTests(TestCase):
    def test_nothing_is_deleted_without_a_term(self):
        for days in (None, 0, -1):
            with self.subTest(days=days), override_settings(AUDIT_LOG_RETENTION_DAYS=days):
                self.assertEqual(purge_audit_log(), 0)
        self.assertFalse(AuditLog.objects.exists())
        with override_settings(AUDIT_LOG_RETENTION_DAYS=1):
            purge_audit_log()
        self.assertEqual(AuditLog.objects.count(), 1)

    def test_a_copy_of_a_row_is_never_written_over_it(self):
        with override_settings(AUDIT_LOG_RETENTION_DAYS=1):
            purge_audit_log()
        with patch('django.db.models.Model.save') as save:
            AuditLog().save()
        self.assertIs(save.call_args.kwargs['force_insert'], True)


class FailedTaskTests(TestCase):
    def test_length_of_the_error(self):
        for size, shown in ((999, 999), (1000, 1000), (1001, 1001), (1500, 1001)):
            with self.subTest(size=size):
                text = safe_error('я ' * (size // 2) + 'я' * (size % 2))
                self.assertEqual((len(text), text.endswith('…')), (shown, size > 1000))

    def test_a_record_without_details(self):
        self.assertEqual(_param_names(None), [])
        with patch('task_ledger.signals.capture_message') as sent:
            record_failed_task(sender='x', task_id=None)
            record_failed_task(sender=SimpleNamespace(name='y', request=SimpleNamespace(retries=2, delivery_info={'routing_key': 'q'})), task_id='7')
        from task_ledger.models import FailedTask
        self.assertEqual(list(FailedTask.objects.order_by('pk').values_list('task_name', 'task_id', 'retries', 'queue')),
                         [('x', '', 0, ''), ('y', '7', 2, 'q')])
        self.assertEqual([call.kwargs['extra']['task_id'] for call in sent.call_args_list], ['', '7'])


class ReportTests(SimpleTestCase):
    def send(self, retries, wait):
        error = TelegramRetryAfter(method=MagicMock(), message='x', retry_after=wait)
        send_funnel_report_telegram.push_request(retries=retries)
        try:
            with patch('telegram_bot.provider.telegram_configured', return_value=True), patch('telegram_bot.sender.send_message', side_effect=error), \
                    patch.object(send_funnel_report_telegram, 'retry', return_value=Retry()) as again:
                try:
                    send_funnel_report_telegram.run.__wrapped__('x')  # without the automatic retry around it
                except (Retry, ConnectionError) as result:
                    return type(result), again.call_args and again.call_args.kwargs['countdown']
        finally:
            send_funnel_report_telegram.pop_request()

    def test_when_telegram_asks_to_wait(self):
        most = send_funnel_report_telegram.max_retries
        self.assertEqual(self.send(0, 5), (Retry, 6))
        self.assertEqual(self.send(most - 1, 5), (Retry, 6))
        for retries in (most, most + 1):
            self.assertEqual(self.send(retries, 5), (ConnectionError, None))

    def test_a_counter_never_breaks_the_page(self):
        with patch('metrics.services.transaction.on_commit', side_effect=RuntimeError), self.assertLogs('metrics', 'WARNING'):
            record_metric('phone_view')


class SmallAnswersTests(TestCase):
    def test_letter_about_one_or_many_messages(self):
        topic = ContactMessage._meta.get_field('topic').choices[0][0]
        rows = [ContactMessage(pk=pk, topic=topic) for pk in (3, 7)]
        self.assertIn('№3', _alert_text(rows[:1]))
        self.assertIn('нових звернень: 2, останнє №7', _alert_text(rows))

    def test_the_announcement_lives_through_its_last_day(self):
        today = timezone.localdate()
        for until, shown in ((None, True), (today, True), (today + timedelta(days=1), True), (today - timedelta(days=1), False)):
            with self.subTest(until=until):
                self.assertEqual(SiteSettings(announcement_text=' x ', announcement_until=until).current_announcement, 'x' if shown else '')

    def test_fast_buyout(self):
        now = timezone.now()
        with patch('listings.serializers.timezone.now', return_value=now):
            for on, until, active in ((False, None, False), (False, now + timedelta(days=1), False), (True, None, True),
                                      (True, now, False), (True, now + timedelta(seconds=1), True), (True, now - timedelta(seconds=1), False)):
                with self.subTest(on=on, until=until):
                    lot = SimpleNamespace(is_express_buyout=on, express_buyout_until=until)
                    self.assertIs(ListingSerializer().get_is_express_active(lot), active)

    def test_photo_of_a_shipment(self):
        for photo, pk, shown in (('a.jpg', 1, True), ('', 1, False), ('a.jpg', None, False)):
            with self.subTest(photo=photo, pk=pk):
                self.assertIs(TrackingEvent(pk=pk, shipment_id=5, photo=photo).get_photo_url() is not None, shown)
