from django.db import migrations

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
        SoldWhereOption.objects.update_or_create(
            code=code, defaults={'title': title, 'sort_order': order, 'is_active': True})


def unseed(apps, schema_editor):
    apps.get_model('local_listings', 'SoldWhereOption').objects.filter(code__in=[c for c, _ in OPTIONS]).delete()


class Migration(migrations.Migration):
    dependencies = [('local_listings', '0017_lifecycle_deleted_blocked_sold')]
    operations = [migrations.RunPython(seed, unseed)]
