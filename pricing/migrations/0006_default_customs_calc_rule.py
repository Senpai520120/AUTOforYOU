"""Default customs rule (2.5, Q5): reproduces the previous calculator formulas.

valid_from = 2000-01-01, not the migration date: otherwise calculations for an earlier date
(calculation_date) would get 422 "no rule", although they were calculated before. The broker
confirms the values (LAUNCH_CHECKLIST).
Only creates the record if there are no rules yet; existing data is not changed.
"""
from datetime import date

from django.db import migrations


def create_default(apps, schema_editor):
    rule_model = apps.get_model('pricing', 'CustomsCalcRule')
    if not rule_model.objects.exists():
        rule_model.objects.create(valid_from=date(2000, 1, 1))


class Migration(migrations.Migration):
    dependencies = [('pricing', '0005_customs_calc_rule_and_date_ranges')]
    operations = [migrations.RunPython(create_default, migrations.RunPython.noop)]
