from django.db import migrations, models


def fill_details(apps, schema_editor):
    """Posts already made take the ad as it is now as published: the deploy republishes nothing."""
    InstagramPost = apps.get_model('instagram', 'InstagramPost')
    posts = InstagramPost.objects.filter(local_listing__isnull=False, details='').exclude(fingerprint='')
    for post in posts.select_related('local_listing').iterator():
        listing = post.local_listing
        InstagramPost.objects.filter(pk=post.pk).update(
            details=f'{listing.year}|{listing.mileage_km}|{listing.city_id}')


class Migration(migrations.Migration):
    dependencies = [('instagram', '0002_publish_perms')]

    operations = [
        migrations.AddField(
            model_name='instagrampost',
            name='details',
            field=models.CharField(
                blank=True, db_default='', default='', max_length=64, verbose_name='Знімок року, пробігу та міста'),
        ),
        migrations.RunPython(fill_details, migrations.RunPython.noop),
    ]
