"""Starting set of specialities (editable in admin) and moderation rights for the staff groups."""
from django.contrib.auth.management import create_permissions
from django.db import migrations

# (name, slug, lucide icon)
CATEGORIES = (
    ('Малярні роботи', 'malyarni-roboty', 'paintbrush'),
    ('Кузовний ремонт', 'kuzovnyi-remont', 'hammer'),
    ('Автомеханік', 'avtomekhanik', 'wrench'),
    ('Автоелектрик', 'avtoelektryk', 'zap'),
    ('Зварювальні роботи', 'zvariuvalni-roboty', 'flame'),
    ('СТО / ремонт ходової', 'sto-khodova', 'car'),
    ('Діагностика', 'diahnostyka', 'gauge'),
    ('Шиномонтаж', 'shynomontazh', 'circle-dot'),
    ('Розвал-сходження', 'rozval-skhodzhennia', 'ruler'),
    ('Хімчистка салону', 'khimchystka-salonu', 'spray-can'),
    ('Полірування', 'poliruvannia', 'sparkles'),
    ('Детейлінг', 'deteilinh', 'gem'),
    ('Тонування', 'tonuvannia', 'sun-dim'),
    ('Автоскло', 'avtosklo', 'app-window'),
    ('ГБО', 'hbo', 'fuel'),
    ('Евакуатор', 'evakuator', 'truck'),
)
GROUPS = ('Модератори', 'Адміністратори')
CODENAMES = (
    'view_proprofile', 'change_proprofile', 'moderate_proprofile', 'view_servicerequest',
    'view_servicecategory',
)


def seed(apps, schema_editor):
    ServiceCategory = apps.get_model('services', 'ServiceCategory')
    for order, (name, slug, icon) in enumerate(CATEGORIES, start=1):
        ServiceCategory.objects.get_or_create(slug=slug, defaults={'name': name, 'icon': icon, 'order': order * 10})

    app_config = apps.get_app_config('services')
    app_config.models_module = True
    create_permissions(app_config, apps=apps, verbosity=0)
    app_config.models_module = None
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')
    permissions = list(Permission.objects.filter(content_type__app_label='services', codename__in=CODENAMES))
    for name in GROUPS:
        group, _ = Group.objects.get_or_create(name=name)
        group.permissions.add(*permissions)


class Migration(migrations.Migration):
    dependencies = [('services', '0001_initial'), ('users', '0010_role_groups')]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
