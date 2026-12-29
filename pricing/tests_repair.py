"""9.60: the repair estimate is a range shown next to the «під ключ» total and never a part of it."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase
from django.utils import timezone

from pricing.admin import unverified_active_count
from pricing.calculator import SelectedRates, calculate_landed_cost, pick_repair_range, repair_estimate
from pricing.models import Calculation, RepairCostRange
from pricing.tests import _make_rates
from pricing.tests_config import CALC_URL, PAYLOAD, RATES_URL, SeededCase, client_for
from pricing.tests_helpers import cache_invalidation_immediate
from pricing.tests_ua_delivery import INPUTS
from tests.factories import make_broker

TODAY = timezone.localdate()
SHARED_URL = '/api/v1/pricing/shared/'
ADMIN_REPAIR = {'source': 'admin', 'damage_type': 'Передня частина', 'min_usd': '1200.00', 'max_usd': '2500.00',
                'currency': 'USD'}


def make_range(**extra):
    return RepairCostRange.objects.create(**{
        'damage_type': 'Передня частина', 'min_usd': D('1200'), 'max_usd': D('2500'),
        'valid_from': TODAY - timedelta(days=30), **extra,
    })


class PureRepairTests(SimpleTestCase):
    def test_range_changes_no_total(self):
        base = calculate_landed_cost(INPUTS, _make_rates())
        chosen = repair_estimate(None, D('1000'), D('3000'))
        result = calculate_landed_cost(INPUTS, replace(_make_rates(), repair=chosen))
        self.assertEqual(result.repair, chosen)
        self.assertEqual((result.total_usd, result.total_uah, result.total_usd_full),
                         (base.total_usd, base.total_uah, base.total_usd_full))

    def test_no_choice_and_no_input_is_no_range(self):
        self.assertIsNone(repair_estimate(None))

    def test_own_figures_are_marked_as_the_visitors(self):
        self.assertEqual(repair_estimate(None, D('100'), D('200')),
                         {'source': 'user', 'damage_type': '', 'min_usd': D('100'), 'max_usd': D('200'),
                          'currency': 'USD'})

    def test_only_an_active_range_can_be_chosen(self):
        row = SimpleNamespace(pk=7, valid_from=TODAY - timedelta(days=9), valid_to=TODAY - timedelta(days=1))
        self.assertIsNone(pick_repair_range([row], 7, TODAY))
        self.assertIs(pick_repair_range([row], 7, TODAY - timedelta(days=1)), row)


    def test_newer_range_does_not_change_the_date_of_the_rates(self):
        older = TODAY - timedelta(days=9)
        chosen = SelectedRates(tier=SimpleNamespace(valid_from=older), repair=SimpleNamespace(valid_from=TODAY))
        self.assertEqual(chosen.rates_updated_on, older)


class RepairApiTests(SeededCase):
    def assertFieldError(self, payload, field, message):
        response = self.calc(**payload)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {field: [message]})

    def test_chosen_range_is_in_the_answer_and_outside_the_total(self):
        row = make_range()
        plain = self.calc().json()['breakdown']
        response = self.calc(repair_rate=row.pk)
        self.assertEqual(response.status_code, 201)
        breakdown = response.json()['breakdown']
        self.assertEqual(breakdown['repair'], ADMIN_REPAIR)
        self.assertEqual((breakdown['total_usd'], breakdown['total_uah'], breakdown['total_usd_full']),
                         (plain['total_usd'], plain['total_uah'], plain['total_usd_full']))
        self.assertIs(response.json()['is_estimate'], True)

    def test_without_a_choice_there_is_no_repair(self):
        make_range()
        self.assertIsNone(self.calc().json()['breakdown']['repair'])

    def test_own_figures(self):
        breakdown = self.calc(repair_min_usd='500', repair_max_usd='900.50').json()['breakdown']
        self.assertEqual(breakdown['repair'], {'source': 'user', 'damage_type': '', 'min_usd': '500.00',
                                               'max_usd': '900.50', 'currency': 'USD'})

    def test_snapshot_keeps_the_applied_range_after_the_tariff_changes(self):
        row = make_range()
        created = self.calc(repair_rate=row.pk).json()
        client = client_for()
        token = client.post(f'/api/v1/pricing/calculations/{created["calculation_id"]}/share/',
                            {'calculation_token': created['calculation_token']}, format='json').json()['share_token']
        with cache_invalidation_immediate:
            row.min_usd, row.max_usd = D('9000'), D('9999')
            row.save()
        saved = Calculation.objects.get(pk=created['calculation_id'])
        self.assertEqual(saved.breakdown['repair'], ADMIN_REPAIR)
        self.assertEqual(saved.rates_snapshot['repair'], ADMIN_REPAIR)
        self.assertEqual(saved.rates_snapshot['meta']['repair_cost_range_id'], row.pk)
        shared = client.post(SHARED_URL, {'share_token': token}, format='json').json()
        self.assertEqual(shared['breakdown']['repair'], ADMIN_REPAIR)

    def test_shared_calculation_without_repair(self):
        created = self.calc().json()
        client = client_for()
        token = client.post(f'/api/v1/pricing/calculations/{created["calculation_id"]}/share/',
                            {'calculation_token': created['calculation_token']}, format='json').json()['share_token']
        shared = client.post(SHARED_URL, {'share_token': token}, format='json').json()
        self.assertIsNone(shared['breakdown']['repair'])

    def test_calculation_by_link_takes_the_range(self):
        row = make_range()
        response = client_for().get(CALC_URL, {**PAYLOAD, 'repair_rate': row.pk})
        self.assertEqual(response.json()['breakdown']['repair'], ADMIN_REPAIR)

    def test_expired_range_is_refused(self):
        row = make_range(valid_to=TODAY - timedelta(days=1))
        self.assertFieldError({'repair_rate': row.pk}, 'repair_rate',
                              'Оцінка ремонту для цього типу пошкодження зараз недоступна.')

    def test_half_of_own_range_is_refused(self):
        self.assertFieldError({'repair_min_usd': '100'}, 'repair_max_usd', 'Вкажіть суму ремонту «до» ($).')
        self.assertFieldError({'repair_max_usd': '100'}, 'repair_min_usd', 'Вкажіть суму ремонту «від» ($).')

    def test_reversed_own_range_is_refused(self):
        self.assertFieldError({'repair_min_usd': '200', 'repair_max_usd': '100'}, 'repair_max_usd',
                              'Сума «до» не може бути меншою за суму «від».')

    def test_negative_own_sum_is_refused(self):
        self.assertFieldError({'repair_min_usd': '-1', 'repair_max_usd': '100'}, 'repair_min_usd',
                              "Сума ремонту не може бути від'ємною.")

    def test_both_sources_at_once_are_refused(self):
        self.assertFieldError({'repair_rate': make_range().pk, 'repair_min_usd': '1', 'repair_max_usd': '2'},
                              'repair_rate', 'Оберіть тип пошкодження або вкажіть власну оцінку, не обидва.')

    def test_unverified_range_makes_the_calculation_a_demo(self):
        row = make_range()
        self.verify_all()
        RepairCostRange.objects.filter(pk=row.pk).update(is_verified=False)
        with cache_invalidation_immediate:
            row.refresh_from_db()
            row.save()
        self.assertIs(self.calc().json()['is_demo'], False)
        self.assertIs(self.calc(repair_rate=row.pk).json()['is_demo'], True)


class RepairOptionsTests(SeededCase):
    def options(self, user=None):
        return client_for(user).get(RATES_URL).json()['repair_cost_ranges']

    def test_empty_table_gives_an_empty_list(self):
        self.assertEqual(self.options(), [])

    def test_guest_sees_active_damage_types_without_sums(self):
        second = make_range(damage_type='Задня частина', sort_order=1)
        first = make_range(damage_type='Боковий удар', sort_order=0)
        make_range(damage_type='Стара', valid_to=TODAY - timedelta(days=1))
        self.assertEqual(self.options(), [{'id': first.pk, 'damage_type': 'Боковий удар'},
                                          {'id': second.pk, 'damage_type': 'Задня частина'}])

    def test_broker_sees_sums(self):
        row = make_range()
        self.assertEqual(self.options(make_broker()), [
            {'id': row.pk, 'damage_type': 'Передня частина', 'min_usd': 1200.0, 'max_usd': 2500.0,
             'is_verified': False}])

    def test_unverified_range_is_not_a_demo_of_the_whole_calculator(self):
        self.verify_all()
        make_range(is_verified=False)
        self.assertIs(client_for().get(RATES_URL).json()['is_demo'], False)

    def test_new_row_shows_at_once(self):
        self.assertEqual(self.options(), [])
        with cache_invalidation_immediate:
            row = make_range()
        self.assertEqual(self.options(), [{'id': row.pk, 'damage_type': 'Передня частина'}])


class RepairModelTests(SeededCase):
    def test_reversed_range_is_invalid(self):
        row = RepairCostRange(damage_type='x', min_usd=D('5'), max_usd=D('4'), valid_from=TODAY)
        with self.assertRaisesMessage(ValidationError, 'Сума «до» не може бути меншою за суму «від».'):
            row.full_clean()

    def test_database_refuses_a_reversed_range(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_range(min_usd=D('5'), max_usd=D('4'))

    def test_periods_of_one_damage_type_do_not_overlap(self):
        make_range()
        row = RepairCostRange(damage_type='Передня частина', min_usd=D('1'), max_usd=D('2'), valid_from=TODAY)
        with self.assertRaisesMessage(ValidationError, 'Період перетинається'):
            row.full_clean()

    def test_unverified_range_does_not_promise_the_site_banner(self):
        before = unverified_active_count()
        make_range()
        self.assertEqual(unverified_active_count(), before)
