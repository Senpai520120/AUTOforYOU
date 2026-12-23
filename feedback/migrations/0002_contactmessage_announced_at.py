from django.db import migrations, models
from django.db.models import F


def mark_existing(apps, schema_editor):
    """Older messages had their notification when they arrived: they must not be announced again."""
    apps.get_model('feedback', 'ContactMessage').objects.update(announced_at=F('created_at'))


class Migration(migrations.Migration):

    dependencies = [
        ('feedback', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='contactmessage',
            name='announced_at',
            field=models.DateTimeField(blank=True, db_index=True, editable=False, null=True),
        ),
        migrations.RunPython(mark_existing, migrations.RunPython.noop),
    ]
