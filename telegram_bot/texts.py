"""Реестр текстов Telegram-бота и постов канала (задача 5.4, 07-C2).

Дефолты живут здесь и только здесь: из них data-миграция заливает `BotText`, и они же
используются, если ключа в БД нет (миграцию откатили, строку удалили). Бот не падает.

Два вида текстов:
- `html` - уходят с parse_mode='HTML'. В админке разрешены только теги Telegram из белого
  списка (`ALLOWED_TAGS`), всё остальное - ошибка валидации. Значения плейсхолдеров
  подставляются экранированными (`formatting.esc`), поэтому данные из БД и от пользователей
  разметку не меняют.
- `plain` - подписи кнопок, описания команд, текст для сайта. Теги запрещены, экранирования нет.
"""
import logging
import re
import string
from dataclasses import dataclass
from html.parser import HTMLParser

from django.core.cache import cache

logger = logging.getLogger(__name__)

HTML = 'html'
PLAIN = 'plain'
BOT_PROFILE_LIMITS = {'bot_description': 512, 'bot_about': 120}  # Bot API: setMyDescription, setMyShortDescription
ALLOWED_TAGS = ('b', 'i', 'u', 's', 'a', 'code', 'pre')
CACHE_PREFIX = 'bottext:'
CACHE_TTL = 300  # страховка для нескольких процессов; основной сброс - сигналы post_save/post_delete


@dataclass(frozen=True)
class TextDef:
    kind: str
    description: str
    default: str
    placeholders: tuple[str, ...] = ()


REGISTRY: dict[str, TextDef] = {
    'start': TextDef(
        HTML, 'Ответ на /start: текст над меню',
        '🚗 <b>AUTOforYOU</b>\n'
        'Пригін авто, свіжі пропозиції та сповіщення з сайту. Оберіть дію:',
    ),
    'start_other_payload': TextDef(
        HTML, 'Ответ на /start с неизвестным параметром ссылки',
        'Ласкаво просимо до AUTOforYOU!\n'
        'Для прив\'язки акаунту скористайтесь кнопкою в особистому кабінеті.',
    ),
    'help': TextDef(
        HTML, 'Ответ на /help',
        '<b>Усе є в меню:</b> /start\n'
        '/prigon — заявка на пригін авто\n'
        '/latest — свіжі авто\n'
        "/unlink — відв'язати акаунт",
    ),
    'latest_empty': TextDef(HTML, 'Ответ на /latest, когда объявлений нет', 'Наразі немає активних оголошень.'),
    'latest_item': TextDef(
        HTML, 'Карточка объявления в ответе на /latest',
        '🚗 <b>{title}</b>\n💵 {price} {currency}\n📦 {status}',
        ('title', 'price', 'currency', 'status'),
    ),
    'btn_view': TextDef(PLAIN, 'Кнопка под карточкой в /latest', 'Переглянути'),
    'link_ok': TextDef(
        HTML, 'Привязка выполнена',
        '✅ Акаунт успішно прив\'язано до Telegram! Тепер ви отримуватимете сповіщення.',
    ),
    'phone_ask': TextDef(
        HTML, 'Просьба поделиться контактом после привязки (4.10)',
        '📱 Щоб підтвердити телефон для подачі оголошень, натисніть «Поділитися контактом» нижче.',
    ),
    'btn_share_contact': TextDef(PLAIN, 'Кнопка «поделиться контактом» (4.10)', 'Поділитися контактом'),
    'phone_ok': TextDef(HTML, 'Телефон подтверждён (4.10)', '✅ Телефон підтверджено. Тепер можна подавати оголошення.'),
    'phone_not_own': TextDef(
        HTML, 'Прислан чужой или пересланный контакт (4.10)',
        '❌ Потрібен ваш власний контакт: натисніть кнопку «Поділитися контактом», а не пересилайте чужий.',
    ),
    'phone_not_linked': TextDef(
        HTML, 'Контакт из чата без привязки к аккаунту (4.10)',
        'ℹ️ Спочатку прив\'яжіть Telegram в особистому кабінеті на сайті, потім поділіться контактом.',
    ),
    'phone_taken': TextDef(
        HTML, 'Номер уже подтверждён на другом аккаунте (4.10)',
        '❌ Цей номер уже підтверджено на іншому акаунті. Зверніться до підтримки.',
    ),
    'phone_bad': TextDef(HTML, 'Номер в контакте не распознан (4.10)', '❌ Не вдалося розпізнати номер. Спробуйте ще раз.'),
    'phone_country': TextDef(HTML, 'Код страны номера не принимается', '❌ Номери з кодом +7 не приймаємо. Підтвердіть номер іншої країни.'),
    'link_already': TextDef(HTML, 'Этот Telegram уже привязан к тому же аккаунту',
                            'ℹ️ Цей Telegram уже прив\'язано до вашого акаунту.'),
    'link_taken': TextDef(
        HTML, 'Этот Telegram уже привязан к другому аккаунту',
        '❌ Цей Telegram уже прив\'язано до іншого акаунту. '
        'Спочатку відв\'яжіть його там, потім повторіть спробу.',
    ),
    'link_expired': TextDef(
        HTML, 'Ссылка привязки просрочена, использована или заменена новой',
        '❌ Посилання застаріло або вже використане. Запросіть нове в особистому кабінеті.',
    ),
    'link_invalid': TextDef(HTML, 'Ссылка привязки не распознана', '❌ Невалідне посилання. Спробуйте ще раз.'),
    'unlink_ok': TextDef(
        HTML, 'Ответ на /unlink: отвязано',
        '✅ Telegram відв\'язано від акаунту. Сповіщення в Telegram більше не надходитимуть.',
    ),
    'unlink_not_linked': TextDef(HTML, 'Ответ на /unlink: аккаунт не привязан',
                                 'ℹ️ Цей Telegram не прив\'язано до жодного акаунту.'),
    'cmd_start': TextDef(PLAIN, 'Описание /start в меню команд (до 256 символов)', 'Головне меню'),
    'cmd_help': TextDef(PLAIN, 'Описание /help в меню команд', 'Список команд'),
    'cmd_latest': TextDef(PLAIN, 'Описание /latest в меню команд', 'Останні оголошення'),
    'cmd_unlink': TextDef(PLAIN, 'Описание /unlink в меню команд', 'Відв\'язати акаунт'),
    'channel_listing': TextDef(
        HTML, 'Пост лота в канале',
        '🚗 <b>{title}</b>\n💵 {price} {currency}\n🔗 {url}',
        ('title', 'price', 'currency', 'url'),
    ),
    'channel_lot_source': TextDef(
        HTML, 'Рядок про джерело під постом лота', 'Джерело: {source}', ('source',)),
    'channel_local_listing': TextDef(
        HTML, 'Пост оголошення по Україні (C2C) в каналі: без телефону та імені продавця',
        '🚗 <b>{title}</b>, {year}\n🛣 {mileage} км\n💵 {price} {currency} ({price_type})\n📍 {city}\n🔗 {url}',
        ('title', 'year', 'mileage', 'price', 'currency', 'price_type', 'city', 'url'),
    ),
    'channel_express_prefix': TextDef(
        HTML, 'Плашка перед постом срочного выкупа', '⚡ <b>ТЕРМІНОВИЙ ВИКУП</b>\n'),
    'channel_digest_header': TextDef(
        HTML, 'Заголовок щоденної добірки лотів', '🔥 <b>Добірка дня: свіжі лоти</b>'),
    'channel_digest_item': TextDef(
        HTML, 'Один лот у щоденній добірці',
        '🚗 <b>{title}</b>\n💵 Ціна: {price} {currency}\n🧾 Під ключ орієнтовно: {total} USD\n🔗 {url}',
        ('title', 'price', 'currency', 'total', 'url'),
    ),
    'channel_digest_footer': TextDef(
        HTML, 'Примітка під щоденною добіркою',
        'Суми орієнтовні: залежать від курсу та ставок на дату оформлення.'),
    'btn_view_listing': TextDef(PLAIN, 'Кнопка под постом в канале', 'Переглянути оголошення'),
    'channel_sold_prefix': TextDef(
        HTML, 'Плашка над постом проданного лота или оголошення (5.2b)', '❌ <b>ПРОДАНО</b>\n'),
    'channel_removed': TextDef(
        HTML, 'Текст поста, который Telegram не дал удалить (старше 48 часов): карточки и кнопки нет',
        '❌ <b>Оголошення знято з публікації</b>'),
    'link_token_note': TextDef(
        PLAIN, 'Пояснение к ссылке привязки (ответ API, показывается на сайте)',
        'Перейдіть за посиланням у Telegram для прив\'язки акаунту. Діє {minutes} хвилин.',
        ('minutes',),
    ),
    # Напоминания о сроке объявления (Q9). Рассылку делает 4.3, здесь только тексты.
    'listing_expiring': TextDef(
        HTML, 'Напоминание: объявление скоро снимется',
        '⏳ Оголошення «{title}» буде знято з публікації через {days} дн. '
        'Продовжити безкоштовно: {renew_url}',
        ('title', 'days', 'renew_url'),
    ),
    'listing_expires_today': TextDef(
        HTML, 'Напоминание: объявление снимается сегодня',
        '⏳ Сьогодні закінчується строк оголошення «{title}». Продовжити безкоштовно: {renew_url}',
        ('title', 'renew_url'),
    ),
    'listing_expired': TextDef(
        HTML, 'Уведомление: объявление снято по сроку',
        'Оголошення «{title}» знято з публікації. Продовжити безкоштовно: {renew_url}',
        ('title', 'renew_url'),
    ),
    # Partner ads in the bot: the form (`ad_*`), own ads (`my_*`), buttons (`btn_ad_*`).
    'cmd_sell': TextDef(
        PLAIN, 'Описание /sell в меню команд',
        'Додати авто на продаж',
    ),
    'cmd_myads': TextDef(
        PLAIN, 'Описание /myads в меню команд',
        'Мої оголошення',
    ),
    'help_ads': TextDef(
        HTML, 'Дополнение к /help, пока раздел объявлений открыт',
        '/sell — додати авто на продаж\n/myads — мої оголошення',
    ),
    'cmd_searches': TextDef(
        PLAIN, 'Описание /searches в меню команд',
        'Збережені пошуки',
    ),
    'help_searches': TextDef(
        HTML, 'Дополнение к /help, пока есть каталоги с подписками',
        '/searches — збережені пошуки: пауза та видалення',
    ),
    'ss_closed': TextDef(
        HTML, 'Подписки: все каталоги выключены',
        'Збережені пошуки зараз недоступні.',
    ),
    'ss_need_link': TextDef(
        HTML, 'Подписки: аккаунт не привязан или недоступен',
        "ℹ️ Щоб керувати збереженими пошуками, прив'яжіть Telegram в особистому кабінеті на сайті, розділ «Telegram».",
    ),
    'ss_empty': TextDef(
        HTML, 'Подписки: список пуст',
        'У вас немає збережених пошуків. Зберегти пошук можна в каталозі на сайті.',
    ),
    'ss_list': TextDef(
        HTML, 'Подписки: список',
        '<b>Ваші збережені пошуки</b>\nОберіть пошук, щоб призупинити або видалити його.',
    ),
    'ss_card': TextDef(
        HTML, 'Подписки: карточка',
        '🔔 <b>{name}</b>\nСповіщення ввімкнені.',
        ('name',),
    ),
    'ss_card_paused': TextDef(
        HTML, 'Подписки: карточка на паузе',
        '⏸ <b>{name}</b>\nСповіщення призупинені.',
        ('name',),
    ),
    'ss_delete_ask': TextDef(
        HTML, 'Подписки: подтверждение удаления',
        'Видалити пошук «{name}»? Сповіщення за ним більше не надходитимуть.',
        ('name',),
    ),
    'ss_deleted': TextDef(
        HTML, 'Подписки: удалено',
        'Пошук видалено.',
    ),
    'ss_not_found': TextDef(
        HTML, 'Подписки: удалён или чужой',
        'Пошук не знайдено.',
    ),
    'btn_ss_pause': TextDef(
        PLAIN, 'Кнопка: пауза',
        'Призупинити',
    ),
    'btn_ss_resume': TextDef(
        PLAIN, 'Кнопка: возобновить',
        'Відновити',
    ),
    'btn_ss_delete': TextDef(
        PLAIN, 'Кнопка: удалить',
        'Видалити',
    ),
    'btn_ss_delete_yes': TextDef(
        PLAIN, 'Кнопка: подтвердить удаление',
        'Так, видалити',
    ),
    'ss_alert': TextDef(
        PLAIN, 'Оповещение о новых авто: заголовок',
        '🔔 Нові авто за пошуком «{name}»: {count}',
        ('name', 'count'),
    ),
    'ss_alert_item': TextDef(
        PLAIN, 'Оповещение о новых авто: строка объявления',
        '🚗 {title}, {year}\n'
        '💵 {price} {currency} · {mileage} км · {city}',
        ('title', 'year', 'price', 'currency', 'mileage', 'city'),
    ),
    'ss_alert_rest': TextDef(
        PLAIN, 'Оповещение о новых авто: сколько ещё',
        'І ще {count} — на сайті.',
        ('count',),
    ),
    'btn_ss_all': TextDef(
        PLAIN, 'Кнопка: все найденные авто',
        'Усі знайдені',
    ),
    'btn_ss_list': TextDef(
        PLAIN, 'Кнопка: к списку',
        'До списку',
    ),
    'ad_need_link': TextDef(
        HTML, 'Объявления: аккаунт не привязан или недоступен',
        "ℹ️ Щоб працювати з оголошеннями, прив'яжіть Telegram в особистому кабінеті на сайті, розділ «Telegram».",
    ),
    'ad_closed': TextDef(
        HTML, 'Объявления: раздел выключен',
        'Розділ оголошень зараз закритий.',
    ),
    'ad_intro': TextDef(
        HTML, 'Начало формы: перед первым вопросом',
        'Заповнимо оголошення крок за кроком. Можна зупинитися й продовжити пізніше: чернетка чекатиме {days} дн.',
        ('days',),
    ),
    'ad_has_draft': TextDef(
        HTML, 'Есть незаконченное объявление',
        'У вас є незавершене оголошення. Продовжити його чи почати заново?',
    ),
    'ad_no_draft': TextDef(
        HTML, 'Незаконченного объявления нет (старая кнопка, черновик истёк)',
        'Незавершеного оголошення немає. Почніть нове.',
    ),
    'ad_progress': TextDef(
        HTML, 'Номер шага формы',
        '<i>Крок {step} з {total}</i>',
        ('step', 'total'),
    ),
    'ad_current': TextDef(
        HTML, 'Текущее значение под вопросом при исправлении',
        'Зараз: <b>{value}</b>',
        ('value',),
    ),
    'ad_ask_make': TextDef(
        HTML, 'Вопрос: марка',
        '<b>Марка.</b> Напишіть назву, наприклад Volkswagen або VW.',
    ),
    'ad_ask_model': TextDef(
        HTML, 'Вопрос: модель',
        '<b>Модель.</b> Напишіть назву або оберіть зі списку.',
    ),
    'ad_ask_number': TextDef(
        HTML, "Вопрос с ответом-числом (рік, пробіг, об'єм)",
        '<b>{label}.</b> Напишіть число.',
        ('label',),
    ),
    'ad_ask_engine': TextDef(
        HTML, "Вопрос: объём двигателя в литрах",
        '<b>Об’єм двигуна, л.</b> Напишіть число, наприклад 1,6.',
    ),
    'ad_ask_choice': TextDef(
        HTML, 'Вопрос с кнопками',
        '<b>{label}.</b> Оберіть варіант.',
        ('label',),
    ),
    'ad_ask_price': TextDef(
        HTML, 'Вопрос: цена',
        '<b>Ціна.</b> Напишіть лише число, валюту оберете далі.',
    ),
    'ad_ask_city': TextDef(
        HTML, 'Вопрос: населённый пункт',
        '<b>Населений пункт.</b> Напишіть назву, наприклад Львів.',
    ),
    'ad_ask_description': TextDef(
        HTML, 'Вопрос: описание',
        '<b>Опис.</b> Розкажіть про стан, комплектацію, що ремонтували. Без телефонів і посилань.',
    ),
    'ad_ask_vin': TextDef(
        HTML, 'Вопрос: VIN',
        '<b>VIN.</b> Напишіть 17 символів з техпаспорта. Для авто, пригнаного зі США, це обов’язково, з Європи чи Кореї — бажано.',
    ),
    'ad_ask_auction': TextDef(
        HTML, 'Вопрос: ссылка на лот аукциона (только для пригнанных авто)',
        '<b>Лот аукціону (необов’язково).</b> Надішліть посилання, якщо авто куплене на аукціоні: покупець побачить '
        'фото до ремонту й пошкодження.',
    ),
    'ad_ask_photos': TextDef(
        HTML, 'Вопрос: фото',
        '<b>Фото.</b> Надішліть від {min} до {max} фото. Перше стане головним. Коли додасте всі, натисніть «Готово».',
        ('min', 'max'),
    ),
    'ad_pick': TextDef(
        HTML, 'Поиск нашёл несколько вариантов',
        'Оберіть зі списку або напишіть точніше.',
    ),
    'ad_not_found': TextDef(
        HTML, 'Поиск ничего не нашёл',
        'За запитом «{query}» нічого не знайшли. Перевірте написання.',
        ('query',),
    ),
    'ad_use_buttons': TextDef(
        HTML, 'Прислан текст там, где нужен выбор кнопкой или фото',
        'Тут потрібно обрати кнопкою або надіслати фото.',
    ),
    'ad_photo_added': TextDef(
        HTML, 'Фото принято (одно сообщение на альбом)',
        'Фото отримано. Надішліть ще або натисніть «Готово».',
    ),
    'ad_photo_bad_type': TextDef(
        HTML, 'Файл не того типа',
        'Цей файл не підходить. Надішліть фото у форматі {formats}.',
        ('formats',),
    ),
    'ad_photo_too_big': TextDef(
        HTML, 'Файл больше лимита',
        'Файл завеликий: максимум {mb} МБ.',
        ('mb',),
    ),
    'ad_photo_later': TextDef(
        HTML, 'Фото прислано раньше шага «Фото»',
        'Фото додасте на останньому кроці. Зараз дайте відповідь на запитання вище.',
    ),
    'ad_preview': TextDef(
        HTML, 'Заголовок предпросмотра',
        '<b>Перевірте оголошення</b>',
    ),
    'ad_line': TextDef(
        HTML, 'Строка предпросмотра: поле и значение',
        '<b>{label}:</b> {value}',
        ('label', 'value'),
    ),
    'ad_need_consents': TextDef(
        HTML, 'Отправка без двух отметок',
        'Поставте обидві позначки нижче, щоб надіслати оголошення.',
    ),
    'ad_what_change': TextDef(
        HTML, 'Выбор поля для исправления',
        'Що змінити?',
    ),
    'ad_cancel_ask': TextDef(
        HTML, 'Подтверждение отмены',
        'Видалити незавершене оголошення? Дані та фото зникнуть.',
    ),
    'ad_cancelled': TextDef(
        HTML, 'Черновик удалён',
        'Чернетку видалено.',
    ),
    'ad_sending': TextDef(
        HTML, 'Объявление отправляется',
        '⏳ Надсилаємо оголошення. Напишемо, щойно буде готово.',
    ),
    'ad_sent': TextDef(
        PLAIN, 'Объявление отправлено (без разметки)',
        '✅ Оголошення «{title}» надіслано на перевірку. Повідомимо, коли його опублікують.',
        ('title',),
    ),
    'ad_send_failed': TextDef(
        PLAIN, 'Объявление не принято сайтом (без разметки)',
        '❌ Оголошення не надіслано. {reason}\n\nДані збережено: натисніть /sell, щоб продовжити.',
        ('reason',),
    ),
    'ad_send_retry': TextDef(
        PLAIN, 'Причина: сбой загрузки, черновик цел',
        'Сталася технічна помилка. Спробуйте ще раз за кілька хвилин.',
    ),
    'my_list': TextDef(
        HTML, 'Заголовок списка своих объявлений',
        '<b>Ваші оголошення: {count}</b>',
        ('count',),
    ),
    'my_empty': TextDef(
        HTML, 'Своих объявлений нет',
        'У вас ще немає оголошень.',
    ),
    'my_card': TextDef(
        HTML, 'Карточка своего объявления',
        '<b>{title}</b>\n{price} {currency}\nСтатус: {status}',
        ('title', 'price', 'currency', 'status'),
    ),
    'my_reason': TextDef(
        HTML, 'Причина отказа или блокировки в карточке',
        'Причина: {reason}',
        ('reason',),
    ),
    'my_not_found': TextDef(
        HTML, 'Объявление удалено или чужое',
        'Оголошення не знайдено.',
    ),
    'my_ask_price': TextDef(
        HTML, 'Новая цена',
        'Напишіть нову ціну в {currency}, лише число. Зараз: <b>{price}</b>',
        ('currency', 'price'),
    ),
    'my_ask_description': TextDef(
        HTML, 'Новое описание',
        'Надішліть новий опис одним повідомленням. Він замінить попередній.',
    ),
    'my_moderation': TextDef(
        HTML, 'Предупреждение: правка вернёт на модерацию',
        'Після зміни оголошення знову піде на перевірку й тимчасово зникне з каталогу.',
    ),
    'my_moderation_price': TextDef(
        HTML, 'Предупреждение: небольшое изменение цены публикуется сразу',
        'Невелика зміна ціни з’явиться в каталозі одразу. Після значної оголошення піде на перевірку.',
    ),
    'my_saved': TextDef(
        HTML, 'Изменение сохранено',
        '✅ Збережено.',
    ),
    'my_sold_ask': TextDef(
        HTML, 'Опрос при отметке «продано»',
        'Де продали «{title}»? Після цього оголошення не можна буде змінити.',
        ('title',),
    ),
    'my_delete_ask': TextDef(
        HTML, 'Подтверждение удаления',
        'Видалити «{title}»? Оголошення зникне з сайту, повернути його не можна.',
        ('title',),
    ),
    'my_deleted': TextDef(
        HTML, 'Объявление удалено',
        'Оголошення видалено.',
    ),
    'btn_yes': TextDef(
        PLAIN, 'Кнопка «Так»',
        'Так',
    ),
    'btn_no': TextDef(
        PLAIN, 'Кнопка «Ні»',
        'Ні',
    ),
    'btn_ad_new': TextDef(
        PLAIN, 'Кнопка: новое объявление',
        'Додати авто',
    ),
    'btn_ad_mine': TextDef(
        PLAIN, 'Кнопка: свои объявления',
        'Мої оголошення',
    ),
    'btn_ad_resume': TextDef(
        PLAIN, 'Кнопка: продолжить черновик',
        'Продовжити',
    ),
    'btn_ad_restart': TextDef(
        PLAIN, 'Кнопка: начать заново',
        'Почати заново',
    ),
    'btn_ad_back': TextDef(
        PLAIN, 'Кнопка: назад',
        '← Назад',
    ),
    'btn_ad_skip': TextDef(
        PLAIN, 'Кнопка: пропустить вопрос',
        'Пропустити',
    ),
    'btn_ad_cancel': TextDef(
        PLAIN, 'Кнопка: отменить',
        'Скасувати',
    ),
    'btn_ad_drop': TextDef(
        PLAIN, 'Кнопка: подтвердить удаление черновика',
        'Так, видалити чернетку',
    ),
    'btn_ad_review': TextDef(
        PLAIN, 'Кнопка: к предпросмотру',
        'До перегляду',
    ),
    'btn_ad_photos_done': TextDef(
        PLAIN, 'Кнопка: фото добавлены',
        'Готово',
    ),
    'btn_ad_photo_undo': TextDef(
        PLAIN, 'Кнопка: убрать последнее фото',
        'Прибрати останнє фото',
    ),
    'btn_ad_photos_clear': TextDef(
        PLAIN, 'Кнопка: убрать все фото',
        'Прибрати всі фото',
    ),
    'btn_ad_change': TextDef(
        PLAIN, 'Кнопка: исправить данные',
        'Змінити дані',
    ),
    'btn_ad_send': TextDef(
        PLAIN, 'Кнопка: отправить на модерацию',
        'Надіслати на перевірку',
    ),
    'btn_ad_agree_rules': TextDef(
        PLAIN, 'Отметка: согласие с правилами',
        'Погоджуюсь із правилами розміщення',
    ),
    'btn_ad_agree_legal': TextDef(
        PLAIN, 'Отметка: юридическое подтверждение (не больше 60 символов)',
        'Авто не в розшуку, не в заставі, документи є',
    ),
    'btn_ad_rules': TextDef(
        PLAIN, 'Кнопка-ссылка на правила',
        'Правила розміщення',
    ),
    'btn_ad_open': TextDef(
        PLAIN, 'Кнопка-ссылка: объявление на сайте',
        'Відкрити на сайті',
    ),
    'btn_ad_cabinet': TextDef(
        PLAIN, 'Кнопка-ссылка: кабинет',
        'Кабінет на сайті',
    ),
    'btn_ad_price': TextDef(
        PLAIN, 'Кнопка: изменить цену',
        'Змінити ціну',
    ),
    'btn_ad_description': TextDef(
        PLAIN, 'Кнопка: изменить описание',
        'Змінити опис',
    ),
    'btn_ad_hide': TextDef(
        PLAIN, 'Кнопка: скрыть',
        'Приховати',
    ),
    'btn_ad_show': TextDef(
        PLAIN, 'Кнопка: вернуть в каталог',
        'Показати знову',
    ),
    'btn_ad_sold': TextDef(
        PLAIN, 'Кнопка: продано',
        'Позначити проданим',
    ),
    'btn_ad_sold_skip': TextDef(
        PLAIN, 'Кнопка: продано, без ответа на опрос',
        'Продано, не вказувати де',
    ),
    'btn_ad_delete': TextDef(
        PLAIN, 'Кнопка: удалить',
        'Видалити',
    ),
    'btn_ad_delete_yes': TextDef(
        PLAIN, 'Кнопка: подтвердить удаление',
        'Так, видалити',
    ),
    'btn_ad_list': TextDef(
        PLAIN, 'Кнопка: к списку',
        'До списку',
    ),
    'btn_ad_newer': TextDef(
        PLAIN, 'Кнопка: страница новее',
        '← Новіші',
    ),
    'btn_ad_older': TextDef(
        PLAIN, 'Кнопка: страница старше',
        'Старіші →',
    ),
    # `/prigon` (9.42): an import request left in the bot.
    'bot_description': TextDef(
        PLAIN, 'Текст в пустом чате над кнопкой «Почати»/Start (до 512 символов)',
        '🚗 AUTOforYOU — пригін авто та оголошення.\n'
        '\n'
        '• розрахунок і заявка на пригін\n'
        '• пошук авто та сповіщення про нові\n'
        '• заявки для майстрів\n'
        '\n'
        'Натисніть кнопку нижче, щоб почати 👇',
    ),
    'bot_about': TextDef(
        PLAIN, 'Профиль бота и карточка при пересылке ссылки (до 120 символов)',
        'Пригін авто, пошук авто та сповіщення з сайту AUTOforYOU',
    ),
    'welcome': TextDef(
        HTML, 'Первое сообщение после «Почати»: под ним постоянная кнопка меню',
        'Вітаємо! 👋 Кнопка «🏠 Меню» завжди внизу екрана: вона поверне вас на початок з будь-якого місця.',
    ),
    'cmd_find': TextDef(
        PLAIN, 'Описание /find в меню команд',
        'Знайти авто в оголошеннях',
    ),
    'cmd_master': TextDef(
        PLAIN, 'Описание /master в меню команд',
        'Меню майстра: заявки клієнтів',
    ),
    'help_find': TextDef(
        HTML, 'Дополнение к /help, пока раздел объявлений открыт',
        '/find — знайти авто: напишіть марку, рік або ціну',
    ),
    'help_master': TextDef(
        HTML, 'Дополнение к /help, пока раздел мастеров открыт',
        '/master — меню майстра: заявки та стрічка',
    ),
    'btn_menu': TextDef(
        PLAIN, 'Кнопка: главное меню',
        '🏠 Меню',
    ),
    'btn_menu_prigon': TextDef(
        PLAIN, 'Меню: заявка на пригон',
        '🚢 Пригнати авто',
    ),
    'btn_menu_find': TextDef(
        PLAIN, 'Меню: поиск авто',
        '🔍 Знайти авто',
    ),
    'btn_menu_fresh': TextDef(
        PLAIN, 'Меню: свежие авто',
        '🆕 Свіжі авто',
    ),
    'btn_menu_sell': TextDef(
        PLAIN, 'Меню: подать объявление',
        '➕ Продати авто',
    ),
    'btn_menu_searches': TextDef(
        PLAIN, 'Меню: сохранённые поиски',
        '🔔 Мої пошуки',
    ),
    'btn_menu_requests': TextDef(
        PLAIN, 'Меню: заявки пользователя',
        '📋 Мої заявки',
    ),
    'btn_menu_account': TextDef(
        PLAIN, 'Меню: аккаунт',
        '👤 Акаунт',
    ),
    'btn_menu_contacts': TextDef(
        PLAIN, 'Меню: контакты и связь с брокером',
        "💬 Зв'язок",
    ),
    'btn_menu_channel': TextDef(
        PLAIN, 'Кнопка-ссылка: канал с объявлениями',
        '📣 Канал з оголошеннями',
    ),
    'btn_menu_link': TextDef(
        PLAIN, 'Кнопка-ссылка: привязать аккаунт',
        "🔗 Прив'язати акаунт",
    ),
    'btn_menu_master': TextDef(
        PLAIN, 'Меню: перейти в меню мастера',
        '🔧 Меню майстра',
    ),
    'btn_menu_common': TextDef(
        PLAIN, 'Меню мастера: перейти в общее меню',
        '🚗 Меню покупця',
    ),
    'btn_menu_broker': TextDef(
        PLAIN, 'Кнопка-ссылка брокера; после текста - число новых заявок',
        'Нові заявки на пригін',
    ),
    'btn_menu_requests_site': TextDef(
        PLAIN, 'Кнопка-ссылка: заявки на пригон на сайте',
        'Заявки на пригін на сайті',
    ),
    'btn_menu_jobs_site': TextDef(
        PLAIN, 'Кнопка-ссылка: заявки мастерам на сайте',
        'Заявки майстрам на сайті',
    ),
    'btn_menu_phone': TextDef(
        PLAIN, 'Аккаунт: подтвердить телефон',
        '📱 Підтвердити телефон',
    ),
    'btn_menu_messages': TextDef(
        PLAIN, 'Кнопка-ссылка: сообщения на сайте',
        'Повідомлення',
    ),
    'btn_menu_notices': TextDef(
        PLAIN, 'Кнопка-ссылка: уведомления на сайте',
        'Сповіщення',
    ),
    'btn_menu_unlink': TextDef(
        PLAIN, 'Аккаунт: отвязать Telegram',
        "Відв'язати Telegram",
    ),
    'btn_menu_unlink_yes': TextDef(
        PLAIN, 'Подтвердить отвязку',
        "Так, відв'язати",
    ),
    'btn_menu_contacts_site': TextDef(
        PLAIN, 'Кнопка-ссылка: страница контактов',
        'Контакти на сайті',
    ),
    'menu_guest': TextDef(
        HTML, 'Меню: Telegram не привязан',
        "ℹ️ Прив'яжіть акаунт на сайті, щоб бачити тут свої оголошення, заявки та сповіщення.",
    ),
    'menu_need_link': TextDef(
        HTML, 'Раздел доступен только привязанному аккаунту',
        "ℹ️ Щоб відкрити цей розділ, прив'яжіть Telegram в особистому кабінеті на сайті, "
        'розділ «Telegram».',
    ),
    'menu_requests': TextDef(
        HTML, 'Заголовок списка своих заявок',
        '<b>Ваші останні заявки</b>',
    ),
    'menu_request': TextDef(
        HTML, 'Строка заявки',
        '• {name} — {status}, {date}',
        ('name', 'status', 'date'),
    ),
    'menu_requests_empty': TextDef(
        HTML, 'Заявок нет',
        'Заявок ще немає. Напишіть, яке авто шукаєте, і менеджер розрахує вартість пригону.',
    ),
    'menu_account': TextDef(
        HTML, 'Экран аккаунта',
        '<b>Ваш акаунт</b>\n'
        '📱 Телефон: {phone}\n'
        '💬 Непрочитаних повідомлень: {unread}',
        ('phone', 'unread'),
    ),
    'menu_phone_yes': TextDef(
        PLAIN, 'Телефон подтверждён (для экрана аккаунта)',
        'підтверджено',
    ),
    'menu_phone_no': TextDef(
        PLAIN, 'Телефон не подтверждён (для экрана аккаунта)',
        'не підтверджено',
    ),
    'menu_unlink_ask': TextDef(
        HTML, 'Подтверждение отвязки',
        "Відв'язати Telegram від акаунту? Сповіщення сюди більше не надходитимуть, а телефон "
        'доведеться підтвердити знову.',
    ),
    'menu_contacts': TextDef(
        HTML, 'Экран связи',
        "<b>Зв'язок з нами</b>\n"
        'Щоб брокер підібрав авто й розрахував пригін, залиште заявку: менеджер зателефонує.',
    ),
    'menu_contact': TextDef(
        HTML, 'Строка контакта',
        '{label}: {value}',
        ('label', 'value'),
    ),
    'menu_unknown': TextDef(
        HTML, 'Ответ на непонятное сообщение или команду',
        'Не зрозумів вас. Оберіть дію в меню.',
    ),
    'menu_need_text': TextDef(
        HTML, 'Прислали не текст, когда ждём ответ',
        'Тут потрібна відповідь текстом або кнопкою вище.',
    ),
    'menu_stale': TextDef(
        PLAIN, 'Кнопка из старого сообщения (всплывающее окно, до 200 символов)',
        'Ця кнопка вже не діє. Відкрийте меню: /start',
    ),
    'menu_slow': TextDef(
        HTML, 'Слишком много поисков подряд',
        'Забагато запитів. Спробуйте за хвилину.',
    ),
    'btn_page_back': TextDef(
        PLAIN, 'Кнопка: предыдущая страница',
        '← Назад',
    ),
    'btn_page_next': TextDef(
        PLAIN, 'Кнопка: следующая страница',
        'Далі →',
    ),
    'btn_notice_open': TextDef(
        PLAIN, 'Кнопка-ссылка под уведомлением',
        'Відкрити на сайті',
    ),
    'search_ask': TextDef(
        HTML, 'Поиск авто: просьба написать запрос',
        '🔍 Напишіть, що шукаєте. Наприклад:\n'
        '• <i>BMW X5</i>\n'
        '• <i>Skoda Octavia від 2016 до 15000 $</i>\n'
        '• <i>Toyota до 600000 грн</i>',
    ),
    'search_found': TextDef(
        HTML, 'Поиск авто: заголовок результатов',
        '<b>Знайдено: {count}</b>. Щоб змінити пошук, напишіть новий запит.',
        ('count',),
    ),
    'search_item': TextDef(
        HTML, 'Поиск авто: строка объявления',
        '🚗 <b>{title}</b>, {year}\n'
        '💵 {price} {currency} · {mileage} км · {city}',
        ('title', 'year', 'price', 'currency', 'mileage', 'city'),
    ),
    'search_none': TextDef(
        HTML, 'Поиск авто: ничего не найдено',
        'За запитом «{query}» нічого не знайдено. Спробуйте коротше: лише марку й модель.',
        ('query',),
    ),
    'search_saved': TextDef(
        HTML, 'Поиск авто: запрос сохранён',
        '🔔 Пошук «{name}» збережено. Напишемо протягом {minutes} хв після появи нового авто, '
        'але не частіше ніж {limit} рази на добу.',
        ('name', 'minutes', 'limit'),
    ),
    'btn_search_save': TextDef(
        PLAIN, 'Кнопка: сохранить поиск',
        '🔔 Стежити за новими',
    ),
    'my_until': TextDef(
        HTML, 'Карточка своего объявления: срок',
        'Діє до {date}',
        ('date',),
    ),
    'my_renewed': TextDef(
        HTML, 'Объявление продлено',
        '✅ Оголошення продовжено.',
    ),
    'btn_ad_renew': TextDef(
        PLAIN, 'Кнопка: продлить объявление',
        'Продовжити',
    ),
    'btn_ad_edit': TextDef(
        PLAIN, 'Кнопка-ссылка: правка на сайте',
        'Змінити фото та дані',
    ),
    'ms_home': TextDef(
        HTML, 'Меню мастера',
        '🔧 <b>Меню майстра</b>\n'
        'Профіль: {status}',
        ('status',),
    ),
    'ms_closed': TextDef(
        PLAIN, 'Раздел мастеров выключен (всплывающее окно)',
        'Розділ майстрів зараз закритий.',
    ),
    'ms_no_profile': TextDef(
        HTML, 'Меню мастера: профиля нет или он заблокирован',
        'Меню майстра доступне з профілем майстра. Створити або перевірити профіль можна на '
        'сайті.',
    ),
    'ms_not_found': TextDef(
        HTML, 'Заявка не найдена',
        'Заявку не знайдено: можливо, її вже закрито.',
    ),
    'ms_list': TextDef(
        HTML, 'Список входящих заявок',
        '<b>Заявки клієнтів: {count}</b>',
        ('count',),
    ),
    'ms_list_empty': TextDef(
        HTML, 'Входящих заявок нет',
        'Заявок від клієнтів ще немає.',
    ),
    'ms_card': TextDef(
        HTML, 'Карточка входящей заявки',
        '<b>{service}</b>\n'
        'Статус: {status}',
        ('service', 'status'),
    ),
    'ms_phone': TextDef(
        PLAIN, 'Телефон клиента (всплывающее окно)',
        'Телефон клієнта: {phone}',
        ('phone',),
    ),
    'ms_phone_none': TextDef(
        PLAIN, 'Телефон клиента больше недоступен (всплывающее окно)',
        'Телефон цієї заявки недоступний.',
    ),
    'ms_decline_ask': TextDef(
        HTML, 'Подтверждение отказа',
        'Відхилити заявку? Клієнт отримає сповіщення, повернути її не можна.',
    ),
    'ms_feed_closed': TextDef(
        HTML, 'Лента недоступна',
        'Стрічка заявок доступна майстрам з опублікованим профілем.',
    ),
    'ms_feed_empty': TextDef(
        HTML, 'Лента пуста',
        'Нових заявок у вашому місті немає.',
    ),
    'ms_feed_card': TextDef(
        HTML, 'Заявка из ленты',
        '<b>{service}</b> · {city}\n'
        'Заявка {number} з {total} · до {until} · відгуків: {offers}',
        ('service', 'city', 'number', 'total', 'until', 'offers'),
    ),
    'ms_own_offer': TextDef(
        HTML, 'Свой отклик на заявку',
        '✅ Ваш відгук: {price} грн, {status}',
        ('price', 'status'),
    ),
    'ms_ask_price': TextDef(
        HTML, 'Отклик: вопрос о цене',
        'Яка ціна роботи в гривнях? Напишіть число.',
    ),
    'ms_ask_kind': TextDef(
        HTML, 'Отклик: вид цены',
        'Це точна ціна чи «від»?',
    ),
    'ms_ask_text': TextDef(
        HTML, 'Отклик: комментарий',
        'Напишіть клієнту кілька слів: що входить у ціну й коли зможете. Без телефонів і '
        'посилань.',
    ),
    'ms_offer_preview': TextDef(
        HTML, 'Отклик: предпросмотр',
        '<b>Ваш відгук</b>\n'
        '{kind}: {price} грн\n'
        '{text}',
        ('kind', 'price', 'text'),
    ),
    'ms_offer_sent': TextDef(
        HTML, 'Отклик отправлен',
        '✅ Відгук надіслано клієнту.',
    ),
    'btn_ms_requests': TextDef(
        PLAIN, 'Мастер: входящие заявки',
        '📥 Заявки',
    ),
    'btn_ms_feed': TextDef(
        PLAIN, 'Мастер: лента открытых заявок',
        '📰 Стрічка',
    ),
    'btn_ms_profile': TextDef(
        PLAIN, 'Кнопка-ссылка: профиль мастера',
        'Профіль на сайті',
    ),
    'btn_ms_calendar': TextDef(
        PLAIN, 'Кнопка-ссылка: календарь мастера',
        'Календар на сайті',
    ),
    'btn_ms_accept': TextDef(
        PLAIN, 'Мастер: принять заявку',
        '✅ Прийняти',
    ),
    'btn_ms_decline': TextDef(
        PLAIN, 'Мастер: отклонить заявку',
        'Відхилити',
    ),
    'btn_ms_decline_yes': TextDef(
        PLAIN, 'Мастер: подтвердить отказ',
        'Так, відхилити',
    ),
    'btn_ms_done': TextDef(
        PLAIN, 'Мастер: работа выполнена',
        '🏁 Виконано',
    ),
    'btn_ms_phone': TextDef(
        PLAIN, 'Мастер: показать телефон клиента',
        '📞 Телефон клієнта',
    ),
    'btn_ms_offer': TextDef(
        PLAIN, 'Мастер: откликнуться',
        'Відгукнутися',
    ),
    'btn_ms_send': TextDef(
        PLAIN, 'Мастер: отправить отклик',
        'Надіслати',
    ),
    'cmd_prigon': TextDef(
        PLAIN, 'Описание /prigon в меню команд',
        'Заявка на пригін авто',
    ),
    'prigon_ask': TextDef(
        HTML, '/prigon: просьба описать авто одним сообщением',
        '🚗 Напишіть одним повідомленням: яке авто шукаєте, який бюджет і коли воно потрібне.',
    ),
    'prigon_bad_text': TextDef(
        HTML, '/prigon: сообщение не принято',
        'Напишіть звичайним текстом, не більше 1000 символів.',
    ),
    'prigon_consents': TextDef(
        HTML, '/prigon: две согласия; второе (партнёру) бот дописывает сам с названием партнёра',
        'Щоб надіслати заявку, позначте обидві згоди нижче.\n\n1. Погоджуюсь на обробку персональних даних відповідно до політики конфіденційності.',
    ),
    'prigon_use_buttons': TextDef(
        HTML, '/prigon: текст вместо отметок',
        'Текст заявки вже маємо. Позначте згоди й поділіться контактом. Щоб почати заново, надішліть /prigon.',
    ),
    'prigon_need_consents': TextDef(
        HTML, '/prigon: контакт без обеих отметок или отметка снята',
        'Без обох згод заявку не надіслати.',
    ),
    'prigon_contact': TextDef(
        HTML, '/prigon: просьба поделиться контактом',
        '📱 Натисніть «Поділитися контактом» нижче, щоб менеджер міг з вами зв’язатися.',
    ),
    'prigon_partner_changed': TextDef(
        HTML, '/prigon: партнёр сменился, согласия нужно дать снова',
        'Партнер, якому передаються заявки, змінився. Перевірте й позначте згоди ще раз.',
    ),
    'prigon_done': TextDef(
        HTML, '/prigon: заявка создана',
        '✅ Заявку <b>{public_id}</b> прийнято. Менеджер зв’яжеться з вами.',
        ('public_id',),
    ),
    'prigon_unavailable': TextDef(
        HTML, '/prigon: заявки не принимаются (партнёр не задан)',
        'Заявки тимчасово не приймаються. Спробуйте пізніше.',
    ),
    'prigon_limit': TextDef(
        HTML, '/prigon: достигнут суточный лимит заявок',
        'Ви вже надіслали максимальну кількість заявок за сьогодні. Спробуйте завтра.',
    ),
    'prigon_bad_phone': TextDef(
        HTML, '/prigon: код страны номера не из списка (core/phones.py)',
        'Заявку не створено: номери з таким кодом країни не приймаємо. Залиште заявку на сайті з іншим номером.',
    ),
    'prigon_failed': TextDef(
        HTML, '/prigon: заявка не прошла проверку',
        'Заявку не вдалося створити. Спробуйте ще раз: /prigon',
    ),
    'prigon_expired': TextDef(
        PLAIN, '/prigon: нажата кнопка старой заявки (всплывающее окно)',
        'Ця заявка вже неактуальна. Надішліть /prigon.',
    ),
    'btn_prigon_data': TextDef(
        PLAIN, '/prigon: кнопка согласия на обработку',
        'Обробка персональних даних',
    ),
    'btn_prigon_partner': TextDef(
        PLAIN, '/prigon: кнопка согласия на передачу',
        'Передача контактів партнеру',
    ),
    'btn_prigon_privacy': TextDef(
        PLAIN, '/prigon: ссылка на политику',
        'Політика конфіденційності',
    ),
}


# ─── Валидация ───────────────────────────────────────────────────────────────

_HREF_RE = re.compile(r'^https://[^\s{}"<>]+$')
_LANG_RE = re.compile(r'^language-[A-Za-z0-9_+-]{1,32}$')
_ENTITIES = ('lt', 'gt', 'amp', 'quot')


class _TagChecker(HTMLParser):
    """Проверка Telegram-HTML: теги из белого списка, парные, без голых `<`, `>`, `&`.

    Атрибуты: у `a` только `href` с литеральным https-адресом (без плейсхолдеров: адрес из данных
    пользователя - фишинг), у `pre`/`code` только `class="language-..."`. Комментарии, DOCTYPE,
    PI, CDATA и неподдерживаемые сущности запрещены.
    """

    def __init__(self):
        super().__init__(convert_charrefs=False)  # иначе `&amp;` и голый `&` неразличимы
        self.stack: list[str] = []
        self.errors: list[str] = []

    def _check_attrs(self, tag, attrs):
        for name, value in attrs:
            if tag == 'a' and name == 'href':
                if not value or not _HREF_RE.match(value):
                    self.errors.append('ссылка <a href> должна быть литеральным адресом https:// '
                                       '(без плейсхолдеров, javascript: и tg://)')
            elif tag in ('pre', 'code') and name == 'class':
                if not value or not _LANG_RE.match(value):
                    self.errors.append(f'у <{tag}> допустим только class="language-..."')
            else:
                self.errors.append(f'атрибут {name} у тега <{tag}> не разрешён')

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            self.errors.append(f'тег <{tag}> не разрешён (разрешены: {", ".join(ALLOWED_TAGS)})')
            return
        if tag == 'a' and 'a' in self.stack:
            self.errors.append('тег <a> нельзя вкладывать в <a>')
        self._check_attrs(tag, attrs)
        self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.errors.append(f'самозакрывающийся тег <{tag}/> не поддерживается')

    def handle_endtag(self, tag):
        if tag not in ALLOWED_TAGS:
            self.errors.append(f'тег </{tag}> не разрешён')
        elif not self.stack or self.stack[-1] != tag:
            self.errors.append(f'тег </{tag}> не имеет пары или закрыт не по порядку')
        else:
            self.stack.pop()

    def handle_data(self, data):
        if '<' in data or '>' in data or '&' in data:
            self.errors.append('символы <, > и & вне тегов нужно писать как &lt; &gt; &amp;')

    def handle_entityref(self, name):
        if name not in _ENTITIES:
            self.errors.append(f'сущность &{name}; не поддерживается (только &lt; &gt; &amp; &quot;)')

    def handle_charref(self, name):
        try:
            code = int(name[1:], 16) if name[:1] in ('x', 'X') else int(name)
        except ValueError:
            code = 0
        if code == 0 or 0xD800 <= code <= 0xDFFF or code > 0x10FFFF:
            self.errors.append(f'числовая сущность &#{name}; недопустима')

    def handle_comment(self, data):
        self.errors.append('HTML-комментарии не поддерживаются')

    def handle_decl(self, decl):
        self.errors.append('объявления <!...> не поддерживаются')

    def handle_pi(self, data):
        self.errors.append('инструкции <?...> не поддерживаются')

    def unknown_decl(self, data):
        self.errors.append('блоки <![...]> не поддерживаются')


def validate_text(key: str, text: str) -> list[str]:
    """Список понятных ошибок; пустой - текст допустим."""
    definition = REGISTRY.get(key)
    if definition is None:
        return [f'неизвестный ключ «{key}»']
    errors: list[str] = []

    try:
        parsed = list(string.Formatter().parse(text))
    except ValueError as exc:
        return [f'ошибка в фигурных скобках: {exc}. Литеральную скобку пишите как {{{{ или }}}}']
    for _literal, field, spec, conversion in parsed:
        if field is None:
            continue
        if field not in definition.placeholders:
            allowed = ', '.join('{%s}' % p for p in definition.placeholders) or 'нет'
            errors.append(f'плейсхолдер {{{field}}} не допускается (допустимые: {allowed})')
        elif spec or conversion:
            errors.append(f'в плейсхолдере {{{field}}} нельзя указывать формат или преобразование')

    if key.startswith('cmd_') and not 3 <= len(text) <= 256:
        errors.append('описание команды в меню Telegram: от 3 до 256 символов')
    if key.startswith('btn_') and len(text) > 64:
        errors.append('текст кнопки Telegram: не больше 64 символов')

    limit = BOT_PROFILE_LIMITS.get(key)
    if limit and len(text) > limit:
        errors.append(f'профиль бота в Telegram: не больше {limit} символов')

    if definition.kind == PLAIN:
        if '<' in text or '>' in text:
            errors.append('в этом тексте HTML-теги не поддерживаются: уберите < и >')
    else:
        checker = _TagChecker()
        checker.feed(text)
        checker.close()
        errors.extend(checker.errors)
        if checker.stack:
            errors.append('не закрыт тег: ' + ', '.join(f'<{t}>' for t in checker.stack))
    return list(dict.fromkeys(errors))


# ─── Получение текста ────────────────────────────────────────────────────────

def _stored(key: str) -> str | None:
    """Текст из кэша или БД; None, если в БД ключа нет (отсутствие не кэшируем)."""
    cache_key = CACHE_PREFIX + key
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    from telegram_bot.models import BotText

    text = BotText.objects.filter(key=key).values_list('text', flat=True).first()
    if text is not None:
        cache.set(cache_key, text, CACHE_TTL)
    return text


def invalidate(key: str) -> None:
    cache.delete(CACHE_PREFIX + key)


def _render(template: str, definition: TextDef, ctx: dict) -> str:
    from telegram_bot.formatting import esc

    values = {k: (esc(v) if definition.kind == HTML else str(v)) for k, v in ctx.items()}
    return string.Formatter().vformat(template, (), values)


def get_text(key: str, **ctx) -> str:
    """Готовый текст по ключу. Значения `ctx` экранируются для html-текстов.

    Нет ключа в БД или сохранённый текст не рендерится (старый шаблон, лишний плейсхолдер) ->
    дефолт из реестра и предупреждение в лог; бот не падает.
    """
    definition = REGISTRY[key]  # неизвестный ключ - ошибка программиста
    template = None
    try:
        template = _stored(key)
    except Exception as exc:  # noqa: BLE001 - недоступная БД/кэш не должны ронять бота
        logger.warning('bottext %s: хранилище недоступно (%s), используется дефолт', key, type(exc).__name__)
    if template is None:
        logger.warning('bottext %s: нет в БД, используется дефолт', key)
        template = definition.default
    try:
        return _render(template, definition, ctx)
    except (KeyError, IndexError, ValueError, AttributeError):
        logger.warning('bottext %s: текст из БД не подходит к плейсхолдерам, используется дефолт', key)
        return _render(definition.default, definition, ctx)


async def aget_text(key: str, **ctx) -> str:
    """Для async-хендлеров: чтение БД/кэша идёт в потоке."""
    from asgiref.sync import sync_to_async

    return await sync_to_async(get_text)(key, **ctx)
