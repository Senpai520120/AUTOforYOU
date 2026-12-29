"""Measures pages of a running site with Lighthouse and compares the medians with the limits.

    python scripts/lighthouse_budget.py http://localhost --report-dir readiness-report

Mobile emulation with Lighthouse's default throttling, each run in a new browser profile (the cookie banner is
shown, as to a first-time visitor). Needs Node and Chrome. Exit code 1 if a limit is exceeded or a page or a
value could not be measured.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from statistics import median
from urllib.parse import urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_links import fetch, sitemap_links  # noqa: E402 - a neighbouring script, not a package

PACKAGE = 'lighthouse@13.9.1'
# No sandbox: the runner does not always allow one, and the pages are our own. HttpsUpgrades: the stand is plain
# http, an upgraded request ends in NO_FCP.
CHROME_FLAGS = '--headless=new --no-sandbox --disable-features=HttpsUpgrades'
RUN_TIMEOUT_SECONDS = 180
# The address of one listing card is not known in advance: this entry of "pages" takes it from the sitemap.
LISTING = '{listing}'
LISTING_PATH = re.compile(r'/local/(\d+)')
# Metric: how many decimals the table shows.
METRICS = {'lcp_ms': 0, 'cls': 3, 'tbt_ms': 0, 'script_kib': 0, 'accessibility': 0}
AUDITS = {'lcp_ms': 'largest-contentful-paint', 'cls': 'cumulative-layout-shift', 'tbt_ms': 'total-blocking-time'}


def listing_path(base, get=fetch):
    """The listing card with the smallest id in the sitemap (the first seeded one), otherwise None."""
    status, _, text, _ = get(urljoin(base, '/sitemap.xml'))
    if status != 200:
        return None
    # Only the path counts: the sitemap is written with the public address of the site.
    found = (LISTING_PATH.fullmatch(urlsplit(url).path) for url in sitemap_links(text))
    ids = [int(match[1]) for match in found if match]
    return f'/local/{min(ids)}' if ids else None


def run_lighthouse(url, output):
    """One run; returns the JSON report. `output` is the report path without the extension."""
    report = Path(f'{output}.report.json')
    report.unlink(missing_ok=True)
    command = ['npx', '--yes', PACKAGE, url, '--quiet', f'--chrome-flags={CHROME_FLAGS}',
               '--only-categories=performance,accessibility', '--output=json', '--output=html',
               f'--output-path={output}']
    done = subprocess.run(command, timeout=RUN_TIMEOUT_SECONDS, check=False)  # noqa: S603
    # A run that ends with an error still writes a report, and the report says what went wrong.
    if not report.is_file():
        raise RuntimeError(f'Lighthouse wrote no report, exit code {done.returncode}')
    return json.loads(report.read_text(encoding='utf-8'))


def values_of(report):
    """The metrics found in a report; one that Lighthouse could not measure is absent."""
    audits = report.get('audits', {})
    values = {metric: audits.get(audit, {}).get('numericValue') for metric, audit in AUDITS.items()}
    for item in audits.get('resource-summary', {}).get('details', {}).get('items', []):
        if item.get('resourceType') == 'script':
            values['script_kib'] = item['transferSize'] / 1024
    score = report.get('categories', {}).get('accessibility', {}).get('score')
    values['accessibility'] = None if score is None else score * 100
    return {metric: value for metric, value in values.items() if value is not None}


def report_problem(url, report):
    error = report.get('runtimeError')
    if error:
        return f"{error.get('code')}: {error.get('message')}"
    shown = urlsplit(report.get('finalDisplayedUrl', '')).path
    if shown != urlsplit(url).path:
        return f'another page was measured: {shown or "unknown"}'
    return None


def measure(base, pages, runs, report_dir, get=fetch, run=run_lighthouse):
    """Returns ({page: {metric: [value of each run]}}, what went wrong). A redirect counts as not 200."""
    results, problems = {}, []
    for page in pages:
        url = urljoin(base, page)
        status = get(url)[0]
        if status != 200:
            problems.append(f'{page}: answered {status}, not measured')
            continue
        name = page.strip('/').replace('/', '-') or 'home'
        for number in range(1, runs + 1):
            try:
                report = run(url, Path(report_dir) / f'{name}-{number}')
            except (RuntimeError, subprocess.TimeoutExpired, ValueError) as error:
                problems.append(f'{page}, run {number}: {error}')
                continue
            problem = report_problem(url, report)
            if problem:
                problems.append(f'{page}, run {number}: {problem}')
                continue
            for metric, value in values_of(report).items():
                results.setdefault(page, {}).setdefault(metric, []).append(value)
    return results, problems


def compare(limits, pages, runs, results):
    """Returns (table rows, failures). A metric without a value from every run is a failure."""
    rows, failures = [], []
    for page in pages:
        for metric, digits in METRICS.items():
            limit = limits[metric]
            values = results.get(page, {}).get(metric, [])
            bound = f"<= {limit['max']}" if 'max' in limit else f">= {limit['min']}"
            shown = ' / '.join(f'{value:.{digits}f}' for value in values) or '-'
            middle = '-'
            if len(values) != runs:
                verdict = 'MISSING'
                failures.append(f'{page}: {metric} has {len(values)} of {runs} values')
            else:
                number = median(values)
                middle = f'{number:.{digits}f}'
                over = number > limit['max'] if 'max' in limit else number < limit['min']
                verdict = 'FAIL' if over else 'ok'
                if over:
                    failures.append(f'{page}: {metric} {number:.{digits}f}, the limit is {bound}')
            rows.append((page, metric, middle, bound, shown, verdict))
    return rows, failures


def table(rows):
    header = ('page', 'metric', 'median', 'limit', 'runs', 'result')
    widths = [max(len(row[i]) for row in (header, *rows)) for i in range(len(header))]
    lines = ['  '.join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in (header, *rows)]
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('base')
    parser.add_argument('--budget', default='load/lighthouse-budget.json')
    parser.add_argument('--report-dir', default='.', help='Lighthouse reports and the table, lighthouse.md')
    args = parser.parse_args(argv)
    budget = json.loads(Path(args.budget).read_text(encoding='utf-8'))
    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)

    listing = listing_path(args.base) if LISTING in budget['pages'] else None
    # Not found: the placeholder stays and fails like any other page that does not answer.
    pages = [listing or page if page == LISTING else page for page in budget['pages']]
    results, problems = measure(args.base, pages, budget['runs'], report_dir)
    rows, failures = compare(budget['limits'], pages, budget['runs'], results)

    failures = problems + failures
    text = table(rows) + '\n\n' + ('\n'.join(failures) or 'all pages are within the budget') + '\n'
    (report_dir / 'lighthouse.md').write_text(text, encoding='utf-8')
    print(text)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
