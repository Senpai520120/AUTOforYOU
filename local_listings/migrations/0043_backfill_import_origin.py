from django.db import migrations


def usa_tick_to_origin(apps, schema_editor):
    listings = apps.get_model('local_listings', 'LocalListing').objects
    listings.filter(imported_from_usa=True, import_origin='').update(import_origin='usa')


class Migration(migrations.Migration):

    dependencies = [('local_listings', '0042_import_origin')]

    # nothing to undo: the old column is still there and was kept in step with the new one
    operations = [migrations.RunPython(usa_tick_to_origin, migrations.RunPython.noop)]
