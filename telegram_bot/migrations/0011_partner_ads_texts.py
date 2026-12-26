"""Texts of partner ads in the bot (frozen copy, the live defaults are in text_registry.REGISTRY).

Reversible: a row is removed only if nobody edited it.
"""

from django.db import migrations

TEXTS = {
    'cmd_sell': 'Додати авто на продаж',
    'cmd_myads': 'Мої оголошення',
    'help_ads': '/sell — додати авто на продаж\n/myads — мої оголошення',
    'ad_need_link': "ℹ️ Щоб працювати з оголошеннями, прив'яжіть Telegram в особистому кабінеті на сайті, розділ «Telegram».",
    'ad_closed': 'Розділ оголошень зараз закритий.',
    'ad_intro': 'Заповнимо оголошення крок за кроком. Можна зупинитися й продовжити пізніше: чернетка чекатиме {days} дн.',
    'ad_has_draft': 'У вас є незавершене оголошення. Продовжити його чи почати заново?',
    'ad_no_draft': 'Незавершеного оголошення немає. Почніть нове.',
    'ad_progress': '<i>Крок {step} з {total}</i>',
    'ad_current': 'Зараз: <b>{value}</b>',
    'ad_ask_make': '<b>Марка.</b> Напишіть назву, наприклад Volkswagen або VW.',
    'ad_ask_model': '<b>Модель.</b> Напишіть назву або оберіть зі списку.',
    'ad_ask_number': '<b>{label}.</b> Напишіть число.',
    'ad_ask_choice': '<b>{label}.</b> Оберіть варіант.',
    'ad_ask_price': '<b>Ціна.</b> Напишіть лише число, валюту оберете далі.',
    'ad_ask_city': '<b>Населений пункт.</b> Напишіть назву, наприклад Львів.',
    'ad_ask_description': '<b>Опис.</b> Розкажіть про стан, комплектацію, що ремонтували. Без телефонів і посилань.',
    'ad_ask_vin': '<b>VIN.</b> Напишіть 17 символів з техпаспорта. Для авто, пригнаного зі США, це обов’язково.',
    'ad_ask_auction': '<b>Історія торгів.</b> Надішліть посилання на аукціон, якщо воно є.',
    'ad_ask_photos': '<b>Фото.</b> Надішліть від {min} до {max} фото. Перше стане головним. Коли додасте всі, натисніть «Готово».',
    'ad_pick': 'Оберіть зі списку або напишіть точніше.',
    'ad_not_found': 'За запитом «{query}» нічого не знайшли. Перевірте написання.',
    'ad_use_buttons': 'Тут потрібно обрати кнопкою або надіслати фото.',
    'ad_photo_added': 'Фото отримано. Надішліть ще або натисніть «Готово».',
    'ad_photo_bad_type': 'Цей файл не підходить. Надішліть фото у форматі {formats}.',
    'ad_photo_too_big': 'Файл завеликий: максимум {mb} МБ.',
    'ad_photo_later': 'Фото додасте на останньому кроці. Зараз дайте відповідь на запитання вище.',
    'ad_preview': '<b>Перевірте оголошення</b>',
    'ad_line': '<b>{label}:</b> {value}',
    'ad_need_consents': 'Поставте обидві позначки нижче, щоб надіслати оголошення.',
    'ad_what_change': 'Що змінити?',
    'ad_cancel_ask': 'Видалити незавершене оголошення? Дані та фото зникнуть.',
    'ad_cancelled': 'Чернетку видалено.',
    'ad_sending': '⏳ Надсилаємо оголошення. Напишемо, щойно буде готово.',
    'ad_sent': '✅ Оголошення «{title}» надіслано на перевірку. Повідомимо, коли його опублікують.',
    'ad_send_failed': '❌ Оголошення не надіслано. {reason}\n\nДані збережено: натисніть /sell, щоб продовжити.',
    'ad_send_retry': 'Сталася технічна помилка. Спробуйте ще раз за кілька хвилин.',
    'my_list': '<b>Ваші оголошення: {count}</b>',
    'my_empty': 'У вас ще немає оголошень.',
    'my_card': '<b>{title}</b>\n{price} {currency}\nСтатус: {status}',
    'my_reason': 'Причина: {reason}',
    'my_not_found': 'Оголошення не знайдено.',
    'my_ask_price': 'Напишіть нову ціну в {currency}, лише число. Зараз: <b>{price}</b>',
    'my_ask_description': 'Надішліть новий опис одним повідомленням. Він замінить попередній.',
    'my_moderation': 'Після зміни оголошення знову піде на перевірку й тимчасово зникне з каталогу.',
    'my_saved': '✅ Збережено.',
    'my_sold_ask': 'Де продали «{title}»? Після цього оголошення не можна буде змінити.',
    'my_delete_ask': 'Видалити «{title}»? Оголошення зникне з сайту, повернути його не можна.',
    'my_deleted': 'Оголошення видалено.',
    'btn_yes': 'Так',
    'btn_no': 'Ні',
    'btn_ad_new': 'Додати авто',
    'btn_ad_mine': 'Мої оголошення',
    'btn_ad_resume': 'Продовжити',
    'btn_ad_restart': 'Почати заново',
    'btn_ad_back': '← Назад',
    'btn_ad_skip': 'Пропустити',
    'btn_ad_cancel': 'Скасувати',
    'btn_ad_drop': 'Так, видалити чернетку',
    'btn_ad_review': 'До перегляду',
    'btn_ad_photos_done': 'Готово',
    'btn_ad_photo_undo': 'Прибрати останнє фото',
    'btn_ad_photos_clear': 'Прибрати всі фото',
    'btn_ad_change': 'Змінити дані',
    'btn_ad_send': 'Надіслати на перевірку',
    'btn_ad_agree_rules': 'Погоджуюсь із правилами розміщення',
    'btn_ad_agree_legal': 'Авто не в розшуку, не в заставі, документи є',
    'btn_ad_rules': 'Правила розміщення',
    'btn_ad_open': 'Відкрити на сайті',
    'btn_ad_cabinet': 'Кабінет на сайті',
    'btn_ad_price': 'Змінити ціну',
    'btn_ad_description': 'Змінити опис',
    'btn_ad_hide': 'Приховати',
    'btn_ad_show': 'Показати знову',
    'btn_ad_sold': 'Позначити проданим',
    'btn_ad_sold_skip': 'Продано, не вказувати де',
    'btn_ad_delete': 'Видалити',
    'btn_ad_delete_yes': 'Так, видалити',
    'btn_ad_list': 'До списку',
    'btn_ad_newer': '← Новіші',
    'btn_ad_older': 'Старіші →',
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
    dependencies = [
        ('telegram_bot', '0010_channel_lot_source_text'),
    ]

    operations = [
        migrations.RunPython(fill, unfill),
    ]
