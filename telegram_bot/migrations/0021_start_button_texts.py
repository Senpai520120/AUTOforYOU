"""Texts around the Start button (frozen copy, the live defaults are in text_registry.REGISTRY)."""

from django.db import migrations

TEXTS = {
    'bot_description': (
        '🚗 AUTOforYOU — пригін авто та оголошення.\n'
        '\n'
        '• розрахунок і заявка на пригін\n'
        '• пошук авто та сповіщення про нові\n'
        '• заявки для майстрів\n'
        '\n'
        'Натисніть кнопку нижче, щоб почати 👇'
    ),
    'bot_about': 'Пригін авто, пошук авто та сповіщення з сайту AUTOforYOU',
    'welcome': 'Вітаємо! 👋 Кнопка «🏠 Меню» завжди внизу екрана: вона поверне вас на початок з будь-якого місця.',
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
    dependencies = [('telegram_bot', '0020_menu_texts')]

    operations = [migrations.RunPython(fill, unfill)]
