"""Insurance is in no sum of the calculator, so the default list of exclusions names it.

Only a row that still holds the previous default is rewritten: the owner's own text stays as it is.
"""
from django.db import migrations, models

from pricing import cache as pricing_cache

OLD_TEXT = 'Ремонт автомобіля\nСертифікація та постановка на облік\nДоставка по Україні\nКомісія брокера'
NEW_TEXT = OLD_TEXT + '\nСтрахування'


def add_insurance(apps, schema_editor):
    settings_model = apps.get_model('pricing', 'CalculatorSettings')
    # A row saved unchanged in the admin has CRLF line ends and is still the default.
    untouched = [OLD_TEXT, OLD_TEXT.replace('\n', '\r\n')]
    if settings_model.objects.filter(exclusions_text__in=untouched).update(exclusions_text=NEW_TEXT):
        pricing_cache.invalidate_all()  # update() sends no signals


class Migration(migrations.Migration):
    dependencies = [('pricing', '0025_pension_base_customs_value')]
    operations = [
        migrations.AlterField(
            model_name='calculatorsettings', name='exclusions_text',
            field=models.TextField(
                default=NEW_TEXT, verbose_name='Що не входить у розрахунок',
                help_text='Один пункт - один рядок. Показується під результатом калькулятора і на сторінках '
                          '«Пригон ... з США».'),
        ),
        migrations.RunPython(add_insurance, migrations.RunPython.noop),
    ]
