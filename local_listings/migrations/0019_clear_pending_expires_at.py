from datetime import timedelta

from django.conf import settings
from django.db import migrations
from django.db.models import F


def clear_pending(apps, schema_editor):
    """20-G2: срок считается от одобрения - у ещё не одобренных (pending) его нет."""
    apps.get_model('local_listings', 'LocalListing').objects.filter(status='pending').update(expires_at=None)


def restore_pending(apps, schema_editor):
    """Обратно: прежнее правило - created_at + 60 дней."""
    days = int(getattr(settings, 'LOCAL_LISTING_EXPIRY_DAYS', 60))
    apps.get_model('local_listings', 'LocalListing').objects.filter(
        status='pending', expires_at__isnull=True,
    ).update(expires_at=F('created_at') + timedelta(days=days))


class Migration(migrations.Migration):
    dependencies = [('local_listings', '0018_seed_sold_where_options')]
    operations = [migrations.RunPython(clear_pending, restore_pending)]
