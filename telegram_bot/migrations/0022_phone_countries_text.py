"""/prigon accepts numbers of other countries too (frozen copy, the live default is in text_registry.REGISTRY)."""

from django.db import migrations

KEY = 'prigon_bad_phone'
BEFORE = 'Заявку не створено: приймаємо лише номери України (+380).'
AFTER = 'Заявку не створено: номери з таким кодом країни не приймаємо. Залиште заявку на сайті з іншим номером.'


def replace(old, new):
    def run(apps, schema_editor):
        # A text edited in the admin stays as it is.
        apps.get_model('telegram_bot', 'BotText').objects.filter(key=KEY, text=old).update(text=new)
    return run


class Migration(migrations.Migration):
    dependencies = [('telegram_bot', '0021_start_button_texts')]

    operations = [migrations.RunPython(replace(BEFORE, AFTER), replace(AFTER, BEFORE))]
