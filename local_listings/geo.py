"""Distances between settlements for the radius search (9.8). Plain Python: the same on SQLite and PostgreSQL.

Coordinates of the settlements of `seed_regions` come from `data/city_coordinates.csv` (source and licence are in
its header). A settlement without coordinates is only near itself.
"""
import csv
import math
from pathlib import Path

from django.core.cache import cache

from .places import normalize_place_name

COORDINATES_FILE = Path(__file__).resolve().parent / 'data' / 'city_coordinates.csv'
RADIUS_CHOICES_KM = (25, 50, 100, 200)
_EARTH_RADIUS_KM = 6371
_CACHE_KEY = 'local_listings:city_points'
# saving a City drops the cache; the lifetime covers bulk writes, which skip `save()`
_CACHE_SECONDS = 60 * 60


def haversine_km(a, b) -> float:
    """Great-circle distance between two (lat, lon) pairs in degrees."""
    lat_a, lon_a, lat_b, lon_b = map(math.radians, (*a, *b))
    h = (math.sin((lat_b - lat_a) / 2) ** 2
         + math.cos(lat_a) * math.cos(lat_b) * math.sin((lon_b - lon_a) / 2) ** 2)
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(h))


def city_points() -> dict:
    """{city id: (lat, lon, name)} of every settlement with coordinates, cached."""
    from .models import City

    points = cache.get(_CACHE_KEY)
    if points is None:
        rows = City.objects.exclude(latitude=None).exclude(longitude=None).values_list(
            'pk', 'latitude', 'longitude', 'name')
        points = {pk: (float(lat), float(lon), name) for pk, lat, lon, name in rows}
        cache.set(_CACHE_KEY, points, _CACHE_SECONDS)
    return points


def forget_city_points():
    cache.delete(_CACHE_KEY)


def nearby_cities(city_id: int, radius_km: int) -> dict:
    """{city id: distance in km} of the settlements within the radius, the chosen one included."""
    points = city_points()
    origin = points.get(city_id)
    if origin is None:
        return {city_id: 0.0}
    distances = {pk: haversine_km(origin[:2], point[:2]) for pk, point in points.items()}
    return {pk: km for pk, km in distances.items() if km <= radius_km}


def _read_coordinates() -> dict:
    """{(region, city) normalized names: (lat, lon)} of the data file."""
    with open(COORDINATES_FILE, encoding='utf-8', newline='') as fh:
        rows = csv.DictReader(line for line in fh if not line.startswith('#'))
        return {(normalize_place_name(row['region']), normalize_place_name(row['name'])): (row['lat'], row['lon'])
                for row in rows}


def fill_coordinates(city_model) -> int:
    """Fill the empty coordinates of the listed settlements; what an administrator entered stays.

    Only the major ones: after the registry import a village may bear the name of a town of the same region, and
    where two major ones do, neither is filled. Takes the model to work in a migration too.
    """
    coordinates = _read_coordinates()
    matches = {}
    for city in city_model.objects.filter(is_major=True).select_related('region'):
        key = (normalize_place_name(city.region.name), normalize_place_name(city.name))
        if key in coordinates:
            matches.setdefault(key, []).append(city)
    filled = []
    for key, cities in matches.items():
        if len(cities) == 1 and cities[0].latitude is None and cities[0].longitude is None:
            cities[0].latitude, cities[0].longitude = coordinates[key]
            filled.append(cities[0])
    city_model.objects.bulk_update(filled, ['latitude', 'longitude'])
    forget_city_points()
    return len(filled)
