"""Plan against fact of a delivered import (9.52): rights, the frozen plan, erasure and the case draft."""
from decimal import Decimal

from django.contrib.admin.models import LogEntry
from django.urls import reverse
from rest_framework.test import APIClient

from audit.models import AuditAction, AuditLog
from content.models import ImportCase
from leads import deal_actual
from leads.models import DealActual, Lead, LeadStatus
from leads.services import anonymize_user_leads, erase_guest_leads
from leads.tests_broker import LIST, BrokerBase, detail
from pricing.calculator import LandedCostInputs, calculate_landed_cost
from pricing.tests import _make_rates
from tests.factories import auth_client, make_admin_role, make_broker, make_moderator, make_staff, make_user

CHANGELIST = 'admin:leads_dealactual_changelist'


def actual_url(pk):
    return f'{LIST}{pk}/actual/'


def breakdown(**kw):
    """A frozen breakdown: 8000 + 500 + 600 + 1300 + 300 before customs, 200 + 400 after, 2000 customs."""
    data = {
        'auction_price_usd': '8000.00', 'auction_fee_usd': '500.00', 'us_land_usd': '600.00',
        'ocean_freight_usd': '1300.00', 'eu_to_ua_usd': '300.00', 'ua_delivery_usd': '200.00',
        'broker_services_total_usd': '400.00', 'broker_services_pending': False, 'total_usd_full': '13300.00',
    }
    data.update(kw)
    return data


FACT = {
    'auction_price_usd': '8400.00', 'auction_fee_usd': '500.00', 'us_delivery_usd': '600.00',
    'ocean_freight_usd': '1100.00', 'eu_delivery_usd': '300.00', 'customs_usd': '2000.00',
    'ua_delivery_usd': '200.00', 'services_usd': '400.00', 'other_usd': '100.00',
}


class DealBase(BrokerBase):
    def setUp(self):
        super().setUp()
        self.obj = self.delivered()

    def delivered(self, assigned_to=None, **kw):
        lead = self.lead(**kw)
        Lead.objects.filter(pk=lead.pk).update(
            status=LeadStatus.DELIVERED, assigned_to=assigned_to or self.broker,
            calculation_snapshot={'breakdown': breakdown(),
                                  'inputs_snapshot': {'vehicle_year': 2019}})
        return Lead.objects.get(pk=lead.pk)

    def save(self, data=None, client=None, lead=None):
        return (client or self.bc).put(actual_url((lead or self.obj).pk), FACT if data is None else data,
                                       format='json')

    def comparison(self):
        return self.bc.get(detail(self.obj.pk)).json()['deal_actual']

    def line(self, key):
        return next(row for row in self.comparison()['lines'] if row['key'] == key)


class AccessTests(DealBase):
    def test_anonymous_401(self):
        self.assertEqual(self.save(client=APIClient()).status_code, 401)

    def test_non_broker_roles_403(self):
        for name, user in {'buyer': make_user(), 'moderator': make_moderator()}.items():
            with self.subTest(name):
                self.assertEqual(self.save(client=auth_client(user)).status_code, 403)
        self.assertFalse(DealActual.objects.exists())

    def test_missing_lead_404(self):
        self.assertEqual(self.bc.put(actual_url(999999), FACT, format='json').status_code, 404)

    def test_colleague_409_and_cannot_edit(self):
        colleague = auth_client(make_broker())
        self.assertEqual(self.save(client=colleague).status_code, 409)
        self.assertFalse(DealActual.objects.exists())
        self.assertFalse(colleague.get(detail(self.obj.pk)).json()['deal_actual']['editable'])

    def test_unassigned_request_is_for_admin_only(self):
        Lead.objects.filter(pk=self.obj.pk).update(assigned_to=None)
        self.assertEqual(self.save().status_code, 409)
        self.assertEqual(self.save(client=auth_client(make_admin_role())).status_code, 200)

    def test_not_delivered_400_and_no_block_in_card(self):
        Lead.objects.filter(pk=self.obj.pk).update(status=LeadStatus.CUSTOMS)
        self.assertEqual(self.save().status_code, 400)
        self.assertIsNone(self.comparison())


class ComparisonTests(DealBase):
    def test_lines_and_total(self):
        self.assertEqual(self.save().status_code, 200)
        data = self.comparison()
        self.assertTrue(data['complete'])
        self.assertEqual(data['total'], {
            'plan': '13300.00', 'actual': '13600.00', 'difference': '300.00', 'percent': '2.3'})
        self.assertEqual(self.line('ocean_freight_usd')['difference'], '-200.00')
        self.assertEqual(self.line('ocean_freight_usd')['percent'], '-15.4')
        self.assertEqual(self.line('customs_usd')['plan'], '2000.00')
        self.assertIsNone(self.line('other_usd')['plan'])

    def test_partial_fact_has_no_total_difference(self):
        self.save({'auction_price_usd': '8400'})
        total = self.comparison()['total']
        self.assertEqual((total['actual'], total['difference'], total['percent']), ('8400.00', None, None))

    def test_pending_lines_have_no_plan(self):
        Lead.objects.filter(pk=self.obj.pk).update(calculation_snapshot={'breakdown': breakdown(
            ua_delivery_usd=None, broker_services_total_usd='0', broker_services_pending=True,
            total_usd_full='12700.00')})
        self.assertIsNone(self.line('ua_delivery_usd')['plan'])
        self.assertIsNone(self.line('services_usd')['plan'])
        self.assertEqual(self.line('customs_usd')['plan'], '2000.00')

    def test_fact_without_a_plan_is_not_compared_in_the_total(self):
        Lead.objects.filter(pk=self.obj.pk).update(calculation_snapshot={'breakdown': breakdown(
            broker_services_total_usd='0', broker_services_pending=True, total_usd_full='12900.00')})
        self.save()
        self.assertFalse(self.comparison()['complete'])
        self.assertIsNone(self.comparison()['total']['difference'])

    def test_plan_of_a_cent_does_not_break_the_card(self):
        Lead.objects.filter(pk=self.obj.pk).update(calculation_snapshot={'breakdown': breakdown(
            auction_price_usd='0.01', total_usd_full='5300.01')})
        self.assertEqual(self.save({**FACT, 'auction_price_usd': '99999999.99'}).status_code, 200)
        self.assertEqual(self.line('auction_price_usd')['percent'], '999999999800.0')

    def test_plan_lines_of_a_real_calculation_add_up_to_its_total(self):
        inputs = LandedCostInputs(auction_price_usd=Decimal('8000'), engine_cc=2000, fuel_type='petrol',
                                  vehicle_year=2018, calculation_year=2026)
        real = calculate_landed_cost(inputs, _make_rates()).to_dict()
        lead = Lead(calculation_snapshot={'breakdown': real})
        plan, total = deal_actual.plan_of(lead)
        self.assertEqual(sum(x for x in plan.values() if x is not None), total)
        self.assertEqual(total, Decimal(real['total_usd_full']))
        self.assertEqual(plan['eu_delivery_usd'], Decimal(real['eu_to_ua_usd']))

    def test_without_calculation_the_fact_is_saved(self):
        Lead.objects.filter(pk=self.obj.pk).update(calculation_snapshot={})
        self.assertEqual(self.save().status_code, 200)
        data = self.comparison()
        self.assertFalse(data['has_calculation'])
        self.assertIsNone(data['total']['plan'])
        self.assertIsNone(data['total']['difference'])
        self.assertEqual(data['total']['actual'], '13600.00')

    def test_save_replaces_the_record(self):
        self.save()
        self.save({'other_usd': '50'})
        record = DealActual.objects.get()
        self.assertIsNone(record.auction_price_usd)
        self.assertEqual(record.other_usd, Decimal('50'))

    def test_negative_amount_400(self):
        self.assertEqual(self.save({'other_usd': '-1'}).status_code, 400)

    def test_personal_data_in_comment_400(self):
        for text in ('тел. 067 123 45 67', 'VIN 1HGCM82633A004352', 'пишіть a@b.com'):
            with self.subTest(text):
                self.assertEqual(self.save({'comment': text}).status_code, 400)
        self.assertFalse(DealActual.objects.exists())

    def test_audit_has_names_of_lines_without_figures(self):
        self.save({'other_usd': '4321', 'comment': 'подорожчав фрахт'})
        entry = AuditLog.objects.get(action=AuditAction.DEAL_ACTUAL_SAVE)
        self.assertEqual(entry.after, {'changed': ['other_usd', 'comment']})
        self.assertEqual(entry.actor_id, self.broker.pk)
        self.assertNotIn('4321', str(entry.after))

    def test_same_values_are_not_logged_twice(self):
        self.save()
        self.save()
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.DEAL_ACTUAL_SAVE).count(), 1)


class ErasureTests(DealBase):
    def test_account_deletion_erases_the_record(self):
        client_user = make_user()
        lead = self.delivered(user=client_user, phone='0671234568')
        self.save(lead=lead)
        anonymize_user_leads(client_user)
        self.assertFalse(DealActual.objects.exists())

    def test_guest_erasure_erases_and_refuses_a_new_record(self):
        self.save()
        erase_guest_leads(Lead.objects.filter(pk=self.obj.pk), by=make_admin_role())
        self.assertFalse(DealActual.objects.exists())
        self.assertEqual(self.save().status_code, 409)
        self.assertIsNone(self.comparison())

    def test_erasure_takes_the_draft_case_and_keeps_a_published_one(self):
        for active in (False, True):
            with self.subTest(active=active):
                lead = self.delivered(phone=f'067123456{int(active)}')
                self.save(lead=lead)
                case = deal_actual.create_case(lead.deal_actual)
                if active:
                    ImportCase.objects.filter(pk=case.pk).update(
                        is_active=True, consent_date='2026-12-01', consent_reference='No 1')
                erase_guest_leads(Lead.objects.filter(pk=lead.pk), by=make_admin_role())
                self.assertEqual(ImportCase.objects.filter(pk=case.pk).exists(), active)


class AdminTests(DealBase):
    def setUp(self):
        super().setUp()
        self.admin = make_staff(superuser=True)
        self.client.force_login(self.admin)

    def run_action(self):
        return self.client.post(reverse(CHANGELIST), {
            'action': 'create_case',
            '_selected_action': list(DealActual.objects.values_list('pk', flat=True))}, follow=True)

    def test_average_deviation_per_line(self):
        self.save()
        other = self.delivered(phone='0671234568')
        self.save({**FACT, 'ocean_freight_usd': '1400.00'}, lead=other)
        response = self.client.get(reverse(CHANGELIST))
        rows = {row['label']: row for row in response.context_data['accuracy']}
        ocean = rows['Морський фрахт']
        self.assertEqual((ocean['count'], ocean['difference'], ocean['percent_abs']),
                         (2, Decimal('-50.00'), Decimal('11.6')))
        self.assertContains(response, 'Середнє відхилення')

    def test_action_makes_one_inactive_draft(self):
        Lead.objects.filter(pk=self.obj.pk).update(vehicle_label='Іван 1HGCM82633A004352')
        self.save()
        self.run_action()
        self.run_action()
        case = ImportCase.objects.get()
        self.assertFalse(case.is_active)
        self.assertIsNone(case.consent_date)
        self.assertEqual(case.title, 'Авто 2019 року')
        self.assertEqual((case.planned_usd, case.actual_usd), (Decimal('13300.00'), Decimal('13600.00')))
        self.assertEqual(LogEntry.objects.filter(object_id=str(case.pk)).count(), 1)

    def test_incomplete_fact_makes_no_case(self):
        self.save({'other_usd': '10'})
        self.run_action()
        self.assertFalse(ImportCase.objects.exists())

    def test_broker_staff_has_no_access(self):
        self.client.force_login(self.broker)
        self.assertEqual(self.client.get(reverse(CHANGELIST)).status_code, 403)

    def test_superuser_can_still_delete_the_request(self):
        self.save()
        url = reverse('admin:leads_lead_delete', args=[self.obj.pk])
        self.assertEqual(self.client.post(url, {'post': 'yes'}).status_code, 302)
        self.assertFalse(DealActual.objects.exists())
