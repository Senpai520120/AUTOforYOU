"""D2 (1.17): the email is stored in lower case, one account per address regardless of case.

Duplicates by lower(email) are not merged automatically (the owner's decision): the migration stops
and outputs the list of addresses and ids — which account to keep is decided by a person.
"""
from collections import defaultdict

from django.db import migrations, models
from django.db.models.functions import Lower


def lowercase_emails(apps, schema_editor):
    User = apps.get_model('users', 'CustomUser')
    groups = defaultdict(list)
    for pk, email in User.objects.order_by('pk').values_list('pk', 'email'):
        groups[email.lower()].append((pk, email))
    duplicates = {key: rows for key, rows in groups.items() if len(rows) > 1}
    if duplicates:
        lines = [
            f'  {key}: ' + ', '.join(f'id={pk} ({email})' for pk, email in rows)
            for key, rows in sorted(duplicates.items())
        ]
        raise RuntimeError(
            'Migration users.0020 stopped: accounts were found whose email differs only '
            'by case. They are not merged automatically; nothing is deleted or changed. Fix it manually '
            'in the admin: change the email of one of the accounts in each group (ids are listed below) '
            'and run migrate again:\n' + '\n'.join(lines)
        )
    for pk, email in User.objects.exclude(email=Lower('email')).values_list('pk', 'email'):
        User.objects.filter(pk=pk).update(email=email.lower())


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0019_oidcidentity'),
    ]

    operations = [
        migrations.RunPython(lowercase_emails, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='customuser',
            constraint=models.UniqueConstraint(Lower('email'), name='users_customuser_email_lower_uniq'),
        ),
    ]
