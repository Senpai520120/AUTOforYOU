"""Texts of `/searches` (11.10, frozen copy, the live defaults are in text_registry.REGISTRY)."""

from django.db import migrations

TEXTS = {
    'cmd_searches': 'Збережені пошуки',
    'help_searches': '/searches — збережені пошуки: пауза та видалення',
    'ss_closed': 'Збережені пошуки зараз недоступні.',
    'ss_need_link': "ℹ️ Щоб керувати збереженими пошуками, прив'яжіть Telegram в особистому кабінеті на сайті, розділ «Telegram».",
    'ss_empty': 'У вас немає збережених пошуків. Зберегти пошук можна в каталозі на сайті.',
    'ss_list': '<b>Ваші збережені пошуки</b>\nОберіть пошук, щоб призупинити або видалити його.',
    'ss_card': '🔔 <b>{name}</b>\nСповіщення ввімкнені.',
    'ss_card_paused': '⏸ <b>{name}</b>\nСповіщення призупинені.',
    'ss_delete_ask': 'Видалити пошук «{name}»? Сповіщення за ним більше не надходитимуть.',
    'ss_deleted': 'Пошук видалено.',
    'ss_not_found': 'Пошук не знайдено.',
    'btn_ss_pause': 'Призупинити',
    'btn_ss_resume': 'Відновити',
    'btn_ss_delete': 'Видалити',
    'btn_ss_delete_yes': 'Так, видалити',
    'btn_ss_list': 'До списку',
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
    dependencies = [('telegram_bot', '0014_import_origin_texts')]

    operations = [migrations.RunPython(fill, unfill)]
