"""Findings of the security review of the broker's working place (9.23)."""
import logging
from datetime import timedelta
from importlib import import_module
from unittest import mock, skipUnless

from django.apps import apps
from django.db import connection
from django.test import Client, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditAction, AuditLog
from leads import crm
from leads.models import Lead, LeadNote, LeadReminder, LeadStatus, LeadStatusChange, ReminderStatus
from leads.services import (
    InvalidTransition,
    anonymize_user_leads,
    broker_change_status,
    change_status,
    create_lead,
    take_lead,
)
from leads.tasks import send_lead_reminders
from leads.tests_broker import detail, take_url
from leads.tests_crm import SECRET_NOTE, CrmBase, assignee_url, later, notes_url, reminder_url
from notifications.models import Notification
from site_settings.models import SiteSettings
from tests.factories import make_admin_role, make_broker, make_staff, make_user
from tests.races import overtaken
from users.services import anonymize_user


def run_reminders():
    with mock.patch('integrations.tasks.send_notification.delay') as telegram:
        send_lead_reminders.apply()
    return telegram


class ErasedRequestTests(CrmBase):
    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.obj = self.lead(user=self.owner, phone='0671234500')

    def test_new_note_and_reminder_are_refused_409(self):
        anonymize_user_leads(self.owner)
        note = self.bc.post(notes_url(self.obj.pk), {'text': 'x'}, format='json')
        reminder = self.bc.put(reminder_url(self.obj.pk), {'remind_at': later().isoformat()}, format='json')
        self.assertEqual(note.status_code, 409)
        self.assertEqual(reminder.status_code, 409)
        self.assertFalse(LeadNote.objects.exists())
        self.assertFalse(LeadReminder.objects.exists())

    def test_comments_of_status_changes_are_erased_and_no_longer_taken(self):
        change_status(self.obj, LeadStatus.IN_PROGRESS, by=self.broker, note='Марія, 0671234500')
        LeadStatusChange.objects.create(lead=self.obj, from_status=LeadStatus.IN_PROGRESS,
                                        to_status=LeadStatus.IN_PROGRESS, note='partner: — → thinking')
        anonymize_user_leads(self.owner)
        notes = LeadStatusChange.objects.filter(lead=self.obj).exclude(note='').values_list('note', flat=True)
        self.assertEqual(list(notes), ['partner: — → thinking'])
        with self.assertRaisesMessage(InvalidTransition, 'Дані клієнта стерто'):
            change_status(self.obj, LeadStatus.REJECTED, by=self.broker, note='Марія')
        change_status(self.obj, LeadStatus.REJECTED, by=self.broker)
        self.obj.refresh_from_db()
        self.assertEqual(self.obj.status, LeadStatus.REJECTED)

    def test_migration_erases_comments_of_erased_requests_only(self):
        guest = self.lead(phone='0671234501')
        for lead in (self.obj, guest):
            LeadStatusChange.objects.create(lead=lead, to_status=LeadStatus.REJECTED, note='Марія')
        Lead.objects.filter(pk=self.obj.pk).update(anonymized_at=timezone.now())
        import_module('leads.migrations.0025_erase_status_notes').erase_status_notes(apps, None)
        self.assertEqual(LeadStatusChange.objects.get(lead=self.obj, to_status=LeadStatus.REJECTED).note, '')
        self.assertEqual(LeadStatusChange.objects.get(note='Марія').lead, guest)

    def test_card_tells_that_the_data_were_erased(self):
        self.assertIsNone(self.bc.get(detail(self.obj.pk)).json()['anonymized_at'])
        anonymize_user_leads(self.owner)
        self.assertIsNotNone(self.bc.get(detail(self.obj.pk)).json()['anonymized_at'])

    def test_migration_marks_only_what_was_certainly_erased(self):
        guest = self.lead(phone='0671234501')
        anonymize_user_leads(self.owner)
        Lead.objects.update(anonymized_at=None)
        Lead.objects.filter(pk=guest.pk).update(name='Користувач видалений')  # a guest may type it
        import_module('leads.migrations.0024_mark_erased_leads').mark_erased(apps, None)
        self.assertEqual(list(Lead.objects.filter(anonymized_at__isnull=False)), [self.obj])


class ReminderFollowsTests(CrmBase):
    def setUp(self):
        super().setUp()
        self.other = make_broker()

    def reminder(self, author, minutes=60, **kw):
        return LeadReminder.objects.create(
            lead=self.obj, author=author, remind_at=timezone.now() + timedelta(minutes=minutes), **kw)

    def hand_to(self, user, by=None):
        crm.hand_over(self.obj, user.pk if user else None, by=by or make_admin_role(), is_admin=True)

    def test_take_moves_it(self):
        self.reminder(self.other)
        self.assertEqual(self.bc.post(take_url(self.obj.pk)).status_code, 200)
        self.assertEqual(LeadReminder.objects.get().author, self.broker)

    def test_first_status_change_moves_it(self):
        self.reminder(self.other)
        broker_change_status(self.obj, 'in_progress', by=self.broker)
        self.assertEqual(LeadReminder.objects.get().author, self.broker)

    def test_release_cancels_it(self):
        take_lead(self.obj, self.broker)
        self.reminder(self.broker)
        response = self.bc.post(assignee_url(self.obj.pk), {'assignee': None}, format='json')
        self.assertIsNone(response.json()['reminder'])
        self.assertEqual(LeadReminder.objects.get().status, ReminderStatus.CANCELLED)

    def test_time_ahead_is_looked_at_again(self):
        self.reminder(self.broker, handled_at=timezone.now(), notified_at=timezone.now())
        self.hand_to(self.other)
        self.assertIsNone(LeadReminder.objects.get().handled_at)

    def test_missed_notice_goes_to_the_new_author_once(self):
        self.reminder(self.broker, minutes=-1)
        self.broker.is_banned = True
        self.broker.save(update_fields=['is_banned'])
        self.assertEqual(run_reminders().call_count, 0)
        self.assertFalse(self.notices().exists())  # a banned author gets no notice
        self.hand_to(self.other)
        run_reminders()
        run_reminders()
        self.assertEqual(self.notices(self.other).count(), 1)
        self.assertFalse(self.notices().exists())

    def test_sent_notice_is_not_repeated(self):
        take_lead(self.obj, self.broker)
        self.reminder(self.broker, minutes=-1)
        run_reminders()
        self.hand_to(self.other)
        run_reminders()
        self.hand_to(self.broker)
        run_reminders()
        self.assertEqual(self.notices().count(), 1)
        self.assertFalse(self.notices(self.other).exists())

    def test_new_time_is_a_new_notice(self):
        self.reminder(self.broker, minutes=-1)
        run_reminders()
        crm.set_reminder(self.obj, later(), by=self.broker)
        self.assertIsNone(LeadReminder.objects.get().notified_at)

    def test_closing_cancels_it(self):
        for number, status in enumerate(('rejected', 'spam', 'delivered')):
            with self.subTest(status=status):
                lead = self.lead(phone=f'067123451{number}')
                LeadReminder.objects.create(lead=lead, author=self.broker, remind_at=later())
                change_status(lead, status, by=self.broker, force=True)
                self.assertEqual(lead.reminders.get().status, ReminderStatus.CANCELLED)

    def test_open_status_keeps_it(self):
        self.reminder(self.broker)
        change_status(self.obj, 'in_progress', by=self.broker)
        self.assertEqual(LeadReminder.objects.get().status, ReminderStatus.OPEN)


class NoteStaysPrivateTests(CrmBase):
    def test_text_is_not_in_journal_notices_or_logs(self):
        owner = make_user()
        self.obj = self.lead(user=owner, phone='0671234500')
        with self.assertLogs(level=logging.DEBUG) as logs:
            logging.getLogger('leads').debug('anchor')
            self.assertEqual(self.bc.post(notes_url(self.obj.pk), {'text': SECRET_NOTE}, format='json').status_code, 201)
            self.due_reminder()
            telegram = run_reminders()
            take_lead(self.obj, self.broker)
            anonymize_user_leads(owner)
        self.assertNotIn(SECRET_NOTE, '\n'.join(logs.output))
        self.assertNotIn(SECRET_NOTE, str(list(AuditLog.objects.values())))
        self.assertNotIn(SECRET_NOTE, str(list(Notification.objects.values())))
        self.assertNotIn(SECRET_NOTE, str(telegram.call_args_list))


class AdminBase(CrmBase):
    def setUp(self):
        super().setUp()
        self.admin = make_staff(superuser=True)
        self.site = Client()
        self.site.force_login(self.admin)
        self.url = reverse('admin:leads_lead_change', args=[self.obj.pk])

    def page_data(self):
        """What the browser would post back from the form as it is now."""
        response = self.site.get(self.url)
        form = response.context['adminform'].form
        data = {}
        for name in form.fields:
            value = form[name].value()
            value = '' if value is None or value is False else str(value)
            data[name] = value
            if form.fields[name].show_hidden_initial:
                data[f'initial-{name}'] = value
        for formset in response.context['inline_admin_formsets']:
            management = formset.formset.management_form
            for name in management.fields:
                data[management.add_prefix(name)] = management[name].value()
        return data

    def save(self, data, **changes):
        response = self.site.post(self.url, {**data, **changes})
        self.assertEqual(response.status_code, 302)
        self.obj.refresh_from_db()


class AdminFormTests(AdminBase):
    def test_stale_tab_does_not_bring_back_the_previous_broker(self):
        other = make_broker()
        other.is_staff = self.broker.is_staff = True
        other.save(update_fields=['is_staff'])
        self.broker.save(update_fields=['is_staff'])
        take_lead(self.obj, self.broker)
        data = self.page_data()
        crm.hand_over(self.obj, other.pk, by=self.broker)
        self.save(data, q_term_ok='true')
        self.assertEqual(self.obj.assigned_to, other)
        self.assertTrue(self.obj.q_term_ok)

    def test_stale_tab_does_not_undo_status_or_answers(self):
        data = self.page_data()
        change_status(self.obj, 'in_progress', by=self.broker)
        Lead.objects.filter(pk=self.obj.pk).update(q_knows_repair=True)
        self.save(data, partner_status='thinking')
        self.assertEqual((self.obj.status, self.obj.q_knows_repair, self.obj.partner_status),
                         ('in_progress', True, 'thinking'))

    def test_stale_tab_does_not_undo_an_erasure(self):
        owner = make_user()
        self.obj = self.lead(user=owner, phone='0671234500')
        self.url = reverse('admin:leads_lead_change', args=[self.obj.pk])
        data = self.page_data()
        anonymize_user_leads(owner)
        self.save(data, q_term_ok='true')
        self.assertEqual((self.obj.phone, self.obj.user), ('', None))
        self.assertIsNotNone(self.obj.anonymized_at)

    def test_assignment_in_admin_moves_and_release_cancels_the_reminder(self):
        self.broker.is_staff = True
        self.broker.save(update_fields=['is_staff'])
        self.due_reminder(author=make_broker())
        self.save(self.page_data(), assigned_to=str(self.broker.pk))
        self.assertEqual(LeadReminder.objects.get().author, self.broker)
        self.save(self.page_data(), assigned_to='')
        self.assertIsNone(self.obj.assigned_to)
        self.assertEqual(LeadReminder.objects.get().status, ReminderStatus.CANCELLED)

    def test_only_active_brokers_are_offered_and_the_present_one_stays(self):
        banned, gone, current = (make_broker(is_staff=True) for _ in range(3))
        Lead.objects.filter(pk=self.obj.pk).update(assigned_to=current)
        type(banned).objects.filter(pk__in=[banned.pk, current.pk]).update(is_banned=True)
        type(gone).objects.filter(pk=gone.pk).update(is_active=False)
        offered = self.site.get(self.url).context['adminform'].form.fields['assigned_to'].queryset
        self.assertIn(current, offered)
        self.assertNotIn(banned, offered)
        self.assertNotIn(gone, offered)


class AdminErasureTests(CrmBase):
    def act(self, user, *leads, confirm=True):
        site = Client()
        site.force_login(user)
        data = {'action': 'erase_data', '_selected_action': [lead.pk for lead in leads]}
        if confirm:
            data['confirm'] = 'yes'
        return site.post(reverse('admin:leads_lead_changelist'), data)

    def test_confirmation_first(self):
        response = self.act(make_staff(superuser=True), self.obj, confirm=False)
        self.assertContains(response, self.obj.public_id)
        self.obj.refresh_from_db()
        self.assertIsNone(self.obj.anonymized_at)

    def test_guest_request_is_erased_and_journalled_without_data(self):
        owner = make_user()
        own = self.lead(user=owner, phone='0671234500', name='Марко')
        crm.add_note(self.obj, SECRET_NOTE, by=self.broker)
        self.due_reminder()
        admin = make_staff(superuser=True)
        self.assertEqual(self.act(admin, self.obj, own).status_code, 302)
        self.obj.refresh_from_db()
        own.refresh_from_db()
        self.assertEqual((self.obj.phone, self.obj.name), ('', 'Користувач видалений'))
        self.assertIsNotNone(self.obj.anonymized_at)
        self.assertEqual((own.phone, own.anonymized_at), ('+380671234500', None))
        self.assertFalse(LeadNote.objects.exists())
        self.assertFalse(LeadReminder.objects.exists())
        entry = AuditLog.objects.get(action=AuditAction.LEAD_ERASE)
        self.assertEqual((entry.actor, entry.target_id), (admin, str(self.obj.pk)))
        for secret in (SECRET_NOTE, 'Іван', '671234567'):
            self.assertNotIn(secret, str(list(AuditLog.objects.values())))

    def test_broker_with_change_right_cannot_erase(self):
        self.broker.is_staff = True
        self.broker.save(update_fields=['is_staff'])
        self.act(self.broker, self.obj)
        self.obj.refresh_from_db()
        self.assertIsNone(self.obj.anonymized_at)


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
class CrmRaceTests(TransactionTestCase):
    def setUp(self):
        site = SiteSettings.load()
        site.partner_name = 'Партнер Тест'
        site.save()
        self.broker, self.owner = make_broker(), make_user()
        self.lead = create_lead(user=self.owner, data={
            'name': 'Іван', 'phone': '0671234567', 'contact_method': 'telegram', 'source': 'landing'})

    def during_the_erasure(self, write):
        def attempt():
            try:
                write()
            except crm.Erased:
                return 'refused'
            return 'written'

        # Called by anonymize_user after the requests are erased and before the commit.
        return overtaken('users.services.default_account_types', lambda: anonymize_user(self.owner), attempt)[1]

    def test_note_that_waited_for_the_erasure_is_refused(self):
        self.assertEqual(self.during_the_erasure(lambda: crm.add_note(self.lead, 'x', by=self.broker)), 'refused')
        self.assertFalse(LeadNote.objects.exists())

    def test_reminder_that_waited_for_the_erasure_is_refused(self):
        self.assertEqual(self.during_the_erasure(
            lambda: crm.set_reminder(self.lead, later(), by=self.broker)), 'refused')
        self.assertFalse(LeadReminder.objects.exists())

    def due(self):
        LeadReminder.objects.create(
            lead=self.lead, author=self.broker, remind_at=timezone.now() - timedelta(minutes=1))

    def test_notice_and_erasure_of_the_author_do_not_deadlock(self):
        self.due()
        with self.assertNoLogs('leads.crm', 'WARNING'):
            # The account is locked, its reminders are not touched yet.
            _, sent = overtaken('leads.services.anonymize_user_leads', lambda: anonymize_user(self.broker),
                                crm.send_due_reminders)
        self.assertEqual(sent, 0)
        self.assertEqual(LeadReminder.objects.get().status, ReminderStatus.CANCELLED)

    def test_notice_waiting_for_a_hand_over_goes_to_the_new_broker_only(self):
        other = make_broker()
        take_lead(self.lead, self.broker)
        self.due()
        with self.assertNoLogs('leads.crm', 'WARNING'):
            _, sent = overtaken('leads.services.log_action',
                                lambda: crm.hand_over(self.lead, other.pk, by=self.broker), crm.send_due_reminders)
        self.assertEqual(sent, 0)
        self.assertEqual(crm.send_due_reminders(), 1)
        self.assertEqual(Notification.objects.get(type=Notification.Type.LEAD_REMINDER).user, other)
