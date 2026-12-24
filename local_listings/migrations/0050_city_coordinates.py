from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('local_listings', '0049_seed_dealer_plan')]

    operations = [
        migrations.AddField(
            model_name='city',
            name='latitude',
            field=models.DecimalField(blank=True, decimal_places=5, max_digits=8, null=True, verbose_name='Широта'),
        ),
        migrations.AddField(
            model_name='city',
            name='longitude',
            field=models.DecimalField(blank=True, decimal_places=5, max_digits=8, null=True, verbose_name='Довгота'),
        ),
    ]
