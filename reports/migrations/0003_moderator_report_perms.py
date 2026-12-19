"""Give the «Модератори» and «Адміністратори» groups view/change on reports (4.5b).

Moderators receive «new report» notifications and close reports in the admin; without these
permissions the reports section answered 403. Reversible: the permissions are removed from the groups.
"""
from django.db import migrations

GROUPS = ('Модератори', 'Адміністратори')
PERMS = {'view_report': 'Can view Скарга', 'change_report': 'Can change Скарга'}


def grant(apps, schema_editor):
    ContentType = apps.get_model('contenttypes', 'ContentType')
    Permission = apps.get_model('auth', 'Permission')
    Group = apps.get_model('auth', 'Group')
    ct, _ = ContentType.objects.get_or_create(app_label='reports', model='report')
    perms = [
        Permission.objects.get_or_create(content_type=ct, codename=code, defaults={'name': name})[0]
        for code, name in PERMS.items()
    ]
    for group in Group.objects.filter(name__in=GROUPS):
        group.permissions.add(*perms)


def revoke(apps, schema_editor):
    Permission = apps.get_model('auth', 'Permission')
    Group = apps.get_model('auth', 'Group')
    perms = Permission.objects.filter(content_type__app_label='reports', codename__in=list(PERMS))
    # Only the moderators group is revoked: the admins group may have received these rights from elsewhere.
    for group in Group.objects.filter(name=GROUPS[0]):
        group.permissions.remove(*perms)


class Migration(migrations.Migration):
    dependencies = [
        ('reports', '0002_lifecycle'),
        ('users', '0016_moderation_queue_perms'),
        ('contenttypes', '0002_remove_content_type_name'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]
    operations = [migrations.RunPython(grant, revoke)]
