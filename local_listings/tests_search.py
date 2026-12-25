"""9.11: text search of the catalog (PostgreSQL), and the substring search other databases keep."""

from datetime import timedelta
from io import StringIO
from unittest import skipIf, skipUnless

from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from local_listings.models import City, LocalListing, Region
from local_listings.search import build_search_key, query_words, spelling_key
from saved_searches.models import SavedSearch
from saved_searches.tasks import _matching_listings
from tests.factories import make_catalog, make_local_listing, make_user
from vehicles.catalog import merge_makes
from vehicles.models import VehicleMakeAlias, VehicleModelAlias

URL = "/api/v1/local/listings/"
POSTGRES = connection.vendor == "postgresql"


class TestSearchWords(SimpleTestCase):
    def test_cyrillic_and_latin_spellings_share_a_key(self):
        for cyrillic, latin in (
            ("тойота", "Toyota"),
            ("камрі", "Camry"),
            ("мерседес", "Mercedes"),
            ("форд", "Ford"),
            ("фокус", "Focus"),
            ("хюндай", "Hyundai"),
            ("київ", "Kyiv"),
            ("лексус", "Lexus"),
            ("джип", "Jeep"),
        ):
            with self.subTest(latin=latin):
                self.assertEqual(spelling_key(cyrillic), spelling_key(latin))

    def test_name_is_stored_joined_and_split(self):
        self.assertEqual(build_search_key("Mazda", "CX-5"), " mazda ks 5 ks5 ")
        self.assertEqual(build_search_key("RAV4"), " rav4 rav 4 ")
        self.assertEqual(build_search_key("", ""), "")

    def test_query_words_are_limited_and_keep_decimals(self):
        self.assertEqual(query_words("Camry 2,5 в Києві"), ["camry", "2.5", "києві"])
        self.assertEqual(query_words("'; -- :* & |"), [])
        self.assertEqual(len(query_words(" ".join(f"w{i}" for i in range(20)))), 8)
        self.assertEqual(query_words("a" * 100), ["a" * 30])


class SearchCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        region = Region.objects.create(name="Київська область", slug="kyivska")
        cls.kyiv = City.objects.create(region=region, name="Київ", slug="kyiv")
        cls.lviv = City.objects.create(region=region, name="Львів", slug="lviv")
        cls.owner = make_user()

    def ad(self, make, model, city=None, **kw):
        city = city or self.kyiv
        return make_local_listing(self.owner, make=make, model=model, region=city.region, city=city, **kw)

    def search(self, text, **params):
        response = APIClient().get(URL, {"search": text, **params})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def found(self, text, **params):
        return [item["id"] for item in self.search(text, **params)["results"]]


class TestSearchKeyIsKept(SearchCase):
    def test_save_and_partial_save_update_the_key(self):
        ad = self.ad("Toyota", "Camry")
        self.assertEqual(ad.search_key, " toiota kamri kiv ")
        ad.city = self.lviv
        ad.save(update_fields=["city"])
        ad.refresh_from_db()
        self.assertEqual(ad.search_key, " toiota kamri lviv ")

    def test_merging_makes_updates_the_key(self):
        target, _ = make_catalog("Volkswagen", "Golf")
        source, model = make_catalog("Фольц", "Golf")
        ad = make_local_listing(self.owner, make_ref=source, model_ref=model, city=self.kyiv, region=self.kyiv.region)
        merge_makes(target, [source])
        ad.refresh_from_db()
        self.assertEqual(ad.search_key, " volksvagen golf kiv ")


    def test_linking_to_the_catalogue_updates_the_key(self):
        make, _ = make_catalog('Volkswagen', 'Golf')
        VehicleMakeAlias.objects.create(make=make, alias='vw')
        ad = self.ad('vw', 'Golf')
        call_command('link_listings_to_catalog', stdout=StringIO())
        ad.refresh_from_db()
        self.assertEqual((ad.make, ad.search_key), ('Volkswagen', ' volksvagen golf kiv '))


@skipIf(POSTGRES, "the substring search of other databases")
class TestSubstringSearch(SearchCase):
    def test_make_model_and_description_are_searched_as_before(self):
        camry = self.ad("Toyota", "Camry")
        other = self.ad("Honda", "Civic", description="Обмін на camry")
        self.ad("Skoda", "Fabia")
        self.assertEqual(self.found("amr"), [other.pk, camry.pk])
        data = self.search("toyta camry")
        self.assertEqual((data["count"], data["search_similar"]), (0, False))


@skipUnless(POSTGRES, "full text and trigram search need PostgreSQL")
class TestPostgresSearch(SearchCase):
    def test_cyrillic_query_finds_latin_names_exactly(self):
        camry = self.ad("Toyota", "Camry")
        self.ad("Toyota", "Corolla")
        data = self.search("тойота камрі")
        self.assertEqual([item["id"] for item in data["results"]], [camry.pk])
        self.assertFalse(data["search_similar"])

    def test_typo_is_matched_and_marked_as_similar(self):
        camry = self.ad("Toyota", "Camry")
        self.ad("Chevrolet", "Camaro")
        data = self.search("toyta camry")
        self.assertEqual([item["id"] for item in data["results"]], [camry.pk])
        self.assertTrue(data["search_similar"])

    def test_exact_matches_are_not_mixed_with_lookalikes(self):
        mazda = self.ad("Mazda", "6")
        lookalike = self.ad("Mazada", "6")
        self.assertEqual(self.found("mazda"), [mazda.pk])
        self.assertEqual(self.found("mazada"), [lookalike.pk])

    def test_engine_volume_and_fuel_words(self):
        wanted = self.ad("Toyota", "Camry", engine_cc=2494, fuel_type="diesel")
        self.ad("Toyota", "Camry", engine_cc=2494, fuel_type="petrol")
        self.ad("Toyota", "Camry", engine_cc=3456, fuel_type="diesel")
        self.assertEqual(self.found("Camry 2.5 дизель"), [wanted.pk])
        self.assertEqual(self.found("камрі 2,5 дизельний"), [wanted.pk])

    def test_year_city_and_word_start(self):
        kyiv = self.ad("Toyota", "Camry", year=2018)
        lviv = self.ad("Toyota", "Camry", city=self.lviv, year=2020)
        self.assertEqual(self.found("camry львів"), [lviv.pk])
        self.assertEqual(self.found("camry kyiv"), [kyiv.pk])
        self.assertEqual(self.found("camry 2018"), [kyiv.pk])
        self.assertEqual(self.found("amry"), [])

    def test_catalogue_aliases_including_two_words(self):
        make, model = make_catalog("Toyota", "Land Cruiser")
        VehicleMakeAlias.objects.create(make=make, alias="японець")
        VehicleModelAlias.objects.create(model=model, alias="крузак великий")
        ad = make_local_listing(self.owner, make_ref=make, model_ref=model, city=self.kyiv, region=self.kyiv.region)
        self.ad("Honda", "Civic")
        self.assertEqual(self.found("японець"), [ad.pk])
        self.assertEqual(self.found("крузак великий"), [ad.pk])

    def test_cyrillic_make_names_that_sound_unlike_the_latin_ones(self):
        ads = {}
        for make, model in (("Renault", "Duster"), ("Peugeot", "308"), ("Hyundai", "Tucson"), ("Porsche", "Macan")):
            make_ref, model_ref = make_catalog(make, model)
            ads[make] = self.ad(make, model, make_ref=make_ref, model_ref=model_ref).pk
        for text, make in (("рено", "Renault"), ("пежо", "Peugeot"), ("хендай", "Hyundai"), ("порше", "Porsche")):
            with self.subTest(text=text):
                self.assertEqual(self.found(text), [ads[make]])

    def test_description_words_by_their_beginning(self):
        ad = self.ad("Honda", "Civic", description="Нова сигналізація, один власник.")
        self.ad("Honda", "Accord", description="Без пробігу по Україні")
        self.assertEqual(self.found("сигналізац"), [ad.pk])

    def test_nonsense_and_special_characters_return_nothing(self):
        self.ad("Toyota", "Camry", description="Гарний стан")
        for text in ("asdfghjkl", "camry qzxwvu", "!!!", "'); DROP TABLE x; --", ":* & | ! ( )", "%_", "z" * 100):
            with self.subTest(text=text):
                self.assertEqual(self.found(text), [])
        self.assertEqual(APIClient().get(URL, {"search": "z" * 101}).status_code, 400)
        self.assertEqual(APIClient().get(URL, {"search": "a\x00"}).status_code, 400)

    def test_only_public_ads_and_no_vin(self):
        self.ad("Toyota", "Camry", status=LocalListing.Status.PENDING)
        self.ad("Toyota", "Camry", expires_at=timezone.now() - timedelta(days=1))
        self.assertEqual(self.found("camry"), [])
        self.assertEqual(self.found("toyta"), [])
        self.ad("Honda", "Civic", vin="1HGCM82633A004352")
        self.assertEqual(self.found("1HGCM82633A004352"), [])

    def test_relevance_only_without_a_chosen_ordering(self):
        named = self.ad("Toyota", "Camry")
        mentioned = self.ad("Honda", "Civic", description="Обміняю на camry")
        self.assertEqual(self.found("camry"), [named.pk, mentioned.pk])
        self.assertEqual(self.found("camry", ordering="-created_at"), [mentioned.pk, named.pk])

    def test_paid_top_stays_above_relevance_and_bump_does_not(self):
        named = self.ad("Toyota", "Camry")
        mentioned = self.ad("Honda", "Civic", description="Обміняю на camry", bumped_at=timezone.now())
        self.assertEqual(self.found("camry"), [named.pk, mentioned.pk])
        LocalListing.objects.filter(pk=mentioned.pk).update(promoted_until=timezone.now() + timedelta(days=1))
        self.assertEqual(self.found("camry"), [mentioned.pk, named.pk])

    def test_similar_search_keeps_the_other_filters(self):
        self.ad("Toyota", "Camry", year=2010)
        recent = self.ad("Toyota", "Camry", year=2020)
        self.assertEqual(self.found("toyta", year_min=2015), [recent.pk])

    def test_saved_search_never_matches_lookalikes(self):
        camry = self.ad("Toyota", "Camry")
        reader = make_user()  # own ads are never reported
        since = timezone.now() - timedelta(days=1)
        for text, expected in (("toyta camry", []), ("тойота камрі", [camry.pk])):
            with self.subTest(text=text):
                saved = SavedSearch.objects.create(
                    user=reader, name=text, filters={"search": text}, last_notified_at=since
                )
                matched = _matching_listings(saved)[0]
                self.assertEqual([ad.pk for ad in matched], expected)

    def test_both_indexes_serve_their_conditions(self):
        from local_listings.search import _description_match, description_vector

        self.ad("Toyota", "Camry", description="сигналізація")
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL enable_seqscan = off")
            cursor.execute("SET LOCAL enable_indexscan = off")
        by_name = LocalListing.objects.order_by().filter(search_key__contains=" kamri")
        by_text = (
            LocalListing.objects.order_by()
            .alias(description_vector=description_vector())
            .filter(_description_match("сигналізац"))
        )
        self.assertIn("ll_search_key_trgm", by_name.explain())
        self.assertIn("ll_description_fts", by_text.explain())
