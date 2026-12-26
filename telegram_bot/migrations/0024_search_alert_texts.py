"""Alerts about new ads show the cars (frozen copy, the live defaults are in text_registry.REGISTRY)."""

from django.db import migrations

TEXTS = {
    'ss_alert': '🔔 Нові авто за пошуком «{name}»: {count}',
    'ss_alert_item': '🚗 {title}, {year}\n💵 {price} {currency} · {mileage} км · {city}',
    'ss_alert_rest': 'І ще {count} — на сайті.',
    'btn_ss_all': 'Усі знайдені',
}
SAVED_BEFORE = '🔔 Пошук «{name}» збережено. Напишемо, коли зʼявляться нові авто.'
SAVED_AFTER = (
    '🔔 Пошук «{name}» збережено. Напишемо протягом {minutes} хв після появи нового авто, '
    'але не частіше ніж {limit} рази на добу.'
)


def fill(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    for key, text in TEXTS.items():
        BotText.objects.get_or_create(key=key, defaults={'text': text})
    # A text edited in the admin stays as it is.
    BotText.objects.filter(key='search_saved', text=SAVED_BEFORE).update(text=SAVED_AFTER)


def unfill(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    for key, text in TEXTS.items():
        BotText.objects.filter(key=key, text=text).delete()
    BotText.objects.filter(key='search_saved', text=SAVED_AFTER).update(text=SAVED_BEFORE)


class Migration(migrations.Migration):
    dependencies = [('telegram_bot', '0023_phone_country_text')]

    operations = [migrations.RunPython(fill, unfill)]
