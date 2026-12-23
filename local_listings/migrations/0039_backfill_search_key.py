from django.db import migrations

from local_listings.search import refresh_search_keys


def backfill(apps, schema_editor):
    refresh_search_keys(apps.get_model('local_listings', 'LocalListing').objects.order_by('pk'))


class Migration(migrations.Migration):

    dependencies = [
        ('local_listings', '0038_locallisting_search_key'),
    ]

    # reverse: nothing to undo, 0038 drops the column
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
