"""Warning before a small price change (frozen copy, the live default is in text_registry.REGISTRY)."""

from django.db import migrations

KEY = 'my_moderation_price'
TEXT = 'Невелика зміна ціни з’явиться в каталозі одразу. Після значної оголошення піде на перевірку.'


def fill(apps, schema_editor):
    apps.get_model('telegram_bot', 'BotText').objects.get_or_create(key=KEY, defaults={'text': TEXT})


def unfill(apps, schema_editor):
    apps.get_model('telegram_bot', 'BotText').objects.filter(key=KEY, text=TEXT).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('telegram_bot', '0012_prigon_texts'),
    ]

    operations = [
        migrations.RunPython(fill, unfill),
    ]
