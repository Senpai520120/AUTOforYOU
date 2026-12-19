import sys

from django.db import migrations, models


def fix_duplicate_confirmed(apps, schema_editor):
    """Keep the earliest confirmed deal per listing; cancel the rest so the unique constraint can be created."""
    Deal = apps.get_model('deals', 'Deal')
    duplicated = (
        Deal.objects.filter(status='confirmed')
        .values('listing_id').annotate(n=models.Count('pk')).filter(n__gt=1)
    )
    fixed = 0
    for row in duplicated:
        deals = list(Deal.objects.filter(listing_id=row['listing_id'], status='confirmed')
                     .order_by('confirmed_at', 'pk'))
        for extra in deals[1:]:
            extra.status = 'cancelled'
            extra.cancel_reason = 'duplicate_fix'
            extra.save(update_fields=['status', 'cancel_reason'])
            fixed += 1
    if fixed:
        sys.stdout.write(f'\n  deals: {fixed} duplicate confirmed deal(s) cancelled (cancel_reason=duplicate_fix)\n')


class Migration(migrations.Migration):

    dependencies = [
        ('deals', '0002_lifecycle'),
    ]

    operations = [
        migrations.RemoveConstraint(model_name='deal', name='unique_deal_listing_buyer'),
        migrations.AddField(
            model_name='deal',
            name='cancel_reason',
            field=models.CharField(
                blank=True, max_length=20, verbose_name='Причина скасування',
                choices=[
                    ('sold_to_other', 'Продано іншому покупцю'),
                    ('sold_elsewhere', 'Продано поза сайтом'),
                    ('by_admin', 'Скасовано адміністратором'),
                    ('duplicate_fix', 'Виправлення дубля підтвердженої угоди'),
                ],
            ),
        ),
        # Reverse is a no-op: cancelled duplicates are not restored.
        migrations.RunPython(fix_duplicate_confirmed, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='deal',
            constraint=models.UniqueConstraint(
                condition=models.Q(('status', 'cancelled'), _negated=True),
                fields=('listing', 'buyer'), name='unique_active_deal_listing_buyer'),
        ),
        migrations.AddConstraint(
            model_name='deal',
            constraint=models.UniqueConstraint(
                condition=models.Q(('status', 'confirmed')),
                fields=('listing',), name='unique_confirmed_deal_per_listing'),
        ),
    ]
