"""GIN indexes of the text search, built concurrently (the catalog stays writable).

PostgreSQL only and therefore not in `Meta.indexes`: SQLite would try to create them and fail.
"""
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector
from django.db import migrations

INDEXES = (
    GinIndex(fields=['search_key'], opclasses=['gin_trgm_ops'], name='ll_search_key_trgm'),
    # must stay the same expression as local_listings.search.description_vector()
    GinIndex(SearchVector('description', config='simple'), name='ll_description_fts'),
)


def drop_indexes(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    for index in INDEXES:
        schema_editor.execute(f'DROP INDEX CONCURRENTLY IF EXISTS {schema_editor.quote_name(index.name)}')


def create_indexes(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    # an interrupted concurrent build leaves an invalid index behind: a repeated run starts clean
    drop_indexes(apps, schema_editor)
    model = apps.get_model('local_listings', 'LocalListing')
    for index in INDEXES:
        schema_editor.add_index(model, index, concurrently=True)


class Migration(migrations.Migration):

    atomic = False

    dependencies = [
        ('local_listings', '0039_backfill_search_key'),
    ]

    operations = [migrations.RunPython(create_indexes, drop_indexes)]
