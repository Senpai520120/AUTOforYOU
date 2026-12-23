"""Give the «Адміністратори» group the right to publish to Instagram (5.6). Reversible."""
from django.db import migrations

GROUP = 'Адміністратори'
PERMS = {
    'publish_instagrampost': 'Може публікувати в Instagram',
    'view_instagrampost': 'Can view Пост в Instagram',
}


def grant(apps, schema_editor):
    ContentType = apps.get_model('contenttypes', 'ContentType')
    Permission = apps.get_model('auth', 'Permission')
    Group = apps.get_model('auth', 'Group')
    ct, _ = ContentType.objects.get_or_create(app_label='instagram', model='instagrampost')
    perms = [
        Permission.objects.get_or_create(content_type=ct, codename=code, defaults={'name': name})[0]
        for code, name in PERMS.items()
    ]
    for group in Group.objects.filter(name=GROUP):
        group.permissions.add(*perms)


def revoke(apps, schema_editor):
    Permission = apps.get_model('auth', 'Permission')
    Group = apps.get_model('auth', 'Group')
    perms = Permission.objects.filter(content_type__app_label='instagram', codename__in=list(PERMS))
    for group in Group.objects.filter(name=GROUP):
        group.permissions.remove(*perms)


class Migration(migrations.Migration):
    dependencies = [
        ('instagram', '0001_initial'),
        ('users', '0024_verified_phone'),
        ('contenttypes', '0002_remove_content_type_name'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]
    operations = [migrations.RunPython(grant, revoke)]
