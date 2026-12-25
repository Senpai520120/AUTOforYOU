"""The question before a chat is linked (frozen copy, the live defaults are in text_registry.REGISTRY)."""

from django.db import migrations

TEXTS = {
    'link_ask': "Прив'язати цей Telegram до акаунту <b>{email}</b>?\n\nПідтверджуйте, лише якщо посилання отримали самі в кабінеті AUTOforYOU.",
    'btn_link_yes': "Так, прив'язати",
    'link_cancelled': "Telegram не прив'язано. Якщо посилання вам надіслав хтось інший, не відкривайте його.",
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
    dependencies = [('telegram_bot', '0027_ad_in_one_message')]

    operations = [migrations.RunPython(fill, unfill)]
