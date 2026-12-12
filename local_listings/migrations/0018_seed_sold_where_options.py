from django.db import migrations

# Decision of step 14: the initial answers of the "Where was it sold?" survey (editable in the admin afterwards).
OPTIONS = [
    ('autoforyou', 'На AUTOforYOU'),
    ('other_site', 'На іншому сайті'),
    ('offline', 'Знайомим / офлайн'),
    ('changed_mind', 'Передумав продавати'),
    ('no_answer', 'Не хочу відповідати'),
]


def seed(apps, schema_editor):
    SoldWhereOption = apps.get_model('local_listings', 'SoldWhereOption')
    for order, (code, title) in enumerate(OPTIONS, start=1):
        SoldWhereOption.objects.get_or_create(code=code, defaults={'title': title, 'sort_order': order})


def unseed(apps, schema_editor):
    # Rows already referenced by listings are kept (PROTECT): only unused seeds are removed.
    SoldWhereOption = apps.get_model('local_listings', 'SoldWhereOption')
    SoldWhereOption.objects.filter(code__in=[c for c, _ in OPTIONS], listings__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [('local_listings', '0017_lifecycle')]
    operations = [migrations.RunPython(seed, unseed)]
