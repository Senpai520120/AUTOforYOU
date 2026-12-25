from decimal import Decimal

from django.db import migrations
from django.db.models import Count, Exists, F, OuterRef, Sum


def forwards(apps, schema_editor):
    ServiceRequest = apps.get_model('services', 'ServiceRequest')
    ProProfile = apps.get_model('services', 'ProProfile')
    ProReview = apps.get_model('services', 'ProReview')
    # The exact moment was not stored: the last change is the closest known one.
    ServiceRequest.objects.filter(status__in=['accepted', 'done']).update(accepted_at=F('updated_at'))
    # Stored ratings counted every review of one author; count only the latest one.
    for profile_id in ProProfile.objects.filter(rating_count__gt=1).values_list('pk', flat=True):
        published = ProReview.objects.filter(request__master_id=profile_id, is_published=True)
        newer = published.filter(request__author_id=OuterRef('request__author_id'), pk__gt=OuterRef('pk'))
        totals = published.filter(~Exists(newer)).aggregate(
            count=Count('pk'), points=Sum(F('quality') + F('politeness') + F('punctuality')))
        if totals['count']:
            average = (Decimal(totals['points']) / (3 * totals['count'])).quantize(Decimal('0.01'))
            ProProfile.objects.filter(pk=profile_id).update(rating_avg=average, rating_count=totals['count'])


class Migration(migrations.Migration):

    dependencies = [('services', '0013_booking_expired_request_accepted_at')]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
