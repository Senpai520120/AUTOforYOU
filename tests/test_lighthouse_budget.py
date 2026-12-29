"""scripts/lighthouse_budget.py: the page speed budget of CI, without the network, a browser or Node."""
import importlib.util
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

_spec = importlib.util.spec_from_file_location(
    'lighthouse_budget', Path(settings.BASE_DIR) / 'scripts' / 'lighthouse_budget.py')
budget = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(budget)

BASE = 'http://localhost'
LIMITS = {
    'lcp_ms': {'max': 2500}, 'cls': {'max': 0.1}, 'tbt_ms': {'max': 300}, 'script_kib': {'max': 400},
    'accessibility': {'min': 95},
}
GOOD = {'lcp_ms': 2000, 'cls': 0.01, 'tbt_ms': 100, 'script_kib': 300, 'accessibility': 100}


def three(**changed):
    """Three runs of one page; a named metric gets the given list of values."""
    return {'/a': {**{metric: [value] * 3 for metric, value in GOOD.items()}, **changed}}


def report(url=f'{BASE}/a', lcp=2000, score=1, script_bytes=307200):
    return {
        'finalDisplayedUrl': url,
        'audits': {
            'largest-contentful-paint': {'numericValue': lcp},
            'cumulative-layout-shift': {'numericValue': 0},
            'total-blocking-time': {'numericValue': 100},
            'resource-summary': {'details': {'items': [
                {'resourceType': 'total', 'transferSize': 999999},
                {'resourceType': 'script', 'transferSize': script_bytes},
            ]}},
        },
        'categories': {'accessibility': {'score': score}},
    }


def trace_error(code='NO_NAVSTART'):
    return {**report(), 'runtimeError': {'code': code, 'message': 'run again'}}


def answers(status=200, text=''):
    return lambda url: (status, 'text/html', text, None)


class CompareTests(SimpleTestCase):
    def failures(self, results, pages=('/a',)):
        return budget.compare(LIMITS, pages, 3, results)[1]

    def test_within_the_limits_including_exactly_at_them(self):
        at_limit = {metric: [limit.get('max', limit.get('min'))] * 3 for metric, limit in LIMITS.items()}
        self.assertEqual(self.failures({'/a': at_limit}), [])

    def test_the_median_counts_not_the_worst_or_the_mean(self):
        self.assertEqual(self.failures(three(lcp_ms=[2400, 9000, 2300])), [])
        self.assertEqual(self.failures(three(lcp_ms=[2600, 100, 2700])), ['/a: lcp_ms 2600, the limit is <= 2500'])

    def test_a_score_below_the_minimum_fails(self):
        self.assertEqual(
            self.failures(three(accessibility=[94, 94, 100])), ['/a: accessibility 94, the limit is >= 95'])

    def test_a_missing_page_fails_on_every_metric(self):
        self.assertEqual(
            self.failures(three(), pages=('/a', '/b')),
            [f'/b: {metric} has 0 of 3 values' for metric in LIMITS])

    def test_a_metric_missing_in_one_run_fails(self):
        self.assertEqual(self.failures(three(tbt_ms=[100, 100])), ['/a: tbt_ms has 2 of 3 values'])

    def test_the_table_shows_median_limit_and_every_run(self):
        rows, _ = budget.compare(LIMITS, ['/a'], 3, three(lcp_ms=[2100, 1900, 2000]))
        self.assertEqual(rows[0], ('/a', 'lcp_ms', '2000', '<= 2500', '2100 / 1900 / 2000', 'ok'))
        self.assertEqual(budget.table(rows).splitlines()[0].split(),
                         ['page', 'metric', 'median', 'limit', 'runs', 'result'])


class ReportTests(SimpleTestCase):
    def test_values_are_read_from_a_report(self):
        self.assertEqual(budget.values_of(report(script_bytes=2048, score=0.9)), {
            'lcp_ms': 2000, 'cls': 0, 'tbt_ms': 100, 'script_kib': 2, 'accessibility': 90,
        })

    def test_what_lighthouse_did_not_measure_is_absent(self):
        broken = {'audits': {'largest-contentful-paint': {'errorMessage': 'NO_LCP'}},
                  'categories': {'accessibility': {'score': None}}}
        self.assertEqual(budget.values_of(broken), {})


class MeasureTests(SimpleTestCase):
    def measure(self, get=answers(), run=lambda url, output: report()):
        return budget.measure(BASE, ['/a'], 3, 'out', get=get, run=run)

    def test_every_run_is_kept_in_its_own_report(self):
        outputs, times = [], iter([10, 30, 20])

        def run(url, output):
            outputs.append(output.name)
            return report(lcp=next(times))

        results, problems, repeats = self.measure(run=run)
        self.assertEqual((results['/a']['lcp_ms'], problems, repeats), ([10, 30, 20], [], []))
        self.assertEqual(outputs, ['a-1', 'a-2', 'a-3'])

    def test_a_page_that_does_not_answer_200_is_not_measured(self):
        run = mock.Mock()
        self.assertEqual(self.measure(get=answers(404), run=run), ({}, ['/a: answered 404, not measured'], []))
        run.assert_not_called()

    def test_a_report_with_a_runtime_error_is_not_counted(self):
        broken = {**report(), 'runtimeError': {'code': 'NO_FCP', 'message': 'no paint'}}
        results, problems, _ = self.measure(run=lambda url, output: broken)
        self.assertEqual((results, problems[0]), ({}, '/a, run 1: NO_FCP: no paint'))

    def test_a_redirect_inside_the_browser_is_not_counted(self):
        results, problems, _ = self.measure(run=lambda url, output: report(url=f'{BASE}/login'))
        self.assertEqual((results, problems[0]), ({}, '/a, run 1: another page was measured: /login'))

    def test_a_failed_run_is_reported_and_the_others_go_on(self):
        outcomes = iter([subprocess.TimeoutExpired('npx', 180), report(), report()])

        def run(url, output):
            outcome = next(outcomes)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        results, problems, _ = self.measure(run=run)
        self.assertEqual((len(results['/a']['lcp_ms']), len(problems)), (2, 1))

    def test_a_trace_error_is_repeated_and_the_repeat_is_counted(self):
        for code in ('NO_TRACING_STARTED', 'NO_RESOURCE_REQUEST', 'NO_NAVSTART', 'NO_DCL'):
            with self.subTest(code=code):
                run = mock.Mock(side_effect=[report(), trace_error(code), report(lcp=1234), report()])
                results, problems, repeats = self.measure(run=run)
                self.assertEqual((results['/a']['lcp_ms'], problems), ([2000, 1234, 2000], []))
                self.assertEqual(repeats, [f'/a, run 2: {code}, repeated'])
                self.assertEqual([call.args[1].name for call in run.call_args_list], ['a-1', 'a-2', 'a-2', 'a-3'])

    def test_two_extra_attempts_per_page_and_then_it_fails(self):
        run = mock.Mock(side_effect=[trace_error(), report(), trace_error(), trace_error(), report()])
        results, problems, repeats = self.measure(run=run)
        self.assertEqual((len(results['/a']['lcp_ms']), run.call_count), (2, 5))
        self.assertEqual(problems, ['/a, run 2: NO_NAVSTART: run again'])
        self.assertEqual(repeats, ['/a, run 1: NO_NAVSTART, repeated', '/a, run 2: NO_NAVSTART, repeated'])

    def test_each_page_has_its_own_attempts(self):
        run = mock.Mock(side_effect=[trace_error(), trace_error(), report(), report(), report(),
                                     trace_error(), report(url=f'{BASE}/b'), report(url=f'{BASE}/b'),
                                     report(url=f'{BASE}/b')])
        _, problems, repeats = budget.measure(BASE, ['/a', '/b'], 3, 'out', get=answers(), run=run)
        self.assertEqual((problems, len(repeats), repeats[-1]), ([], 3, '/b, run 1: NO_NAVSTART, repeated'))

    def test_anything_but_a_trace_error_is_not_repeated(self):
        outcomes = {
            'page painted nothing': trace_error('NO_FCP'),
            'page hung': trace_error('PAGE_HUNG'),
            'redirect': report(url=f'{BASE}/login'),
            'slow page': report(lcp=9000),
        }
        for name, outcome in outcomes.items():
            with self.subTest(name):
                run = mock.Mock(return_value=outcome)
                _, _, repeats = self.measure(run=run)
                self.assertEqual((run.call_count, repeats), (3, []))

    def test_a_run_that_raised_is_not_repeated(self):
        run = mock.Mock(side_effect=subprocess.TimeoutExpired('npx', 180))
        _, problems, repeats = self.measure(run=run)
        self.assertEqual((run.call_count, len(problems), repeats), (3, 3, []))

    def test_a_run_without_a_report_is_an_error_even_if_an_old_one_exists(self):
        with TemporaryDirectory() as folder:
            (Path(folder) / 'a-1.report.json').write_text('{}', encoding='utf-8')
            with mock.patch.object(budget.subprocess, 'run', return_value=mock.Mock(returncode=1)):
                with self.assertRaisesMessage(RuntimeError, 'no report, exit code 1'):
                    budget.run_lighthouse(f'{BASE}/a', Path(folder) / 'a-1')


class ListingTests(SimpleTestCase):
    def sitemap(self, *paths):
        locs = ''.join(f'<url><loc>https://site.example{path}</loc></url>' for path in paths)
        return answers(text=f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{locs}</urlset>')

    def test_the_first_listing_of_the_sitemap_by_id(self):
        get = self.sitemap('/ua', '/local/12', '/local/dealers', '/local/7')
        self.assertEqual(budget.listing_path(BASE, get), '/local/7')

    def test_no_listing_or_no_sitemap(self):
        self.assertIsNone(budget.listing_path(BASE, self.sitemap('/ua')))
        self.assertIsNone(budget.listing_path(BASE, answers(500)))


class MainTests(SimpleTestCase):
    def run_main(self, results, listing='/local/7'):
        with TemporaryDirectory() as folder:
            limits = Path(folder) / 'budget.json'
            limits.write_text(json.dumps({'runs': 3, 'pages': ['{listing}'], 'limits': LIMITS}), encoding='utf-8')
            with mock.patch.object(budget, 'listing_path', return_value=listing), \
                    mock.patch.object(budget, 'measure', return_value=results) as measured, \
                    mock.patch('builtins.print'):
                code = budget.main([BASE, '--budget', str(limits), '--report-dir', folder])
            return code, measured.call_args.args[1], (Path(folder) / 'lighthouse.md').read_text(encoding='utf-8')

    def test_exit_code_and_report(self):
        values = {metric: [value] * 3 for metric, value in GOOD.items()}
        code, pages, text = self.run_main(({'/local/7': values}, [], []))
        self.assertEqual((code, pages), (0, ['/local/7']))
        self.assertIn('all pages are within the budget', text)
        self.assertNotIn('repeated', text)

    def test_repeats_are_written_in_the_report_and_do_not_fail(self):
        values = {metric: [value] * 3 for metric, value in GOOD.items()}
        code, _, text = self.run_main(({'/local/7': values}, [], ['/local/7, run 1: NO_NAVSTART, repeated']))
        self.assertEqual(code, 0)
        self.assertIn('/local/7, run 1: NO_NAVSTART, repeated', text)

    def test_a_problem_alone_fails_the_check(self):
        values = {metric: [value] * 3 for metric, value in GOOD.items()}
        code, _, text = self.run_main(({'/local/7': values}, ['/local/7, run 1: boom'], []))
        self.assertEqual(code, 1)
        self.assertIn('/local/7, run 1: boom', text)

    def test_without_a_listing_the_placeholder_stays_and_fails(self):
        code, pages, _ = self.run_main(({}, [], []), listing=None)
        self.assertEqual((code, pages), (1, ['{listing}']))

    def test_the_committed_budget_covers_every_metric_and_page(self):
        data = json.loads((Path(settings.BASE_DIR) / 'load' / 'lighthouse-budget.json').read_text(encoding='utf-8'))
        self.assertEqual(set(data['limits']), set(budget.METRICS))
        self.assertEqual(data['pages'], [
            '/', '/calculator', '/ua', '/prigon/e2e-toyota-camry', '{listing}', '/login'])
        self.assertEqual(data['runs'], 3)
        self.assertEqual(data['limits'], {
            'lcp_ms': {'max': 2500}, 'cls': {'max': 0.1}, 'tbt_ms': {'max': 300}, 'script_kib': {'max': 290},
            'accessibility': {'min': 95},
        })
