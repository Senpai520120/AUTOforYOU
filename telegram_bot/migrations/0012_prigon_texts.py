"""Texts of `/prigon` (frozen copy, the live defaults are in text_registry.REGISTRY).

/start and /help now mention the command. Reversible: a row somebody edited is left alone in both directions.
"""

from django.db import migrations

TEXTS = {
    'cmd_prigon': 'Заявка на пригін авто',
    'prigon_ask': '🚗 Напишіть одним повідомленням: яке авто шукаєте, який бюджет і коли воно потрібне.',
    'prigon_bad_text': 'Напишіть звичайним текстом, не більше 1000 символів.',
    'prigon_consents': 'Щоб надіслати заявку, позначте обидві згоди нижче.\n\n1. Погоджуюсь на обробку персональних даних відповідно до політики конфіденційності.',
    'prigon_use_buttons': 'Текст заявки вже маємо. Позначте згоди й поділіться контактом. Щоб почати заново, надішліть /prigon.',
    'prigon_need_consents': 'Без обох згод заявку не надіслати.',
    'prigon_contact': '📱 Натисніть «Поділитися контактом» нижче, щоб менеджер міг з вами зв’язатися.',
    'prigon_partner_changed': 'Партнер, якому передаються заявки, змінився. Перевірте й позначте згоди ще раз.',
    'prigon_done': '✅ Заявку <b>{public_id}</b> прийнято. Менеджер зв’яжеться з вами.',
    'prigon_unavailable': 'Заявки тимчасово не приймаються. Спробуйте пізніше.',
    'prigon_limit': 'Ви вже надіслали максимальну кількість заявок за сьогодні. Спробуйте завтра.',
    'prigon_bad_phone': 'Заявку не створено: приймаємо лише номери України (+380).',
    'prigon_failed': 'Заявку не вдалося створити. Спробуйте ще раз: /prigon',
    'prigon_expired': 'Ця заявка вже неактуальна. Надішліть /prigon.',
    'btn_prigon_data': 'Обробка персональних даних',
    'btn_prigon_partner': 'Передача контактів партнеру',
    'btn_prigon_privacy': 'Політика конфіденційності',
}
# key: (old default, new default)
CHANGED = {
    'start': (
        "Ласкаво просимо до AUTOforYOU! 🚗\n\n/help — список команд\n/latest — останні оголошення\n/unlink — відв'язати акаунт\n\nЩоб отримувати сповіщення — прив'яжіть акаунт у особистому кабінеті.",
        "Ласкаво просимо до AUTOforYOU! 🚗\n\n/help — список команд\n/prigon — заявка на пригін авто\n/latest — останні оголошення\n/unlink — відв'язати акаунт\n\nЩоб отримувати сповіщення — прив'яжіть акаунт у особистому кабінеті.",
    ),
    'help': (
        "<b>Команди бота:</b>\n/start — привітання\n/help — ця довідка\n/latest — 3–5 свіжих оголошень (в наявності або в дорозі)\n/unlink — відв'язати Telegram від акаунту",
        "<b>Команди бота:</b>\n/start — привітання\n/help — ця довідка\n/prigon — заявка на пригін авто\n/latest — 3–5 свіжих оголошень (в наявності або в дорозі)\n/unlink — відв'язати Telegram від акаунту",
    ),
}


def fill(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    for key, text in TEXTS.items():
        BotText.objects.get_or_create(key=key, defaults={'text': text})
    for key, (old, new) in CHANGED.items():
        BotText.objects.filter(key=key, text=old).update(text=new)


def unfill(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    for key, text in TEXTS.items():
        BotText.objects.filter(key=key, text=text).delete()
    for key, (old, new) in CHANGED.items():
        BotText.objects.filter(key=key, text=new).update(text=old)


class Migration(migrations.Migration):
    dependencies = [
        ('telegram_bot', '0011_partner_ads_texts'),
    ]

    operations = [
        migrations.RunPython(fill, unfill),
    ]
