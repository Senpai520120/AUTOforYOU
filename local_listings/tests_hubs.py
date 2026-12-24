"""9.9: figures and addresses of the make / model / city pages of the private catalogue."""
from datetime import timedelta
from decimal import Decimal

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from local_listings.models import City, LocalListing, Region
from tests.base import CleanCacheTestCase
from tests.factories import make_catalog, make_local_listing, make_user
from vehicles.models import VehicleMake

HUB = '/api/v1/local/hub/'
HUBS = '/api/v1/local/hubs/'
Status = LocalListing.Status


def address(make, model=None, region=None, city=None):
    return {'make': make, 'model': model, 'region': region, 'city': city}


class HubTestData(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.toyota, cls.camry = make_catalog('Toyota', 'Camry')
        _, cls.corolla = make_catalog('Toyota', 'Corolla')
        cls.skoda, cls.fabia = make_catalog('Skoda', 'Fabia')
        region = Region.objects.create(name='Львівська область', slug='lvivska')
        cls.lviv = City.objects.create(region=region, name='Львів', slug='lviv')
        cls.stryi = City.objects.create(region=region, name='Стрий', slug='stryi')
        owner = make_user()

        def ad(model, city, price, year, status=Status.ACTIVE, **kw):
            return make_local_listing(
                owner, status, region=region, city=city, make_ref=model.make, model_ref=model,
                price=price, currency='USD', year=year, **kw)

        later = timezone.now() + timedelta(days=1)
        ad(cls.camry, cls.lviv, '8000', 2015)
        ad(cls.camry, cls.lviv, '21000.50', 2020, expires_at=later)
        ad(cls.camry, cls.stryi, '12000', 2018)
        ad(cls.corolla, cls.lviv, '9000', 2016)
        ad(cls.fabia, cls.stryi, '5000', 2012)
        # none of these may change a figure: every one is cheaper and older, or dearer and newer
        for status in (Status.SOLD, Status.PENDING, Status.HIDDEN, Status.BLOCKED, Status.REJECTED,
                       Status.DRAFT, Status.EXPIRED, Status.DELETED):
            ad(cls.camry, cls.lviv, '1', 1990, status)
        ad(cls.camry, cls.lviv, '999999', 2030, expires_at=timezone.now() - timedelta(minutes=1))

    def hub(self, **params):
        response = APIClient().get(HUB, params)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data


class TestHubFacts(HubTestData):
    def test_make_page_counts_only_published_ads(self):
        data = self.hub(make='toyota')
        self.assertEqual(data['count'], 4)
        self.assertEqual(Decimal(data['price_usd_min']), Decimal('8000'))
        self.assertEqual(Decimal(data['price_usd_max']), Decimal('21000.50'))
        self.assertEqual((data['year_min'], data['year_max']), (2015, 2020))
        self.assertIsNone(data['model'])
        self.assertIsNone(data['city'])
        self.assertEqual(data['models'], [
            {'slug': 'camry', 'name': 'Camry', 'count': 3}, {'slug': 'corolla', 'name': 'Corolla', 'count': 1}])
        self.assertEqual([(c['region_slug'], c['slug'], c['count']) for c in data['cities']],
                         [('lvivska', 'lviv', 3), ('lvivska', 'stryi', 1)])

    def test_model_and_city_pages_narrow_the_figures(self):
        model = self.hub(make='toyota', model='camry')
        self.assertEqual((model['count'], model['model']['slug'], model['model']['id']), (3, 'camry', self.camry.pk))
        city = self.hub(make='toyota', region='lvivska', city='stryi')
        self.assertEqual((city['count'], city['year_min'], city['year_max']), (1, 2018, 2018))
        self.assertEqual(city['city']['id'], self.stryi.pk)
        self.assertEqual(city['city']['region'], self.stryi.region_id)

    def test_nothing_about_sellers_is_answered(self):
        data = self.hub(make='toyota')
        self.assertEqual(set(data), {
            'make', 'model', 'city', 'count', 'indexable', 'price_usd_min', 'price_usd_max', 'year_min', 'year_max',
            'models', 'cities'})

    def test_other_spellings_answer_with_the_canonical_slugs(self):
        for text in ('Toyota', 'TOYOTA', 'тойота'):
            with self.subTest(text=text):
                self.assertEqual(self.hub(make=text)['make']['slug'], 'toyota')
        self.assertEqual(self.hub(make='toyota', model='CAMRY')['model']['slug'], 'camry')
        self.assertEqual(self.hub(make='toyota', region='LVIVSKA', city='Львів')['city']['slug'], 'lviv')

    def test_unknown_and_switched_off_names_are_404(self):
        VehicleMake.objects.filter(pk=self.skoda.pk).update(is_active=False)
        City.objects.filter(pk=self.stryi.pk).update(is_active=False)
        for params in (
            {'make': 'lada'}, {'make': 'skoda'}, {'make': 'toyota', 'model': 'fabia'},
            {'make': 'toyota', 'region': 'lvivska', 'city': 'odesa'},
            {'make': 'toyota', 'region': 'odeska', 'city': 'lviv'},
            {'make': 'toyota', 'region': 'lvivska', 'city': 'stryi'},
        ):
            with self.subTest(params=params):
                self.assertEqual(APIClient().get(HUB, params).status_code, 404)

    def test_incomplete_or_mixed_parameters_are_refused(self):
        for params in (
            {}, {'make': 'toyota', 'city': 'lviv'}, {'make': 'toyota', 'region': 'lvivska'},
            {'make': 'toyota', 'model': 'camry', 'region': 'lvivska', 'city': 'lviv'}, {'make': 'a' * 101},
        ):
            with self.subTest(params=params):
                self.assertEqual(APIClient().get(HUB, params).status_code, 400)

    def test_threshold_decides_indexing(self):
        self.assertTrue(self.hub(make='toyota', model='camry')['indexable'])
        self.assertFalse(self.hub(make='toyota', model='corolla')['indexable'])

    def test_empty_page_has_no_figures(self):
        make_catalog('Audi', 'A4')
        data = self.hub(make='audi')
        self.assertEqual((data['count'], data['indexable'], data['price_usd_min'], data['year_min']),
                         (0, False, None, None))

    def test_answer_is_cached_for_a_while(self):
        self.assertIn('max-age=', APIClient().get(HUB, {'make': 'toyota'})['Cache-Control'])

    def test_query_count_does_not_grow_with_the_ads(self):
        client = APIClient()
        with self.assertNumQueries(5):  # make, city, figures, models, cities
            client.get(HUB, {'make': 'toyota', 'region': 'lvivska', 'city': 'lviv'})
        owner = make_user()
        for i in range(5):
            _, model = make_catalog('Toyota', f'Model {i}')
            make_local_listing(owner, make_ref=self.toyota, model_ref=model)
        with self.assertNumQueries(5):
            client.get(HUB, {'make': 'toyota', 'region': 'lvivska', 'city': 'lviv'})


class TestMakeLinkOfAnAd(HubTestData):
    def make_slug(self, ad):
        response = APIClient().get(f'/api/v1/local/listings/{ad.pk}/')
        self.assertEqual(response.status_code, 200)
        return response.data['make_slug']

    def test_ad_names_the_address_of_its_make(self):
        self.assertEqual(self.make_slug(make_local_listing(make_user(), make_ref=self.toyota)), 'toyota')

    def test_ad_outside_the_catalogue_of_makes_has_none(self):
        self.assertIsNone(self.make_slug(make_local_listing(make_user(), make_ref=None, model_ref=None)))


class TestHubList(HubTestData):
    def results(self):
        response = APIClient().get(HUBS)
        self.assertEqual(response.status_code, 200)
        return response.data['results']

    def test_only_pages_with_enough_published_ads(self):
        # Corolla, Skoda and Stryi have too few; the sold and expired Camry ads in Lviv do not count
        self.assertEqual(self.results(), [
            address('toyota'), address('toyota', model='camry'), address('toyota', region='lvivska', city='lviv')])

    @override_settings(LOCAL_HUB_MIN_ADS=4)
    def test_threshold_is_a_setting(self):
        self.assertEqual(self.results(), [address('toyota')])

    def test_switched_off_make_and_city_are_left_out(self):
        City.objects.filter(pk=self.lviv.pk).update(is_active=False)
        self.assertEqual(self.results(), [address('toyota'), address('toyota', model='camry')])
        VehicleMake.objects.filter(pk=self.toyota.pk).update(is_active=False)
        self.assertEqual(self.results(), [])

    def test_query_count(self):
        with self.assertNumQueries(3):
            APIClient().get(HUBS)


@override_settings(C2C_ENABLED=False)
class TestHubsOfClosedCatalogue(HubTestData):
    def test_both_endpoints_are_404(self):
        self.assertEqual(APIClient().get(HUB, {'make': 'toyota'}).status_code, 404)
        self.assertEqual(APIClient().get(HUBS).status_code, 404)
