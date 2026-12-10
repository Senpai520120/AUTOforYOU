from django.db import migrations


def deactivate(apps, schema_editor):
    """Q9: платного продления нет. Строки не удаляются: старые Payment ссылаются на тариф."""
    apps.get_model('local_listings', 'PromotionTariff').objects.filter(type='renew').update(active=False)


def activate(apps, schema_editor):
    apps.get_model('local_listings', 'PromotionTariff').objects.filter(type='renew').update(active=True)


class Migration(migrations.Migration):
    dependencies = [('local_listings', '0019_clear_pending_expires_at')]
    operations = [migrations.RunPython(deactivate, activate)]
