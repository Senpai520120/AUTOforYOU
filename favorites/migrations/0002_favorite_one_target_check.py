import logging

from django.db import migrations, models

logger = logging.getLogger(__name__)


def delete_invalid_rows(apps, schema_editor):
    """Rows with no target or both targets cannot be served; they are deleted before the CHECK is added."""
    Favorite = apps.get_model('favorites', 'Favorite')
    invalid = Favorite.objects.filter(
        models.Q(local_listing__isnull=True, imported_listing__isnull=True)
        | models.Q(local_listing__isnull=False, imported_listing__isnull=False)
    )
    count = invalid.count()
    if count:
        invalid.delete()
    logger.warning('favorites.0002: deleted %d favorite rows violating "exactly one target"', count)


class Migration(migrations.Migration):

    dependencies = [
        ('favorites', '0001_initial'),
    ]

    operations = [
        # Reverse is a no-op: deleted invalid rows cannot be restored (and were unusable).
        migrations.RunPython(delete_invalid_rows, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='favorite',
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(('imported_listing__isnull', True), ('local_listing__isnull', False)),
                    models.Q(('imported_listing__isnull', False), ('local_listing__isnull', True)),
                    _connector='OR',
                ),
                name='fav_exactly_one_target',
            ),
        ),
    ]
