"""9.8: «city + N km» in the catalogue of private ads, saved searches and the coordinates of the settlements."""
from decimal import Decimal
from io import StringIO

from django.core.management import call_command

from local_listings.filters import apply_local_listing_filters
from local_listings.geo import city_points, fill_coordinates, haversine_km, nearby_cities
from local_listings.models import City, LocalListing, Region
from notifications.models import Notification
from saved_searches.models import SavedSearch
from saved_searches.serializers import normalize_saved_filters
from saved_searches.tasks import check_saved_searches
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_local_listing, make_user

URL = '/api/v1/local/listings/'
LVIV = ('49.83826', '24.02324')


def _city(region, name, point=(None, None), **kw):
    return City.objects.create(region=region, name=name, slug=f'c{City.objects.count()}',
                               latitude=point[0], longitude=point[1], **kw)


class TestRadiusFilter(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        lviv_region = Region.objects.create(name='Перша область', slug='first')
        other_region = Region.objects.create(name='Друга область', slug='second')
        cls.lviv = _city(lviv_region, 'Львів', LVIV)
        cls.near = _city(lviv_region, 'Винники', ('49.81561', '24.12996'))  # about 8 km
        cls.across = _city(other_region, 'Стрий', ('49.25603', '23.85047'))  # about 66 km, another region
        cls.far = _city(other_region, 'Київ', ('50.45466', '30.52380'))
        cls.unknown = _city(lviv_region, 'Без координат')
        cls.lviv_region = lviv_region
        owner = make_user()
        cls.ads = {
            city: make_local_listing(owner, region=city.region, city=city)
            for city in (cls.lviv, cls.near, cls.across, cls.far, cls.unknown)
        }

    def _results(self, query):
        response = self.client.get(f'{URL}?{query}')
        self.assertEqual(response.status_code, 200, response.content)
        return {item['id']: item for item in response.json()['results']}

    def _expect(self, query, *cities):
        self.assertEqual(sorted(self._results(query)), sorted(self.ads[city].pk for city in cities))

    def test_haversine_matches_a_known_distance(self):
        kyiv = (50.45466, 30.52380)
        self.assertAlmostEqual(haversine_km((49.83826, 24.02324), kyiv), 468, delta=3)

    def test_radius_takes_the_cities_inside_the_circle(self):
        self._expect(f'city={self.lviv.pk}&radius_km=25', self.lviv, self.near)
        self._expect(f'city={self.lviv.pk}&radius_km=100', self.lviv, self.near, self.across)

    def test_without_radius_only_the_city(self):
        self._expect(f'city={self.lviv.pk}', self.lviv)

    def test_region_of_the_chosen_city_does_not_cut_the_circle(self):
        self._expect(f'region={self.lviv_region.pk}&city={self.lviv.pk}&radius_km=100',
                     self.lviv, self.near, self.across)

    def test_a_city_without_coordinates_is_only_itself(self):
        self._expect(f'city={self.unknown.pk}&radius_km=200', self.unknown)

    def test_radius_without_city_selects_nothing_away(self):
        self._expect('radius_km=25', self.lviv, self.near, self.across, self.far, self.unknown)

    def test_radius_outside_the_list_is_rejected(self):
        response = self.client.get(f'{URL}?city={self.lviv.pk}&radius_km=30')
        self.assertEqual(response.status_code, 400)
        self.assertIn('radius_km', response.json())

    def test_works_with_other_filters_and_sorting(self):
        LocalListing.objects.filter(pk=self.ads[self.near].pk).update(year=2001, price='1')
        results = self.client.get(f'{URL}?city={self.lviv.pk}&radius_km=100&year_min=2010&ordering=price').json()
        self.assertEqual(results['count'], 2)

    def test_cards_tell_the_distance_between_cities(self):
        results = self._results(f'city={self.lviv.pk}&radius_km=100')
        across, own = results[self.ads[self.across].pk], results[self.ads[self.lviv].pk]
        self.assertEqual((across['distance_km'], across['distance_from']), (66, 'Львів'))
        self.assertEqual((own['distance_km'], own['distance_from']), (None, None))

    def test_no_distance_outside_a_radius_search(self):
        item = self._results(f'city={self.near.pk}')[self.ads[self.near].pk]
        self.assertIsNone(item['distance_km'])

    def test_moving_a_city_is_seen_at_once(self):
        self.assertNotIn(self.far.pk, nearby_cities(self.lviv.pk, 25))
        self.far.latitude, self.far.longitude = LVIV
        self.far.save()
        self.assertIn(self.far.pk, nearby_cities(self.lviv.pk, 25))

    def test_coordinates_are_read_once(self):
        city_points()
        with self.assertNumQueries(0):
            nearby_cities(self.lviv.pk, 100)

    def test_saved_search_keeps_the_radius_and_drops_it_without_a_city(self):
        self.assertEqual(normalize_saved_filters({'city': str(self.lviv.pk), 'radius_km': '50'}),
                         {'city': str(self.lviv.pk), 'radius_km': '50'})
        self.assertEqual(normalize_saved_filters({'radius_km': '50'}), {})

    def test_saved_search_matches_the_same_ads(self):
        params = normalize_saved_filters({'city': str(self.lviv.pk), 'radius_km': '25'})
        found = apply_local_listing_filters(LocalListing.objects.all(), params)
        self.assertEqual(set(found), {self.ads[self.lviv], self.ads[self.near]})

    def test_notifier_reports_a_new_ad_from_inside_the_circle_only(self):
        buyer = make_user()
        search = SavedSearch.objects.create(
            user=buyer, name='Навколо Львова', notify=True,
            filters={'city': str(self.lviv.pk), 'radius_km': '25'})
        SavedSearch.objects.filter(pk=search.pk).update(created_at=self.ads[self.lviv].created_at.replace(year=2000))
        check_saved_searches()
        links = set(Notification.objects.filter(user=buyer).values_list('link', flat=True))
        self.assertEqual(links, {f'/local/{self.ads[self.lviv].pk}', f'/local/{self.ads[self.near].pk}'})

    def test_saved_searches_name_their_cities_in_one_query(self):
        buyer = make_user()
        for city in (self.lviv, self.across):
            SavedSearch.objects.create(user=buyer, name=city.name, filters={'city': str(city.pk)})
        SavedSearch.objects.create(user=buyer, name='без міста', filters={})
        client = auth_client(buyer)
        response = client.get('/api/v1/saved-searches/')
        self.assertEqual(response.status_code, 200)
        names = {row['name']: row['city_name'] for row in response.json()['results']}
        self.assertEqual(names, {'Львів': 'Львів', 'Стрий': 'Стрий', 'без міста': ''})


class TestCityCoordinates(CleanCacheTestCase):
    def _point(self, region, name):
        city = City.objects.get(region__name=region, name=name)
        return city.latitude, city.longitude

    def test_city_seed_fills_them(self):
        call_command('seed_regions', stdout=StringIO())
        self.assertEqual(self._point('Львівська область', 'Львів'), (Decimal(LVIV[0]), Decimal(LVIV[1])))
        # the data file has no row for the ambiguous name
        self.assertEqual(self._point('Миколаївська область', 'Жовтневе'), (None, None))

    def test_only_empty_coordinates_of_the_listed_town_are_filled(self):
        lviv = Region.objects.create(name='Львівська область', slug='lviv')
        kyiv = Region.objects.create(name='Київська область', slug='kyiv')
        edited = _city(lviv, 'Стрий', ('1.00000', '2.00000'), is_major=True)
        village = _city(lviv, 'Львів')
        elsewhere = _city(kyiv, 'Дрогобич', is_major=True)
        town = _city(lviv, 'Броди', is_major=True)
        self.assertEqual(fill_coordinates(City), 1)
        for city in (edited, village, elsewhere, town):
            city.refresh_from_db()
        self.assertEqual(edited.latitude, Decimal('1.00000'))
        self.assertIsNone(village.latitude)
        self.assertIsNone(elsewhere.latitude)
        self.assertIsNotNone(town.latitude)

    def test_two_major_places_of_one_name_are_not_guessed(self):
        lviv = Region.objects.create(name='Львівська область', slug='lviv')
        _city(lviv, 'Броди', is_major=True)
        _city(lviv, 'Броди', is_major=True)
        self.assertEqual(fill_coordinates(City), 0)
