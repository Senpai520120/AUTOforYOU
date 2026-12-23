from django.db import migrations, models
from django.db.models import F, Q


def publish_current_prices(apps, schema_editor):
    """Older rows do not say which prices passed moderation, so only the approved price of today becomes public.

    One row per ad: nothing to compare it with, so no old row can turn into a "price reduced" badge.
    """
    history = apps.get_model('local_listings', 'ListingPriceHistory')
    approved = Q(listing__status='active') | Q(
        listing__status__in=['sold', 'hidden', 'expired', 'blocked'], listing__moderated_at__isnull=False,
    )
    rows = (
        history.objects.filter(approved, price=F('listing__price'), currency=F('listing__currency'))
        .select_related('listing').order_by('listing_id', '-changed_at', '-pk')
    )
    done = set()
    for row in rows.iterator():
        if row.listing_id in done:
            continue
        done.add(row.listing_id)
        moderated_at = row.listing.moderated_at
        row.published_at = max(row.changed_at, moderated_at) if moderated_at else row.changed_at
        row.save(update_fields=['published_at'])


class Migration(migrations.Migration):

    dependencies = [
        ('local_listings', '0028_moderation_hints'),
    ]

    operations = [
        migrations.AddField(
            model_name='listingpricehistory',
            name='published_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Опубліковано'),
        ),
        migrations.RunPython(publish_current_prices, migrations.RunPython.noop),
    ]
