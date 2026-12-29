"""cosmic-ray filter: skip mutants that cannot tell us anything about the tests.

    python scripts/mutation_skip_noise.py <session.sqlite>            before `exec`: changes no test can or should notice
    python scripts/mutation_skip_noise.py --after <session.sqlite>    after `exec`: the second half of a pair already caught

An equivalent mutant cannot be recognised in general, so every rule names its reason. A place no rule fits is marked
in the code: `# pragma: no mutate (why)`.
"""
import ast
import re
import sys
from functools import lru_cache
from pathlib import Path

from cosmic_ray.tools.filters.filter_app import FilterApp
from cosmic_ray.work_item import TestOutcome, WorkerOutcome, WorkResult

ROOT = Path(__file__).resolve().parent.parent
LOGGERS = {'logger', 'log', 'logging'}
CONSOLE = {'stdout', 'stderr', 'style'}
# The value changes speed, locking strength, immutability or the look of a keyboard in Telegram: SQLite tests see no
# difference. `ignore_result` repeats CELERY_TASK_IGNORE_RESULT of the whole project.
SILENT_KEYWORDS = {
    'frozen', 'slots', 'no_key', 'exc_info', 'ignore_result', 'resize_keyboard', 'one_time_keyboard',
}
# Cars and people that exist only on a developer's or an e2e stand.
DEMO_DATA = re.compile(r'/management/commands/(e2e_\w+|seed_demo_\w+)\.py$')
# How the pages of the admin look. Rights (`has_*_permission`, `readonly_fields`, `actions`) are not here on purpose.
ADMIN_LAYOUT = {
    'list_display', 'list_filter', 'list_per_page', 'list_select_related', 'search_fields', 'ordering', 'fieldsets', 'extra',
    'date_hierarchy', 'save_on_top', 'show_full_result_count', 'list_max_show_all',
}
# `x == 'a'` turned into `>=` and `<=`: any other value of x gives one of them away. The order of words means nothing,
# so one caught half proves the other value is tested. Both alive is a real gap and stays in the report.
TWINS = {
    'core/ReplaceComparisonOperator_Eq_GtE': 'core/ReplaceComparisonOperator_Eq_LtE',
    'core/ReplaceComparisonOperator_NotEq_Lt': 'core/ReplaceComparisonOperator_NotEq_Gt',
}
TWINS |= {second: first for first, second in TWINS.items()}


@lru_cache
def tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding='utf-8'))


@lru_cache
def defined_settings() -> frozenset:
    """Top level only: a name set inside an `if` may be missing."""
    names = (target.id for node in tree(ROOT / 'core/settings.py').body if isinstance(node, ast.Assign)
             for target in node.targets if isinstance(target, ast.Name))
    return frozenset(names)


def _in_bytes(path: Path, position: tuple[int, int]) -> tuple[int, int]:
    """cosmic-ray counts characters, ast counts bytes: they part on a line with Ukrainian text."""
    row, column = position
    return row, len(path.read_text(encoding='utf-8').splitlines()[row - 1][:column].encode())


def _start(node) -> tuple[int, int]:
    return node.lineno, node.col_offset


def _end(node) -> tuple[int, int]:
    return node.end_lineno, node.end_col_offset


def _line_before(path: Path, node) -> tuple[int, int]:
    """cosmic-ray puts a decorator at the line break in front of it."""
    return node.lineno - 1, len(path.read_text(encoding='utf-8').splitlines()[node.lineno - 2].encode())


def _root_names(node) -> set[str]:
    """logger.info -> {logger, info}; self.stdout.write -> {self, stdout, write}"""
    names = set()
    while isinstance(node, ast.Attribute):
        names.add(node.attr)
        node = node.value
    return names | ({node.id} if isinstance(node, ast.Name) else set())


def _is_word(node) -> bool:
    """A text, a member of an enumeration or an id: equal or not, never more or less."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str | bool | None)
    if isinstance(node, ast.Attribute):
        member = node.attr.isupper() and isinstance(node.value, ast.Name | ast.Attribute) and _starts_upper(node.value)
        return member or node.attr in ('pk', 'id') or node.attr.endswith('_id')
    return isinstance(node, ast.Name) and (node.id == 'pk' or node.id.endswith('_id'))


def _starts_upper(node) -> bool:
    return (node.attr if isinstance(node, ast.Attribute) else node.id)[0].isupper()


def _comparisons(module):
    """(from, to, left, right): the operator stands between the two."""
    for node in ast.walk(module):
        if isinstance(node, ast.Compare):
            sides = [node.left, *node.comparators]
            for left, right in zip(sides, sides[1:], strict=False):
                yield _end(left), _start(right), left, right


@lru_cache
def ranges(path: Path) -> tuple:
    """(from, to, operators, reason) for every place of the module that a rule covers."""
    module, found = tree(path), []
    if DEMO_DATA.search(path.as_posix()):
        found.append(((1, 0), (len(path.read_text(encoding='utf-8').splitlines()) + 1, 0), r'.', 'demo data'))
    for start, end, left, right in _comparisons(module):
        if any(isinstance(side, ast.Constant) and side.value is None for side in (left, right)):
            found.append((start, end, r'_(Is_Eq|IsNot_NotEq|Eq_Is|NotEq_IsNot)$', '`is None` and `== None` are the same here'))
    for node in ast.walk(module):
        if isinstance(node, ast.Call):
            names = _root_names(node.func)
            if names & LOGGERS or 'self' in names and names & CONSOLE:
                found.append((_start(node), _end(node), r'.', 'text of the log or the console'))
            if names == {'_crontab'}:
                found.append((_start(node), _end(node), r'.', 'the hour of a periodic task'))
            if names == {'getattr'} and len(node.args) == 3 and _reads_known_setting(node):
                found.append((_start(node.args[2]), _end(node.args[2]), r'.', 'the setting is always defined: the default is never used'))
            found += [(_start(word.value), _end(word.value), r'/Replace(True|False)With', f'{word.arg}= is not visible to a test')
                      for word in node.keywords if word.arg in SILENT_KEYWORDS]
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            hints = [arg.annotation for arg in ast.walk(node.args) if isinstance(arg, ast.arg)] + [node.returns]
            found += [(_start(hint), _end(hint), r'BinaryOperator_BitOr', 'type hint') for hint in hints if hint]
            found += [(_line_before(path, mark), _end(mark), r'/RemoveDecorator$', 'heading of a column in the admin')
                      for mark in node.decorator_list if isinstance(mark, ast.Call) and _root_names(mark.func) == {'admin', 'display'}]
            if node.args.kwonlyargs and not node.args.vararg:
                before = [_end(part) for part in (*node.args.posonlyargs, *node.args.args, *node.args.defaults)]
                found.append((max(before, default=_start(node)), _start(node.args.kwonlyargs[0]), r'BinaryOperator_Mul_',
                              'the `*` of keyword-only arguments is not a multiplication'))
        elif isinstance(node, ast.ClassDef) and path.name == 'admin.py':
            found += [(_start(part), _end(part), r'.', 'layout of the admin: columns, filters, sizes')
                      for part in node.body if isinstance(part, ast.Assign) and _root_names(part.targets[0]) & ADMIN_LAYOUT]
        elif isinstance(node, ast.AnnAssign):
            found.append((_start(node.annotation), _end(node.annotation), r'BinaryOperator_BitOr', 'type hint'))
    return tuple(found)


def _reads_known_setting(node) -> bool:
    where, name = node.args[:2]
    return isinstance(where, ast.Name) and where.id == 'settings' and isinstance(name, ast.Constant) and name.value in defined_settings()


def reason(path: Path, operator: str, position: tuple[int, int]) -> str:
    """Why this mutant is not worth running; '' when it is."""
    place = _in_bytes(path, position)
    return next((why for start, end, operators, why in ranges(path) if start <= place < end and re.search(operators, operator)), '')


def compares_words(path: Path, position: tuple[int, int]) -> bool:
    place = _in_bytes(path, position)
    return any(start <= place < end and (_is_word(left) or _is_word(right)) for start, end, left, right in _comparisons(tree(path)))


def _skipped(why: str) -> WorkResult:
    return WorkResult(output=why, test_outcome=None, diff=None, worker_outcome=WorkerOutcome.SKIPPED)


class SkipNoiseFilter(FilterApp):
    def description(self):
        return __doc__

    def add_args(self, parser):
        parser.add_argument('--after', action='store_true', help='drop the second half of a pair that is already caught')

    def filter(self, work_db, args):
        if args.after:
            return self.drop_twins(work_db)
        for item in work_db.work_items:
            why = next(filter(None, (reason(m.module_path, m.operator_name, tuple(m.start_pos)) for m in item.mutations)), '')
            if why:
                work_db.set_result(item.job_id, _skipped(why))

    def drop_twins(self, work_db):
        places = {item.job_id: [(m.module_path, tuple(m.start_pos), m.operator_name) for m in item.mutations] for item in work_db.work_items}
        results = dict(work_db.results)
        caught = {places[job][0] for job, result in results.items() if result.test_outcome == TestOutcome.KILLED}
        for job, result in results.items():
            path, position, operator = places[job][0]
            if (result.test_outcome == TestOutcome.SURVIVED and (path, position, TWINS.get(operator)) in caught
                    and compares_words(path, position)):
                work_db.set_result(job, _skipped('the other half of the pair is caught'))


if __name__ == '__main__':
    sys.exit(SkipNoiseFilter().main())
