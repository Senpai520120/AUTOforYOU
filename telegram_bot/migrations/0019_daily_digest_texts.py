"""Texts of the daily digest (9.44, frozen copy, the live defaults are in text_registry.REGISTRY)."""

from django.db import migrations

TEXTS = {
    'channel_digest_header': '🔥 <b>Добірка дня: свіжі лоти</b>',
    'channel_digest_item': '🚗 <b>{title}</b>\n💵 Ціна: {price} {currency}\n'
                           '🧾 Під ключ орієнтовно: {total} USD\n🔗 {url}',
    'channel_digest_footer': 'Суми орієнтовні: залежать від курсу та ставок на дату оформлення.',
}


def fill(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    for key, text in TEXTS.items():
        BotText.objects.get_or_create(key=key, defaults={'text': text})


def unfill(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    for key, text in TEXTS.items():
        BotText.objects.filter(key=key, text=text).delete()


class Migration(migrations.Migration):
    dependencies = [('telegram_bot', '0018_daily_digest')]

    operations = [migrations.RunPython(fill, unfill)]
