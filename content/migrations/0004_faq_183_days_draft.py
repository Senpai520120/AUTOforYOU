"""Inactive FAQ slot for the 183-day sale rule (task 10.35).

No legal statement here: the lawyer words it, the owner replaces the marker in the admin and activates the entry.
"""
from django.db import migrations

QUESTION = 'Чи є податкові наслідки, якщо продати пригнане авто невдовзі після купівлі?'
ANSWER = ('[ПЕРЕВІРИТИ З ЮРИСТОМ: текст про оподаткування продажу авто, яким володіли менше 183 днів '
          '(Закон № 5064-IX): з якої дати, ставки, винятки]')


def add_draft(apps, schema_editor):
    apps.get_model('content', 'FaqItem').objects.get_or_create(
        question=QUESTION, defaults={'answer': ANSWER, 'order': 100, 'is_active': False})


def remove_draft(apps, schema_editor):
    # An answer the owner has already written stays.
    apps.get_model('content', 'FaqItem').objects.filter(question=QUESTION, answer=ANSWER).delete()


class Migration(migrations.Migration):
    dependencies = [('content', '0003_article')]

    operations = [migrations.RunPython(add_draft, remove_draft)]
