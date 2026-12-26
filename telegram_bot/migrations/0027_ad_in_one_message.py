"""An ad in one message (frozen copy, the live defaults are in text_registry.REGISTRY)."""

from django.db import migrations

TEXTS = {
    'ad_quick_photos': '📷 Фото додано. Тепер напишіть про авто одним повідомленням: марка, модель, рік, пробіг, двигун, коробка, ціна, місто.',
    'ad_quick_read': '🪄 Розклали ваш текст по полях. Перевірте, чи все правильно. Виправити можна кнопкою або повідомленням, наприклад «ціна 12000$».',
    'ad_quick_left': 'Залишилося уточнити: <b>{fields}</b>. Можна написати все одним повідомленням.',
    'ad_quick_contacts': 'Телефон і посилання з тексту прибрали: покупці побачать номер із вашого профілю.',
    'ad_queued': '🕓 Це авто збережено наступним у черзі (усього: {count}). Спершу завершіть поточне оголошення.',
    'ad_queue_full': 'У черзі вже {count} авто. Завершіть поточне оголошення й надішліть це ще раз.',
    'ad_next': '➡️ Наступне авто вже чекає: натисніть /sell.',
}
INTRO_BEFORE = 'Заповнимо оголошення крок за кроком. Можна зупинитися й продовжити пізніше: чернетка чекатиме {days} дн.'
INTRO_AFTER = (
    '<b>Найшвидше — одним повідомленням.</b> Надішліть фото авто, а в підписі до них усе, що знаєте. Наприклад:\n'
    '\n'
    '<i>Skoda Octavia 2016, дизель 2.0, автомат, 185 тис. км, універсал, сірий, передній привід, розмитнена, не бита, Вінниця, 11500$, торг</i>\n'
    '\n'
    'Бот розкладе дані по полях і запитає лише те, чого бракує. Або відповідайте на запитання по черзі. Чернетка чекатиме {days} дн.'
)
PHOTO_LATER = 'Фото додасте на останньому кроці. Зараз дайте відповідь на запитання вище.'


def fill(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    for key, text in TEXTS.items():
        BotText.objects.get_or_create(key=key, defaults={'text': text})
    # A text edited in the admin stays as it is.
    BotText.objects.filter(key='ad_intro', text=INTRO_BEFORE).update(text=INTRO_AFTER)
    BotText.objects.filter(key='ad_photo_later').delete()  # photos are taken at any step now


def unfill(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    for key, text in TEXTS.items():
        BotText.objects.filter(key=key, text=text).delete()
    BotText.objects.filter(key='ad_intro', text=INTRO_AFTER).update(text=INTRO_BEFORE)
    BotText.objects.get_or_create(key='ad_photo_later', defaults={'text': PHOTO_LATER})


class Migration(migrations.Migration):
    dependencies = [('telegram_bot', '0026_phone_country_any')]

    operations = [migrations.RunPython(fill, unfill)]
