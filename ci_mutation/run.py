"""One part of the whole-project mutation run on a GitHub runner: python ci_mutation/run.py <part> <parts>.

Temporary branch, never merged. Works until BUDGET_MINUTES are over; summary.py reports what was not done.
"""
# ruff: noqa: S603, S607, S311 - commands are built here; the shuffle is not a secret
import gzip
import json
import os
import queue
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from cosmic_ray.mutating import mutate_code
from cosmic_ray.plugins import get_operator

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / 'ci_mutation'
BOX = Path(tempfile.mkdtemp(prefix='afy-mutation-'))
TEMPLATE = BOX / 'template.sqlite3'
FIRST, FIRST_SECS, SECOND_SECS = 60, 6, 90


def run_tests(copy, tests, times, database=None):
    names, out, db = BOX / f'{copy.name}-tests.json', BOX / f'{copy.name}-out.json', database or BOX / f'{copy.name}.sqlite3'
    names.write_text(json.dumps(tests))
    out.unlink(missing_ok=True)
    if database is None:
        shutil.copyfile(TEMPLATE, db)
    env = {**os.environ, 'DEBUG': 'true', 'SECRET_KEY': 'mutation-testing-not-secret', 'DATABASE_URL': '', 'REDIS_URL': '',
           'TELEGRAM_BOT_TOKEN': '', 'PYTHONUTF8': '1', 'PYTHONPATH': str(TOOL), 'PYTHONDONTWRITEBYTECODE': '1',
           'DJANGO_SETTINGS_MODULE': 'afy_mut_settings', 'AFY_DB': str(db), 'AFY_TESTS': str(names), 'AFY_OUT': str(out),
           'AFY_MIGRATE': '1' if database else ''}
    try:
        done = subprocess.run([sys.executable, 'manage.py', 'test', '--keepdb', '--failfast'], cwd=copy, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120 + 4 * sum(times[t] for t in tests))
    except subprocess.TimeoutExpired:
        return 'KILLED', 'timeout'
    if done.returncode == 0:
        return 'SURVIVED', ''
    bad = json.loads(out.read_text())['bad'] if out.exists() else []
    return 'KILLED', bad[0] if bad else 'crash: ' + (done.stderr.decode('utf-8', 'replace').strip().splitlines() or [''])[-1][:200]


def split(tests, times, killers):
    known = sorted((t for t in tests if killers.get(t)), key=lambda t: -killers[t])[:15]
    head, total = [], 0
    for test in known + [t for t in tests if t not in known]:
        if head and total + times[test] > FIRST_SECS:
            continue
        head.append(test)
        total += times[test]
        if len(head) == FIRST:
            break
    chosen, rest, total = set(head), [], 0
    for test in tests:
        if test not in chosen and total + times[test] <= SECOND_SECS:
            rest.append(test)
            total += times[test]
    return head, rest


def check(copy, item, tests, times, killers):
    source = (REPO / item['path']).read_text(encoding='utf-8')
    mutant = mutate_code(source, get_operator(item['op'])(**item['args']), item['occ'])
    if mutant is None:
        return 'NO_MUTANT', '', 0
    head, rest = split(tests, times, killers)
    target = copy / item['path']
    try:
        target.write_text(mutant, encoding='utf-8')
        outcome, note = run_tests(copy, head, times)
        count = len(head)
        if outcome == 'SURVIVED' and rest:
            outcome, note = run_tests(copy, rest, times)
            count += len(rest)
    finally:
        target.write_text(source, encoding='utf-8')
    if outcome == 'SURVIVED':
        note = item['where'] + ('' if count == len(tests) else f', {count} of {len(tests)} tests')
    return outcome, note, count


def main(part, parts):
    data = json.loads(gzip.decompress((TOOL / 'items.json.gz').read_bytes()))
    times, names = data['times'], data['names']
    copies = []
    for number in range(int(os.environ.get('MUTATION_WORKERS') or os.cpu_count())):
        copies.append(BOX / f'w{number}')
        subprocess.run(['git', 'worktree', 'add', '-q', '--force', '--detach', str(copies[-1]), 'HEAD'], cwd=REPO, check=True)
    sample = list(times)[::max(1, len(times) // 60)]
    state = run_tests(copies[0], sample, times, database=TEMPLATE)
    if state[0] != 'SURVIVED':
        raise SystemExit(f'The untouched code fails: {state}')
    deadline = time.monotonic() + 60 * float(os.environ['BUDGET_MINUTES'])
    todo, results, killers, lock = queue.Queue(), [], {}, threading.Lock()
    # Shuffled the same way in every part: neighbours cost alike, so a plain slice would load the parts unevenly.
    random.Random(0).shuffle(data['items'])
    for item in data['items'][part::parts]:
        todo.put(item)

    def work(copy):
        while time.monotonic() < deadline:
            try:
                item = todo.get_nowait()
            except queue.Empty:
                return
            tests = [names[i] for i in data['lists'][item['tests']]]
            started = time.monotonic()
            outcome, note, count = check(copy, item, tests, times, killers.setdefault(item['path'], {}))
            with lock:
                if outcome == 'KILLED':
                    killers[item['path']][note] = killers[item['path']].get(note, 0) + 1
                results.append([item['id'], outcome, note, count, round(time.monotonic() - started, 1)])

    threads = [threading.Thread(target=work, args=(copy,)) for copy in copies]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    # A test that also fails alone on the untouched code has caught nothing.
    caught = sorted({r[2] for r in results if r[1] == 'KILLED' and r[2] in times})
    false_alarms = set()
    while caught:
        outcome, note = run_tests(copies[0], caught, times)
        if outcome == 'SURVIVED':
            break
        if note not in caught:
            raise SystemExit(f'The last check broke: {note}')
        false_alarms.add(note)
        caught.remove(note)
    results = [r for r in results if r[2] not in false_alarms]
    (REPO / 'result.json').write_text(json.dumps(results))
    for copy in copies:
        subprocess.run(['git', 'worktree', 'remove', '--force', str(copy)], cwd=REPO, check=True)
    shutil.rmtree(BOX, ignore_errors=True)
    print(len(results), 'done,', sum(r[1] == 'SURVIVED' for r in results), 'missed,', len(false_alarms), 'false alarms')


if __name__ == '__main__':
    main(int(sys.argv[1]), int(sys.argv[2]))
