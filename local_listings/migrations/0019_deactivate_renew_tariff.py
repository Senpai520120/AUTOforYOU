from django.db import migrations


def deactivate(apps, schema_editor):
    """Q9: renewal is free, so the paid RENEW tariff is switched off (rows stay: old Payments reference them)."""
    apps.get_model('local_listings', 'PromotionTariff').objects.filter(type='renew').update(active=False)


def reactivate(apps, schema_editor):
    apps.get_model('local_listings', 'PromotionTariff').objects.filter(type='renew').update(active=True)


class Migration(migrations.Migration):
    dependencies = [('local_listings', '0018_seed_sold_where_options')]
    operations = [migrations.RunPython(deactivate, reactivate)]
