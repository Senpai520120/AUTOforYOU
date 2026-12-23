"""Lot catalog filter rules: the catalog and the saved-search matching (11.10) use the same code."""
from django.db.models import Q

# Parameter -> ORM lookup. `status` and `channel` narrow the page only and are not saved as a subscription.
_LOOKUPS = {
    'status': 'status',
    'channel': 'channel',
    'currency': 'currency',
    'min_price': 'price__gte',
    'max_price': 'price__lte',
    'make': 'vehicle__make__iexact',
    'model': 'vehicle__model__icontains',
    'year_min': 'vehicle__year__gte',
    'year_max': 'vehicle__year__lte',
    'fuel_type': 'vehicle__fuel_type',
    'source_auction': 'vehicle__source_auction',
    'damage': 'vehicle__damage_type__icontains',
}
SAVED_LOT_FILTERS = (*(k for k in _LOOKUPS if k not in ('status', 'channel')), 'search')


def apply_listing_filters(qs, data):
    """`data` is validated by `ListingFilterSerializer`."""
    for param, lookup in _LOOKUPS.items():
        if data.get(param) not in (None, ''):
            qs = qs.filter(**{lookup: data[param]})
    # Every word must be found in the make, model or VIN.
    for term in (data.get('search') or '').replace(',', ' ').split():
        qs = qs.filter(
            Q(vehicle__make__icontains=term) | Q(vehicle__model__icontains=term) | Q(vehicle__vin__icontains=term))
    return qs
