"""9.66: the notice about an import lead, and the outcome of a complaint in words.

Texts edited in the admin are kept: only rows that still hold the previous default are rewritten.
"""
from django.db import migrations, models

OLD_REPORT = ('Вашу скаргу розглянуто', 'Дякуємо, що допомагаєте робити сервіс безпечнішим.')
NEW_REPORT = ('Вашу скаргу розглянуто', '{outcome}')
OLD_WARNING = ('Попередження від модератора', 'Причина: {reason}')
NEW_WARNING = (
    'Попередження від модератора',
    'Причина: {reason}. Перегляньте правила; якщо не згодні, напишіть нам зі сторінки «Контакти».',
)
LEAD_STATUS = (
    'Заявка {number}: {status}',
    'Стан вашої заявки на пригон змінився. Усі заявки — у «Мої заявки на пригон».',
)

CHOICES = [
    ('new_message', 'Нове повідомлення'), ('listing_approved', 'Оголошення опубліковано'),
    ('listing_rejected', 'Оголошення відхилено'), ('listing_expiring', 'Оголошення скоро закінчується'),
    ('saved_search_match', 'Нове авто за збереженим пошуком'), ('deal_proposed', 'Пропозиція угоди'),
    ('deal_confirmed', 'Угода підтверджена'), ('deal_cancelled', 'Угода скасована'), ('review_received', 'Новий відгук'),
    ('new_lead', 'Нова заявка брокеру'), ('lead_undelivered', 'Заявку не доставлено брокеру'),
    ('contact_anomaly', 'Масовий перегляд телефонів'),
    ('listing_expires_today', 'Оголошення закінчується сьогодні'), ('listing_expired', 'Оголошення знято з каталогу'),
    ('moderation_pending', 'Нове оголошення на модерації'), ('report_new', 'Нова скарга'),
    ('listing_hidden', 'Оголошення приховано за скаргою'), ('report_reviewed', 'Скаргу розглянуто'),
    ('autohide_deferred', 'Багато скарг без приховування'), ('user_report_new', 'Нова скарга на користувача'),
    ('account_warning', 'Попередження від модератора'), ('service_request_new', 'Нова заявка майстру'),
    ('service_request_status', 'Статус заявки майстру'), ('service_review_ask', 'Прохання залишити відгук'),
    ('service_review_new', 'Новий відгук про майстра'), ('service_profile_status', 'Рішення щодо профілю майстра'),
    ('service_moderation', 'Майстри: потрібна перевірка'), ('open_request_new', 'Нова заявка в стрічці'),
    ('open_request_offer', 'Відгук на вашу заявку'), ('open_request_closing', 'Заявка скоро закриється'),
    ('open_request_no_offers', 'На заявку ніхто не відгукнувся'), ('open_request_chosen', 'Клієнт обрав вас'),
    ('open_request_ended', 'Заявку в стрічці закрито'), ('open_request_hidden', 'Заявку приховано модератором'),
    ('lead_status', 'Статус заявки на пригон'),
]


def _rewrite(apps, pairs):
    NotificationTemplate = apps.get_model('notifications', 'NotificationTemplate')
    for code, (old_title, old_text), (title, text) in pairs:
        NotificationTemplate.objects.filter(code=code, title=old_title, text=old_text).update(title=title, text=text)


def forwards(apps, schema_editor):
    NotificationTemplate = apps.get_model('notifications', 'NotificationTemplate')
    NotificationTemplate.objects.get_or_create(
        code='lead_status', defaults={'title': LEAD_STATUS[0], 'text': LEAD_STATUS[1]})
    _rewrite(apps, (('report_reviewed', OLD_REPORT, NEW_REPORT), ('account_warning', OLD_WARNING, NEW_WARNING)))


def backwards(apps, schema_editor):
    NotificationTemplate = apps.get_model('notifications', 'NotificationTemplate')
    NotificationTemplate.objects.filter(code='lead_status', title=LEAD_STATUS[0], text=LEAD_STATUS[1]).delete()
    _rewrite(apps, (('report_reviewed', NEW_REPORT, OLD_REPORT), ('account_warning', NEW_WARNING, OLD_WARNING)))


class Migration(migrations.Migration):
    dependencies = [('notifications', '0018_alter_notification_type_and_more')]
    operations = [
        migrations.AlterField(
            model_name='notification', name='type',
            field=models.CharField(choices=CHOICES, db_index=True, max_length=30),
        ),
        migrations.AlterField(
            model_name='notificationtemplate', name='code',
            field=models.CharField(choices=CHOICES, max_length=30, unique=True, verbose_name='Тип'),
        ),
        migrations.RunPython(forwards, backwards),
    ]
