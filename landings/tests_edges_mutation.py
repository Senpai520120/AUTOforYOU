"""Pages «a model from the USA»: edges of the publication rules, a broken cache, missing rates. Found untested by the mutation run."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from landings import services
from landings.models import ModelLandingPage
from pricing.calculator import MissingRate

FULL = {'fuel_type': 'petrol', 'engine_cc': 2000, 'calc_year': 2020, 'auction_price_usd': Decimal(5000), 'auction_location': 'A',
        'us_port': 'B', 'eu_port': 'C'}


class PageRulesTests(SimpleTestCase):
    def test_years(self):
        for years, field in (
            ((2018, 2018, 2018), None), ((2018, 2020, 2020), None), ((2020, 2018, None), 'year_to'), ((2018, 2020, 2017), 'calc_year'),
            ((2018, 2020, 2021), 'calc_year'), ((2018, None, 2030), None), ((None, 2020, 2000), None),
        ):
            page = ModelLandingPage(year_from=years[0], year_to=years[1], calc_year=years[2], is_published=False)
            with self.subTest(years=years):
                if field is None:
                    page.clean()
                else:
                    with self.assertRaises(ValidationError) as refused:
                        page.clean()
                    self.assertEqual(list(refused.exception.message_dict), [field])

    def test_what_a_calculation_needs(self):
        self.assertEqual(services._inputs(ModelLandingPage(**FULL))['engine_cc'], 2000)
        self.assertIsNone(services._inputs(ModelLandingPage(**FULL))['battery_capacity_kwh'])
        for missing in FULL:
            with self.subTest(missing=missing):
                self.assertIsNone(services._inputs(ModelLandingPage(**{**FULL, missing: '' if isinstance(FULL[missing], str) else None})))

    def test_battery(self):
        for kwh, good in ((None, False), (0, False), (-1, False), (Decimal('0.5'), True), (1, True), (60, True)):
            inputs = services._inputs(ModelLandingPage(**{**FULL, 'fuel_type': 'electric', 'engine_cc': None, 'battery_capacity_kwh': kwh}))
            with self.subTest(kwh=kwh):
                self.assertEqual(inputs and (inputs['battery_capacity_kwh'], inputs['engine_cc']), (kwh, 0) if good else None)

    def test_years_of_the_price_table(self):
        page = ModelLandingPage(**FULL, year_from=2018, year_to=2020)
        texts = SimpleNamespace(table_vehicle_ages='1,2,3,4,5,6', table_engine_volumes='2000')
        with patch('landings.services.pricing_cache.get_calculator_settings', return_value=texts), \
                patch('landings.services.pricing_cache.get_catalog'), patch('landings.services.build_price_table') as table:
            services._build_price_table(page, date(2022, 1, 1))
            self.assertEqual(table.call_args.args[3], [2020, 2019, 2018])

    def test_a_broken_cache_does_not_break_the_page(self):
        with patch('landings.services.cache') as cache, self.assertLogs('landings', 'WARNING') as logs:
            for name in ('get', 'set', 'delete'):
                getattr(cache, name).side_effect = OSError
            self.assertEqual(services._cache_version(), 'nocache')
            self.assertIsNone(services._cache_get('x'))
            services._cache_set('x', 1)
            services.bump_cache_version()
        self.assertEqual(len(logs.records), 4)


class PublicationTests(TestCase):
    def test_edges(self):
        page = SimpleNamespace(pk=1)
        for size, short in ((9, True), (10, False), (11, False)):
            with self.subTest(size=size), patch('landings.services.unique_text_length', return_value=size), \
                    patch('landings.services.published_pages', return_value=[page]), \
                    patch('landings.services.LandingSettings.get_solo', return_value=SimpleNamespace(min_text_chars=10)):
                self.assertIs(bool(services.text_length_error(page)), short)
                self.assertEqual(services.thin_published_pages(), [page] if short else [])
            with self.subTest(models=size), patch('landings.services.selection_models', return_value=[page] * size), \
                    patch('landings.services.published_with_calculation', return_value=[]), \
                    patch('landings.services._min_selection_models', return_value=10), \
                    patch('landings.services.LandingSelection.objects.filter', return_value=[SimpleNamespace(has_draft_marker=lambda: False)]):
                self.assertIs(bool(services.too_few_models_error(None)), short)
                self.assertEqual(len(services.available_selections()), 0 if short else 1)

    def test_too_many_pages(self):
        limit = services.LandingSettings.get_solo().max_published
        for count, warned in ((limit, False), (limit + 1, True)):
            with self.subTest(count=count), patch('landings.services.published_pages') as pages:
                pages.return_value.count.return_value = count
                self.assertIs(bool(services.publication_warning()), warned)

    def test_no_calculation_without_a_rate(self):
        with patch('landings.services.select_rates', return_value=SimpleNamespace(missing=[])), \
                patch('landings.services.run_calculation', side_effect=MissingRate('x')):
            self.assertIsNone(services.build_landing_calculation(ModelLandingPage(**FULL)))
