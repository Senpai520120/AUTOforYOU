"""Role groups and their rights (task 1.2, Q10).

Brokers: view pricing.Calculation (rights to Lead will appear in 2.1/2.4).
Moderators and Administrators: local_listings.moderate_locallisting + view/change of listings (for the admin).
The moderator boundary: no payments.*, pricing.*, SiteSettings, Lead.
User emails/IDs are not fixed here: roles are assigned in the admin.
"""
from django.db import migrations

BROKERS = 'Брокери'
MODERATORS = 'Модератори'
ADMINS = 'Адміністратори'


def _ensure_permissions(apps):
    # Permissions are created by the post_migrate signal, and on a clean DB it fires
    # after all migrations. We create the needed ones ourselves.
    from django.contrib.auth.management import create_permissions
    for label in ('local_listings', 'pricing'):
        try:
            config = apps.get_app_config(label)
        except LookupError:
            continue
        config.models_module = True  # create_permissions skips configs without models_module
        create_permissions(config, verbosity=0, apps=apps)


def create_groups(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')
    _ensure_permissions(apps)

    # For work in the admin (moderation queue, actions) the view/change of listings are needed;
    # photos - view only (inline). Tariffs, payments, users are not granted.
    moderate = Permission.objects.filter(
        content_type__app_label='local_listings',
        codename__in=[
            'moderate_locallisting', 'view_locallisting', 'change_locallisting',
            'view_locallistingimage',
        ],
    )
    view_calc = Permission.objects.filter(
        content_type__app_label='pricing', codename='view_calculation',
    )
    Group.objects.get_or_create(name=BROKERS)[0].permissions.set(view_calc)
    Group.objects.get_or_create(name=MODERATORS)[0].permissions.set(moderate)
    Group.objects.get_or_create(name=ADMINS)[0].permissions.set(moderate)


def delete_groups(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Group.objects.filter(name__in=[BROKERS, MODERATORS, ADMINS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0009_role_broker'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('local_listings', '0006_moderate_permission'),
        ('pricing', '0004_auction_fee_v2'),
    ]

    operations = [migrations.RunPython(create_groups, delete_groups)]
