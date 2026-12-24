from decimal import Decimal

from django.db import migrations

# The owner's starting terms (2026-12-24); changed in the admin afterwards.
NAME = 'Пакет дилера'


def seed(apps, schema_editor):
    DealerPlan = apps.get_model('local_listings', 'DealerPlan')
    if not DealerPlan.objects.exists():
        DealerPlan.objects.create(
            name=NAME, price_uah=Decimal('1000.00'), duration_days=30, max_active_listings=200)


class Migration(migrations.Migration):
    dependencies = [('local_listings', '0048_dealerplan_dealersubscription')]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
