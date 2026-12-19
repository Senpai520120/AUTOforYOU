"""4.3a (Q9): starting texts of the listing-term notifications. Reversible: rollback removes only untouched rows."""
from django.db import migrations

TEMPLATES = {
    'listing_expiring': (
        'Оголошення «{listing}» завершується через {days} дн.',
        'Продовжте безкоштовно в кабінеті одним кліком, щоб воно залишалось у каталозі.',
    ),
    'listing_expires_today': (
        'Оголошення «{listing}» сьогодні закінчується',
        'Продовжте безкоштовно в кабінеті, інакше воно буде знято з каталогу.',
    ),
    'listing_expired': (
        'Оголошення «{listing}» знято з каталогу',
        'Термін дії закінчився. У кабінеті натисніть «Відновити» - це безкоштовно.',
    ),
}


def seed(apps, schema_editor):
    NotificationTemplate = apps.get_model('notifications', 'NotificationTemplate')
    for code, (title, text) in TEMPLATES.items():
        NotificationTemplate.objects.get_or_create(code=code, defaults={'title': title, 'text': text})


def unseed(apps, schema_editor):
    NotificationTemplate = apps.get_model('notifications', 'NotificationTemplate')
    for code, (title, text) in TEMPLATES.items():
        NotificationTemplate.objects.filter(code=code, title=title, text=text).delete()


class Migration(migrations.Migration):
    dependencies = [('notifications', '0008_listing_lifecycle')]
    operations = [migrations.RunPython(seed, unseed)]
