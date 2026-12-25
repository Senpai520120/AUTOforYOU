"""The refusal of a phone names no single code any more; a text changed in the admin stays as it is."""

from django.db import migrations

KEY = 'phone_country'
OLD = '❌ Номери з кодом +7 не приймаємо. Підтвердіть номер іншої країни.'
NEW = '❌ Номери з кодом цієї країни не приймаємо. Підтвердіть, будь ласка, номер іншої країни.'


def _replace(apps, old, new):
    apps.get_model('telegram_bot', 'BotText').objects.filter(key=KEY, text=old).update(text=new)


def forward(apps, schema_editor):
    _replace(apps, OLD, NEW)


def backward(apps, schema_editor):
    _replace(apps, NEW, OLD)


class Migration(migrations.Migration):
    dependencies = [('telegram_bot', '0025_moderation_texts')]

    operations = [migrations.RunPython(forward, backward)]
