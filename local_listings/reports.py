"""Owner's aggregate «Де продали?» (9.12): counts only, no listing and no seller in the result."""
from datetime import date

from django.db.models import Count, F

from .models import LocalListing, SoldChannel


def sold_where_counts(start: date, end: date) -> list[dict]:
    """Ads sold from ``start`` to ``end`` inclusive (dates in TIME_ZONE), by channel and survey answer.

    Counted by ``sold_at``, so an ad deleted or blocked after the sale stays in its period.
    """
    rows = (
        LocalListing.objects.filter(sold_at__date__range=(start, end))
        .values('sold_channel', 'sold_where_id', 'sold_where__title', 'sold_where__sort_order')
        .annotate(count=Count('pk'))
        # PostgreSQL would put the ads without an answer last, SQLite puts them first.
        .order_by('sold_channel', F('sold_where__sort_order').asc(nulls_first=True), 'sold_where_id')
    )
    channels = dict(SoldChannel.choices)
    return [
        {
            'channel': channels.get(row['sold_channel'], 'Не вказано'),
            'answer': row['sold_where__title'] or 'Без відповіді',
            'count': row['count'],
        }
        for row in rows
    ]
