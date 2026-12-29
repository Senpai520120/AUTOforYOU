"""The last-day reminder sent on the evening before. Reversible: rollback removes only an untouched row."""
from django.db import migrations

CODE = 'listing_expires_tomorrow'
TEMPLATE = {
    'title': 'Оголошення «{listing}» завтра зранку закінчується',
    'text': 'Продовжте безкоштовно в кабінеті, інакше воно буде знято з каталогу.',
}


def seed(apps, schema_editor):
    apps.get_model('notifications', 'NotificationTemplate').objects.get_or_create(code=CODE, defaults=TEMPLATE)


def unseed(apps, schema_editor):
    apps.get_model('notifications', 'NotificationTemplate').objects.filter(code=CODE, **TEMPLATE).delete()


class Migration(migrations.Migration):
    dependencies = [('notifications', '0028_listing_expires_tomorrow_type')]
    operations = [migrations.RunPython(seed, unseed)]
