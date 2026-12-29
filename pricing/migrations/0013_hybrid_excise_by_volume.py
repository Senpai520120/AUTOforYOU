from decimal import Decimal

from django.db import migrations

# Owner's decision of 2026-11-20, subpara. 215.3.5-1 of the Tax Code (PKU): a hybrid is calculated
# by the ICE formula, the rate depends on the volume.
# Only the untouched seed row (hybrid, 0..∞, 5 EUR/100cc, without valid_to) is changed:
# the admin's edits are not overwritten.


def split_hybrid(apps, schema_editor):
    Rate = apps.get_model('pricing', 'CustomsExciseRate')
    if Rate.objects.filter(fuel_type='hybrid', engine_cc_min=3001).exists():
        return
    for row in Rate.objects.filter(fuel_type='hybrid', engine_cc_min=0, engine_cc_max__isnull=True,
                                   valid_to__isnull=True, eur_per_100cc=Decimal('5.0000')):
        Rate.objects.create(
            fuel_type='hybrid', engine_cc_min=3001, engine_cc_max=None, eur_per_100cc=Decimal('10.0000'),
            ev_excise_eur_per_kwh=row.ev_excise_eur_per_kwh, duty_rate=row.duty_rate, vat_rate=row.vat_rate,
            valid_from=row.valid_from)
        row.engine_cc_max = 3000
        row.save(update_fields=['engine_cc_max'])


class Migration(migrations.Migration):

    dependencies = [
        ('pricing', '0012_place_names_uk'),
    ]

    operations = [
        migrations.RunPython(split_hybrid, migrations.RunPython.noop),
    ]
