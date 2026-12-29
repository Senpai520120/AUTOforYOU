"""Fallback notification texts (4.7, 06-C5).

Initial values of the NotificationTemplate templates (the data migration writes the same ones)
and a fallback text, used if the template in the admin is empty or contains an unknown placeholder.
No email or personal data (1.9).
Placeholders: {listing} - «Марка Модель Рік», {sender} - public name, {preview} - start of the
message, {rating} - review rating.
"""

DEFAULT_TEMPLATES = {
    'dealer_plan_ending': (
        'Пакет дилера закінчується {date}',
        'Після цього нові оголошення подаються в межах звичайного ліміту. Опубліковані залишаються до кінця строку.',
    ),
    'dealer_plan_ended': (
        'Пакет дилера закінчився',
        'Опубліковані оголошення залишаються до кінця строку. Нові подаються в межах звичайного ліміту.',
    ),
    'new_message': ('Нове повідомлення від {sender}', '{listing}: «{preview}»'),
    'deal_proposed': (
        'Пропозиція угоди',
        'Продавець {sender} пропонує підтвердити угоду за оголошенням {listing}.',
    ),
    'deal_confirmed': ('Угоду підтверджено', 'Покупець підтвердив угоду за оголошенням {listing}.'),
    'deal_cancelled': ('Угоду скасовано', 'Учасник скасував угоду за оголошенням {listing}.'),
    'review_received': ('Новий відгук', 'Покупець залишив відгук {rating}★ про вас.'),
    # 4.5a: to moderators; {who} - «Користувач #id (маска email)» or «Гість (хеш abcd1234…)», no phone numbers.
    'contact_anomaly': ('Масовий перегляд телефонів', '{who} переглянув телефони {count} оголошень за добу.'),
    # 4.5b (05-Q9): moderators get the queue/report notices; the owner gets the reason; the reporter gets no details.
    'moderation_pending': ('Нове оголошення на модерації', '{listing}: оголошення чекає перевірки в черзі модерації.'),
    'report_new': ('Нова скарга', 'Скарга на оголошення {listing} чекає розгляду.'),
    'autohide_deferred': (
        'Поріг скарг: потрібне рішення',
        '{listing}: багато скарг, але оголошення не приховано автоматично. Перегляньте скарги.',
    ),
    'listing_hidden': ('Оголошення приховано за скаргою', '«{listing}» приховано. Причина: {reason}'),
    'user_report_new': ('Нова скарга на користувача', 'Скарга на користувача чекає розгляду.'),
    'account_warning': (
        'Попередження від модератора',
        'Причина: {reason}. Перегляньте правила; якщо не згодні, напишіть нам зі сторінки «Контакти».',
    ),
    # {outcome} - REPORT_OUTCOMES: what was decided, nothing about the other side.
    'report_reviewed': ('Вашу скаргу розглянуто', '{outcome}'),
    # The client of an import request; {number} - AFY code, {status} - the status as the cabinet shows it.
    # 9.23: to the broker who set the time; the code of the request and nothing about the client.
    'lead_reminder': ('Зателефонуйте за заявкою {number}', 'Настав час дзвінка, який ви запланували.'),
    'lead_status': (
        'Заявка {number}: {status}',
        'Стан вашої заявки на пригон змінився. Усі заявки — у «Мої заявки на пригон».',
    ),
    # 4.3a (Q9): ad term; {listing} - «Марка Модель Рік», {days} - how many days are left. Renewal is free.
    'listing_expiring': (
        'Оголошення «{listing}» завершується через {days} дн.',
        'Продовжте безкоштовно в кабінеті одним кліком, щоб воно залишалось у каталозі.',
    ),
    'listing_expires_today': (
        'Оголошення «{listing}» сьогодні закінчується',
        'Продовжте безкоштовно в кабінеті, інакше воно буде знято з каталогу.',
    ),
    'listing_expires_tomorrow': (
        'Оголошення «{listing}» завтра зранку закінчується',
        'Продовжте безкоштовно в кабінеті, інакше воно буде знято з каталогу.',
    ),
    'listing_expired': (
        'Оголошення «{listing}» знято з каталогу',
        'Термін дії закінчився. У кабінеті натисніть «Відновити» - це безкоштовно.',
    ),
    # 9.63: directory of masters; {service} - speciality, {status} - new status, no names or phones.
    'service_request_new': ('Нова заявка від клієнта', 'Послуга: {service}.'),
    'service_request_status': ('Заявка: {status}', 'Послуга: {service}.'),
    'service_review_ask': (
        'Роботу виконано: залиште відгук', 'Послуга: {service}. Оцініть майстра в кабінеті.',
    ),
    'service_review_new': ('Новий відгук про вас', 'Оцінка {rating}★. Відповісти можна в кабінеті.'),
    'service_profile_status': ('Профіль майстра: {status}', '{reason}'),
    'service_moderation': ('Майстри: потрібна перевірка', '{service}'),
    # 9.70: feed of requests; no names, phones or texts of the request.
    'open_request_new': ('Нова заявка у стрічці', 'Послуга: {service}. Місто: {city}.'),
    'open_request_offer': ('Майстер відгукнувся на вашу заявку', 'Послуга: {service}.'),
    'open_request_closing': (
        'Ваша заявка скоро закриється', 'Послуга: {service}. Оберіть майстра або продовжіть заявку.',
    ),
    'open_request_no_offers': (
        'На заявку поки ніхто не відгукнувся', 'Послуга: {service}. Напишіть майстрам напряму з каталогу.',
    ),
    'open_request_chosen': ('Клієнт обрав вас', 'Послуга: {service}. Телефон клієнта — у кабінеті.'),
    'open_request_ended': ('Заявку у стрічці закрито', 'Послуга: {service}. Ваш відгук не обрано.'),
    # 9.74: booking calendar; {time} is Kyiv time.
    'booking_proposed': ('Клієнт пропонує час', 'На {time}. Підтвердіть або відхиліть запис.'),
    'booking_confirmed': ('Запис підтверджено', 'Майстер чекає вас {time}.'),
    'booking_declined': ('Запис відхилено', 'Майстер не зможе {time}. Оберіть інший час.'),
    'booking_cancelled': ('Запис скасовано', 'Клієнт скасував запис на {time}.'),
    # 9.20: a public price of a saved ad went down.
    'favorite_price_drop': ('Ціна в обраному знижена', '{listing}: {old_price} → {new_price} {currency}.'),
    'open_request_hidden': (
        'Модератор приховав вашу заявку', 'Послуга: {service}. Майстри її більше не бачать.',
    ),
}

PLACEHOLDERS_HELP = '{listing} - оголошення, {sender} - ім\'я відправника, {preview} - початок повідомлення, {rating} - оцінка, {who}/{count} - масовий перегляд телефонів, {days} - днів до кінця строку оголошення, {reason} - причина приховування або відмови, {service} - спеціальність майстра, {status} - статус, {city} - місто заявки, {number} - код заявки на пригон, {outcome} - рішення за скаргою, {time} - дата і час запису (Київ), {old_price}/{new_price}/{currency} - зміна ціни'
