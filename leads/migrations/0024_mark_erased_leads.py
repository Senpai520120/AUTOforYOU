from django.db import migrations
from django.utils import timezone


def mark_erased(apps, schema_editor):
    """Requests erased before the mark existed.

    Certain: every request is created with a normalised phone and nothing but the erasure empties it.
    When they were erased is not stored anywhere, so the time of the migration stands for it.
    """
    Lead = apps.get_model('leads', 'Lead')
    Lead.objects.filter(
        anonymized_at__isnull=True, user__isnull=True, name='Користувач видалений', phone='', email='',
    ).update(anonymized_at=timezone.now())


class Migration(migrations.Migration):

    dependencies = [
        ('leads', '0023_lead_anonymized_at_leadreminder_notified_at'),
    ]

    operations = [
        migrations.RunPython(mark_erased, migrations.RunPython.noop),
    ]
