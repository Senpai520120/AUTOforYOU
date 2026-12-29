"""D8 (1.17): no more than one dealer application in the pending status per user.

Pending duplicates per user are not merged automatically (the owner's decision): the migration
stops and outputs the list.
"""
from collections import defaultdict

from django.db import migrations, models


def check_pending_duplicates(apps, schema_editor):
    Application = apps.get_model('users', 'DealerApplication')
    groups = defaultdict(list)
    for pk, user_id in Application.objects.filter(status='pending').order_by('pk').values_list('pk', 'user_id'):
        groups[user_id].append(pk)
    duplicates = {user_id: ids for user_id, ids in groups.items() if len(ids) > 1}
    if duplicates:
        lines = [f'  user_id={user_id}: заявки id={ids}' for user_id, ids in sorted(duplicates.items())]
        raise RuntimeError(
            'Migration users.0021 stopped: some users have several dealer applications in status '
            'pending. They are not merged automatically; nothing is deleted or changed. Fix it manually '
            'in the admin «Заявки дилеров»: set the extra pending applications (ids are listed below) '
            'to status rejected and run migrate again:\n' + '\n'.join(lines)
        )


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0020_email_lowercase_unique'),
    ]

    operations = [
        migrations.RunPython(check_pending_duplicates, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='dealerapplication',
            constraint=models.UniqueConstraint(
                condition=models.Q(('status', 'pending')), fields=('user',),
                name='dealerapp_one_pending_per_user',
            ),
        ),
    ]
