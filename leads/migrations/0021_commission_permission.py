"""Give the «Адміністратори» group the right to keep the commission accounting (10.11). Reversible."""
from django.db import migrations

ADMINS = 'Адміністратори'
CODENAME = 'manage_commission'


def _permission(apps):
    from django.contrib.auth.management import create_permissions
    config = apps.get_app_config('leads')
    config.models_module = True
    create_permissions(config, verbosity=0, apps=apps)
    return apps.get_model('auth', 'Permission').objects.get(content_type__app_label='leads', codename=CODENAME)


def forward(apps, schema_editor):
    permission = _permission(apps)
    apps.get_model('auth', 'Group').objects.get_or_create(name=ADMINS)[0].permissions.add(permission)


def backward(apps, schema_editor):
    permission = _permission(apps)
    apps.get_model('auth', 'Group').objects.get_or_create(name=ADMINS)[0].permissions.remove(permission)


class Migration(migrations.Migration):

    dependencies = [
        ('leads', '0020_commission_terms_states'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [migrations.RunPython(forward, backward)]
