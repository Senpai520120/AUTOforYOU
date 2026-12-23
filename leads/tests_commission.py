"""Commission accounting (10.11): rights, audit, reconciliation act, client's answer."""
import csv
from datetime import date
from decimal import Decimal
from io import StringIO

from django.core.exceptions import ValidationError
from django.urls import reverse

from audit.models import AuditAction, AuditLog
from leads.commission import record_client_answer
from leads.models import ClientAnswer, LeadCommission, LeadExportLog
from tests.base import CleanCacheTestCase
from tests.factories import make_admin_role, make_broker, make_lead, make_moderator, make_staff, make_user

LIST = 'admin:leads_leadcommission_changelist'
ADD = 'admin:leads_leadcommission_add'
CHANGE = 'admin:leads_leadcommission_change'


def make_commission(number=1, **kw):
    data = dict(
        lead=make_lead(public_id=f'AFY-C-{number}', name='Secret Name', partner_name='Partner'),
        deal_date=date(2026, 3, 1), deal_amount=Decimal('1000.00'), deal_currency='USD',
        commission_due=Decimal('100.00'), commission_paid=Decimal('40.00'), commission_currency='USD',
    )
    data.update(kw)
    return LeadCommission.objects.create(**data)


def form_data(lead=None, **kw):
    data = {
        'deal_date': '2026-03-01', 'deal_amount': '1000.00', 'deal_currency': 'USD', 'commission_due': '100.00',
        'commission_paid': '0', 'commission_currency': 'USD', 'paid_date': '', 'document_url': '',
    }
    if lead:
        data['lead'] = lead.pk
    data.update(kw)
    return data


class CommissionRightsTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.item = make_commission()
        self.urls = [reverse(LIST), reverse(ADD), reverse(CHANGE, args=[self.item.pk])]

    def test_anonymous_is_sent_to_login(self):
        for url in self.urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn('/login/', response['Location'])

    def test_buyer_is_sent_to_login(self):
        self.client.force_login(make_user())
        for url in self.urls:
            self.assertEqual(self.client.get(url).status_code, 302)

    def test_other_staff_is_forbidden_even_with_model_permissions(self):
        for user in (make_moderator(), make_staff()):
            self.client.force_login(user)
            for url in self.urls:
                self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.post(self.urls[2], form_data(commission_due='1')).status_code, 403)

    def test_broker_and_admin_open_all_pages(self):
        for user in (make_broker(), make_admin_role()):
            self.client.force_login(user)
            for url in self.urls:
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_delete_is_forbidden(self):
        self.client.force_login(make_admin_role())
        url = reverse('admin:leads_leadcommission_delete', args=[self.item.pk])
        self.assertEqual(self.client.post(url, {'post': 'yes'}).status_code, 403)
        self.assertTrue(LeadCommission.objects.filter(pk=self.item.pk).exists())


class CommissionAuditTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.broker = make_broker()
        self.client.force_login(self.broker)

    def entries(self):
        return AuditLog.objects.filter(action=AuditAction.COMMISSION_CHANGE).order_by('pk')

    def test_create_and_change_are_logged_with_values(self):
        lead = make_lead(public_id='AFY-C-9')
        self.assertEqual(self.client.post(reverse(ADD), form_data(lead)).status_code, 302)
        item = LeadCommission.objects.get()
        url = reverse(CHANGE, args=[item.pk])
        self.assertEqual(self.client.post(url, form_data(commission_paid='100')).status_code, 302)
        created, changed = self.entries()
        self.assertIsNone(created.before)
        self.assertEqual(created.actor, self.broker)
        self.assertEqual(changed.before['commission_paid'], '0.00')
        self.assertEqual(changed.after['commission_paid'], '100.00')

    def test_save_without_changes_is_not_logged(self):
        item = make_commission(commission_paid=Decimal('0'))
        response = self.client.post(reverse(CHANGE, args=[item.pk]), form_data())
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.entries().exists())

    def test_negative_amount_is_rejected(self):
        item = make_commission()
        with self.assertRaises(ValidationError):
            item.commission_due = Decimal('-1')
            item.full_clean()


class ReconciliationActTests(CleanCacheTestCase):
    def export(self, *items):
        return self.client.post(reverse(LIST), {'action': 'export_act', '_selected_action': [i.pk for i in items]})

    def test_act_has_balances_and_totals_per_currency_without_client_data(self):
        first = make_commission(1)
        second = make_commission(2, commission_paid=Decimal('130.00'))
        third = make_commission(3, commission_currency='EUR', document_url='https://example.com/act')
        self.client.force_login(make_broker())
        response = self.export(first, second, third)
        text = response.content.decode('utf-8-sig')
        self.assertNotIn('Відповідь клієнта', text)  # the act goes to the partner
        rows = list(csv.reader(StringIO(text)))
        self.assertEqual([row[7] for row in rows[1:4]], ['60.00', '-30.00', '60.00'])
        self.assertEqual([(r[5], r[6], r[7], r[8]) for r in rows[4:]],
                         [('100.00', '40.00', '60.00', 'EUR'), ('200.00', '170.00', '30.00', 'USD')])
        self.assertNotIn('Secret Name', text)
        self.assertNotIn('+380501234567', text)
        log = LeadExportLog.objects.get()
        self.assertEqual((log.channel, log.row_count), ('act', 3))

    def test_formula_in_partner_name_is_escaped(self):
        item = make_commission(1)
        item.lead.partner_name = '=HYPERLINK("x")'
        item.lead.save()
        self.client.force_login(make_admin_role())
        rows = list(csv.reader(StringIO(self.export(item).content.decode('utf-8-sig'))))
        self.assertTrue(rows[1][1].startswith("'="))

    def test_moderator_cannot_export(self):
        item = make_commission()
        self.client.force_login(make_moderator())
        self.assertEqual(self.export(item).status_code, 403)
        self.assertFalse(LeadExportLog.objects.exists())


class ClientAnswerTests(CleanCacheTestCase):
    def test_answer_is_stored_and_unknown_is_rejected(self):
        lead = make_lead(public_id='AFY-C-1')
        record_client_answer(lead.pk, ClientAnswer.BOUGHT)
        lead.refresh_from_db()
        self.assertEqual(lead.client_answer, 'bought')
        self.assertIsNotNone(lead.client_answered_at)
        with self.assertRaises(ValueError):
            record_client_answer(lead.pk, 'maybe')
