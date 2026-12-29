"""
    Pages of the models «Пригон з США» (task 2.16a): calculation, publication, API, seed, lead with
    landing_slug.
"""
import io
import json
import tempfile
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from landings.models import LandingFaqItem, LandingSelection, LandingSettings, ModelLandingPage
from landings.services import build_landing_calculation, bump_cache_version, can_publish, thin_published_pages
from leads.models import Lead
from pricing import cache as pricing_cache
from pricing.cache import invalidate_all
from pricing.calculator import (
    LandedCostInputs,
    build_rate_snapshot_from_db,
    calc_auction_fees,
    calculate_landed_cost,
    select_rates,
)
from pricing.inputs import FORM_DEFAULTS
from pricing.models import BrokerServiceFee, Calculation, ExchangeRate, OceanFreightRate
from pricing.services import calculation_token
from pricing.tests_helpers import cache_invalidation_immediate
from site_settings.models import SiteSettings
from tests.base import CleanCacheTestCase
from tests.factories import make_admin_role, make_broker, make_moderator, make_staff, make_user

LIST_URL = '/api/v1/landings/'
LEADS_URL = '/api/v1/leads/'
PAGE_FIELDS = dict(
    make='Toyota', model='Camry', year_from=2015, year_to=2020, calc_year=2018,
    auction_price_usd=Decimal('5000'), fuel_type='petrol', engine_cc=2000,
    auction='copart', auction_location='general', us_port='houston', eu_port='klaipeda',
)

MIN_CHARS = LandingSettings._meta.get_field('min_text_chars').default
LONG_TEXT = 'a' * MIN_CHARS


def make_page(slug='toyota-camry', **kw):
    return ModelLandingPage.objects.create(**{**PAGE_FIELDS, 'slug': slug, **kw})


def detail_url(slug):
    return f'{LIST_URL}{slug}/'


class SeededCase(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_rates', verbosity=0)
        call_command('seed_auction_fees', '--clear', verbosity=0)

    def expire_rates(self):
        """All sea rates ended yesterday: none is active."""
        yesterday = timezone.localdate() - timedelta(days=1)
        OceanFreightRate.objects.update(valid_from=yesterday - timedelta(days=30), valid_to=yesterday)
        invalidate_all()


class CalculationServiceTests(SeededCase):
    def test_page_and_calculator_api_give_the_same_calculation(self):
        landing = make_page()
        landing.refresh_from_db()  # prices as the database returns them: 5000.00
        page = build_landing_calculation(landing)
        body = {k: str(v) for k, v in PAGE_FIELDS.items() if k not in ('make', 'model', 'year_from', 'year_to', 'calc_year')}
        response = APIClient().post('/api/v1/pricing/calculate/', {**body, 'vehicle_year': PAGE_FIELDS['calc_year']})
        self.assertEqual(response.status_code, 201)
        saved = Calculation.objects.get(pk=response.data['calculation_id'])
        self.assertEqual(page['breakdown'], saved.breakdown)
        self.assertEqual(page['rates_snapshot'], saved.rates_snapshot)
        self.assertIsNotNone(saved.rates_snapshot['meta']['pension_bracket_id'])

    def test_matches_direct_calculator_call(self):
        page = make_page()
        calc = build_landing_calculation(page)
        # Reference: the same rate selection and the pure function directly.
        today = timezone.localdate()
        inputs = {'auction_price_usd': Decimal('5000'), 'engine_cc': 2000, 'fuel_type': 'petrol',
                  'vehicle_year': 2018, 'auction': 'copart', 'auction_location': 'general', 'us_port': 'houston',
                  'eu_port': 'klaipeda', **FORM_DEFAULTS}
        sel = select_rates(pricing_cache.get_catalog(), inputs, today)
        rates = build_rate_snapshot_from_db(
            calc_auction_fees(bid=Decimal('5000'), tier=sel.tier, fixed_fees=sel.fixed_fees), sel.us_land, sel.ocean,
            sel.eu_to_ua, sel.usd_to_uah, sel.usd_to_eur, sel.excise, 2018, today.year, rule=sel.rule, on_date=today)
        rates.broker_services = []
        expected = calculate_landed_cost(
            LandedCostInputs(Decimal('5000'), 2000, 'petrol', 2018, today.year), rates, sel.pension_brackets, sel.rule)
        self.assertEqual(calc['total_usd'], str(expected.total_usd))
        self.assertEqual(calc['total_uah'], str(expected.total_uah))
        self.assertEqual(calc['total_usd_full'], str(expected.total_usd_full))
        self.assertEqual(calc['breakdown']['total_usd_full'], str(expected.total_usd_full))
        self.assertGreater(Decimal(calc['total_usd_full']), Decimal(calc['total_usd']))
        self.assertIs(calc['is_estimate'], True)
        self.assertEqual(calc['rates_valid_from'], sel.rates_updated_on.isoformat())

    def test_incomplete_inputs_give_none(self):
        for field, value in (('auction_price_usd', None), ('fuel_type', ''), ('engine_cc', None),
                             ('calc_year', None), ('us_port', ''), ('eu_port', ''), ('auction_location', '')):
            with self.subTest(field=field):
                self.assertIsNone(build_landing_calculation(make_page(slug=f'p-{field}'.replace('_', '-'),
                                                                      **{field: value})))

    @cache_invalidation_immediate
    def test_page_does_not_list_as_excluded_what_its_sum_includes(self):
        self.assertIn('Комісія брокера', build_landing_calculation(make_page())['exclusions'])
        BrokerServiceFee.objects.create(title='Брокер', fee_mode='fixed', amount_usd=Decimal('200'),
                                        valid_from=timezone.localdate() - timedelta(days=1))
        self.assertNotIn('Комісія брокера', build_landing_calculation(make_page(slug='with-fee'))['exclusions'])

    def test_petrol_zero_cc_gives_none(self):
        self.assertIsNone(build_landing_calculation(make_page(engine_cc=0)))

    def test_electric_zero_or_empty_cc_ok(self):
        for cc in (0, None):
            with self.subTest(cc=cc):
                page = make_page(slug=f'ev-{cc}', fuel_type='electric', engine_cc=cc,
                                 battery_capacity_kwh=Decimal('75.0'))
                self.assertIsNotNone(build_landing_calculation(page))

    def test_phev_without_cc_gives_none(self):
        page = make_page(slug='phev-no-cc', fuel_type='phev', engine_cc=None, battery_capacity_kwh=Decimal('14.0'))
        self.assertIsNone(build_landing_calculation(page))

    def test_hybrid_without_cc_gives_none(self):
        self.assertIsNone(build_landing_calculation(make_page(slug='hybrid-no-cc', fuel_type='hybrid', engine_cc=None)))

    def test_fresh_rate_not_stale(self):
        calc = build_landing_calculation(make_page())
        self.assertIs(calc['exchange_rate_stale'], False)
        self.assertIsNone(calc['exchange_rate_warning'])

    def test_stale_rate_flagged_but_calculation_kept(self):
        page = make_page()
        ExchangeRate.objects.update(date=timezone.localdate() - timedelta(days=30))
        invalidate_all()
        calc = build_landing_calculation(page)
        self.assertIsNotNone(calc)
        self.assertIs(calc['exchange_rate_stale'], True)
        self.assertIn('застарілий', calc['exchange_rate_warning'])
        page.is_published = True
        page.save()
        public = APIClient().get(detail_url(page.slug)).data['calculation']
        self.assertIs(public['exchange_rate_stale'], True)
        self.assertEqual(public['exchange_rate_warning'], calc['exchange_rate_warning'])

    def test_diesel_hybrid_pays_diesel_excise(self):
        for fuel in ('hybrid', 'phev'):
            with self.subTest(fuel=fuel):
                diesel = build_landing_calculation(make_page(slug=f'{fuel}-d', fuel_type=fuel, hybrid_engine='diesel'))
                plain = build_landing_calculation(make_page(slug=f'{fuel}-p', fuel_type=fuel))
                pure_diesel = build_landing_calculation(make_page(slug=f'{fuel}-pure', fuel_type='diesel'))
                self.assertEqual(plain['inputs']['hybrid_engine'], 'petrol')
                self.assertEqual(diesel['inputs']['hybrid_engine'], 'diesel')
                self.assertEqual(diesel['breakdown']['excise_eur'], pure_diesel['breakdown']['excise_eur'])
                self.assertNotEqual(diesel['breakdown']['excise_eur'], plain['breakdown']['excise_eur'])

    def test_hybrid_engine_is_ignored_for_other_fuels(self):
        calc = build_landing_calculation(make_page(hybrid_engine='diesel'))
        self.assertNotIn('hybrid_engine', calc['inputs'])

    def test_electric_needs_battery(self):
        page = make_page(fuel_type='electric', engine_cc=None, battery_capacity_kwh=None)
        self.assertIsNone(build_landing_calculation(page))
        page.battery_capacity_kwh = Decimal('75.0')
        self.assertIsNotNone(build_landing_calculation(page))

    def test_expired_rates_give_none(self):
        page = make_page()
        self.expire_rates()
        self.assertIsNone(build_landing_calculation(page))
        self.assertFalse(can_publish(page))

    @cache_invalidation_immediate
    def test_rate_change_changes_total_without_code_change(self):
        page = make_page()
        before = Decimal(build_landing_calculation(page)['total_usd'])
        OceanFreightRate.objects.filter(us_port='houston', eu_port='klaipeda').update(cost_usd=Decimal('9300'))
        invalidate_all()
        after = Decimal(build_landing_calculation(page)['total_usd'])
        self.assertGreater(after, before)


class PublishValidationTests(SeededCase):
    def test_publish_without_calculation_rejected(self):
        page = make_page(auction_price_usd=None, is_published=True)
        with self.assertRaisesMessage(ValidationError, 'Не можна опублікувати без розрахунку'):
            page.full_clean()

    def test_publish_with_calculation_ok(self):
        page = make_page(is_published=True)
        page.full_clean()

    def test_publish_with_expired_rates_rejected(self):
        page = make_page(is_published=True)
        self.expire_rates()
        with self.assertRaisesMessage(ValidationError, 'Не можна опублікувати без розрахунку'):
            page.full_clean()

    def test_publish_with_draft_marker_rejected(self):
        page = make_page(is_published=True, typical_term_text='[ПЕРЕВІРИТИ ЗІ ВЛАСНИКОМ: термін]')
        with self.assertRaisesMessage(ValidationError, 'Приберіть позначку'):
            page.full_clean()

    def test_draft_with_no_calculation_is_ok(self):
        make_page(auction_price_usd=None).full_clean()

    def test_slug_unique_and_charset(self):
        make_page()
        with self.assertRaisesMessage(ValidationError, 'вже існує'):
            ModelLandingPage(slug='toyota-camry', make='A', model='B').full_clean()
        for bad in ('Toyota-Camry', 'тойота', 'a b', '-a', 'a--b', 'a_b'):
            with self.subTest(slug=bad), self.assertRaisesMessage(ValidationError, 'Лише малі латинські'):
                ModelLandingPage(slug=bad, make='A', model='B').full_clean()

    def test_year_range_validation(self):
        page = ModelLandingPage(slug='x', make='A', model='B', year_from=2020, year_to=2015)
        with self.assertRaisesMessage(ValidationError, 'не може бути меншим'):
            page.full_clean()
        page = ModelLandingPage(slug='x', make='A', model='B', year_from=2015, year_to=2020, calc_year=2024)
        with self.assertRaisesMessage(ValidationError, 'поза діапазоном'):
            page.full_clean()


class TextThresholdTests(SeededCase):
    MESSAGE = 'Текст замалий: {} із {} символів (вступ, опис, що входить у ціну). Допишіть унікальний текст про модель.'

    def test_short_text_rejected_with_exact_message(self):
        page = ModelLandingPage(slug='t', is_published=True, **{**PAGE_FIELDS, 'intro': 'a' * (MIN_CHARS - 1)})
        with self.assertRaisesMessage(ValidationError, self.MESSAGE.format(MIN_CHARS - 1, MIN_CHARS)):
            page.full_clean()

    def test_exact_threshold_passes(self):
        ModelLandingPage(slug='ok', is_published=True, **{**PAGE_FIELDS, 'intro': LONG_TEXT}).full_clean()

    def test_one_below_threshold_fails(self):
        bad = ModelLandingPage(slug='bad', is_published=True, **{**PAGE_FIELDS, 'intro': LONG_TEXT[:-1]})
        with self.assertRaisesMessage(ValidationError, 'Текст замалий'):
            bad.full_clean()

    def test_sum_of_three_fields_and_strip(self):
        third = MIN_CHARS // 3
        page = ModelLandingPage(slug='sum', is_published=True, **{
            **PAGE_FIELDS, 'intro': ' ' + 'a' * third + ' ', 'description': 'b' * third,
            'included_text': 'c' * (MIN_CHARS - 2 * third), 'h1': 'h' * 150})
        page.full_clean()

    def test_h1_meta_and_term_not_counted(self):
        page = ModelLandingPage(slug='nc', is_published=True, **{
            **PAGE_FIELDS, 'h1': 'h' * 200, 'typical_term_text': 't' * 200, 'meta_title': 'm' * 120,
            'meta_description': 'd' * 300})
        with self.assertRaisesMessage(ValidationError, 'Текст замалий: 0 із'):
            page.full_clean()

    def test_changed_setting_changes_result(self):
        LandingSettings.objects.update_or_create(pk=1, defaults={'min_text_chars': 100})
        page = ModelLandingPage(slug='cfg', is_published=True, **{**PAGE_FIELDS, 'intro': 'a' * 100})
        page.full_clean()
        LandingSettings.objects.update_or_create(pk=1, defaults={'min_text_chars': 101})
        with self.assertRaisesMessage(ValidationError, 'Текст замалий: 100 із 101'):
            page.full_clean()

    def test_already_published_short_page_is_not_touched(self):
        page = make_page(is_published=True)  # short text, published before the threshold appeared
        page.sort_order = 5
        page.full_clean()
        page.save()
        self.assertEqual(APIClient().get(detail_url(page.slug)).status_code, 200)
        page.refresh_from_db()
        self.assertTrue(page.is_published)

    def test_republishing_short_page_is_checked(self):
        page = make_page(is_published=True)
        ModelLandingPage.objects.filter(pk=page.pk).update(is_published=False)
        page.refresh_from_db()
        page.is_published = True
        with self.assertRaisesMessage(ValidationError, 'Текст замалий'):
            page.full_clean()

    def test_thin_published_pages_excludes_drafts_and_thick(self):
        make_page(slug='thin', is_published=True)
        make_page(slug='thick', is_published=True, intro=LONG_TEXT)
        make_page(slug='draft')
        self.assertEqual([p.slug for p in thin_published_pages()], ['thin'])


class LandingApiTests(SeededCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()

    def test_stale_cached_calc_without_total_usd_full_does_not_crash(self):
        """
    10.1: a dict from the cache of the old schema (without the field) does not break the list and the
    detail view.
"""
        page = make_page(is_published=True)
        old = build_landing_calculation(page)
        del old['total_usd_full']
        with mock.patch('landings.services.cached_calculation', return_value=old):
            detail = self.client.get(detail_url(page.slug))
            listing = self.client.get(LIST_URL)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()['calculation']['total_usd_full'], old['total_usd'])
        self.assertEqual(listing.status_code, 200)

    def test_cache_key_has_schema_version(self):
        page = make_page(is_published=True)
        with mock.patch('landings.services.cache') as fake:
            fake.get.return_value = None
            from landings.services import cached_calculation
            cached_calculation(page)
        self.assertIn(':v2:', fake.set.call_args[0][0])

    def test_detail_ok_and_matches_service(self):
        page = make_page(is_published=True, typical_term_text='два-три місяці')
        resp = self.client.get(detail_url(page.slug))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        calc = build_landing_calculation(page)
        self.assertIs(data['calculation']['is_estimate'], True)
        self.assertEqual(data['calculation']['total_usd'], calc['total_usd'])
        self.assertEqual(data['calculation']['total_uah'], calc['total_uah'])
        self.assertIsInstance(data['calculation']['total_usd'], str)
        Decimal(data['calculation']['total_usd'])
        self.assertEqual(data['calculation']['total_usd_full'], calc['total_usd_full'])
        self.assertIsInstance(data['calculation']['total_usd_full'], str)
        Decimal(data['calculation']['total_usd_full'])
        self.assertEqual(data['calculation']['rates_valid_from'], calc['rates_valid_from'])
        self.assertEqual(data['calculation']['currency'], 'USD')
        self.assertEqual(data['typical_term_text'], 'два-три місяці')
        self.assertEqual(data['h1'], 'Пригон Toyota Camry з США — ціна під ключ')

    def test_custom_h1_used(self):
        page = make_page(is_published=True, h1='Свій заголовок')
        self.assertEqual(self.client.get(detail_url(page.slug)).json()['h1'], 'Свій заголовок')

    def test_no_service_fields_leaked(self):
        page = make_page(is_published=True)
        data = self.client.get(detail_url(page.slug)).json()
        self.assertEqual(set(data) & {'id', 'is_published', 'sort_order', 'created_at', 'rates_snapshot'}, set())
        self.assertNotIn('rates_snapshot', data['calculation'])
        self.assertNotIn('meta', str(data['calculation'].keys()))

    def test_model_data_returned_when_filled(self):
        page = make_page(is_published=True, generation='XV70')
        data = self.client.get(detail_url(page.slug)).json()
        self.assertEqual((data['fuel_type'], data['engine_cc'], data['generation']), ('Бензин', 2000, 'XV70'))
        self.assertNotIn('battery_capacity_kwh', data)

    def test_battery_returned_for_ev(self):
        page = make_page(is_published=True, fuel_type='electric', engine_cc=None,
                         battery_capacity_kwh=Decimal('75.5'))
        data = self.client.get(detail_url(page.slug)).json()
        self.assertEqual(data['battery_capacity_kwh'], '75.5')
        self.assertNotIn('engine_cc', data)

    def test_empty_model_data_not_in_response(self):
        page = make_page(is_published=True)
        data = self.client.get(detail_url(page.slug)).json()
        self.assertEqual(set(data) & {'battery_capacity_kwh', 'generation', 'faq'}, set())

    def test_faq_only_active_clean_ordered(self):
        page = make_page(is_published=True)
        LandingFaqItem.objects.create(page=page, question='Друге?', answer='Б', order=2, is_active=True)
        LandingFaqItem.objects.create(page=page, question='Перше?', answer='А', order=1, is_active=True)
        LandingFaqItem.objects.create(page=page, question='Неактивне?', answer='В', order=0)
        LandingFaqItem.objects.create(page=page, question='Чернетка?', answer='[ПЕРЕВІРИТИ]', order=0, is_active=True)
        faq = self.client.get(detail_url(page.slug)).json()['faq']
        self.assertEqual(faq, [{'question': 'Перше?', 'answer': 'А'}, {'question': 'Друге?', 'answer': 'Б'}])

    def test_faq_without_active_items_has_no_key(self):
        page = make_page(is_published=True)
        LandingFaqItem.objects.create(page=page, question='Неактивне?', answer='В')
        self.assertNotIn('faq', self.client.get(detail_url(page.slug)).json())

    def test_faq_of_other_page_not_leaked(self):
        page = make_page(is_published=True)
        other = make_page(slug='other')
        LandingFaqItem.objects.create(page=other, question='Чуже?', answer='В', is_active=True)
        self.assertNotIn('faq', self.client.get(detail_url(page.slug)).json())

    def test_unpublished_is_404_and_not_in_list(self):
        page = make_page()
        self.assertEqual(self.client.get(detail_url(page.slug)).status_code, 404)
        self.assertEqual(self.client.get(LIST_URL).json()['results'], [])

    def test_unknown_slug_is_404(self):
        self.assertEqual(self.client.get(detail_url('no-such')).status_code, 404)

    def test_published_without_calculation_is_404_and_not_in_list(self):
        page = make_page(is_published=True)
        ModelLandingPage.objects.filter(pk=page.pk).update(auction_price_usd=None)  # bypassing clean()
        bump_cache_version()
        self.assertEqual(self.client.get(detail_url(page.slug)).status_code, 404)
        self.assertEqual(self.client.get(LIST_URL).json()['results'], [])

    @cache_invalidation_immediate
    def test_rates_expired_after_publication_is_404(self):
        page = make_page(is_published=True)
        self.assertEqual(self.client.get(detail_url(page.slug)).status_code, 200)
        self.expire_rates()
        self.assertEqual(self.client.get(detail_url(page.slug)).status_code, 404)
        self.assertEqual(self.client.get(LIST_URL).json()['results'], [])

    def test_draft_marker_hides_page_published_by_bypass(self):
        page = make_page(is_published=True)
        ModelLandingPage.objects.filter(pk=page.pk).update(intro='[ПЕРЕВІРИТИ ЗІ ВЛАСНИКОМ: вступ]')
        bump_cache_version()
        self.assertEqual(self.client.get(detail_url(page.slug)).status_code, 404)

    def test_list_fields(self):
        page = make_page(is_published=True)
        make_page(slug='hidden')
        results = self.client.get(LIST_URL).json()['results']
        self.assertEqual(len(results), 1)
        self.assertEqual(set(results[0]), {
            'slug', 'make', 'model', 'total_usd', 'total_usd_full', 'total_uah', 'updated_at',
            'is_estimate', 'is_demo', 'rates_valid_from', 'is_home_example'})
        self.assertEqual(results[0]['slug'], page.slug)

    def test_list_price_and_rates_date_come_from_the_calculation(self):
        page = make_page(is_published=True)
        calc = build_landing_calculation(page)
        item = self.client.get(LIST_URL).json()['results'][0]
        self.assertEqual(
            (item['total_usd_full'], item['rates_valid_from'], item['is_estimate'], item['is_demo']),
            (calc['total_usd_full'], calc['rates_valid_from'], True, calc['is_demo']))

    def test_list_marks_the_home_example(self):
        make_page(slug='plain', is_published=True)
        make_page(slug='example', is_published=True, is_home_example=True)
        marks = {i['slug']: i['is_home_example'] for i in self.client.get(LIST_URL).json()['results']}
        self.assertEqual(marks, {'plain': False, 'example': True})

    def test_hub_intro_from_settings(self):
        self.assertEqual(self.client.get(LIST_URL).json()['intro'], '')
        LandingSettings.objects.create(pk=1, hub_intro='Вступ хаба')
        self.assertEqual(self.client.get(LIST_URL).json()['intro'], 'Вступ хаба')

    def test_hub_intro_draft_is_hidden_and_rejected_by_clean(self):
        obj = LandingSettings.objects.create(pk=1, hub_intro='[ПЕРЕВІРИТИ: вступ]')
        self.assertEqual(self.client.get(LIST_URL).json()['intro'], '')
        with self.assertRaisesMessage(ValidationError, 'hub_intro'):
            obj.full_clean()

    def test_only_one_home_example(self):
        make_page(slug='first', is_home_example=True)
        second = ModelLandingPage(**PAGE_FIELDS, slug='second', is_home_example=True)
        with self.assertRaisesMessage(ValidationError, 'Приклад на головній уже вибрано'):
            second.full_clean()
        with self.assertRaises(IntegrityError), transaction.atomic():
            second.save()

    def test_get_writes_nothing(self):
        page = make_page(is_published=True)
        updated = page.updated_at
        for url in (detail_url(page.slug), LIST_URL):
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.client.get(url).status_code, 200)
            writes = [q['sql'] for q in queries if q['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE'))]
            self.assertEqual(writes, [])
        self.assertEqual(Calculation.objects.count(), 0)
        page.refresh_from_db()
        self.assertEqual(page.updated_at, updated)

    def test_post_not_allowed(self):
        page = make_page(is_published=True)
        self.assertEqual(self.client.post(detail_url(page.slug), {}, format='json').status_code, 405)


class CacheTests(SeededCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.page = make_page(is_published=True)

    def get(self):
        return self.client.get(detail_url(self.page.slug))

    def test_second_request_uses_cache(self):
        with mock.patch('landings.services.build_landing_calculation',
                        wraps=build_landing_calculation) as spy:
            self.assertEqual(self.get().status_code, 200)
            self.assertEqual(self.get().status_code, 200)
        self.assertEqual(spy.call_count, 1)

    @cache_invalidation_immediate
    def test_rate_save_resets_cache(self):
        first = self.get().json()['calculation']['total_usd']
        rate = OceanFreightRate.objects.get(us_port='houston', eu_port='klaipeda')
        rate.cost_usd = Decimal('9300')
        rate.save()
        self.assertNotEqual(self.get().json()['calculation']['total_usd'], first)

    def test_page_save_resets_cache(self):
        self.assertEqual(self.get().json()['intro'], '')
        self.page.intro = 'Новий вступ'
        self.page.save()
        self.assertEqual(self.get().json()['intro'], 'Новий вступ')

    def test_save_without_updated_at_still_resets_cache(self):
        first = self.get().json()['calculation']['total_usd']
        self.page.auction_price_usd = Decimal('9000')
        self.page.save(update_fields=['auction_price_usd'])  # updated_at in the DB is not changed: it does not trigger the signal
        self.assertNotEqual(self.get().json()['calculation']['total_usd'], first)

    def test_page_delete_resets_cache(self):
        self.assertEqual(self.get().status_code, 200)
        self.page.delete()
        self.assertEqual(self.get().status_code, 404)

    @cache_invalidation_immediate
    def test_expired_rates_reset_cache(self):
        self.assertEqual(self.get().status_code, 200)
        self.expire_rates()
        self.assertEqual(self.get().status_code, 404)

    def test_cache_cleared_externally_recomputes(self):
        self.get()
        cache.clear()
        self.assertEqual(self.get().status_code, 200)


class MaxPublishedTests(SeededCase):
    def test_warning_only_above_limit_and_limit_is_data(self):
        from landings.services import publication_warning
        for i in range(3):
            make_page(slug=f'm-{i}', is_published=True)
        self.assertIsNone(publication_warning())
        LandingSettings.objects.update_or_create(pk=1, defaults={'max_published': 2})
        self.assertIn('3', publication_warning())
        LandingSettings.objects.update_or_create(pk=1, defaults={'max_published': 50})
        self.assertIsNone(publication_warning())

    def test_publish_above_limit_is_not_blocked(self):
        LandingSettings.objects.update_or_create(pk=1, defaults={'max_published': 1})
        for i in range(2):
            make_page(slug=f'm-{i}', is_published=True).full_clean()
        self.assertEqual(ModelLandingPage.objects.filter(is_published=True).count(), 2)

    def test_default_limit_is_a_field_default(self):
        self.assertEqual(LandingSettings.get_solo().max_published, 30)


class AdminTests(SeededCase):
    URL = '/admin/landings/modellandingpage/'

    def post_action(self, user, pages):
        client = APIClient()
        client.force_login(user)
        return client.post(self.URL, {'action': 'publish_selected', '_selected_action': [p.pk for p in pages]},
                           follow=True)

    def test_action_publishes_only_pages_with_calculation(self):
        good = make_page(slug='good', intro=LONG_TEXT)
        no_price = make_page(slug='no-price', auction_price_usd=None, intro=LONG_TEXT)
        marked = make_page(slug='marked', intro='[ПЕРЕВІРИТИ ЗІ ВЛАСНИКОМ: вступ]' + LONG_TEXT)
        resp = self.post_action(make_staff(superuser=True), [good, no_price, marked])
        self.assertEqual(resp.status_code, 200)
        for p in (good, no_price, marked):
            p.refresh_from_db()
        self.assertEqual((good.is_published, no_price.is_published, marked.is_published), (True, False, False))
        text = resp.content.decode()
        self.assertIn('Toyota Camry: Не можна опублікувати без розрахунку', text)
        self.assertIn('Toyota Camry: Приберіть позначку', text)

    def test_action_rejects_short_text_with_exact_message(self):
        short = make_page(slug='short', intro='a' * (MIN_CHARS - 1))
        resp = self.post_action(make_staff(superuser=True), [short])
        short.refresh_from_db()
        self.assertFalse(short.is_published)
        self.assertIn(f'Toyota Camry: Текст замалий: {MIN_CHARS - 1} із {MIN_CHARS} символів '
                      '(вступ, опис, що входить у ціну). Допишіть унікальний текст про модель.',
                      resp.content.decode())

    def test_only_admin_sees_module(self):
        for user, code in ((make_staff(), 403), (make_broker(is_staff=True), 403), (make_staff(superuser=True), 200)):
            client = APIClient()
            client.force_login(user)
            self.assertEqual(client.get(self.URL).status_code, code)

    def staff_with_all_perms(self, user, group_name):
        perms = Permission.objects.filter(content_type__app_label='landings')
        group, _ = Group.objects.get_or_create(name=group_name)
        group.permissions.add(*perms)
        user.groups.add(group)
        user.user_permissions.add(*perms)
        return user

    def not_admin_users(self):
        return {
            'moderator': self.staff_with_all_perms(make_moderator(), 'Модератори'),
            'admins-group-not-admin-role': self.staff_with_all_perms(
                make_user(role='buyer', is_staff=True), 'Адміністратори'),
        }

    def test_staff_with_all_perms_but_not_admin_role_gets_403(self):
        for name, user in self.not_admin_users().items():
            with self.subTest(user=name):
                self.assertNotEqual(user.role, 'admin')
                client = APIClient()
                client.force_login(user)
                self.assertEqual(client.get(self.URL).status_code, 403)

    def test_admin_role_without_superuser_gets_200(self):
        user = make_admin_role()
        self.assertFalse(user.is_superuser)
        client = APIClient()
        client.force_login(user)
        self.assertEqual(client.get(self.URL).status_code, 200)

    def test_moderator_cannot_change_or_publish(self):
        page = make_page(slug='mod-target')
        client = APIClient()
        client.force_login(self.not_admin_users()['moderator'])
        change = client.post(f'{self.URL}{page.pk}/change/', {
            'slug': page.slug, 'make': 'X', 'model': 'Y', 'is_published': 'on', 'auction': 'copart'})
        self.assertEqual(change.status_code, 403)
        action = client.post(self.URL, {'action': 'publish_selected', '_selected_action': [page.pk]})
        self.assertEqual(action.status_code, 403)
        page.refresh_from_db()
        self.assertEqual((page.is_published, page.make), (False, 'Toyota'))

    def test_list_shows_hidden_warning(self):
        page = make_page(is_published=True)
        ModelLandingPage.objects.filter(pk=page.pk).update(auction_price_usd=None)
        client = APIClient()
        client.force_login(make_staff(superuser=True))
        self.assertIn('сторінка прихована', client.get(self.URL).content.decode())

    def test_limit_warning_in_changelist(self):
        LandingSettings.objects.update_or_create(pk=1, defaults={'max_published': 1})
        make_page(slug='a', is_published=True)
        make_page(slug='b', is_published=True)
        client = APIClient()
        client.force_login(make_staff(superuser=True))
        self.assertIn('рекомендована межа', client.get(self.URL).content.decode())


class SeedCommandTests(SeededCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def run_seed(self, *args):
        out = io.StringIO()
        call_command('seed_landing_pages', *args, stdout=out)
        return out.getvalue()

    def test_creates_drafts_without_prices_and_is_idempotent(self):
        self.run_seed()
        count = ModelLandingPage.objects.count()
        self.assertGreater(count, 0)
        self.assertFalse(ModelLandingPage.objects.filter(is_published=True).exists())
        self.assertFalse(ModelLandingPage.objects.exclude(auction_price_usd=None).exists())
        for page in ModelLandingPage.objects.all():
            self.assertTrue(page.has_draft_marker())
            self.assertIsNone(build_landing_calculation(page))
        ModelLandingPage.objects.filter(slug='toyota-camry').update(intro='Правка власника', auction_price_usd=1)
        self.run_seed()
        self.assertEqual(ModelLandingPage.objects.count(), count)
        camry = ModelLandingPage.objects.get(slug='toyota-camry')
        self.assertEqual((camry.intro, camry.auction_price_usd), ('Правка власника', Decimal('1')))

    def test_default_list_has_fifteen_models_with_both_bmw(self):
        self.run_seed()
        self.assertEqual(ModelLandingPage.objects.count(), 15)
        self.assertEqual(
            list(ModelLandingPage.objects.filter(make='BMW').order_by('slug').values_list('slug', 'model')),
            [('bmw-x3', 'X3'), ('bmw-x5', 'X5')])

    def test_file_keys_are_whitelisted(self):
        path = Path(self.tmp.name) / 'm.json'
        path.write_text(json.dumps({'models': [
            {'slug': 'evil-car', 'make': 'Evil', 'model': 'Car', 'is_published': True, 'auction_price_usd': '1',
             'intro': 'без позначки', 'calc_year': 2018, 'year_from': 2015, 'year_to': 2020}]}), encoding='utf-8')
        self.run_seed('--file', str(path))
        page = ModelLandingPage.objects.get(slug='evil-car')
        self.assertFalse(page.is_published)
        self.assertIsNone(page.auction_price_usd)
        self.assertTrue(page.has_draft_marker())
        self.assertEqual((page.calc_year, page.year_from, page.year_to), (2018, 2015, 2020))

    def test_invalid_item_aborts_whole_run(self):
        path = Path(self.tmp.name) / 'bad.json'
        path.write_text(json.dumps({'models': [
            {'slug': 'good-one', 'make': 'A', 'model': 'B'},
            {'slug': 'Bad Slug', 'make': 'A', 'model': 'B'}]}), encoding='utf-8')
        with self.assertRaisesMessage(CommandError, 'Bad Slug'):
            self.run_seed('--file', str(path))
        self.assertEqual(ModelLandingPage.objects.count(), 0)

    def test_dry_run_writes_nothing(self):
        out = self.run_seed('--dry-run')
        self.assertIn('dry-run', out)
        self.assertEqual(ModelLandingPage.objects.count(), 0)

    def test_draft_texts_have_no_digits(self):
        self.run_seed()
        pages = ModelLandingPage.objects.all()
        self.assertTrue(pages)
        for page in pages:
            text = (page.intro + page.included_text + page.typical_term_text).replace(page.title, '')
            self.assertFalse(any(ch.isdigit() for ch in text))


class LeadWithLandingSlugTests(SeededCase):
    def setUp(self):
        super().setUp()
        s = SiteSettings.load()
        s.partner_name = 'Партнер Тест'
        s.save()
        patcher = mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'lead': '1000/hour'})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = APIClient()
        self.page = make_page(is_published=True)

    def post(self, **kw):
        body = {'name': 'Іван', 'phone': '0671234567', 'contact_method': 'telegram',
                'consent': True, 'partner_consent': True, 'landing_slug': self.page.slug, **kw}
        return self.client.post(LEADS_URL, body, format='json')

    def test_creates_lead_with_server_snapshot(self):
        resp = self.post()
        self.assertEqual(resp.status_code, 201)
        lead = Lead.objects.get()
        calc = build_landing_calculation(self.page)
        self.assertEqual(lead.source, 'landing')
        self.assertEqual(lead.landing_slug, 'toyota-camry')
        self.assertEqual(lead.entry_page_url, '/prigon/toyota-camry')
        self.assertEqual(lead.vehicle_label, 'Toyota Camry')
        snap = lead.calculation_snapshot
        self.assertEqual(snap['inputs_snapshot']['make'], 'Toyota')
        self.assertEqual(snap['inputs_snapshot']['auction_price_usd'], '5000.00')
        self.assertIs(snap['is_estimate'], True)
        self.assertEqual(snap['rates_valid_from'], calc['rates_valid_from'])
        self.assertIn('excise_eur_per_100cc', snap['rates_snapshot'])
        self.assertEqual(snap['breakdown']['total_usd'], calc['total_usd'])
        self.assertEqual(snap['total_usd_full'], calc['total_usd_full'])
        self.assertEqual(snap['breakdown']['total_usd_full'], calc['total_usd_full'])
        self.assertEqual(lead.total_usd, Decimal(calc['total_usd']))
        self.assertEqual(lead.total_uah, Decimal(calc['total_uah']))
        self.assertEqual(Calculation.objects.count(), 0)

    def test_client_supplied_amounts_and_urls_are_ignored(self):
        resp = self.post(total_usd='1', total_usd_full='1', total_uah='1',
                         calculation_snapshot={'total_usd': '1', 'total_usd_full': '1'},
                         entry_page_url='/evil', source='calculator', vehicle_label='Подмена')
        self.assertEqual(resp.status_code, 201)
        lead = Lead.objects.get()
        self.assertEqual(lead.source, 'landing')
        self.assertEqual(lead.entry_page_url, '/prigon/toyota-camry')
        self.assertEqual(lead.vehicle_label, 'Toyota Camry')
        calc = build_landing_calculation(self.page)
        self.assertEqual(lead.total_usd, Decimal(calc['total_usd']))
        self.assertEqual(lead.calculation_snapshot['total_usd'], calc['total_usd'])
        self.assertEqual(lead.calculation_snapshot['total_usd_full'], calc['total_usd_full'])

    def test_unknown_or_unpublished_slug_is_400(self):
        make_page(slug='draft')
        for slug in ('no-such', 'draft'):
            with self.subTest(slug=slug):
                resp = self.post(landing_slug=slug)
                self.assertEqual(resp.status_code, 400)
                self.assertIn('landing_slug', resp.json())
        self.assertEqual(Lead.objects.count(), 0)

    def test_blank_slug_creates_lead_without_amounts(self):
        resp = self.post(landing_slug='', source='landing')
        self.assertEqual(resp.status_code, 201)
        lead = Lead.objects.get()
        self.assertEqual((lead.total_usd, lead.total_uah, lead.calculation_snapshot), (None, None, {}))
        self.assertEqual(lead.landing_slug, '')

    def test_published_page_with_draft_marker_is_400(self):
        ModelLandingPage.objects.filter(pk=self.page.pk).update(intro='[ПЕРЕВІРИТИ ЗІ ВЛАСНИКОМ: вступ]')
        bump_cache_version()
        resp = self.post()
        self.assertEqual(resp.status_code, 400)
        self.assertIn('landing_slug', resp.json())
        self.assertEqual(Lead.objects.count(), 0)

    def test_page_without_calculation_is_400(self):
        self.expire_rates()
        resp = self.post()
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(Lead.objects.count(), 0)

    def test_consents_still_required(self):
        resp = self.post(consent=False)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(Lead.objects.count(), 0)

    def test_slug_with_calculation_id_is_400(self):
        calc = Calculation.objects.create(inputs_snapshot={}, rates_snapshot={}, breakdown={},
                                          total_usd=Decimal('1'), total_uah=Decimal('1'))
        resp = self.post(calculation_id=calc.pk, calculation_token=calculation_token(calc))
        self.assertEqual(resp.status_code, 400)
        self.assertIn('landing_slug', resp.json())


SELECTIONS = '/api/v1/landings/selections/'


class SelectionTests(SeededCase):
    def setUp(self):
        super().setUp()
        LandingSettings.objects.update_or_create(pk=1, defaults={'min_selection_models': 2})
        self.cheap = make_page('cheap', is_published=True, auction_price_usd=Decimal('3000'))
        self.dear = make_page('dear', is_published=True, auction_price_usd=Decimal('30000'))
        self.mid = make_page('mid', is_published=True, auction_price_usd=Decimal('8000'))
        make_page('draft', auction_price_usd=Decimal('1000'))
        self.mid_total = Decimal(build_landing_calculation(self.mid)['total_usd_full'])

    def make(self, **kw):
        return LandingSelection.objects.create(**{
            'kind': 'budget', 'slug': 'budget', 'title': 'До бюджету', 'intro': 'Вступ',
            'max_total_usd': self.mid_total, 'is_published': True, **kw})

    def detail(self, slug='budget'):
        return APIClient().get(f'{SELECTIONS}{slug}/')

    def test_budget_keeps_models_within_the_step_cheapest_first(self):
        self.make()
        r = self.detail()
        self.assertEqual(r.status_code, 200)
        self.assertEqual([m['slug'] for m in r.json()['results']], ['cheap', 'mid'])
        self.assertEqual([s['slug'] for s in APIClient().get(SELECTIONS).json()['results']], ['budget'])

    def test_too_few_models_is_404_and_not_listed(self):
        self.make(max_total_usd=self.mid_total - 1)
        self.assertEqual(self.detail().status_code, 404)
        self.assertEqual(APIClient().get(SELECTIONS).json()['results'], [])

    def test_unpublished_and_draft_marker_are_hidden(self):
        self.make(is_published=False)
        self.make(slug='marked', intro='перевірити')
        self.assertEqual(self.detail().status_code, 404)
        self.assertEqual(self.detail('marked').status_code, 404)

    def test_electric_takes_only_electric_models(self):
        self.make(kind='electric', slug='electric', max_total_usd=None)
        self.assertEqual(self.detail('electric').status_code, 404)
        for slug in ('ev-one', 'ev-two'):
            make_page(slug, is_published=True, fuel_type='electric', engine_cc=None,
                      battery_capacity_kwh=Decimal('60'))
        r = self.detail('electric')
        self.assertEqual(r.status_code, 200)
        self.assertEqual({m['slug'] for m in r.json()['results']}, {'ev-one', 'ev-two'})

    def test_publication_is_refused_with_too_few_models(self):
        selection = LandingSelection(kind='budget', slug='s', title='T', intro='I', max_total_usd=Decimal('1'),
                                     is_published=True)
        with self.assertRaisesMessage(ValidationError, '0 із 2'):
            selection.full_clean()
        selection.max_total_usd = self.mid_total
        selection.full_clean()

    def test_budget_amount_belongs_to_the_budget_kind_only(self):
        for kind, amount, message in (('budget', None, 'Вкажіть бюджет'), ('electric', Decimal('5'), 'лише для типу')):
            with self.subTest(kind=kind):
                with self.assertRaisesMessage(ValidationError, message):
                    LandingSelection(kind=kind, slug='s', title='T', intro='I', max_total_usd=amount).full_clean()

    def test_admin_list_shows_the_count(self):
        self.make()
        self.client.force_login(make_admin_role())
        r = self.client.get('/admin/landings/landingselection/')
        self.assertContains(r, '<td class="field-models_now">2</td>', html=True)
