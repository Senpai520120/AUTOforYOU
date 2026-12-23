from django.db import migrations


def mark_private_dialogs(apps, schema_editor):
    """Only a dialog that still has its private ad is known to be private; one that lost both links stays False."""
    Conversation = apps.get_model('messaging', 'Conversation')
    Conversation.objects.filter(local_listing__isnull=False).update(is_private=True)


class Migration(migrations.Migration):

    dependencies = [('messaging', '0003_contactblock')]

    operations = [migrations.RunPython(mark_private_dialogs, migrations.RunPython.noop)]
