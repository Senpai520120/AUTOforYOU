from django.db import migrations


def fill(apps, schema_editor):
    from local_listings.geo import fill_coordinates

    fill_coordinates(apps.get_model('local_listings', 'City'))


class Migration(migrations.Migration):

    dependencies = [('local_listings', '0050_city_coordinates')]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
