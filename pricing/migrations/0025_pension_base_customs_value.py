"""The pension levy is taken from the customs value (owner's approval of 2026-12-26).

Item 13 of the Order approved by Resolution No. 1740 (https://zakon.rada.gov.ua/laws/show/1740-98-п): the
value of
the car by its documents, but not below the customs value. VAT is left out:
https://hsc.gov.ua/2026/01/01/pensijnij-zbir-pri-pershij-reyestratsiyi-legkovogo-avtomobilya-v-ukrayini-u-2026-rotsi/

Only an open rule nobody confirmed and nobody moved to another base is replaced: it is closed and a copy with
the
new base starts today. Saved calculations are frozen snapshots.
"""
from datetime import timedelta

from django.db import migrations
from django.utils import timezone

from pricing import cache as pricing_cache

OLD_BASES = {'pension_bracket_base': 'auction_price', 'pension_rate_base': 'total_before_pension'}
NEW_BASES = {'pension_bracket_base': 'customs_value', 'pension_rate_base': 'customs_value'}
KEPT_FIELDS = ('customs_value_includes_eu_to_ua', 'customs_value_includes_auction_fees', 'age_coeff_min',
               'age_coeff_max', 'age_offset_years')
NOTE = ('База пенсійного збору - митна вартість (п. 13 Порядку № 1740), звірено 26.12.2026. '
        'Зсув віку - за калькулятором митниці. Решту значень підтверджує митний брокер.')


def correct_pension_base(apps, schema_editor):
    rule_model = apps.get_model('pricing', 'CustomsCalcRule')
    row = rule_model.objects.filter(valid_to=None, is_verified=False, confirmed_by_broker=False, **OLD_BASES).first()
    if row is None:
        return
    today = timezone.localdate()
    never_used = not apps.get_model('pricing', 'CustomsExciseRate').objects.exists()
    if never_used or row.valid_from >= today:
        rule_model.objects.filter(pk=row.pk).update(note=NOTE, **NEW_BASES)
    else:
        rule_model.objects.filter(pk=row.pk).update(valid_to=today - timedelta(days=1))
        rule_model.objects.create(valid_from=today, note=NOTE, **NEW_BASES,
                                  **{f: getattr(row, f) for f in KEPT_FIELDS})
    pricing_cache.invalidate_all()  # historical models send no signals


class Migration(migrations.Migration):
    dependencies = [('pricing', '0024_pension_base_defaults')]
    operations = [migrations.RunPython(correct_pension_base, migrations.RunPython.noop)]
