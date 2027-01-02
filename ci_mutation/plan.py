"""Builds ci_mutation/items.json.gz: every mutant of the backend and the tests that run its line.

    python ci_mutation/plan.py
PLAN_APPS=favorites,audit plans only these apps with only their tests; PLAN_PROCESSES limits the test processes.

Temporary branch, never merged. Glue only: coverage.py maps lines to tests, cosmic-ray enumerates the mutants,
the repository's filters drop the equivalent ones.
"""
# ruff: noqa: S603, S607 - commands are built here, not from input
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from collections import Counter
from pathlib import Path

from afy_common import REPO, TOOL, app_of
from cosmic_ray.work_db import WorkDB, use_db
from coverage import CoverageData
from coverage.parser import PythonParser

CLASS_PREFIX = 'class:'  # as in afy_plan_runner, which cannot be imported without Django set up
SKIP_DIRS = {'.claude', 'cars', 'docs', 'scripts', 'ci_mutation', 'frontend', 'migrations', 'tests'}


def in_scope(path):
    parts = path.split('/')
    return not (SKIP_DIRS.intersection(parts[:-1]) or parts[-1] == 'manage.py' or parts[-1].startswith('tests')
                or ('commands' in parts and parts[-1].startswith(('e2e_', 'seed_demo_'))))


def run(*command, env=None, check=True):
    return subprocess.run([sys.executable, '-m', *command], cwd=REPO, env=env, check=check)


def measure(box, paths, apps):
    """Runs the tests once; returns what the runner saw and the coverage data."""
    modules, out, config = box / 'modules.json', box / 'tests.json', box / 'coveragerc'
    modules.write_text(json.dumps([p.removesuffix('.py').removesuffix('/__init__').replace('/', '.') for p in paths]))
    config.write_text(f'[run]\nconcurrency = multiprocessing,thread\nparallel = true\nsigterm = true\n'
                      f'source = {REPO.as_posix()}\nomit = {REPO.as_posix()}/.claude/*,{REPO.as_posix()}/.venv/*\ndata_file = {(box / "cov").as_posix()}\n')
    env = {**os.environ, 'DEBUG': 'true', 'SECRET_KEY': 'mutation-testing-not-secret', 'DATABASE_URL': '', 'REDIS_URL': '',
           'TELEGRAM_BOT_TOKEN': '', 'PYTHONUTF8': '1', 'PYTHONPATH': str(TOOL), 'AFY_MODULES': str(modules), 'AFY_OUT': str(out),
           'COVERAGE_RCFILE': str(config)}
    processes = os.environ.get('PLAN_PROCESSES') or str(os.cpu_count())
    # A failing test makes the exit code non-zero: it is left out below.
    run('coverage', 'run', 'manage.py', 'test', *apps, '--testrunner=afy_plan_runner.Runner', f'--parallel={processes}',
        '--durations=20', env=env, check=False)
    if not out.exists():
        raise SystemExit('The test run did not finish')
    run('coverage', 'combine', env=env)
    data = CoverageData(str(box / 'cov'))
    data.read()
    return json.loads(out.read_text()), data


def mutants(box, paths):
    """cosmic-ray's session, filtered as in scripts/mutation.sh: what has no result yet is worth running."""
    config, session = box / 'cosmic.toml', box / 'session.sqlite'
    excluded = tomllib.loads((REPO / 'mutation/calculator.toml').read_text())['cosmic-ray']['filters']['operators-filter']
    config.write_text(
        f'[cosmic-ray]\nmodule-path = {json.dumps(paths)}\ntimeout = 300.0\nexcluded-modules = []\ntest-command = "true"\n\n'
        f'[cosmic-ray.distributor]\nname = "local"\n\n'
        f'[cosmic-ray.filters.operators-filter]\nexclude-operators = {json.dumps(excluded["exclude-operators"])}\n')
    run('cosmic_ray.cli', 'init', str(config), str(session), '--force')
    run('cosmic_ray.tools.filters.operators_filter', str(session), str(config))
    run('cosmic_ray.tools.filters.pragma_no_mutate', str(session))
    for script in ('mutation_skip_schema.py', 'mutation_skip_noise.py'):
        subprocess.run([sys.executable, str(REPO / 'scripts' / script), str(session)], cwd=REPO, check=True)
    with use_db(str(session), WorkDB.Mode.open) as work_db:
        skipped = {job for job, _ in work_db.results}
        found = [item.mutations[0] for item in work_db.work_items if item.job_id not in skipped]
    # The session has no stable order; ids and the shuffle of run.py should not differ between two plans.
    return sorted(found, key=lambda m: (m.module_path.as_posix(), m.start_pos, m.operator_name, m.occurrence))


def contexts_by_statement(data, path):
    """Coverage records some lines of a multi-line statement only: join them under its first line."""
    measured = str(REPO / path)
    parser = PythonParser(filename=measured)
    parser.parse_source()
    found = {}
    for line, contexts in data.contexts_by_lineno(measured).items():
        found.setdefault(parser.first_line(line), set()).update(contexts)
    return parser, found


def main():
    started = time.monotonic()
    box = Path(tempfile.mkdtemp(prefix='afy-plan-'))
    apps = [app for app in os.environ.get('PLAN_APPS', '').split(',') if app]
    tracked = subprocess.run(['git', 'ls-files', '*.py'], cwd=REPO, capture_output=True, text=True, check=True).stdout.split()
    every = [p for p in tracked if in_scope(p)]
    paths = [p for p in every if not apps or app_of(p) in apps]

    tests, data = measure(box, every, apps)
    print(f'Tests: {len(tests["seen"])} run, {time.monotonic() - started:.0f} s', flush=True)
    for test in tests['bad']:
        print('Fails on the untouched code, left out:', test)
    # "setUpClass (module.Class)" stands for every test of a class that could not start.
    broken = tuple(t.split('(')[1].rstrip(')') + '.' for t in tests['bad'] if t.startswith(('setUpClass (', 'setUpModule (')))
    good = [t for t in tests['seen'] if t not in tests['bad'] and not t.startswith(broken or ' ')]
    times = {t: tests['times'].get(t, 0.0) for t in good}
    names = sorted(good)
    number = {name: i for i, name in enumerate(names)}
    by_class, by_app = {}, {}
    for name in names:
        by_class.setdefault(CLASS_PREFIX + name.rsplit('.', 1)[0], []).append(name)
        by_app.setdefault(name.split('.')[0], []).append(name)

    lists, list_numbers, items, uncovered, cache = [], {}, [], [], {}
    for mutant_id, mutant in enumerate(mutants(box, paths)):
        path, app = mutant.module_path.as_posix(), app_of(mutant.module_path.as_posix())
        if path not in cache:
            cache[path] = contexts_by_statement(data, path)
        parser, found = cache[path]
        # cosmic-ray places a removed decorator at the line break in front of it.
        row = mutant.start_pos[0] + mutant.operator_name.endswith('/RemoveDecorator')
        contexts = found.get(parser.first_line(row), set())
        running = {t for c in contexts for t in by_class.get(c, [c]) if t in number}
        where = 'line'
        if not running and '' in contexts:
            where, running = 'import', set(by_app.get(app, []))
        item = {'id': mutant_id, 'path': path, 'op': mutant.operator_name, 'args': mutant.operator_args,
                'occ': mutant.occurrence, 'pos': list(mutant.start_pos), 'line': row}
        if not running:
            uncovered.append(item)
            continue
        # The app's own tests and the fast ones first: run.py takes the head of this list.
        key = tuple(number[t] for t in sorted(running, key=lambda t: (not t.startswith(app + '.'), times[t], t)))
        if key not in list_numbers:
            list_numbers[key] = len(lists)
            lists.append(key)
        items.append({**item, 'where': where, 'tests': list_numbers[key]})

    if items and not any(i['where'] == 'line' for i in items):
        raise SystemExit('No line was credited to a test: coverage contexts are lost')
    plan = {'times': times, 'names': names, 'lists': lists, 'items': items, 'uncovered': uncovered}
    (TOOL / 'items.json.gz').write_bytes(gzip.compress(json.dumps(plan).encode()))
    run_counts, no_test = Counter(app_of(i['path']) for i in items), Counter(app_of(i['path']) for i in uncovered)
    for app in sorted(run_counts | no_test):
        print(f'{app}: {run_counts[app]} to run, {no_test[app]} without a test')
    shutil.rmtree(box, ignore_errors=True)
    print(f'Total: {len(items)} to run, {len(uncovered)} without a test, {time.monotonic() - started:.0f} s')


if __name__ == '__main__':
    main()
