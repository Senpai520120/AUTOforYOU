"""4.3a (G2.4, G2.5): типи listing_expires_today / listing_expired и их начальные тексты."""
from django.db import migrations, models

CHOICES = [('new_message', 'Нове повідомлення'), ('listing_approved', 'Оголошення опубліковано'), ('listing_rejected', 'Оголошення відхилено'), ('listing_expiring', 'Оголошення скоро закінчується'), ('listing_expires_today', 'Оголошення закінчується сьогодні'), ('listing_expired', 'Оголошення знято з каталогу'), ('saved_search_match', 'Нове авто за збереженим пошуком'), ('deal_proposed', 'Пропозиція угоди'), ('deal_confirmed', 'Угода підтверджена'), ('deal_cancelled', 'Угода скасована'), ('review_received', 'Новий відгук'), ('new_lead', 'Нова заявка брокеру'), ('lead_undelivered', 'Заявку не доставлено брокеру'), ('contact_anomaly', 'Масовий перегляд телефонів')]

TEMPLATES = {
    'listing_expiring': (
        'Оголошення «{listing}» завершується через {days} дн.',
        'Продовжте безкоштовно в кабінеті, щоб воно залишалось у каталозі.',
    ),
    'listing_expires_today': (
        'Оголошення «{listing}» закінчується сьогодні',
        'Продовжте безкоштовно в кабінеті, щоб воно не зникло з каталогу.',
    ),
    'listing_expired': (
        'Оголошення «{listing}» знято з каталогу',
        'Термін дії закінчився. Продовжте безкоштовно в кабінеті, щоб повернути його в каталог.',
    ),
}


def seed(apps, schema_editor):
    NotificationTemplate = apps.get_model('notifications', 'NotificationTemplate')
    for code, (title, text) in TEMPLATES.items():
        NotificationTemplate.objects.get_or_create(code=code, defaults={'title': title, 'text': text})


def unseed(apps, schema_editor):
    NotificationTemplate = apps.get_model('notifications', 'NotificationTemplate')
    for code, (title, text) in TEMPLATES.items():
        NotificationTemplate.objects.filter(code=code, title=title, text=text).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('notifications', '0007_contact_anomaly_type'),
    ]

    operations = [
        migrations.AlterField(
            model_name='notification',
            name='type',
            field=models.CharField(choices=CHOICES, db_index=True, max_length=30),
        ),
        migrations.AlterField(
            model_name='notificationtemplate',
            name='code',
            field=models.CharField(choices=CHOICES, max_length=30, unique=True, verbose_name='Тип'),
        ),
        migrations.RunPython(seed, unseed),
    ]
