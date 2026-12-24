"""Corrects the seeded customs tariffs after the official sources (owner's approval of 2026-12-24).

Sources: https://cabinet.customs.gov.ua/autocalc, https://customs.gov.ua/mitne-oformlennia-avtomobilia,
https://hsc.gov.ua/2026/01/01/pensijnij-zbir-pri-pershij-reyestratsiyi-legkovogo-avtomobilya-v-ukrayini-u-2026-rotsi/,
https://jurliga.ligazakon.net/news/247836_prezident-pdpisav-derzhavniy-byudzhet-na-2027-rk

Only rows still equal to what the project seeded are replaced: the old row is closed and a new one starts the next
day. Rows edited or verified by an administrator stay as they are; saved calculations are frozen snapshots.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.db import migrations
from django.db.models import Q
from django.utils import timezone

from pricing import cache as pricing_cache

NEXT_YEAR = date(2027, 1, 1)
# (min, max, rate): 165 and 290 living wages of 3028 (old seed), 3328 (2026) and 3691 (2027).
OLD_BRACKETS = [('0', '499620', '0.03'), ('499620', '878120', '0.04'), ('878120', None, '0.05')]
BRACKETS_2026 = [('0', '549120', '0.03'), ('549120', '965120', '0.04'), ('965120', None, '0.05')]
BRACKETS_2027 = [('0', '609015', '0.03'), ('609015', '1070390', '0.04'), ('1070390', None, '0.05')]

OLD_RULE = {
    'valid_from': date(2000, 1, 1), 'valid_to': None, 'is_verified': False,
    'pension_bracket_base': 'auction_price', 'pension_rate_base': 'total_before_pension',
    'customs_value_includes_eu_to_ua': False, 'customs_value_includes_auction_fees': False,
    'age_coeff_min': 1, 'age_coeff_max': 15, 'age_offset_years': 0,
    'confirmed_by_broker': False, 'confirmed_at': None,
    'note': 'ПЕРЕВІРИТИ за чинним законодавством: значення за замовчуванням повторюють попередні цифри '
            'калькулятора, їх підтверджує митний брокер (питання Q5).',
}
RULE_NOTE = ('Зсув віку 1 - за калькулятором митниці (cabinet.customs.gov.ua/autocalc), звірено 24.12.2026. '
             'Решту значень підтверджує митний брокер.')


def _decimal(value):
    return None if value is None else Decimal(value)


def fix_age_rule(rule_model, today, fresh):
    row = rule_model.objects.filter(**OLD_RULE).first()
    if row is None:
        return
    values = {f: getattr(row, f) for f in OLD_RULE}
    values.update(age_offset_years=1, note=RULE_NOTE)
    if fresh:  # nothing was ever calculated with this rule: no history to keep
        rule_model.objects.filter(pk=row.pk).update(**values)
        return
    rule_model.objects.filter(pk=row.pk).update(valid_to=today - timedelta(days=1))
    rule_model.objects.create(**{**values, 'valid_from': today})


def fix_phev_excise(rate_model, today):
    rows = list(rate_model.objects.filter(fuel_type='phev'))
    if len(rows) != 1:
        return
    row = rows[0]
    old = (row.engine_cc_min, row.engine_cc_max, row.eur_per_100cc, row.ev_excise_eur_per_kwh, row.duty_rate,
           row.vat_rate, row.valid_to, row.is_verified)
    if old != (0, None, 0, 1, 0, Decimal('0.2'), None, False):
        return
    new = {'eur_per_100cc': Decimal('5'), 'ev_excise_eur_per_kwh': None, 'duty_rate': Decimal('0.1'),
           'vat_rate': row.vat_rate}
    start = max(today, row.valid_from)
    if row.valid_from < start:
        row.valid_to = start - timedelta(days=1)
        row.save(update_fields=['valid_to'])
        rate_model.objects.create(fuel_type='phev', engine_cc_min=0, engine_cc_max=3000, valid_from=start, **new)
    else:
        rate_model.objects.filter(pk=row.pk).update(engine_cc_max=3000, **new)
    rate_model.objects.create(fuel_type='phev', engine_cc_min=3001, engine_cc_max=None, valid_from=start,
                              **{**new, 'eur_per_100cc': Decimal('10')})


def fix_pension_brackets(bracket_model, today):
    rows = list(bracket_model.objects.filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today))
                .order_by('min_value_uah'))
    found = [(r.min_value_uah, r.max_value_uah, r.rate, r.valid_to, r.is_verified) for r in rows]
    expected = [(_decimal(a), _decimal(b), _decimal(c), None, False) for a, b, c in OLD_BRACKETS]
    if found != expected:
        return
    boundary = min(today, NEXT_YEAR)
    for row, this_year, next_year in zip(rows, BRACKETS_2026, BRACKETS_2027):
        def values(bracket):
            return {'min_value_uah': _decimal(bracket[0]), 'max_value_uah': _decimal(bracket[1]),
                    'rate': _decimal(bracket[2])}

        if row.valid_from >= NEXT_YEAR:
            bracket_model.objects.filter(pk=row.pk).update(**values(next_year))
            continue
        year_end = NEXT_YEAR - timedelta(days=1)
        if row.valid_from < boundary:
            bracket_model.objects.filter(pk=row.pk).update(valid_to=boundary - timedelta(days=1))
            if boundary < NEXT_YEAR:
                bracket_model.objects.create(valid_from=boundary, valid_to=year_end, **values(this_year))
        else:
            bracket_model.objects.filter(pk=row.pk).update(valid_to=year_end, **values(this_year))
        bracket_model.objects.create(valid_from=NEXT_YEAR, **values(next_year))


def correct_tariffs(apps, schema_editor):
    today = timezone.localdate()
    excise = apps.get_model('pricing', 'CustomsExciseRate')
    fix_age_rule(apps.get_model('pricing', 'CustomsCalcRule'), today, fresh=not excise.objects.exists())
    fix_phev_excise(excise, today)
    fix_pension_brackets(apps.get_model('pricing', 'PensionFundBracket'), today)
    pricing_cache.invalidate_all()  # historical models send no signals


class Migration(migrations.Migration):
    dependencies = [('pricing', '0020_official_customs_defaults')]
    operations = [migrations.RunPython(correct_tariffs, migrations.RunPython.noop)]
