"""cosmic-ray filter: skip mutants inside `@extend_schema(...)` decorators (OpenAPI docs, not behaviour).

Without it three quarters of the callback «survivors» were numbers in response descriptions, and the weekly run was red.
CI checks the schema itself by comparing openapi.yaml. Usage: python scripts/mutation_skip_schema.py <session.sqlite>
"""
import ast
import sys
from functools import lru_cache

from cosmic_ray.tools.filters.filter_app import FilterApp
from cosmic_ray.work_item import WorkerOutcome, WorkResult

SCHEMA_DECORATORS = ('extend_schema', 'extend_schema_view')


@lru_cache
def schema_lines(path) -> frozenset:
    lines = set()
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        for decorator in getattr(node, 'decorator_list', []):
            func = decorator.func if isinstance(decorator, ast.Call) else decorator
            if isinstance(func, ast.Name) and func.id in SCHEMA_DECORATORS:
                lines.update(range(decorator.lineno, decorator.end_lineno + 1))
    return frozenset(lines)


class SkipSchemaFilter(FilterApp):
    def description(self):
        return __doc__

    def filter(self, work_db, _args):
        skipped = WorkResult(output=None, test_outcome=None, diff=None, worker_outcome=WorkerOutcome.SKIPPED)
        for item in work_db.work_items:
            if any(m.start_pos[0] in schema_lines(m.module_path) for m in item.mutations):
                work_db.set_result(item.job_id, skipped)


if __name__ == '__main__':
    sys.exit(SkipSchemaFilter().main())
