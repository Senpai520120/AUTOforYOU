"""The broker's working tools (9.23): notes, the call reminder, hand-over and the speed of the answer."""
from datetime import datetime, timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from audit.models import AuditAction, AuditLog
from leads import crm
from leads.models import LeadNote, LeadReminder, ReminderStatus
from leads.services import anonymize_user_leads, take_lead
from leads.tasks import send_lead_reminders
from leads.tests_broker import LIST, BrokerBase, detail, take_url
from notifications.models import Notification
from notifications.preferences import update_settings
from tests.factories import auth_client, make_admin_role, make_broker, make_user
from users.export import build_user_export

STAFF = '/api/v1/broker/staff/'
SECRET_NOTE = 'Марія, дружина клієнта, +380509998877'


def notes_url(pk):
    return f'{LIST}{pk}/notes/'


def reminder_url(pk):
    return f'{LIST}{pk}/reminder/'


def done_url(pk):
    return f'{LIST}{pk}/reminder/done/'


def assignee_url(pk):
    return f'{LIST}{pk}/assignee/'


def later(hours=1):
    return timezone.now() + timedelta(hours=hours)


class CrmBase(BrokerBase):
    def setUp(self):
        super().setUp()
        self.obj = self.lead()

    def due_reminder(self, lead=None, author=None, **kw):
        return LeadReminder.objects.create(
            lead=lead or self.obj, author=author or self.broker, remind_at=timezone.now() - timedelta(minutes=1), **kw)

    def notices(self, user=None):
        return Notification.objects.filter(user=user or self.broker, type=Notification.Type.LEAD_REMINDER)


class AccessTests(CrmBase):
    def calls(self):
        pk = self.obj.pk
        return [
            ('get', STAFF, None), ('post', notes_url(pk), {'text': 'x'}),
            ('put', reminder_url(pk), {'remind_at': later().isoformat()}), ('delete', reminder_url(pk), None),
            ('post', done_url(pk), None), ('post', assignee_url(pk), {'assignee': None}),
        ]

    def test_anonymous_401(self):
        for method, url, data in self.calls():
            with self.subTest(url=url, method=method):
                self.assertEqual(getattr(APIClient(), method)(url, data, format='json').status_code, 401)

    def test_client_403_even_on_their_own_request(self):
        owner = make_user()
        self.obj = self.lead(user=owner, phone='0671234500')
        client = auth_client(owner)
        for method, url, data in self.calls():
            with self.subTest(url=url, method=method):
                self.assertEqual(getattr(client, method)(url, data, format='json').status_code, 403)
        self.assertFalse(LeadNote.objects.exists())

    def test_unknown_request_404(self):
        for method, url, data in self.calls()[1:]:
            url = url.replace(f'/{self.obj.pk}/', '/999999/')
            with self.subTest(url=url, method=method):
                self.assertEqual(getattr(self.bc, method)(url, data, format='json').status_code, 404)


class NoteTests(CrmBase):
    def test_notes_are_listed_newest_first_with_author(self):
        self.bc.post(notes_url(self.obj.pk), {'text': 'перша'}, format='json')
        response = self.bc.post(notes_url(self.obj.pk), {'text': 'друга'}, format='json')
        self.assertEqual(response.status_code, 201)
        notes = response.json()['notes']
        self.assertEqual([n['text'] for n in notes], ['друга', 'перша'])
        self.assertEqual(notes[0]['author']['id'], self.broker.pk)

    def test_colleague_may_add_a_note_to_a_taken_request(self):
        take_lead(self.obj, make_broker())
        response = self.bc.post(notes_url(self.obj.pk), {'text': 'дзвонив'}, format='json')
        self.assertEqual(response.status_code, 201)

    def test_text_limit_and_empty(self):
        for text in ('', '   ', 'x' * 1001, 'a\x00b'):
            with self.subTest(text=text[:5]):
                response = self.bc.post(notes_url(self.obj.pk), {'text': text}, format='json')
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.bc.post(notes_url(self.obj.pk), {'text': 'x' * 1000}, format='json').status_code, 201)

    def test_append_only(self):
        note = crm.add_note(self.obj, 'x', by=self.broker)
        with self.assertRaises(ValidationError):
            note.save()
        with self.assertRaises(ValidationError):
            note.delete()
        with self.assertRaises(ValidationError):
            LeadNote.objects.update(text='y')

    def test_note_never_reaches_the_client_the_export_or_the_list(self):
        owner = make_user()
        self.obj = self.lead(user=owner, phone='0671234500')
        crm.add_note(self.obj, SECRET_NOTE, by=self.broker)
        self.assertNotIn(SECRET_NOTE, auth_client(owner).get('/api/v1/leads/mine/').content.decode())
        self.assertNotIn(SECRET_NOTE, str(build_user_export(owner)))
        csv = b''.join(self.bc.get(f'{LIST}export.csv').streaming_content).decode()
        self.assertNotIn(SECRET_NOTE, csv)
        self.assertNotIn(SECRET_NOTE, self.bc.get(LIST).content.decode())

    def test_writes_are_limited(self):
        with patch('rest_framework.throttling.ScopedRateThrottle.THROTTLE_RATES', {'lead_crm': '1/hour'}):
            self.bc.post(notes_url(self.obj.pk), {'text': 'a'}, format='json')
            response = self.bc.post(notes_url(self.obj.pk), {'text': 'b'}, format='json')
        self.assertEqual(response.status_code, 429)


class ReminderApiTests(CrmBase):
    def put(self, value, client=None):
        return (client or self.bc).put(reminder_url(self.obj.pk), {'remind_at': value}, format='json')

    def test_time_without_zone_is_kyiv_time(self):
        day = (timezone.now() + timedelta(days=30)).date()
        response = self.put(f'{day}T10:30')
        self.assertEqual(response.status_code, 200)
        expected = datetime(day.year, day.month, day.day, 10, 30, tzinfo=crm.KYIV)
        self.assertEqual(LeadReminder.objects.get().remind_at, expected)
        self.assertFalse(response.json()['reminder']['is_due'])

    def test_past_and_far_future_are_refused(self):
        for value in (later(-1), later(24 * 400)):
            with self.subTest(value=value):
                self.assertEqual(self.put(value.isoformat()).status_code, 400)

    def test_move_keeps_one_open_reminder_and_notifies_again(self):
        self.due_reminder(handled_at=timezone.now())
        self.assertEqual(self.put(later(2).isoformat()).status_code, 200)
        reminder = LeadReminder.objects.get()
        self.assertIsNone(reminder.handled_at)
        self.assertGreater(reminder.remind_at, later(1))

    def test_done_and_cancel(self):
        for method, url, outcome in (('post', done_url, ReminderStatus.DONE),
                                     ('delete', reminder_url, ReminderStatus.CANCELLED)):
            with self.subTest(outcome=outcome):
                self.put(later().isoformat())
                response = getattr(self.bc, method)(url(self.obj.pk))
                self.assertEqual(response.status_code, 200)
                self.assertIsNone(response.json()['reminder'])
                self.assertTrue(LeadReminder.objects.filter(status=outcome).exists())
        self.assertEqual(self.bc.post(done_url(self.obj.pk)).status_code, 404)

    def test_colleagues_request_409_admin_allowed(self):
        take_lead(self.obj, make_broker())
        self.assertEqual(self.put(later().isoformat()).status_code, 409)
        self.assertFalse(LeadReminder.objects.exists())
        self.assertEqual(self.put(later().isoformat(), auth_client(make_admin_role())).status_code, 200)

    def test_due_mark_in_list_and_today_filter(self):
        tomorrow = self.lead(phone='0671234501')
        LeadReminder.objects.create(lead=tomorrow, author=self.broker, remind_at=crm.end_of_today())
        self.due_reminder()
        data = self.bc.get(f'{LIST}?reminder=today').json()
        self.assertEqual([row['id'] for row in data['results']], [self.obj.pk])
        self.assertTrue(data['results'][0]['reminder']['is_due'])
        self.assertEqual(self.bc.get(f'{LIST}?reminder=week').status_code, 400)


class ReminderTaskTests(CrmBase):
    def run_task(self):
        # The patch stays on while the callbacks run, so it is the outer one.
        with patch('integrations.tasks.send_notification.delay') as telegram, \
                self.captureOnCommitCallbacks(execute=True):
            send_lead_reminders.apply()
        return telegram

    def test_one_notice_with_the_code_only(self):
        self.due_reminder()
        telegram = self.run_task()
        self.assertEqual(self.run_task().call_count, 0)
        notice = self.notices().get()
        self.assertEqual(notice.link, f'/broker/leads/{self.obj.pk}')
        telegram.assert_called_once()
        self.assertEqual(telegram.call_args.kwargs, {'group': 'requests'})
        for text in (notice.title + notice.text, telegram.call_args.args[1]):
            self.assertIn(self.obj.public_id, text)
            for secret in ('Іван', '671234567', 'telegram'):
                self.assertNotIn(secret, text)

    def test_not_due_done_and_cancelled_are_silent(self):
        LeadReminder.objects.create(lead=self.obj, author=self.broker, remind_at=later())
        for status in (ReminderStatus.DONE, ReminderStatus.CANCELLED):
            self.due_reminder(status=status)
        self.run_task()
        self.assertFalse(self.notices().exists())

    def test_lost_role_gets_nothing(self):
        self.due_reminder()
        self.broker.role = 'buyer'
        self.broker.save(update_fields=['role'])
        self.assertEqual(self.run_task().call_count, 0)
        self.assertFalse(self.notices().exists())
        self.assertIsNotNone(LeadReminder.objects.get().handled_at)

    def test_switched_off_on_site_by_the_settings(self):
        update_settings(self.broker, groups={'requests': {'site': False}})
        self.due_reminder()
        self.run_task()
        self.assertFalse(self.notices().exists())


class AssignmentTests(CrmBase):
    def post(self, assignee, client=None):
        return (client or self.bc).post(assignee_url(self.obj.pk), {'assignee': assignee}, format='json')

    def test_take_hand_over_release_are_recorded(self):
        other = make_broker(first_name='Олег')
        self.bc.post(take_url(self.obj.pk))
        self.assertEqual(self.post(other.pk).status_code, 200)
        response = self.post(None, auth_client(other))
        self.assertEqual(response.status_code, 200)
        history = response.json()['assignments']
        steps = [(h['by']['id'], (h['from_user'] or {}).get('id'), (h['to_user'] or {}).get('id')) for h in history]
        self.assertEqual(steps, [(other.pk, other.pk, None), (self.broker.pk, self.broker.pk, other.pk),
                                 (self.broker.pk, None, self.broker.pk)])
        self.obj.refresh_from_db()
        self.assertIsNone(self.obj.assigned_to)
        self.assertEqual(self.obj.status, 'in_progress')
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.LEAD_ASSIGN).count(), 3)

    def test_open_reminder_goes_with_the_request(self):
        other = make_broker()
        self.due_reminder()
        self.post(other.pk)
        self.assertEqual(LeadReminder.objects.get().author, other)

    def test_only_active_brokers(self):
        banned, gone = make_broker(), make_broker()
        banned.is_banned = True
        banned.save(update_fields=['is_banned'])
        gone.is_active = False
        gone.save(update_fields=['is_active'])
        for user in (make_user(), make_admin_role(), banned, gone):
            with self.subTest(user=user.pk):
                self.assertEqual(self.post(user.pk).status_code, 400)
        self.assertEqual([row['id'] for row in self.bc.get(STAFF).json()], [self.broker.pk])

    def test_colleagues_request_409_admin_allowed(self):
        take_lead(self.obj, make_broker())
        self.assertEqual(self.post(self.broker.pk).status_code, 409)
        self.assertEqual(self.post(self.broker.pk, auth_client(make_admin_role())).status_code, 200)

    def test_closed_request_is_not_handed_over(self):
        self.obj.status = 'rejected'
        self.obj.save(update_fields=['status'])
        self.assertEqual(self.post(self.broker.pk).status_code, 400)

    def test_without_assignee_filter(self):
        taken = self.lead(phone='0671234501')
        take_lead(taken, self.broker)
        data = self.bc.get(f'{LIST}?assigned_to=none').json()
        self.assertEqual([row['id'] for row in data['results']], [self.obj.pk])


class ResponseSpeedTests(CrmBase):
    def answered(self, minutes, age_days=1, **kw):
        lead = self.lead(phone=f'06700{minutes:05d}')
        created = timezone.now() - timedelta(days=age_days)
        type(lead).objects.filter(pk=lead.pk).update(
            created_at=created, first_response_at=created + timedelta(minutes=minutes), **kw)

    def median(self):
        return self.bc.get(LIST).json()['median_response_minutes']

    def test_median_of_the_last_30_days_without_spam_and_repeats(self):
        self.assertIsNone(self.median())
        for minutes in (10, 20, 90):
            self.answered(minutes)
        self.answered(1000, age_days=31)
        self.answered(2000, status='spam')
        self.answered(3000, duplicate_of=self.obj)
        self.assertEqual(self.median(), 20)


class QueryCountTests(CrmBase):
    def fill(self, number):
        lead = self.lead(phone=f'06711{number:05d}')
        take_lead(lead, make_broker())
        self.due_reminder(lead=lead)
        return lead

    def count(self, url):
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(self.bc.get(url).status_code, 200)
        return len(ctx)

    def test_list_is_constant(self):
        self.fill(1)
        before = self.count(LIST)
        for number in (2, 3, 4):
            self.fill(number)
        self.assertEqual(self.count(LIST), before)

    def test_card_is_constant(self):
        lead = self.fill(1)
        crm.add_note(lead, 'x', by=self.broker)
        before = self.count(detail(lead.pk))
        for _ in range(3):
            other = make_broker()
            crm.add_note(lead, 'y', by=other)
            crm.hand_over(lead, other.pk, by=other, is_admin=True)
        self.assertEqual(self.count(detail(lead.pk)), before)


class ErasureTests(CrmBase):
    def test_client_account_erasure_removes_notes_and_reminders(self):
        owner = make_user()
        own = self.lead(user=owner, phone='0671234500')
        for lead in (own, self.obj):
            crm.add_note(lead, SECRET_NOTE, by=self.broker)
            self.due_reminder(lead=lead)
        anonymize_user_leads(owner)
        self.assertEqual(list(LeadNote.objects.values_list('lead_id', flat=True)), [self.obj.pk])
        self.assertEqual(list(LeadReminder.objects.values_list('lead_id', flat=True)), [self.obj.pk])

    def test_broker_account_erasure_cancels_their_open_reminders(self):
        self.due_reminder()
        anonymize_user_leads(self.broker)
        self.assertEqual(LeadReminder.objects.get().status, ReminderStatus.CANCELLED)

    def test_broker_export_holds_own_reminders(self):
        self.due_reminder()
        rows = build_user_export(self.broker)['lead_reminders']
        self.assertEqual([row['lead__public_id'] for row in rows], [self.obj.public_id])
