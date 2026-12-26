"""Answer to a contact with a country code the site does not accept (frozen copy, the live default is in text_registry.REGISTRY)."""

from django.db import migrations

KEY = 'phone_country'
TEXT = '❌ Номери з кодом +7 не приймаємо. Підтвердіть номер іншої країни.'


def fill(apps, schema_editor):
    apps.get_model('telegram_bot', 'BotText').objects.get_or_create(key=KEY, defaults={'text': TEXT})


def unfill(apps, schema_editor):
    apps.get_model('telegram_bot', 'BotText').objects.filter(key=KEY, text=TEXT).delete()


class Migration(migrations.Migration):
    dependencies = [('telegram_bot', '0022_phone_countries_text')]

    operations = [migrations.RunPython(fill, unfill)]
