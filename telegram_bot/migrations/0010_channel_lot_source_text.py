"""11.9: the source line under a lot post. Reversible: a row is removed only if nobody edited it."""

from django.db import migrations

KEY, TEXT = "channel_lot_source", "Джерело: {source}"


def fill(apps, schema_editor):
    apps.get_model("telegram_bot", "BotText").objects.get_or_create(key=KEY, defaults={"text": TEXT})


def unfill(apps, schema_editor):
    apps.get_model("telegram_bot", "BotText").objects.filter(key=KEY, text=TEXT).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("telegram_bot", "0009_channel_post_lifecycle_texts"),
    ]

    operations = [
        migrations.RunPython(fill, unfill),
    ]
