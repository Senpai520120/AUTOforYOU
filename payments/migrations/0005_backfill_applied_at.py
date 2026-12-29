"""Task 1.15 (F3): payments already completed count as applied, otherwise a repeated callback would apply them
again.

Payment has the updated_at field (auto_now): the moment the status last changed to completed is taken from it.
The reverse operation is a noop: no data is deleted, the rollback of 0004 removes the field.
"""
from django.db import migrations
from django.db.models import F


def backfill(apps, schema_editor):
    Payment = apps.get_model('payments', 'Payment')
    Payment.objects.filter(status='completed', applied_at__isnull=True).update(applied_at=F('updated_at'))


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0004_payment_applied_at'),
    ]

    operations = [
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
