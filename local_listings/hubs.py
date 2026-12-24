"""Search landing pages of the private catalogue (9.9): make, make + model, make + city.

Read only. Every figure comes from the ads the public catalogue shows; the ads are linked to the make, model and
city by id, the same way the catalogue filters them, so a hub never promises more than its «all ads» link gives.
"""
from django.conf import settings
from django.db.models import Count, Max, Min

from vehicles.catalog import resolve_make, resolve_model
from vehicles.models import VehicleMake, VehicleModel

from .models import City
from .places import normalize_place_name
from .services import published_ads

# neighbouring pages listed on a hub, the fullest first
MAX_NEIGHBOURS = 30


def find_make(text):
    """The make of a URL part: its slug, else another spelling of it (an alias, the name). None when unknown."""
    return VehicleMake.objects.filter(slug=text.lower(), is_active=True).first() or resolve_make(text)


def find_model(make, text):
    return (VehicleModel.objects.filter(make=make, slug=text.lower(), is_active=True).first()
            or resolve_model(make, text))


def find_city(region_text, city_text):
    """By the slugs, else by the name inside the region when only one place carries it."""
    places = City.objects.filter(region__slug=region_text.lower(), is_active=True).select_related('region')
    by_slug = places.filter(slug=city_text.lower()).first()
    if by_slug:
        return by_slug
    named = list(places.filter(search_name=normalize_place_name(city_text))[:2])
    return named[0] if len(named) == 1 else None


def hub_facts(make, model=None, city=None):
    """Figures of one page and its neighbours in a constant number of queries."""
    make_ads = published_ads().filter(make_ref=make)
    ads = make_ads
    if model:
        ads = ads.filter(model_ref=model)
    if city:
        ads = ads.filter(city=city)
    # the stored USD price, as it was at the moment of saving; an ad without a rate has none
    facts = ads.aggregate(
        count=Count('pk'), price_usd_min=Min('price_usd'), price_usd_max=Max('price_usd'),
        year_min=Min('year'), year_max=Max('year'),
    )
    models = (make_ads.filter(model_ref__is_active=True)
              .values('model_ref__slug', 'model_ref__name')
              .annotate(count=Count('pk')).order_by('-count', 'model_ref__name')[:MAX_NEIGHBOURS])
    cities = (make_ads.filter(city__is_active=True)
              .values('city__region__slug', 'city__slug', 'city__name', 'city__region__name')
              .annotate(count=Count('pk')).order_by('-count', 'city__name', 'city_id')[:MAX_NEIGHBOURS])
    return {
        'make': make,
        'model': model,
        'city': city,
        'indexable': facts['count'] >= settings.LOCAL_HUB_MIN_ADS,
        **facts,
        'models': [{'slug': row['model_ref__slug'], 'name': row['model_ref__name'], 'count': row['count']}
                   for row in models],
        'cities': [{'region_slug': row['city__region__slug'], 'slug': row['city__slug'], 'name': row['city__name'],
                    'region_name': row['city__region__name'], 'count': row['count']}
                   for row in cities],
    }


def indexable_hubs():
    """URL parts of every page with enough ads to be offered to search engines."""
    ads = published_ads().filter(make_ref__is_active=True)

    def enough(queryset, **fields):
        rows = (queryset.values(*fields.values()).annotate(count=Count('pk'))
                .filter(count__gte=settings.LOCAL_HUB_MIN_ADS).order_by(*fields.values()))
        empty = dict.fromkeys(('make', 'model', 'region', 'city'))
        return [empty | {name: row[path] for name, path in fields.items()} for row in rows]

    make = 'make_ref__slug'
    return [
        *enough(ads, make=make),
        *enough(ads.filter(model_ref__is_active=True), make=make, model='model_ref__slug'),
        *enough(ads.filter(city__is_active=True), make=make, region='city__region__slug', city='city__slug'),
    ]
