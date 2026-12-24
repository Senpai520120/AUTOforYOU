from django.db import migrations


def erase_city_and_car(apps, schema_editor):
    """The erasure used to leave the client's own words: the city and the car he typed."""
    Lead = apps.get_model('leads', 'Lead')
    Lead.objects.filter(anonymized_at__isnull=False).update(city='', vehicle_label='')


class Migration(migrations.Migration):

    dependencies = [
        ('leads', '0025_erase_status_notes'),
    ]

    operations = [
        migrations.RunPython(erase_city_and_car, migrations.RunPython.noop),
    ]
