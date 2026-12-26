"""Texts of the menu, the car search and the master's menu (frozen copy, the live defaults are in text_registry.REGISTRY)."""

from django.db import migrations

TEXTS = {
    'cmd_find': 'Знайти авто в оголошеннях',
    'cmd_master': 'Меню майстра: заявки клієнтів',
    'help_find': '/find — знайти авто: напишіть марку, рік або ціну',
    'help_master': '/master — меню майстра: заявки та стрічка',
    'btn_menu': '🏠 Меню',
    'btn_menu_prigon': '🚢 Пригнати авто',
    'btn_menu_find': '🔍 Знайти авто',
    'btn_menu_fresh': '🆕 Свіжі авто',
    'btn_menu_sell': '➕ Продати авто',
    'btn_menu_searches': '🔔 Мої пошуки',
    'btn_menu_requests': '📋 Мої заявки',
    'btn_menu_account': '👤 Акаунт',
    'btn_menu_contacts': "💬 Зв'язок",
    'btn_menu_channel': '📣 Канал з оголошеннями',
    'btn_menu_link': "🔗 Прив'язати акаунт",
    'btn_menu_master': '🔧 Меню майстра',
    'btn_menu_common': '🚗 Меню покупця',
    'btn_menu_broker': 'Нові заявки на пригін',
    'btn_menu_requests_site': 'Заявки на пригін на сайті',
    'btn_menu_jobs_site': 'Заявки майстрам на сайті',
    'btn_menu_phone': '📱 Підтвердити телефон',
    'btn_menu_messages': 'Повідомлення',
    'btn_menu_notices': 'Сповіщення',
    'btn_menu_unlink': "Відв'язати Telegram",
    'btn_menu_unlink_yes': "Так, відв'язати",
    'btn_menu_contacts_site': 'Контакти на сайті',
    'menu_guest': "ℹ️ Прив'яжіть акаунт на сайті, щоб бачити тут свої оголошення, заявки та сповіщення.",
    'menu_need_link': (
        "ℹ️ Щоб відкрити цей розділ, прив'яжіть Telegram в особистому кабінеті на сайті, "
        'розділ «Telegram».'
    ),
    'menu_requests': '<b>Ваші останні заявки</b>',
    'menu_request': '• {name} — {status}, {date}',
    'menu_requests_empty': 'Заявок ще немає. Напишіть, яке авто шукаєте, і менеджер розрахує вартість пригону.',
    'menu_account': (
        '<b>Ваш акаунт</b>\n'
        '📱 Телефон: {phone}\n'
        '💬 Непрочитаних повідомлень: {unread}'
    ),
    'menu_phone_yes': 'підтверджено',
    'menu_phone_no': 'не підтверджено',
    'menu_unlink_ask': (
        "Відв'язати Telegram від акаунту? Сповіщення сюди більше не надходитимуть, а телефон "
        'доведеться підтвердити знову.'
    ),
    'menu_contacts': (
        "<b>Зв'язок з нами</b>\n"
        'Щоб брокер підібрав авто й розрахував пригін, залиште заявку: менеджер зателефонує.'
    ),
    'menu_contact': '{label}: {value}',
    'menu_unknown': 'Не зрозумів вас. Оберіть дію в меню.',
    'menu_need_text': 'Тут потрібна відповідь текстом або кнопкою вище.',
    'menu_stale': 'Ця кнопка вже не діє. Відкрийте меню: /start',
    'menu_slow': 'Забагато запитів. Спробуйте за хвилину.',
    'btn_page_back': '← Назад',
    'btn_page_next': 'Далі →',
    'btn_notice_open': 'Відкрити на сайті',
    'search_ask': (
        '🔍 Напишіть, що шукаєте. Наприклад:\n'
        '• <i>BMW X5</i>\n'
        '• <i>Skoda Octavia від 2016 до 15000 $</i>\n'
        '• <i>Toyota до 600000 грн</i>'
    ),
    'search_found': '<b>Знайдено: {count}</b>. Щоб змінити пошук, напишіть новий запит.',
    'search_item': (
        '🚗 <b>{title}</b>, {year}\n'
        '💵 {price} {currency} · {mileage} км · {city}'
    ),
    'search_none': 'За запитом «{query}» нічого не знайдено. Спробуйте коротше: лише марку й модель.',
    'search_saved': '🔔 Пошук «{name}» збережено. Напишемо, коли зʼявляться нові авто.',
    'btn_search_save': '🔔 Стежити за новими',
    'my_until': 'Діє до {date}',
    'my_renewed': '✅ Оголошення продовжено.',
    'btn_ad_renew': 'Продовжити',
    'btn_ad_edit': 'Змінити фото та дані',
    'ms_home': (
        '🔧 <b>Меню майстра</b>\n'
        'Профіль: {status}'
    ),
    'ms_closed': 'Розділ майстрів зараз закритий.',
    'ms_no_profile': (
        'Меню майстра доступне з профілем майстра. Створити або перевірити профіль можна на '
        'сайті.'
    ),
    'ms_not_found': 'Заявку не знайдено: можливо, її вже закрито.',
    'ms_list': '<b>Заявки клієнтів: {count}</b>',
    'ms_list_empty': 'Заявок від клієнтів ще немає.',
    'ms_card': (
        '<b>{service}</b>\n'
        'Статус: {status}'
    ),
    'ms_phone': 'Телефон клієнта: {phone}',
    'ms_phone_none': 'Телефон цієї заявки недоступний.',
    'ms_decline_ask': 'Відхилити заявку? Клієнт отримає сповіщення, повернути її не можна.',
    'ms_feed_closed': 'Стрічка заявок доступна майстрам з опублікованим профілем.',
    'ms_feed_empty': 'Нових заявок у вашому місті немає.',
    'ms_feed_card': (
        '<b>{service}</b> · {city}\n'
        'Заявка {number} з {total} · до {until} · відгуків: {offers}'
    ),
    'ms_own_offer': '✅ Ваш відгук: {price} грн, {status}',
    'ms_ask_price': 'Яка ціна роботи в гривнях? Напишіть число.',
    'ms_ask_kind': 'Це точна ціна чи «від»?',
    'ms_ask_text': (
        'Напишіть клієнту кілька слів: що входить у ціну й коли зможете. Без телефонів і '
        'посилань.'
    ),
    'ms_offer_preview': (
        '<b>Ваш відгук</b>\n'
        '{kind}: {price} грн\n'
        '{text}'
    ),
    'ms_offer_sent': '✅ Відгук надіслано клієнту.',
    'btn_ms_requests': '📥 Заявки',
    'btn_ms_feed': '📰 Стрічка',
    'btn_ms_profile': 'Профіль на сайті',
    'btn_ms_calendar': 'Календар на сайті',
    'btn_ms_accept': '✅ Прийняти',
    'btn_ms_decline': 'Відхилити',
    'btn_ms_decline_yes': 'Так, відхилити',
    'btn_ms_done': '🏁 Виконано',
    'btn_ms_phone': '📞 Телефон клієнта',
    'btn_ms_offer': 'Відгукнутися',
    'btn_ms_send': 'Надіслати',
}
# key: (the default before, the default now); a text edited in the admin stays
REWRITTEN = {
    'start': (
        ('Ласкаво просимо до AUTOforYOU! 🚗\n'
         '\n'
         '/help — список команд\n'
         '/prigon — заявка на пригін авто\n'
         '/latest — останні оголошення\n'
         "/unlink — відв'язати акаунт\n"
         '\n'
         "Щоб отримувати сповіщення — прив'яжіть акаунт у особистому кабінеті."),
        ('🚗 <b>AUTOforYOU</b>\n'
         'Пригін авто, свіжі пропозиції та сповіщення з сайту. Оберіть дію:'),
    ),
    'help': (
        ('<b>Команди бота:</b>\n'
         '/start — привітання\n'
         '/help — ця довідка\n'
         '/prigon — заявка на пригін авто\n'
         '/latest — 3–5 свіжих оголошень (в наявності або в дорозі)\n'
         "/unlink — відв'язати Telegram від акаунту"),
        ('<b>Усе є в меню:</b> /start\n'
         '/prigon — заявка на пригін авто\n'
         '/latest — свіжі авто\n'
         "/unlink — відв'язати акаунт"),
    ),
    'cmd_start': (
        ('Привітання'),
        ('Головне меню'),
    ),
}


def fill(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    for key, text in TEXTS.items():
        BotText.objects.get_or_create(key=key, defaults={'text': text})
    for key, (before, now) in REWRITTEN.items():
        BotText.objects.filter(key=key, text=before).update(text=now)


def unfill(apps, schema_editor):
    BotText = apps.get_model('telegram_bot', 'BotText')
    for key, text in TEXTS.items():
        BotText.objects.filter(key=key, text=text).delete()
    for key, (before, now) in REWRITTEN.items():
        BotText.objects.filter(key=key, text=now).update(text=before)


class Migration(migrations.Migration):
    dependencies = [('telegram_bot', '0019_daily_digest_texts')]

    operations = [migrations.RunPython(fill, unfill)]
