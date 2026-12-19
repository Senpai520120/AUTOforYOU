"""5.2b: «ПРОДАНО» mark and the text of a post Telegram refused to delete (older than 48 hours).

Reversible: a row is removed only if nobody edited it.
"""

from django.db import migrations

TEXTS = {
    "channel_sold_prefix": "❌ <b>ПРОДАНО</b>\n",
    "channel_removed": "❌ <b>Оголошення знято з публікації</b>",
}


def fill(apps, schema_editor):
    BotText = apps.get_model("telegram_bot", "BotText")
    for key, text in TEXTS.items():
        BotText.objects.get_or_create(key=key, defaults={"text": text})


def unfill(apps, schema_editor):
    BotText = apps.get_model("telegram_bot", "BotText")
    for key, text in TEXTS.items():
        BotText.objects.filter(key=key, text=text).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("telegram_bot", "0008_local_listing_autopost"),
    ]

    operations = [
        migrations.RunPython(fill, unfill),
    ]
