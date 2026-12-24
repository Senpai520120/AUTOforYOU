from django.db import migrations
from django.db.models import F


def erase_status_notes(apps, schema_editor):
    """The erasure used to leave the comments of status changes, which may name the client."""
    LeadStatusChange = apps.get_model('leads', 'LeadStatusChange')
    # The same status twice: an entry of the partner's status, made by the code and free of personal data.
    LeadStatusChange.objects.filter(
        lead__anonymized_at__isnull=False).exclude(from_status=F('to_status')).update(note='')


class Migration(migrations.Migration):

    dependencies = [
        ('leads', '0024_mark_erased_leads'),
    ]

    operations = [
        migrations.RunPython(erase_status_notes, migrations.RunPython.noop),
    ]
