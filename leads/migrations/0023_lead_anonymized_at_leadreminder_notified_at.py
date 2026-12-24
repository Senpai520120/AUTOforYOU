from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('leads', '0022_leadnote_leadreminder'),
    ]

    operations = [
        migrations.AddField(
            model_name='lead',
            name='anonymized_at',
            field=models.DateTimeField(blank=True, editable=False, null=True, verbose_name='Дані стерто'),
        ),
        migrations.AddField(
            model_name='leadreminder',
            name='notified_at',
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
    ]
