"""Merges the results of the parts: python ci_mutation/summary.py <folder with result.json files> [output folder].

Writes summary.md (also into GITHUB_STEP_SUMMARY) and missed.json.
"""
import difflib
import gzip
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

from afy_common import REPO, TOOL, app_of
from cosmic_ray.mutating import mutate_code
from cosmic_ray.plugins import get_operator

sys.path.insert(0, str(REPO / 'scripts'))
from mutation_skip_noise import TWINS, compares_words  # noqa: E402

COLUMNS = ['checks', 'done', 'caught', 'missed', 'no test runs the line', 'not done']


def change(item):
    """The changed lines before and after, short."""
    source = (REPO / item['path']).read_text(encoding='utf-8')
    mutant = mutate_code(source, get_operator(item['op'])(**item['args']), item['occ'])
    old, new = source.splitlines(), mutant.splitlines()
    for tag, a, b, c, d in difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes():
        if tag != 'equal':
            return [' '.join(line.strip() for line in part)[:160] for part in (old[a:b], new[c:d])]
    return ['', '']


def main(folder, out):
    plan = json.loads(gzip.decompress((TOOL / 'items.json.gz').read_bytes()))
    results = {row[0]: row for file in sorted(Path(folder).rglob('result.json')) for row in json.loads(file.read_text())}

    def place(item, operator):
        return item['path'], tuple(item['pos']), operator

    caught = {place(i, i['op']) for i in plan['items'] if results.get(i['id'], ['', ''])[1] == 'KILLED'}
    table, missed, equivalent = defaultdict(Counter), [], 0
    for item in plan['uncovered']:
        table[app_of(item['path'])].update(['checks', 'no test runs the line'])
    for item in plan['items']:
        row = table[app_of(item['path'])]
        row['checks'] += 1
        if item['id'] not in results:
            row['not done'] += 1
            continue
        row['done'] += 1
        _, outcome, note, *_ = results[item['id']]
        if outcome == 'KILLED':
            row['caught'] += 1
        elif outcome == 'SURVIVED':
            # The rule of `mutation_skip_noise.py --after`, applied across the parts.
            if place(item, TWINS.get(item['op'])) in caught and compares_words(REPO / item['path'], tuple(item['pos'])):
                equivalent += 1
                continue
            row['missed'] += 1
            before, after = change(item)
            missed.append({'path': item['path'], 'line': item['line'], 'operator': item['op'],
                           'before': before, 'after': after, 'note': note})

    total = sum(table.values(), Counter())
    lines = ['# Mutation run of the whole backend', '', f'| app | {" | ".join(COLUMNS)} |', '|---' * (len(COLUMNS) + 1) + '|']
    lines += [f'| {name} | {" | ".join(str(row[c]) for c in COLUMNS)} |'
              for name, row in [*sorted(table.items()), ('**total**', total)]]
    lines += ['', f'Equivalent (the other half of the pair is caught), not in `missed`: {equivalent}.']
    if total['not done']:
        lines += ['', f'**Incomplete: {total["not done"]} checks were not done** (out of time or a part failed).']
    text = '\n'.join(lines) + '\n'

    out.mkdir(parents=True, exist_ok=True)
    (out / 'summary.md').write_text(text, encoding='utf-8')
    missed.sort(key=lambda m: (m['path'], m['line'], m['operator']))
    (out / 'missed.json').write_text(json.dumps(missed, ensure_ascii=False, indent=1), encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as file:
            file.write(text)
    print(text)


if __name__ == '__main__':
    main(sys.argv[1], Path(sys.argv[2]) if len(sys.argv) > 2 else Path('.'))
