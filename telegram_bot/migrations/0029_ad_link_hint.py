"""The answer to a lone link in the ad dialogue (frozen copy, the live default is in text_registry.REGISTRY)."""

from django.db import migrations

KEY = 'ad_link_hint'
TEXT = '🔗 За самим посиланням бот оголошення не прочитає. Перешліть сюди свій допис із фото, і ми заповнимо оголошення з нього.'


def fill(apps, schema_editor):
    apps.get_model('telegram_bot', 'BotText').objects.get_or_create(key=KEY, defaults={'text': TEXT})


def unfill(apps, schema_editor):
    apps.get_model('telegram_bot', 'BotText').objects.filter(key=KEY, text=TEXT).delete()


class Migration(migrations.Migration):
    dependencies = [('telegram_bot', '0028_link_question_texts')]

    operations = [migrations.RunPython(fill, unfill)]
