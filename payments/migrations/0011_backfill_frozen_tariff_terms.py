"""Older payments get the type and the days of their tariff as it is now, so a later edit no longer changes them.

`tariff_confirmed` stays empty: nobody knows whether the price was confirmed when the order was made.
The reverse is a noop: the values are the ones those orders were following anyway.
"""
from django.db import migrations

BATCH_SIZE = 500


def backfill(apps, schema_editor):
    Payment = apps.get_model('payments', 'Payment')
    PromotionTariff = apps.get_model('local_listings', 'PromotionTariff')
    for tariff in PromotionTariff.objects.all():
        for field, value, empty in (
            ('tariff_type', tariff.type, {'tariff_type': ''}),
            ('tariff_duration_days', tariff.duration_days, {'tariff_duration_days__isnull': True}),
        ):
            rows = Payment.objects.filter(tariff_id=tariff.pk, **empty).order_by('pk').values_list('pk', flat=True)
            while pks := list(rows[:BATCH_SIZE]):
                Payment.objects.filter(pk__in=pks).update(**{field: value})


class Migration(migrations.Migration):
    # each batch commits on its own; an interrupted run continues with the rows that are still empty
    atomic = False

    dependencies = [
        ('local_listings', '0031_promotiontariff_period'),
        ('payments', '0010_payment_tariff_confirmed'),
    ]

    operations = [
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
