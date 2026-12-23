"""Catalogue filters and sorting. Query parameters that do not parse are ignored."""
from decimal import Decimal, InvalidOperation

from django.db.models import F, Min, Q

from .models import PriceCurrency

SORTS = {
    'rating': (F('rating_avg').desc(nulls_last=True), F('rating_count').desc()),
    'price': (F('min_price').asc(nulls_last=True),),
    'new': (),
}


def _int(value):
    return int(value) if value and value.isascii() and value.isdigit() and len(value) < 10 else None


def _money(value):
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError):
        return None
    return amount if amount.is_finite() and 0 <= amount < 10**8 else None


def filter_pros(queryset, params):
    category = params.get('category', '')
    # Prices in other currencies are not comparable without a rate, so they take no part in price filters.
    priced = Q(services__currency=PriceCurrency.UAH)
    if category:
        queryset = queryset.filter(services__category__slug=category)
        priced &= Q(services__category__slug=category)
    for name in ('region', 'city'):
        if (value := _int(params.get(name))) is not None:
            queryset = queryset.filter(**{f'{name}_id': value})
    if params.get('verified') == '1':
        queryset = queryset.filter(is_verified=True)
    if params.get('on_site') == '1':
        queryset = queryset.filter(works_on_site=True)
    if (rating := _money(params.get('min_rating'))) is not None:
        queryset = queryset.filter(rating_avg__gte=rating)
    queryset = queryset.annotate(min_price=Min('services__price_from', filter=priced))
    if (price := _money(params.get('max_price'))) is not None:
        queryset = queryset.filter(min_price__lte=price)
    order = SORTS.get(params.get('sort'), SORTS['rating'])
    return queryset.order_by(*order, '-created_at', '-pk')
