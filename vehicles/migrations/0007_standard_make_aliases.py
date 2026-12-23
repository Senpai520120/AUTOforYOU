from django.db import migrations

from vehicles.catalog import add_standard_aliases


def add_aliases(apps, schema_editor):
    """Makes already in the catalogue; new ones get their spellings on creation (vehicles/signals.py)."""
    make_model = apps.get_model('vehicles', 'VehicleMake')
    alias_model = apps.get_model('vehicles', 'VehicleMakeAlias')
    for make in make_model.objects.all().iterator():
        add_standard_aliases(make, make_model, alias_model)


class Migration(migrations.Migration):
    dependencies = [('vehicles', '0006_vehicleimage_lot_source')]

    operations = [migrations.RunPython(add_aliases, migrations.RunPython.noop)]
