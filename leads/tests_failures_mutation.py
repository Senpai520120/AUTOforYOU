"""Requests when something around them fails (cache, Telegram, mail, a broken template) and the edges of their rules.
Found untested by the mutation run."""
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import count
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from billiard.exceptions import SoftTimeLimitExceeded
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError as ApiError
from rest_framework.test import APIClient

from leads import client_mail, commission, crm, deal_actual, notify, services, tasks
from leads.exports import filter_leads
from leads.funnel import funnel, month_bounds
from leads.models import (
    Lead,
    LeadCommission,
    LeadExportLog,
    LeadNotificationSettings,
    LeadReminder,
    LeadStatus,
    LeadStatusChange,
    NotifyStatus,
    validate_template,
)
from leads.serializers import REMINDER_MAX_AHEAD
from notifications.models import Notification
from tests.factories import auth_client, make_admin_role, make_broker, make_lead, make_user

DAY = date(2026, 5, 10)
BROKEN = RuntimeError('down')
OWNER = {'FAILED_TASK_ALERT_CHAT_ID': '1', 'LEAD_UNANSWERED_ALERT_COOLDOWN_MINUTES': 7}
_numbers = count(1)


def numbered_lead(**kw):
    return make_lead(public_id=f'AFY-F-{next(_numbers):04d}', **kw)


@override_settings(**OWNER)
class OwnerAlertTests(TestCase):
    """The owner hears about a problem even when the cache or a channel is broken."""

    def alerts(self):
        lead = numbered_lead()
        return (('backup chat', lambda: notify.alert_owner_backup_used(lead, 'x')),
                ('unanswered', tasks.alert_unanswered_leads))

    def run_all(self, **cache_errors):
        for name, run in self.alerts():
            with self.subTest(name), patch('metrics.reports.unanswered_leads', return_value=([1], [])), \
                    patch('django.core.cache.cache') as shared, patch('leads.tasks.cache') as own, \
                    patch('core.tasks._send_failed_task_alert') as send:
                cache = shared if name == 'backup chat' else own
                for method, error in cache_errors.items():
                    getattr(cache, method).side_effect = error
                yield run, cache, send

    def test_pause_is_as_long_as_the_setting_says(self):
        for run, cache, send in self.run_all():
            run()
            self.assertEqual(cache.add.call_args.kwargs['timeout'], 7 * 60)
            send.assert_called_once()
            cache.delete.assert_not_called()

    def test_no_second_alert_during_the_pause(self):
        for run, cache, send in self.run_all():
            cache.add.return_value = False
            self.assertFalse(run())
            send.assert_not_called()

    def test_broken_cache_does_not_silence_the_alert(self):
        for run, _, send in self.run_all(add=BROKEN, delete=BROKEN):
            send.return_value = False
            self.assertFalse(run())
            send.assert_called_once()

    def test_a_channel_that_raises_counts_as_not_delivered(self):
        lead = numbered_lead()
        with patch('core.tasks._send_failed_task_alert', side_effect=BROKEN), patch('django.core.cache.cache') as cache:
            self.assertIs(notify.alert_owner_undelivered([lead]), False)
            self.assertIs(notify.alert_owner_backup_used(lead, 'x'), False)
            cache.delete.assert_called_once_with(notify.BACKUP_ALERT_KEY)

    @override_settings(FAILED_TASK_ALERT_CHAT_ID='', FAILED_TASK_ALERT_EMAIL='')
    def test_without_a_channel(self):
        lead = numbered_lead()
        self.assertIs(notify.alert_owner_undelivered([lead]), False)
        self.assertIs(notify.alert_owner_backup_used(lead, 'x'), False)

    def test_a_failed_alert_does_not_stop_the_repeated_sending(self):
        with patch('leads.tasks._alert_owner_pending', side_effect=BROKEN), self.assertLogs('leads', 'WARNING'):
            self.assertEqual(tasks.resend_undelivered_leads()['resent'], 0)


class BrokerNoticeTests(TestCase):
    def test_everyone_is_counted(self):
        for _ in range(2):
            make_broker()
            make_admin_role()
        self.assertEqual(notify.notify_brokers_in_app('x', '/x'), 2)
        self.assertEqual(notify.alert_admins_undelivered(numbered_lead()), 2)
        self.assertEqual(Notification.objects.count(), 4)

    def test_channel_needs_the_switch_the_chat_and_the_token(self):
        cfg = LeadNotificationSettings.get_solo()
        for enabled, chat, token in ((1, 1, 1), (0, 1, 1), (1, 0, 1), (1, 1, 0)):
            cfg.telegram_enabled, cfg.telegram_chat_id = bool(enabled), '-100' if chat else ''
            cfg.save()
            with self.subTest(enabled=enabled, chat=chat, token=token), override_settings(TELEGRAM_BROKER_CHAT_ID=''), \
                    patch('telegram_bot.provider.telegram_configured', return_value=bool(token)):
                self.assertIs(notify.telegram_channel_configured(), bool(enabled and chat and token))

    def test_a_repeat_is_marked_on_a_line_of_its_own(self):
        first = numbered_lead()
        lead = numbered_lead(duplicate_of=first)
        note = notify.duplicate_note(lead)
        self.assertEqual(notify.render_new_lead_text(lead, 'text'), f'{note}\ntext')
        cfg = LeadNotificationSettings.get_solo()
        cfg.email_body_template, cfg.email_subject_template = 'body', 'subject'
        self.assertEqual(notify.render_new_lead_email(lead, cfg), (f'{note}: subject', f'{note}\n\nbody'))

    def test_text_of_exactly_the_limit_is_not_cut(self):
        for size, kept in ((notify.TELEGRAM_LIMIT, notify.TELEGRAM_LIMIT), (notify.TELEGRAM_LIMIT + 2, notify.TELEGRAM_LIMIT // 2 + 1)):
            with self.subTest(size=size):
                lead = numbered_lead()
                lead.comment = 'я' * size  # longer than the column: PostgreSQL would not store it
                self.assertEqual(len(notify.render_new_lead_text(lead, '{comment}')), kept)

    def test_a_short_field_is_dropped_whole(self):
        fill = 'я' * (notify.TELEGRAM_LIMIT - 1)
        for size, kept in ((40, 0), (42, 0)):
            text = notify.render_new_lead_text(numbered_lead(comment='x' * size), fill + '{comment}')
            with self.subTest(size=size):
                self.assertEqual(text.count('x'), kept)
        text = notify.render_new_lead_text(numbered_lead(comment='x' * 42), 'я' * (notify.TELEGRAM_LIMIT - 21) + '{comment}')
        self.assertEqual(text.count('x'), 21)
        with self.assertRaises(notify.MessageTooLong):
            notify.render_new_lead_text(numbered_lead(comment='x'), 'я' * (notify.TELEGRAM_LIMIT + 1))

    def test_a_broken_referrer_is_shown_as_direct(self):
        self.assertEqual(notify._email_source(Lead(referrer='https://[broken')), notify.DIRECT)
        self.assertEqual(notify._email_source(Lead(referrer='https://site.test/a?b')), 'site.test')


class TemplateTests(TestCase):
    def test_every_placeholder_is_checked(self):
        validate_template('text {{ }} {id} tail')
        for value in ('{{ {a.b}', 'a {id!r}', '{id:>5}', '{0}', '{'):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                validate_template(value)

    def test_a_broken_template_marks_the_request(self):
        lead = numbered_lead()
        cfg = LeadNotificationSettings.get_solo()
        cfg.telegram_enabled, cfg.telegram_chat_id, cfg.broker_emails = True, '-100', 'broker@mail.test'
        cfg.new_lead_template = cfg.email_body_template = '{id.nothing}'
        cfg.save()
        with patch('telegram_bot.provider.telegram_configured', return_value=True), self.assertLogs('leads', 'WARNING'):
            self.assertEqual(tasks._telegram_step(MagicMock(), lead, cfg, False), {'status': NotifyStatus.FAILED})
            self.assertEqual(tasks.notify_broker_email(lead.pk), {'status': NotifyStatus.FAILED})
        lead.refresh_from_db()
        self.assertEqual((lead.telegram_error, lead.email_error), ('template_error', 'template_error'))

    def test_a_failure_of_the_mail_step_is_not_left_as_sending(self):
        lead = numbered_lead()
        with patch('leads.notify.broker_emails', side_effect=BROKEN), self.assertLogs('leads', 'WARNING'):
            tasks.notify_broker_email(lead.pk)
        lead.refresh_from_db()
        self.assertEqual((lead.email_status, lead.email_error), (NotifyStatus.FAILED, 'RuntimeError'))


class SendToAllTests(SimpleTestCase):
    def test_result_of_several_addresses(self):
        good, off, bad = {'configured': True, 'queued': True}, {'configured': False}, {'configured': True, 'error': 'full'}
        for answers, expected in (
            ([good, good], (NotifyStatus.SENT, '')), ([BROKEN, good], (NotifyStatus.SENT, 'partial:RuntimeError')),
            ([off, off], (NotifyStatus.SKIPPED, '')), ([off, bad], (NotifyStatus.FAILED, 'full')),
            ([BROKEN, BROKEN], (NotifyStatus.FAILED, 'RuntimeError')),
        ):
            send = MagicMock(side_effect=answers)
            with self.subTest(answers=answers):
                self.assertEqual(tasks._send_to_all(send, ['a', 'b'], 's', 'b', 1), expected)
                self.assertEqual(send.call_count, 2)


class RetryTests(TestCase):
    """A lost connection is tried again a fixed number of times, never without an end."""

    def one(self, error, retries, allow=True):
        task = MagicMock(retry=MagicMock(side_effect=InterruptedError))
        task.request.retries = retries
        lead = numbered_lead()
        with patch('telegram_bot.sender.send_message', side_effect=error):
            try:
                return tasks._send_one(task, lead, '1', 'x', None, False, allow)[0], task
            except InterruptedError:
                return 'retry', task

    def test_last_attempt(self):
        flood = type('Flood', (Exception,), {'retry_after': 5})()
        for error in (ConnectionError(), flood):
            for retries, allow, expected in (
                (0, True, 'retry'), (tasks.MAX_RETRIES - 1, True, 'retry'), (tasks.MAX_RETRIES, True, NotifyStatus.FAILED),
                (tasks.MAX_RETRIES + 1, True, NotifyStatus.FAILED), (0, False, NotifyStatus.FAILED),
            ):
                with self.subTest(error=type(error).__name__, retries=retries, allow=allow):
                    self.assertEqual(self.one(error, retries, allow)[0], expected)
        self.assertEqual(self.one(flood, 0)[1].retry.call_args.kwargs['countdown'], 6)

    def test_journal_waits_longer_every_time(self):
        run = tasks.send_journal_task.run.__func__
        for result, eager, retries, countdown in (
            ('failed', False, 0, 60), ('failed', False, 2, 180), ('failed', False, tasks.MAX_RETRIES, None),
            ('failed', False, tasks.MAX_RETRIES + 1, None), ('failed', True, 0, None), ('sent', False, 0, None),
        ):
            task = MagicMock(retry=MagicMock(side_effect=InterruptedError))
            task.request.retries = retries
            with self.subTest(result=result, eager=eager, retries=retries), \
                    override_settings(CELERY_TASK_ALWAYS_EAGER=eager), \
                    patch('leads.services.send_journal_message', return_value=result):
                if countdown is None:
                    self.assertEqual(run(task, 1), {'status': result})
                else:
                    self.assertRaises(InterruptedError, run, task, 1)
                    self.assertEqual(task.retry.call_args.kwargs['countdown'], countdown)

    @override_settings(LEAD_JOURNAL_CHAT_ID='')
    def test_journal_that_is_off_sends_nothing(self):
        numbered_lead()
        self.assertEqual(tasks.resend_journal(), {'sent': 0})

    @override_settings(LEAD_JOURNAL_CHAT_ID='-1')
    def test_journal_without_a_message_number_is_tried_again(self):
        lead = numbered_lead()
        for ok, number in ((True, None), (False, 5)):
            answer = SimpleNamespace(ok=ok, message_id=number, reason='')
            with self.subTest(ok=ok), patch('telegram_bot.provider.telegram_configured', return_value=True), \
                    patch('telegram_bot.sender.send_message', return_value=answer), self.assertLogs('leads', 'WARNING'):
                self.assertEqual(services.send_journal_message(lead.pk), 'failed')


class ReminderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.broker, cls.now = make_broker(), timezone.now()
        cls.rows = [LeadReminder.objects.create(lead=numbered_lead(assigned_to=cls.broker), author=cls.broker, remind_at=cls.now)
                    for _ in range(2)]

    def test_one_broken_reminder_does_not_stop_the_others(self):
        with patch('leads.crm._send_one', side_effect=[BROKEN, 1]), self.assertLogs('leads', 'WARNING'):
            self.assertEqual(crm.send_due_reminders(self.now), 1)

    def test_the_time_limit_of_the_task_does_stop_it(self):
        with patch('leads.crm._send_one', side_effect=SoftTimeLimitExceeded), self.assertRaises(SoftTimeLimitExceeded):
            crm.send_due_reminders(self.now)

    def test_a_reminder_closed_meanwhile_is_not_counted(self):
        self.assertEqual(crm._send_one(0, self.now), 0)
        with patch('leads.crm._may_be_reminded', return_value=False):
            self.assertEqual(crm._send_one(self.rows[0].pk, self.now), 0)

    def test_end_of_today_is_the_next_midnight_in_kyiv(self):
        end = crm.end_of_today(datetime(2026, 5, 10, 20, 59, tzinfo=UTC))
        self.assertEqual(end.astimezone(UTC), datetime(2026, 5, 10, 21, 0, tzinfo=UTC))

    def test_time_of_a_reminder(self):
        from leads.serializers import ReminderSetSerializer
        with patch('leads.serializers.timezone.now', return_value=self.now):
            check = ReminderSetSerializer().validate_remind_at
            for value in (self.now + timedelta(seconds=1), self.now + REMINDER_MAX_AHEAD):
                self.assertEqual(check(value), value)
            for value in (self.now, self.now + REMINDER_MAX_AHEAD + timedelta(seconds=1)):
                with self.subTest(value=value), self.assertRaises(ApiError):
                    check(value)


class AnotherBrokerTests(TestCase):
    """Without the word that it is an administrator, nobody touches a request of another broker."""

    def test_every_action_refuses_by_default(self):
        owner, other = make_broker(), make_broker()
        lead = numbered_lead(assigned_to=owner, status=LeadStatus.IN_PROGRESS)
        LeadReminder.objects.create(lead=lead, author=owner, remind_at=timezone.now())
        later = timezone.now() + timedelta(days=1)
        for name, act in (
            ('reminder', lambda: crm.set_reminder(lead, later, by=other)),
            ('close', lambda: crm.close_reminder(lead, 'done', by=other)),
            ('hand over', lambda: crm.hand_over(lead, other.pk, by=other)),
            ('status', lambda: services.broker_change_status(lead, LeadStatus.REJECTED, by=other)),
            ('partner', lambda: services.set_partner_status(lead, 'bought', by=other)),
            ('answers', lambda: services.qualify_lead(lead, {}, by=other)),
        ):
            with self.subTest(name), self.assertRaises(services.AlreadyTaken):
                act()


class RequestRulesTests(TestCase):
    def test_client_notice_that_fails_is_only_logged(self):
        with patch('leads.services.notify', side_effect=BROKEN), self.assertLogs('leads', 'ERROR'):
            services.notify_client_status(1, 'x', LeadStatus.REJECTED)

    def test_months_are_added_to_a_calendar_date(self):
        for start, months, expected in (
            ((2026, 8, 31), 6, (2027, 2, 28)), ((2026, 6, 30), 6, (2026, 12, 30)), ((2026, 12, 31), 1, (2027, 1, 31)),
            ((2026, 1, 31), 1, (2026, 2, 28)), ((2026, 1, 15), 24, (2028, 1, 15)),
        ):
            with self.subTest(start=start, months=months):
                self.assertEqual(services.add_months(datetime(*start), months), datetime(*expected))

    def test_a_key_taken_by_another_phone(self):
        key = uuid4()
        lead = numbered_lead(idempotency_key=key, phone='+380500000005')
        self.assertEqual(services.find_replay(key, '+380500000005'), lead)
        for phone in ('+380500000004', '+380500000006'):
            with self.subTest(phone=phone), self.assertRaises(services.KeyConflict):
                services.find_replay(key, phone)

    def test_a_wrong_window_switches_the_check_off(self):
        numbered_lead(phone='+380500000005')
        for window in (-5, None, 0):
            with self.subTest(window=window), override_settings(LEAD_DUPLICATE_WINDOW_MINUTES=window):
                self.assertIsNone(services.find_phone_duplicate('+380500000005', timezone.now() - timedelta(minutes=9)))

    def test_a_calculation_of_another_account_is_refused(self):
        owner = make_user()
        for user in (None, AnonymousUser(), make_user(), SimpleNamespace(pk=owner.pk)):
            with self.subTest(user=user), self.assertRaisesMessage(ValueError, 'іншому користувачу'):
                services.create_lead(user=user, data={}, calculation=SimpleNamespace(user_id=owner.pk))

    def test_status_changed_without_an_account(self):
        lead = numbered_lead()
        for by in (None, SimpleNamespace(pk=None), AnonymousUser()):
            services.change_status(lead, LeadStatus.IN_PROGRESS, by=by)
            Lead.objects.filter(pk=lead.pk).update(status=LeadStatus.NEW)
        self.assertEqual(set(LeadStatusChange.objects.values_list('changed_by', flat=True)), {None})

    def test_letter_only_to_a_known_request_with_an_address(self):
        with patch('leads.client_mail.send_email') as send, patch('leads.client_mail.consume_email_slot', return_value=True) as slot:
            client_mail.send_lead_confirmation(0)
            client_mail.send_lead_confirmation(numbered_lead(email='').pk)
            slot.assert_not_called()
            slot.return_value = False
            client_mail.send_lead_confirmation(numbered_lead(email='buyer@mail.test').pk)
            send.assert_not_called()
            slot.return_value = True
            client_mail.send_lead_confirmation(numbered_lead(email='buyer@mail.test').pk)
            send.assert_called_once()


class CommissionEdgeTests(TestCase):
    def test_a_form_opened_before_another_save_is_refused(self):
        record = LeadCommission.objects.create(lead=numbered_lead(), deal_date=DAY, deal_amount=100, deal_currency='USD', commission_currency='USD', commission_due=10)
        version = record.updated_at.isoformat()
        self.assertEqual(commission.lock_for_edit(record.pk, version), record)
        for other in ('', '9999-01-01T00:00:00+00:00', '2000-01-01T00:00:00+00:00'):
            with self.subTest(other=other), self.assertRaisesMessage(ValidationError, 'Запис змінено'):
                commission.lock_for_edit(record.pk, other)

    def test_filter_agrees_with_the_state(self):
        rows = {}
        for name, paid, cancelled in (('due', 0, None), ('partly', Decimal('0.5'), None), ('paid', 10, None),
                                      ('cancelled', 0, DAY)):
            rows[name] = LeadCommission.objects.create(
                lead=numbered_lead(), deal_date=DAY, deal_amount=100, deal_currency='USD', commission_currency='USD', commission_due=10, commission_paid=paid,
                paid_date=DAY if paid else None, cancelled_at=cancelled)
        for name, row in rows.items():
            with self.subTest(name):
                self.assertEqual(row.state, name)
                self.assertEqual(list(commission.filter_state(LeadCommission.objects.all(), name)), [row])

    def test_overpaid_is_paid_and_never_overdue(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        row = LeadCommission(commission_due=Decimal(10), commission_paid=Decimal(11), due_date=yesterday)
        self.assertEqual((row.state, row.is_overdue), ('paid', False))
        row.commission_paid = Decimal('9.5')
        self.assertIs(row.is_overdue, True)


class PlanTests(SimpleTestCase):
    def test_services_without_a_mark_are_not_planned(self):
        for breakdown, expected in (({}, None), ({'broker_services_pending': True}, None),
                                    ({'broker_services_pending': False}, Decimal(7))):
            snapshot = {'breakdown': {'broker_services_total_usd': '7', 'total_usd_full': '100', **breakdown}}
            with self.subTest(breakdown=breakdown):
                self.assertEqual(deal_actual.plan_of(Lead(calculation_snapshot=snapshot))[0]['services_usd'], expected)

    def test_a_request_without_a_calculation(self):
        for snapshot, known in ((None, False), ({}, False), ({'breakdown': {}}, False), ({'breakdown': {'a': 1}}, True)):
            with self.subTest(snapshot=snapshot):
                self.assertIs(deal_actual.compare(Lead(calculation_snapshot=snapshot), None)['has_calculation'], known)

    def test_title_of_a_car_without_a_make(self):
        for inputs, title in (({'year': 2019}, 'Авто 2019 року'), ({}, 'Авто з пригону'),
                              ({'make': 'Audi', 'model': 'A4', 'year': 2019}, 'Audi A4 2019')):
            with self.subTest(inputs=inputs):
                self.assertEqual(deal_actual._car_title(Lead(calculation_snapshot={'inputs_snapshot': inputs})), title)


class ReportTests(TestCase):
    def test_last_day_of_the_export_is_included_and_the_next_is_not(self):
        lead = numbered_lead()
        for moment, included in ((datetime(2026, 5, 10, 23, 59, tzinfo=UTC), True), (datetime(2026, 5, 11, tzinfo=UTC), False)):
            Lead.objects.filter(pk=lead.pk).update(created_at=moment)
            with self.subTest(moment=moment):
                self.assertIs(filter_leads(date_to=DAY).exists(), included)

    def test_export_without_an_account_is_still_logged(self):
        from leads.exports import csv_response
        for user in (None, SimpleNamespace(pk=5)):
            csv_response(Lead.objects.none(), user=user, channel='command', filters={})
        self.assertEqual(LeadExportLog.objects.filter(user=None).count(), 2)

    def test_partner_answers_of_a_month(self):
        start, _ = month_bounds(2026, 5)
        for status in ('', 'bought', 'bought'):
            Lead.objects.filter(pk=numbered_lead(partner_status=status).pk).update(created_at=start)
        numbers = [n for _, n in funnel(2026, 5)['by_partner_status']]
        self.assertEqual((numbers[0], sorted(numbers[1:])), (1, [0] * (len(numbers) - 2) + [2]))
        self.assertEqual({n for _, n in funnel(2026, 6)['by_partner_status']}, {0})


class BrokerApiEdgeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.broker = make_broker()
        cls.lead = numbered_lead(phone='+380501234567', assigned_to=cls.broker)

    def found(self, **params):
        response = auth_client(self.broker).get('/api/v1/broker/leads/', params)
        return response.status_code, response.data.get('count') if response.status_code == 200 else None

    def test_search_by_three_digits_of_a_phone(self):
        self.assertEqual([self.found(search=s) for s in ('456', '45', '999')], [(200, 1), (200, 0), (200, 0)])

    def test_wrong_data_is_refused(self):
        url = f'/api/v1/broker/leads/{self.lead.pk}/assignee/'
        self.assertEqual(auth_client(self.broker).post(url, {'assignee': 'x'}, format='json').status_code, 400)
        with patch('leads.client_mail.email_available', return_value=True), patch('leads.views.require_captcha'):
            answer = APIClient().post('/api/v1/leads/send-calculation/', {'email': 'x'}, format='json')
        self.assertEqual(answer.status_code, 400)
