"""Compares a database before and after the current migrations (scripts/check_upgrade.sh).

    check_upgrade.py empty             fail unless the database has no tables
    check_upgrade.py snapshot FILE     save every row of every table
    check_upgrade.py verify FILE       nothing of the snapshot is lost or changed, the main models are readable
"""
import json
import os
import sys
from pathlib import Path

import django

# Deliberate removals and rewrites by migrations since BASE_REF of check_upgrade.sh: name -> the migration.
# Drop the entries when BASE_REF moves past them: a listed column is not compared at all.
ALLOWED_LOSSES: dict[str, str] = {}  # table
_CUSTOMS = 'pricing 0021 and 0025 bring the seeded customs rules to the law and close the old rows'
_TOWNS = 'local_listings 0053 renames or hides towns of the seed'
ALLOWED_CHANGES: dict[str, str] = {  # table.column
    'local_listings_city.is_active': _TOWNS,
    'local_listings_city.name': _TOWNS,
    'local_listings_city.search_name': _TOWNS,
    'local_listings_city.slug': _TOWNS,
    'local_listings_promotiontariff.active': 'local_listings 0019 switches the renewal tariff off',
    'local_listings_promotiontariff.price': 'local_listings 0023 replaces the untouched seed prices',
    'pricing_calculatorsettings.exclusions_text': 'pricing 0026 adds insurance to the untouched default list',
    'pricing_customscalcrule.valid_to': _CUSTOMS,
    'pricing_customsexciserate.duty_rate': _CUSTOMS,
    'pricing_customsexciserate.engine_cc_max': _CUSTOMS,
    'pricing_customsexciserate.eur_per_100cc': _CUSTOMS,
    'pricing_customsexciserate.ev_excise_eur_per_kwh': _CUSTOMS,
    'pricing_pensionfundbracket.max_value_uah': _CUSTOMS,
    'pricing_pensionfundbracket.min_value_uah': _CUSTOMS,
    'pricing_pensionfundbracket.valid_to': _CUSTOMS,
    'telegram_bot_bottext.text': 'telegram_bot data migrations reword the default texts of the bot',
}
# Each must have rows in the old database (otherwise the check proves nothing) and be readable by the current ORM.
MAIN_MODELS = (
    'users.CustomUser',
    'leads.Lead',
    'local_listings.LocalListing',
    'pricing.Calculation',
    'payments.Payment',
)


def snapshot(connection):
    """{table: {'count': n, 'rows': {id: {column: text}}}}; a table without `id` is only counted."""
    tables = {}
    with connection.cursor() as cursor:
        for table in connection.introspection.table_names(cursor):
            cursor.execute(f'SELECT * FROM {connection.ops.quote_name(table)}')  # noqa: S608 - names of our own DB
            columns = [column[0] for column in cursor.description]
            records = [dict(zip(columns, row)) for row in cursor.fetchall()]
            tables[table] = {
                'count': len(records),
                'rows': {str(r['id']): {c: repr(v) for c, v in r.items()} for r in records if 'id' in r},
            }
    return tables


def compare(before, after, allowed_losses=ALLOWED_LOSSES, allowed_changes=ALLOWED_CHANGES):
    """Problems as text. Rows and columns that migrations add are fine."""
    problems = []
    for table, old in sorted(before.items()):
        if table in allowed_losses or not old['count']:
            continue
        new = after.get(table)
        if new is None:
            problems.append(f'{table}: the table is gone, it had {old["count"]} rows')
            continue
        if new['count'] < old['count']:
            problems.append(f'{table}: {old["count"]} rows before, {new["count"]} after')
        missing = [pk for pk in old['rows'] if pk not in new['rows']]
        if missing:
            problems.append(f'{table}: rows with these ids are gone: {", ".join(missing[:10])}')
        # A removed column is a change too: its values are lost.
        changed = {}
        for pk, row in old['rows'].items():
            if pk in new['rows']:
                for column, value in row.items():
                    if new['rows'][pk].get(column) != value:
                        changed.setdefault(column, pk)
        problems += [f'{table}.{column}: changed or removed, for example in id {pk}'
                     for column, pk in sorted(changed.items()) if f'{table}.{column}' not in allowed_changes]
    return problems


def unreadable_models(before, labels=MAIN_MODELS):
    """Loads every row of the main models with the current code."""
    from django.apps import apps

    problems = []
    for label in labels:
        model = apps.get_model(label)
        if not before.get(model._meta.db_table, {}).get('count'):
            problems.append(f'{label}: no rows in the old database, the upgrade of this model is not checked')
        try:
            list(model._default_manager.all())
        except Exception as error:  # any failure to read is the finding
            problems.append(f'{label}: {type(error).__name__}: {error}')
    return problems


def main(argv):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
    django.setup()
    from django.db import connection

    command = argv[0]
    if command == 'empty':
        with connection.cursor() as cursor:
            if connection.introspection.table_names(cursor):
                print('The database is not empty: this check is only for a throwaway one.')
                return 1
        return 0
    path = Path(argv[1])
    if command == 'snapshot':
        path.write_text(json.dumps(snapshot(connection)), encoding='utf-8')
        return 0
    before = json.loads(path.read_text(encoding='utf-8'))
    problems = compare(before, snapshot(connection)) + unreadable_models(before)
    for problem in problems:
        print(problem)
    rows = sum(table['count'] for table in before.values())
    print(f'Tables before: {len(before)}, rows: {rows}. Problems: {len(problems)}.')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
