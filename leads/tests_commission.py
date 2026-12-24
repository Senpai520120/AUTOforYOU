"""Commission accounting (10.11): money rules, rights, audit, reconciliation act, anonymisation."""
import csv
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditAction, AuditLog
from audit.services import log_action
from leads import commission
from leads.commission import record_client_answer
from leads.models import (
    ClientAnswer,
    CommissionState,
    CommissionTerms,
    LeadCommission,
    LeadExportLog,
    LeadStatus,
)
from leads.services import anonymize_user_leads
from tests.base import CleanCacheTestCase
from tests.factories import make_broker, make_lead, make_moderator, make_staff, make_user
from users.services import assign_role

LIST = 'admin:leads_leadcommission_changelist'
ADD = 'admin:leads_leadcommission_add'
CHANGE = 'admin:leads_leadcommission_change'
TERMS_LIST = 'admin:leads_commissionterms_changelist'
TERMS_ADD = 'admin:leads_commissionterms_add'
YESTERDAY = timezone.localdate() - timedelta(days=1)


def make_owner():
    """Admin role the way the admin action grants it: group «Адміністратори» and is_staff."""
    user = make_user()
    assign_role(user, 'admin')
    return user


def make_commission(number=1, **kw):
    lead_kw = kw.pop('lead_kw', {})
    data = dict(
        lead=make_lead(public_id=f'AFY-C-{number}', name='Secret Name', email='secret@example.com',
                       partner_name='Partner', **lead_kw),
        deal_date=date(2026, 3, 1), deal_amount=Decimal('1000.00'), deal_currency='USD',
        commission_due=Decimal('100.00'), commission_paid=Decimal('40.00'), commission_currency='USD',
        paid_date=date(2026, 3, 5),
    )
    data.update(kw)
    item = LeadCommission.objects.create(**data)
    # An older version: the clock of Windows ticks too coarsely to tell a save from the next one.
    LeadCommission.objects.filter(pk=item.pk).update(updated_at=datetime(2026, 1, 1, tzinfo=UTC))
    item.refresh_from_db()
    return item


def form_data(lead=None, **kw):
    data = {
        'deal_date': '2026-03-01', 'deal_amount': '1000.00', 'deal_currency': 'USD', 'commission_due': '100.00',
        'commission_paid': '0', 'commission_currency': 'USD', 'due_date': '', 'paid_date': '', 'cancelled_at': '',
        'document_ref': '', 'note': '',
    }
    if lead:
        data['lead'] = lead.pk
    data.update(kw)
    return data


def change_data(item, **kw):
    """What the change page opened right now would post."""
    item.refresh_from_db()
    return form_data(**{'version': item.updated_at.isoformat(), **kw})


def make_terms(**kw):
    data = dict(mode='percent', percent=Decimal('2.50'), valid_from=date(2026, 1, 1))
    data.update(kw)
    return CommissionTerms.objects.create(**data)


class CommissionRightsTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.item = make_commission()
        self.urls = [reverse(LIST), reverse(ADD), reverse(CHANGE, args=[self.item.pk]),
                     reverse(TERMS_LIST), reverse(TERMS_ADD)]

    def assert_refused(self, user):
        self.client.force_login(user)
        for url in self.urls:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post(self.urls[2], form_data(commission_due='1')).status_code, 403)

    def test_anonymous_and_buyer_are_sent_to_login(self):
        for login in (None, make_user()):
            if login:
                self.client.force_login(login)
            for url in self.urls:
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn('/login/', response['Location'])

    def test_broker_moderator_and_plain_staff_are_forbidden_even_with_the_permission(self):
        from django.contrib.auth.models import Permission
        perm = Permission.objects.get(codename='manage_commission')
        for user in (make_broker(), make_moderator(), make_staff()):
            user.user_permissions.add(perm)
            self.assert_refused(user)

    def test_admin_role_without_the_permission_is_forbidden(self):
        user = make_owner()
        user.groups.clear()
        self.assert_refused(user)

    def test_admin_role_with_the_permission_opens_all_pages(self):
        self.client.force_login(make_owner())
        for url in self.urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_superuser_opens_all_pages_without_a_group(self):
        self.client.force_login(make_staff(superuser=True))
        for url in self.urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_delete_is_forbidden(self):
        self.client.force_login(make_owner())
        url = reverse('admin:leads_leadcommission_delete', args=[self.item.pk])
        self.assertEqual(self.client.post(url, {'post': 'yes'}).status_code, 403)
        self.assertTrue(LeadCommission.objects.filter(pk=self.item.pk).exists())


class CommissionEntryTests(CleanCacheTestCase):
    """Through the admin form: that is how the owner enters money."""

    def setUp(self):
        super().setUp()
        self.client.force_login(make_owner())
        self.lead = make_lead(public_id='AFY-C-9')

    def add(self, **kw):
        return self.client.post(reverse(ADD), form_data(self.lead, **kw))

    def assert_rejected(self, field, **kw):
        response = self.add(**kw)
        self.assertEqual(response.status_code, 200)
        self.assertIn(field, response.context['adminform'].form.errors)
        self.assertFalse(LeadCommission.objects.exists())

    def test_percent_is_rounded_half_up_in_the_deal_currency_and_frozen(self):
        terms = make_terms(payment_days=10)
        response = self.add(deal_amount='1000.20', deal_currency='EUR', commission_due='', commission_currency='')
        self.assertEqual(response.status_code, 302)
        item = LeadCommission.objects.get()
        # 2.5 % of 1000.20 is 25.005.
        self.assertEqual((item.commission_due, item.commission_currency), (Decimal('25.01'), 'EUR'))
        self.assertEqual(item.due_date, date(2026, 3, 11))
        self.assertEqual((item.terms_snapshot['terms_id'], item.terms_snapshot['percent']), (terms.pk, '2.50'))

    def test_later_terms_do_not_touch_a_record_and_a_corrected_sum_uses_the_frozen_ones(self):
        terms = make_terms()
        self.add(commission_due='', commission_currency='')
        item = LeadCommission.objects.get()
        CommissionTerms.objects.filter(pk=terms.pk).update(percent=Decimal('9.00'))
        url = reverse(CHANGE, args=[item.pk])
        self.client.post(url, change_data(item, commission_due='25.00', note='x'))
        item.refresh_from_db()
        self.assertEqual(item.commission_due, Decimal('25.00'))
        self.client.post(url, change_data(item, commission_due='25.00', deal_amount='2000'))
        item.refresh_from_db()
        self.assertEqual(item.commission_due, Decimal('50.00'))
        self.assertEqual(item.terms_snapshot['percent'], '2.50')

    def test_amount_typed_over_a_computed_one_drops_the_snapshot(self):
        make_terms()
        self.add(commission_due='', commission_currency='')
        item = LeadCommission.objects.get()
        self.client.post(reverse(CHANGE, args=[item.pk]), change_data(item, commission_due='30'))
        item.refresh_from_db()
        self.assertEqual((item.commission_due, item.terms_snapshot), (Decimal('30.00'), {}))

    def test_fixed_terms_keep_their_currency(self):
        make_terms(mode='fixed', percent=None, amount=Decimal('150.00'), currency='EUR')
        self.assert_rejected('commission_currency', commission_due='', commission_currency='USD')
        self.add(commission_due='', commission_currency='')
        item = LeadCommission.objects.get()
        self.assertEqual((item.commission_due, item.commission_currency), (Decimal('150.00'), 'EUR'))

    def test_without_terms_on_the_deal_date_the_sum_must_be_typed(self):
        make_terms(valid_from=date(2026, 3, 2))
        make_terms(valid_from=date(2025, 1, 1), valid_to=date(2026, 2, 28))
        self.assert_rejected('commission_due', commission_due='', commission_currency='')

    def test_typed_sum_needs_a_currency(self):
        self.assert_rejected('commission_currency', commission_currency='')

    def test_money_rules(self):
        self.assert_rejected('commission_paid', commission_paid='100.01', paid_date='2026-03-02')
        self.assert_rejected('paid_date', commission_paid='1')
        self.assert_rejected('paid_date', paid_date='2026-03-02')
        self.assert_rejected('cancelled_at', commission_paid='1', paid_date='2026-03-02', cancelled_at='2026-03-03')
        self.assert_rejected('deal_amount', deal_amount='0')
        self.assert_rejected('commission_due', commission_due='-1')

    def test_spam_lead_and_second_record_are_rejected(self):
        self.lead.status = LeadStatus.SPAM
        self.lead.save()
        self.assert_rejected('__all__')
        self.lead.status = LeadStatus.NEW
        self.lead.save()
        self.assertEqual(self.add().status_code, 302)
        response = self.add()
        self.assertEqual(response.status_code, 200)
        self.assertIn('lead', response.context['adminform'].form.errors)

    def test_terms_periods_must_not_overlap_and_modes_keep_their_fields(self):
        make_terms()
        with self.assertRaisesMessage(ValidationError, 'перетинається'):
            CommissionTerms(mode='percent', percent=Decimal('1'), valid_from=date(2026, 6, 1)).full_clean()
        for bad in (dict(mode='percent', amount=Decimal('1')), dict(mode='fixed', amount=Decimal('1'))):
            with self.assertRaisesMessage(ValidationError, 'Режим'):
                CommissionTerms(valid_from=date(2000, 1, 1), valid_to=date(2000, 2, 1), **bad).clean()


class CommissionEditTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(make_owner())
        self.lead = make_lead(public_id='AFY-C-9')

    def add_computed(self, **kw):
        data = form_data(self.lead, commission_due='', commission_currency='', **kw)
        self.assertEqual(self.client.post(reverse(ADD), data).status_code, 302)
        return LeadCommission.objects.get()

    def change(self, item, **kw):
        """Posts the page as it is shown, with `kw` edited."""
        item.refresh_from_db()
        shown = {name: str(getattr(item, name) or '') for name in (
            'deal_date', 'deal_amount', 'deal_currency', 'commission_due', 'commission_currency', 'due_date')}
        data = change_data(item, **{**shown, **kw})
        response = self.client.post(reverse(CHANGE, args=[item.pk]), data)
        item.refresh_from_db()
        return response

    def assert_refused(self, response, field):
        self.assertEqual(response.status_code, 200)
        self.assertIn(field, response.context['adminform'].form.errors)

    def test_stale_page_cannot_overwrite_a_payment(self):
        item = make_commission(commission_paid=0, paid_date=None)
        url = reverse(CHANGE, args=[item.pk])
        opened = change_data(item)
        first = {**opened, 'commission_paid': '100', 'paid_date': '2026-03-04'}
        self.assertEqual(self.client.post(url, first).status_code, 302)
        response = self.client.post(url, {**opened, 'note': 'late'})
        self.assertContains(response, 'Запис змінено, оновіть сторінку.')
        item.refresh_from_db()
        self.assertEqual((item.commission_paid, item.note), (Decimal('100.00'), ''))

    def test_page_shows_the_version_it_must_send_back(self):
        item = make_commission()
        response = self.client.get(reverse(CHANGE, args=[item.pk]))
        self.assertContains(response, f'value="{item.updated_at.isoformat()}"')

    def test_currency_alone_cannot_leave_percent_terms(self):
        make_terms()
        item = self.add_computed()
        self.assert_refused(self.change(item, commission_currency='EUR'), 'commission_currency')
        self.assertEqual(self.change(item, commission_due='20', commission_currency='EUR').status_code, 302)
        self.assertEqual((item.commission_currency, item.terms_snapshot), ('EUR', {}))

    def test_currency_alone_cannot_leave_fixed_terms(self):
        make_terms(mode='fixed', percent=None, amount=Decimal('150'), currency='EUR')
        item = self.add_computed()
        self.assert_refused(self.change(item, commission_currency='USD'), 'commission_currency')
        self.assertEqual(self.change(item, commission_due='20', commission_currency='USD').status_code, 302)
        self.assertEqual((item.commission_currency, item.terms_snapshot), ('USD', {}))

    def test_deal_currency_change_recomputes_a_percent_commission(self):
        make_terms()
        item = self.add_computed()
        self.assertEqual(self.change(item, deal_currency='EUR').status_code, 302)
        self.assertEqual((item.commission_currency, item.commission_due), ('EUR', Decimal('25.00')))

    def test_date_moved_to_other_terms_recomputes_and_moves_the_due_date(self):
        old = make_terms(payment_days=10)
        item = self.add_computed()
        # Closed after the record was made, as happens when the partner changes the rate.
        CommissionTerms.objects.filter(pk=old.pk).update(valid_to=date(2026, 3, 31))
        new = make_terms(mode='fixed', percent=None, amount=Decimal('150'), currency='EUR',
                         payment_days=5, valid_from=date(2026, 4, 1))
        self.assertEqual(self.change(item, deal_date='2026-04-10').status_code, 302)
        self.assertEqual((item.commission_due, item.commission_currency, item.due_date, item.terms_snapshot['terms_id']),
                         (Decimal('150.00'), 'EUR', date(2026, 4, 15), new.pk))

    def test_date_inside_the_same_terms_keeps_them_frozen(self):
        terms = make_terms(payment_days=10, valid_to=date(2026, 12, 31))
        item = self.add_computed()
        self.assertEqual(item.terms_snapshot['valid_to'], '2026-12-31')
        CommissionTerms.objects.filter(pk=terms.pk).update(percent=Decimal('9'))
        self.change(item, deal_date='2026-03-02')
        self.assertEqual((item.commission_due, item.due_date), (Decimal('25.00'), date(2026, 3, 12)))

    def test_date_before_the_terms_is_refused(self):
        make_terms()
        item = self.add_computed()
        self.assert_refused(self.change(item, deal_date='2025-12-31'), 'commission_due')

    def test_date_after_the_frozen_end_without_new_terms_is_refused(self):
        make_terms(valid_to=date(2026, 3, 31))
        item = self.add_computed()
        self.assert_refused(self.change(item, deal_date='2026-04-01'), 'commission_due')

    def test_hand_entered_amount_and_due_date_survive_a_date_change(self):
        make_terms(payment_days=10, valid_to=date(2026, 3, 31))
        make_terms(percent=Decimal('5'), payment_days=20, valid_from=date(2026, 4, 1))
        self.client.post(reverse(ADD), form_data(self.lead, due_date='2026-03-25'))
        item = LeadCommission.objects.get()
        self.change(item, deal_date='2026-04-10')
        self.assertEqual((item.commission_due, item.due_date), (Decimal('100.00'), date(2026, 3, 25)))

    def test_due_date_typed_together_with_a_new_deal_date_is_not_moved(self):
        make_terms(payment_days=10)
        self.client.post(reverse(ADD), form_data(self.lead, due_date='2026-03-25'))
        item = LeadCommission.objects.get()
        # 11 March is what the terms would have given for the old date: still a person's choice.
        self.change(item, deal_date='2026-03-05', due_date='2026-03-11')
        self.assertEqual(item.due_date, date(2026, 3, 11))

    def test_computed_due_date_of_a_typed_amount_moves_too(self):
        make_terms(payment_days=10)
        self.client.post(reverse(ADD), form_data(self.lead))
        item = LeadCommission.objects.get()
        self.change(item, deal_date='2026-05-01')
        self.assertEqual((item.commission_due, item.due_date), (Decimal('100.00'), date(2026, 5, 11)))


class CommissionAuditAccessTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        item = make_commission()
        terms = make_terms()
        actor = make_owner()
        self.money = [log_action(actor, AuditAction.COMMISSION_CHANGE, item),
                      log_action(actor, AuditAction.SETTINGS_CHANGE, terms)]
        self.other = log_action(actor, AuditAction.SETTINGS_CHANGE, actor)

    def seen(self, user):
        self.client.force_login(user)
        response = self.client.get(reverse('admin:audit_auditlog_changelist'))
        return {entry.pk for entry in response.context['cl'].queryset}

    def open(self, entry):
        return self.client.get(reverse('admin:audit_auditlog_change', args=[entry.pk])).status_code

    def test_owner_sees_the_money_entries(self):
        self.assertTrue({e.pk for e in self.money} <= self.seen(make_owner()))
        self.assertEqual([self.open(e) for e in self.money], [200, 200])

    def test_admin_without_the_right_sees_neither_list_nor_entry(self):
        user = make_owner()
        user.groups.clear()
        seen = self.seen(user)
        self.assertIn(self.other.pk, seen)
        self.assertFalse(seen & {e.pk for e in self.money})
        self.assertEqual([self.open(e) for e in self.money], [302, 302])
        self.assertEqual(self.open(self.other), 200)


class CommissionConstraintTests(CleanCacheTestCase):
    def test_database_refuses_bad_rows(self):
        item = make_commission()
        for change in (
            {'commission_paid': Decimal('100.01')}, {'commission_due': Decimal('-1'), 'commission_paid': 0},
            {'deal_amount': 0}, {'commission_paid': Decimal('-1')}, {'cancelled_at': date(2026, 4, 1)},
            {'commission_currency': 'GBP'}, {'deal_currency': ''},
        ):
            with self.subTest(change=change), self.assertRaises(IntegrityError), transaction.atomic():
                LeadCommission.objects.filter(pk=item.pk).update(**change)

    def test_negative_due_is_refused_by_the_amounts_constraint_and_the_field(self):
        item = make_commission(commission_paid=0, paid_date=None)
        with self.assertRaisesMessage(IntegrityError, 'commission_amounts_valid'), transaction.atomic():
            LeadCommission.objects.filter(pk=item.pk).update(commission_due=Decimal('-0.01'))
        item.commission_due = Decimal('-0.01')
        with self.assertRaisesMessage(ValidationError, 'commission_due'):
            item.full_clean()

    def test_database_refuses_mixed_terms(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_terms(amount=Decimal('1'))


class CommissionStateTests(CleanCacheTestCase):
    def test_states_overdue_and_totals_per_currency(self):
        unpaid = make_commission(1, commission_paid=0, paid_date=None, due_date=YESTERDAY)
        partly = make_commission(2, due_date=timezone.localdate())
        paid = make_commission(3, commission_paid=Decimal('100'), due_date=YESTERDAY)
        cancelled = make_commission(4, commission_paid=0, paid_date=None, cancelled_at=date(2026, 3, 2),
                                    due_date=YESTERDAY)
        euro = make_commission(5, commission_currency='EUR')
        items = [unpaid, partly, paid, cancelled]
        self.assertEqual([i.state for i in items], [
            CommissionState.DUE, CommissionState.PARTLY, CommissionState.PAID, CommissionState.CANCELLED])
        self.assertEqual([i.is_overdue for i in items], [True, False, False, False])
        everything = LeadCommission.objects.all()
        for state, expected in (('due', [unpaid]), ('partly', [partly, euro]), ('paid', [paid]),
                                ('cancelled', [cancelled]), ('overdue', [unpaid])):
            self.assertEqual(set(commission.filter_state(everything, state)), set(expected), state)
        eur, usd = commission.totals(everything)
        self.assertEqual((eur['currency'], eur['deals'], eur['balance']), ('EUR', 1, Decimal('60.00')))
        self.assertEqual(
            (usd['deals'], usd['due'], usd['paid'], usd['balance'], usd['overdue']),
            (3, Decimal('300.00'), Decimal('140.00'), Decimal('160.00'), Decimal('100.00')))

    def test_overdue_counts_by_the_kyiv_day(self):
        item = make_commission(commission_paid=0, paid_date=None, due_date=date(2026, 6, 10))
        # 00:30 of 11 June in Kyiv, still 10 June in UTC.
        with mock.patch('django.utils.timezone.now', return_value=datetime(2026, 6, 10, 21, 30, tzinfo=UTC)):
            everything = LeadCommission.objects.all()
            self.assertTrue(item.is_overdue)
            self.assertEqual(list(commission.filter_state(everything, 'overdue')), [item])
            self.assertEqual(commission.totals(everything)[0]['overdue'], Decimal('100.00'))

    def test_month_filter_takes_both_edge_days_of_the_month_only(self):
        days = [date(2026, 3, 31), date(2026, 4, 1), date(2026, 4, 30), date(2026, 5, 1)]
        items = [make_commission(n, deal_date=day) for n, day in enumerate(days)]
        self.client.force_login(make_owner())
        response = self.client.get(reverse(LIST) + '?month=2026-04')
        self.assertEqual(set(response.context['cl'].queryset), set(items[1:3]))

    def test_list_shows_totals_of_the_filtered_rows(self):
        make_commission(1)
        make_commission(2, deal_date=date(2026, 4, 30), commission_currency='EUR')
        self.client.force_login(make_owner())
        for query, currencies in (('', ['EUR', 'USD']), ('?month=2026-04', ['EUR']), ('?state=paid', [])):
            response = self.client.get(reverse(LIST) + query)
            self.assertEqual([row['currency'] for row in response.context['totals']], currencies, query)
            if currencies:
                self.assertContains(response, 'Разом за вибраними записами')

    def test_owner_dashboard_shows_money_only_with_the_permission(self):
        make_commission()
        owner = make_owner()
        self.client.force_login(owner)
        response = self.client.get(reverse('owner_dashboard'))
        self.assertEqual([(r['currency'], r['deals'], r['due'], r['paid']) for r in response.context['commissions']],
                         [('USD', 1, Decimal('100.00'), Decimal('40.00'))])
        self.assertContains(response, 'Комісія партнера')
        owner.groups.clear()
        response = self.client.get(reverse('owner_dashboard'))
        self.assertNotContains(response, 'Комісія партнера')


class CommissionAuditTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_owner()
        self.client.force_login(self.owner)

    def entries(self):
        return AuditLog.objects.filter(action=AuditAction.COMMISSION_CHANGE).order_by('pk')

    def test_create_and_change_are_logged_with_values(self):
        lead = make_lead(public_id='AFY-C-9', name='Secret Name')
        self.assertEqual(self.client.post(reverse(ADD), form_data(lead)).status_code, 302)
        item = LeadCommission.objects.get()
        url = reverse(CHANGE, args=[item.pk])
        data = change_data(item, commission_paid='100', paid_date='2026-03-04')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        created, changed = self.entries()
        self.assertIsNone(created.before)
        self.assertEqual(created.actor, self.owner)
        self.assertEqual(changed.before['commission_paid'], '0.00')
        self.assertEqual(changed.after['commission_paid'], '100.00')

    def test_free_text_is_logged_as_changed_without_its_value(self):
        item = make_commission(commission_paid=0, paid_date=None)
        url = reverse(CHANGE, args=[item.pk])
        self.client.post(url, change_data(item, note='Secret Name', document_ref='Secret Name act'))
        entry = self.entries().get()
        self.assertEqual(entry.after['text_changed'], ['document_ref', 'note'])
        self.assertNotIn('Secret', f'{entry.before}{entry.after}{entry.target_repr}')

    def test_save_without_changes_is_not_logged(self):
        item = make_commission(commission_paid=0, paid_date=None)
        response = self.client.post(reverse(CHANGE, args=[item.pk]), change_data(item))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.entries().exists())

    def test_terms_are_logged(self):
        data = {'mode': 'percent', 'percent': '3', 'amount': '', 'currency': '', 'payment_days': '',
                'valid_from': '2026-01-01', 'valid_to': ''}
        self.assertEqual(self.client.post(reverse(TERMS_ADD), data).status_code, 302)
        entry = AuditLog.objects.get(action=AuditAction.SETTINGS_CHANGE)
        self.assertEqual((entry.target_type, entry.after['percent']), ('leads.commissionterms', '3.00'))


class ReconciliationActTests(CleanCacheTestCase):
    def export(self, *items):
        return self.client.post(reverse(LIST), {'action': 'export_act', '_selected_action': [i.pk for i in items]})

    def test_act_has_balances_and_totals_per_currency_without_client_data(self):
        first = make_commission(1, note='private note')
        second = make_commission(2, commission_paid=0, paid_date=None, cancelled_at=date(2026, 3, 9))
        third = make_commission(3, commission_currency='EUR', document_ref='Act 7')
        self.client.force_login(make_owner())
        text = self.export(first, second, third).content.decode('utf-8-sig')
        rows = list(csv.reader(StringIO(text)))
        self.assertEqual([(r[0], r[7], r[9]) for r in rows[1:4]], [
            ('AFY-C-1', '60.00', 'Сплачено частково'), ('AFY-C-2', '0.00', 'Скасовано'),
            ('AFY-C-3', '60.00', 'Сплачено частково')])
        self.assertEqual([(r[5], r[6], r[7], r[8]) for r in rows[4:]],
                         [('100.00', '40.00', '60.00', 'EUR'), ('100.00', '40.00', '60.00', 'USD')])
        self.assertEqual(rows[3][12], 'Act 7')
        for private in ('Secret Name', '+380501234567', 'secret@example.com', 'private note', 'Відповідь клієнта'):
            self.assertNotIn(private, text)
        log = LeadExportLog.objects.get()
        self.assertEqual((log.channel, log.row_count), ('act', 3))

    def test_formulas_are_escaped(self):
        item = make_commission(1, document_ref='@SUM(1)')
        item.lead.partner_name = '=HYPERLINK("x")'
        item.lead.save()
        self.client.force_login(make_owner())
        rows = list(csv.reader(StringIO(self.export(item).content.decode('utf-8-sig'))))
        self.assertEqual((rows[1][1][:2], rows[1][12][:2]), ("'=", "'@"))

    def test_broker_cannot_export(self):
        item = make_commission()
        self.client.force_login(make_broker())
        self.assertEqual(self.export(item).status_code, 403)
        self.assertFalse(LeadExportLog.objects.exists())


class OldRowsCheckTests(TransactionTestCase):
    """The check of migration 0020 on the schema before it."""

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.migrate([('leads', target)])
        return MigrationExecutor(connection).loader.project_state([('leads', target)]).apps

    def setUp(self):
        leaves = MigrationExecutor(connection).loader.graph.leaf_nodes('leads')
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(leaves))
        self.apps = self.migrate('0019_lead_source_telegram')

    def test_bad_rows_are_named_and_left_as_they_were(self):
        rows = self.apps.get_model('leads', 'LeadCommission').objects
        ids = []
        for number, (paid, currency) in enumerate((('10', 'USD'), ('101', 'USD'), ('0', ''))):
            lead = self.apps.get_model('leads', 'Lead').objects.create(
                public_id=f'AFY-M-{number}', source='calculator', consent_at=timezone.now(),
                partner_consent_at=timezone.now())
            ids.append(rows.create(lead=lead, deal_date=date(2026, 3, 1), deal_amount='1000', deal_currency='USD',
                                   commission_due='100', commission_paid=paid, commission_currency=currency).pk)
        with self.assertRaisesMessage(RuntimeError, f'pk: {ids[1:]}'):
            self.migrate('0020_commission_terms_states')
        self.assertEqual([row.commission_paid for row in rows.order_by('pk')], [10, 101, 0])
        rows.all().delete()


class CommissionPersonalDataTests(CleanCacheTestCase):
    def test_page_opened_before_anonymisation_cannot_restore_the_text(self):
        user = make_user()
        item = make_commission(note='Secret Name called', lead_kw={'user': user})
        opened = change_data(item, note='Secret Name called', commission_paid='40', paid_date='2026-03-05')
        anonymize_user_leads(user)
        self.client.force_login(make_owner())
        self.client.post(reverse(CHANGE, args=[item.pk]), opened)
        item.refresh_from_db()
        self.assertEqual(item.note, '')

    def test_money_record_survives_anonymisation_without_free_text(self):
        user = make_user()
        item = make_commission(note='Secret Name called', document_ref='Act 7', lead_kw={'user': user})
        anonymize_user_leads(user)
        item.refresh_from_db()
        item.lead.refresh_from_db()
        self.assertEqual((item.note, item.document_ref, item.commission_due), ('', '', Decimal('100.00')))
        self.assertEqual((item.lead.phone, item.lead.email, item.lead.public_id), ('', '', 'AFY-C-1'))


class ClientAnswerTests(CleanCacheTestCase):
    def test_answer_is_stored_and_unknown_is_rejected(self):
        lead = make_lead(public_id='AFY-C-1')
        record_client_answer(lead.pk, ClientAnswer.BOUGHT)
        lead.refresh_from_db()
        self.assertEqual(lead.client_answer, 'bought')
        self.assertIsNotNone(lead.client_answered_at)
        with self.assertRaises(ValueError):
            record_client_answer(lead.pk, 'maybe')


class ErasedClientTextTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(make_owner())

    def erase(self, lead):
        type(lead).objects.filter(pk=lead.pk).update(anonymized_at=timezone.now())

    def test_note_and_document_of_an_erased_request_are_not_taken(self):
        item = make_commission()
        self.erase(item.lead)
        response = self.client.post(
            reverse(CHANGE, args=[item.pk]), change_data(item, note='Марія', document_ref='Акт Марії'))
        self.assertContains(response, 'Дані клієнта стерто', count=2)
        item.refresh_from_db()
        self.assertEqual((item.note, item.document_ref), ('', ''))

    def test_new_record_for_an_erased_request(self):
        lead = make_lead(public_id='AFY-C-9')
        self.erase(lead)
        self.assertContains(self.client.post(reverse(ADD), form_data(lead, note='Марія')), 'Дані клієнта стерто')
        self.assertFalse(LeadCommission.objects.exists())
        self.assertEqual(self.client.post(reverse(ADD), form_data(lead)).status_code, 302)
        self.assertTrue(LeadCommission.objects.exists())
