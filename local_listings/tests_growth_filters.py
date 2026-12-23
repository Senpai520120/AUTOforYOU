"""9.8: engine volume, photos, seller type and several makes; the catalog and saved searches match alike."""
from django.http import QueryDict
from django.test import TestCase
from rest_framework.test import APIClient

from local_listings.filters import apply_local_listing_filters
from local_listings.models import LocalListing, LocalListingImage
from saved_searches.models import SavedSearch
from saved_searches.serializers import normalize_saved_filters
from tests.factories import make_catalog, make_dealer, make_local_listing, make_user

URL = '/api/v1/local/listings/'


class TestGrowthFilters(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.toyota, cls.camry = make_catalog('Toyota', 'Camry')
        cls.skoda, fabia = make_catalog('Skoda', 'Fabia')
        cls.audi, a4 = make_catalog('Audi', 'A4')
        private = make_user()
        dealer = make_dealer()
        cls.small = make_local_listing(private, engine_cc=1400, make_ref=cls.toyota, model_ref=cls.camry)
        cls.middle = make_local_listing(dealer, engine_cc=2000, seller_type='dealer',
                                        make_ref=cls.skoda, model_ref=fabia)
        # posted as a dealer, but the owner is not verified (any more): shown as a private seller
        cls.big = make_local_listing(private, engine_cc=3000, seller_type='dealer', make_ref=cls.audi, model_ref=a4)
        cls.no_volume = make_local_listing(private, engine_cc=None)
        for _ in range(2):
            LocalListingImage.objects.create(listing=cls.small, source_url='https://img.example.com/1.jpg')
        LocalListingImage.objects.create(listing=cls.middle, image='local_listings/x.jpg')
        LocalListingImage.objects.create(listing=cls.big)  # neither a file nor a link: nothing to show

    def _ids(self, query):
        response = APIClient().get(f'{URL}?{query}')
        self.assertEqual(response.status_code, 200, response.data)
        return sorted(item['id'] for item in response.data['results'])

    def _expect(self, query, *ads):
        self.assertEqual(self._ids(query), sorted(ad.pk for ad in ads))

    def test_engine_volume_bounds_are_inclusive_and_drop_ads_without_volume(self):
        self._expect('engine_cc_min=2000', self.middle, self.big)
        self._expect('engine_cc_max=2000', self.small, self.middle)
        self._expect('engine_cc_min=1500&engine_cc_max=2500', self.middle)

    def test_with_photos_keeps_each_ad_once(self):
        self._expect('with_photos=true', self.small, self.middle)

    def test_seller_type_follows_the_public_badge(self):
        self._expect('seller_type=dealer', self.middle)
        self._expect('seller_type=private', self.small, self.big, self.no_volume)

    def test_several_makes_as_a_list_or_repeated(self):
        self._expect(f'make_id={self.toyota.pk},{self.skoda.pk}', self.small, self.middle)
        self._expect(f'make_id={self.toyota.pk}&make_id={self.audi.pk}', self.small, self.big)
        self._expect(f'make_id=&make_id={self.audi.pk}', self.big)
        self._expect(f'make_id={self.skoda.pk}', self.middle)

    def test_model_narrows_several_makes(self):
        self._expect(f'make_id={self.toyota.pk},{self.skoda.pk}&model_id={self.camry.pk}', self.small)

    def test_model_text_is_not_tied_to_the_first_of_several_makes(self):
        skoda, combi = make_catalog('Skoda', 'Camry Combi')
        other = make_local_listing(self.small.owner, make_ref=skoda, model_ref=combi, model='Camry Combi')
        self._expect(f'make_id={self.toyota.pk},{skoda.pk}&model=Camry', self.small, other)

    def test_invalid_values_are_rejected(self):
        for query, field in (
            ('engine_cc_min=abc', 'engine_cc_min'), ('engine_cc_max=-1', 'engine_cc_max'),
            ('engine_cc_max=100001', 'engine_cc_max'), ('with_photos=false', 'with_photos'),
            ('seller_type=shop', 'seller_type'), ('make_id=1,abc', 'make_id'), ('make_id=1,', 'make_id'),
            ('make_id=0', 'make_id'), (f'make_id={2**31}', 'make_id'),
            ('make_id=' + ','.join(map(str, range(1, 12))), 'make_id'),
        ):
            with self.subTest(query=query):
                response = APIClient().get(f'{URL}?{query}')
                self.assertEqual(response.status_code, 400)
                self.assertEqual(list(response.data), [field])

    def test_saved_search_stores_and_matches_like_the_catalog(self):
        filters = {
            'make_id': f'{self.toyota.pk},{self.skoda.pk},{self.toyota.pk}', 'engine_cc_min': 1500,
            'with_photos': 'true', 'seller_type': 'dealer',
        }
        client = APIClient()
        client.force_authenticate(make_user())
        response = client.post('/api/v1/saved-searches/', {'name': 'S', 'filters': filters}, format='json')

        self.assertEqual(response.status_code, 201, response.data)
        stored = SavedSearch.objects.get(pk=response.data['id']).filters
        self.assertEqual(stored, {
            'make_id': f'{self.toyota.pk},{self.skoda.pk}', 'engine_cc_min': '1500',
            'with_photos': 'true', 'seller_type': 'dealer',
        })
        matched = apply_local_listing_filters(LocalListing.objects.all(), normalize_saved_filters(stored))
        self.assertEqual([ad.pk for ad in matched], [self.middle.pk])

    def test_repeated_make_id_from_a_query_dict(self):
        params = QueryDict(f'make_id={self.toyota.pk}&make_id={self.audi.pk}')
        matched = apply_local_listing_filters(LocalListing.objects.all(), params)
        self.assertEqual(sorted(ad.pk for ad in matched), sorted([self.small.pk, self.big.pk]))
