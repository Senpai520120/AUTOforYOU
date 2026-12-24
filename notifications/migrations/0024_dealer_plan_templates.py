from django.db import migrations

from notifications.defaults import DEFAULT_TEMPLATES

CODES = ('dealer_plan_ending', 'dealer_plan_ended')


def seed(apps, schema_editor):
    NotificationTemplate = apps.get_model('notifications', 'NotificationTemplate')
    for code in CODES:
        title, text = DEFAULT_TEMPLATES[code]
        NotificationTemplate.objects.get_or_create(code=code, defaults={'title': title, 'text': text})


class Migration(migrations.Migration):
    dependencies = [('notifications', '0023_alter_notification_type_and_more')]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
