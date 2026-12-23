"""Moderators decide on complaints about reviews, so they must be able to read them."""
from django.contrib.auth.management import create_permissions
from django.db import migrations

GROUPS = ('Модератори', 'Адміністратори')


def grant(apps, schema_editor):
    app_config = apps.get_app_config('services')
    app_config.models_module = True
    create_permissions(app_config, apps=apps, verbosity=0)
    app_config.models_module = None
    permission = apps.get_model('auth', 'Permission').objects.get(
        content_type__app_label='services', codename='view_proreview')
    for group in apps.get_model('auth', 'Group').objects.filter(name__in=GROUPS):
        group.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [('services', '0003_proreview')]

    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
