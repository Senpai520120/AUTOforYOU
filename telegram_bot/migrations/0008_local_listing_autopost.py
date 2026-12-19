"""5.3: autopost flag for C2C ads (off by default, 05-Q11/07-Q3) and the C2C post template.

Reversible: the field is dropped; the template row is removed only if nobody edited it.
"""

from django.db import migrations, models

KEY = "channel_local_listing"
TEXT = "🚗 <b>{title}</b>, {year}\n🛣 {mileage} км\n💵 {price} {currency} ({price_type})\n📍 {city}\n🔗 {url}"


def fill(apps, schema_editor):
    BotText = apps.get_model("telegram_bot", "BotText")
    BotText.objects.get_or_create(key=KEY, defaults={"text": TEXT})


def unfill(apps, schema_editor):
    BotText = apps.get_model("telegram_bot", "BotText")
    BotText.objects.filter(key=KEY, text=TEXT).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("telegram_bot", "0007_channel_publish_perms"),
    ]

    operations = [
        migrations.AddField(
            model_name="channelpublishingsettings",
            name="autopost_local_listings",
            field=models.BooleanField(
                default=False,
                verbose_name="Автопост оголошень по Україні після схвалення",
                help_text="Схвалене модератором оголошення публікується в канал без телефону та імені продавця.",
            ),
        ),
        migrations.RunPython(fill, unfill),
    ]
