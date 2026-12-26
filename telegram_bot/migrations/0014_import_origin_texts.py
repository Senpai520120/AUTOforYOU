"""Ad form texts of 9.65 (frozen copy, the live defaults are in text_registry.REGISTRY).

A stored text is replaced only if nobody edited it; reversible the same way.
"""

from django.db import migrations

NEW_KEY = 'ad_ask_engine'
NEW_TEXT = '<b>Об’єм двигуна, л.</b> Напишіть число, наприклад 1,6.'
CHANGED = {  # key: (before, after)
    'ad_ask_vin': (
        '<b>VIN.</b> Напишіть 17 символів з техпаспорта. Для авто, пригнаного зі США, це обов’язково.',
        '<b>VIN.</b> Напишіть 17 символів з техпаспорта. Для авто, пригнаного зі США, це обов’язково, '
        'з Європи чи Кореї — бажано.',
    ),
    'ad_ask_auction': (
        '<b>Історія торгів.</b> Надішліть посилання на аукціон, якщо воно є.',
        '<b>Лот аукціону (необов’язково).</b> Надішліть посилання, якщо авто куплене на аукціоні: покупець побачить '
        'фото до ремонту й пошкодження.',
    ),
}


def forwards(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    BotText.objects.get_or_create(key=NEW_KEY, defaults={'text': NEW_TEXT})
    for key, (before, after) in CHANGED.items():
        BotText.objects.filter(key=key, text=before).update(text=after)


def backwards(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    BotText.objects.filter(key=NEW_KEY, text=NEW_TEXT).delete()
    for key, (before, after) in CHANGED.items():
        BotText.objects.filter(key=key, text=after).update(text=before)


class Migration(migrations.Migration):
    dependencies = [
        ('telegram_bot', '0013_price_change_text'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
