from django.contrib.postgres.operations import TrigramExtension
from django.db import migrations, models


class PgTrgm(TrigramExtension):
    """Django skips other databases only on the way forward; the reverse would query pg_extension on SQLite."""

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == 'postgresql':
            super().database_backwards(app_label, schema_editor, from_state, to_state)


class Migration(migrations.Migration):

    dependencies = [
        ('local_listings', '0037_remove_locallisting_complaints_settled_at'),
    ]

    operations = [
        # pg_trgm is a trusted extension (PostgreSQL 13+): the database user needs CREATE on the database,
        # not superuser. Skipped on SQLite.
        PgTrgm(),
        migrations.AddField(
            model_name='locallisting',
            name='search_key',
            field=models.TextField(blank=True, db_default='', default='', editable=False),
        ),
    ]
