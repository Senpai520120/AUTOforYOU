"""9.65: the origin of an imported car, the engine volume typed in litres, the number of doors. No network."""

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TransactionTestCase
from rest_framework.test import APITestCase

from tests.factories import REQUIRED_SPECS, auth_client, catalog_ids, make_local_listing, make_region_city, make_user
from users.export import build_user_export
from users.services import anonymize_user

from .filters import apply_local_listing_filters
from .models import LocalListing
from .serializers import VIN_NEEDED
from .validators import ENGINE_VOLUME_ERROR, engine_volume_to_cc, format_litres

URL = "/api/v1/local/listings/"
VIN = "1HGCM82633A004352"
LINK = "https://auction.example.com/lot/1"


class TestEngineVolume(SimpleTestCase):
    def test_litres_and_cubic_centimetres(self):
        for typed, cc in (
            ("1,6", 1600),
            ("1.6", 1600),
            ("1.598", 1598),
            ("1598", 1598),
            (" 2 ", 2000),
            ("1,6 л", 1600),
            ("500", 500),
            ("10", 10000),
        ):
            with self.subTest(typed=typed):
                self.assertEqual(engine_volume_to_cc(typed), cc)

    def test_not_a_volume(self):
        for typed in ("", "abc", "0", "-1", "nan", "inf", "100000", "1,6,0"):
            with self.subTest(typed=typed):
                with self.assertRaisesMessage(ValidationError, "від 0,5 до 10"):
                    engine_volume_to_cc(typed)

    def test_shown_with_one_decimal(self):
        for cc, shown in ((1598, "1,6"), (1600, "1,6"), (1450, "1,5"), (1249, "1,2"), (2000, "2,0")):
            with self.subTest(cc=cc):
                self.assertEqual(format_litres(cc), shown)


class FormCase(APITestCase):
    def setUp(self):
        cache.clear()  # listing creation is throttled per user id, and ids repeat between tests
        self.region, self.city = make_region_city()
        self.user = make_user()
        self.client = auth_client(self.user)

    def post(self, **kw):
        return self.client.post(
            URL,
            {
                **REQUIRED_SPECS,
                **catalog_ids(),
                "year": 2015,
                "mileage_km": 1000,
                "price": "5000",
                "currency": "USD",
                "fuel_type": "petrol",
                "transmission": "manual",
                "body_type": "sedan",
                "region": self.region.pk,
                "city": self.city.pk,
                "contact_phone": "+380501234567",
                "agreed_to_rules": True,
                "legal_confirmed": True,
                **kw,
            },
            format="json",
        )

    def patch(self, listing, **data):
        return self.client.patch(f"{URL}{listing.pk}/", data, format="json")

    def found(self, **params):
        queryset = apply_local_listing_filters(LocalListing.objects.all(), params)
        return set(queryset.values_list("pk", flat=True))


class TestImportOrigin(FormCase):
    def test_only_the_usa_needs_a_vin(self):
        self.assertEqual(self.post(import_origin="usa").json()["vin"], [VIN_NEEDED])
        for origin in ("europe", "korea"):
            with self.subTest(origin=origin):
                response = self.post(import_origin=origin)
                self.assertEqual(response.status_code, 201, response.content)
                listing = LocalListing.objects.get(pk=response.json()["id"])
                self.assertEqual((listing.import_origin, listing.imported_from_usa), (origin, False))

    def test_unknown_origin_is_refused(self):
        response = self.post(import_origin="china")
        self.assertEqual(response.status_code, 400)
        self.assertIn("import_origin", response.json())

    def test_the_old_column_mirrors_the_new_one(self):
        listing = make_local_listing(self.user, vin=VIN, import_origin="usa")
        stored = LocalListing.objects.filter(pk=listing.pk).values_list("imported_from_usa", flat=True)
        self.assertTrue(stored.get())
        listing.import_origin = "korea"
        listing.save(update_fields=["import_origin"])
        self.assertFalse(stored.get())

    def test_a_write_of_the_previous_release_wins(self):
        ticked = make_local_listing(self.user)
        unticked = make_local_listing(self.user, import_origin="usa", vin=VIN)
        LocalListing.objects.filter(pk=ticked.pk).update(imported_from_usa=True)
        LocalListing.objects.filter(pk=unticked.pk).update(imported_from_usa=False)
        self.assertEqual(LocalListing.objects.get(pk=ticked.pk).import_origin, "usa")
        self.assertEqual(LocalListing.objects.get(pk=unticked.pk).import_origin, "")

    def test_the_tick_of_the_previous_pages_is_still_accepted(self):
        response = self.post(imported_from_usa=True, vin=VIN)
        self.assertEqual(response.status_code, 201, response.content)
        listing = LocalListing.objects.get()
        self.assertEqual(listing.import_origin, "usa")
        self.assertEqual(self.patch(listing, imported_from_usa=False).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.import_origin, "")

    def test_an_old_untick_does_not_erase_another_origin(self):
        listing = make_local_listing(self.user, import_origin="korea")
        self.assertEqual(self.patch(listing, imported_from_usa=False).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.import_origin, "korea")

    def test_a_new_origin_goes_to_moderation_the_same_one_does_not(self):
        listing = make_local_listing(self.user, import_origin="korea")
        self.assertEqual(self.patch(listing, import_origin="korea").status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.ACTIVE)
        self.assertEqual(self.patch(listing, import_origin="europe").status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, LocalListing.Status.PENDING)

    def test_filter_and_old_parameter(self):
        usa = make_local_listing(self.user, import_origin="usa", vin=VIN).pk
        korea = make_local_listing(self.user, import_origin="korea").pk
        plain = make_local_listing(self.user).pk
        self.assertEqual(self.found(import_origin="korea"), {korea})
        self.assertEqual(self.found(imported_from_usa="true"), {usa})
        self.assertEqual(self.found(imported_from_usa="false"), {korea, plain})
        rows = self.client.get(URL, {"import_origin": "korea"}).json()["results"]
        self.assertEqual([(row["id"], row["import_origin"]) for row in rows], [(korea, "korea")])

    def test_saved_searches_keep_old_and_take_new_parameters(self):
        for filters in ({"imported_from_usa": "true"}, {"import_origin": "europe", "doors": "5"}):
            with self.subTest(filters=filters):
                response = self.client.post("/api/v1/saved-searches/", {"name": str(filters), "filters": filters}, format="json")
                self.assertEqual(response.status_code, 201, response.content)
                self.assertEqual(response.json()["filters"], filters)

    def test_export_has_it_and_anonymisation_erases_it(self):
        listing = make_local_listing(self.user, import_origin="usa", vin=VIN, doors=5)
        exported = build_user_export(self.user)["local_listings"][0]
        self.assertEqual((exported["import_origin"], exported["doors"]), ("usa", 5))
        self.assertTrue(anonymize_user(self.user))
        stored = LocalListing.objects.filter(pk=listing.pk).values_list("import_origin", "imported_from_usa")
        self.assertEqual(stored.get(), ("", False))


class TestEngineLimits(FormCase):
    def test_new_volume_is_checked(self):
        for volume in (100, 16000):
            with self.subTest(volume=volume):
                self.assertEqual(self.post(engine_cc=volume).json()["engine_cc"], [ENGINE_VOLUME_ERROR])
        self.assertEqual(self.post(engine_cc=1598).status_code, 201)

    def test_a_volume_saved_before_the_limits_does_not_block_an_edit(self):
        listing = make_local_listing(self.user, engine_cc=2)
        self.assertEqual(self.patch(listing, engine_cc=2, mileage_km=10).status_code, 200)
        self.assertEqual(self.patch(listing, engine_cc=3).status_code, 400)


class TestDoors(FormCase):
    def test_saved_validated_and_filtered(self):
        self.assertEqual(self.post(doors=6).status_code, 400)
        response = self.post(doors=3)
        self.assertEqual(response.status_code, 201, response.content)
        three = response.json()["id"]
        make_local_listing(self.user, doors=5)
        make_local_listing(self.user)
        LocalListing.objects.filter(pk=three).update(status=LocalListing.Status.ACTIVE)
        self.assertEqual(self.found(doors="3"), {three})
        self.assertEqual([row["doors"] for row in self.client.get(URL, {"doors": 3}).json()["results"]], [3])
        self.assertEqual(self.client.get(URL, {"doors": 6}).status_code, 400)

    def test_change_stays_published_like_the_body_type(self):
        listing = make_local_listing(self.user, doors=3)
        self.assertEqual(self.patch(listing, doors=5).status_code, 200)
        listing.refresh_from_db()
        self.assertEqual((listing.doors, listing.status), (5, LocalListing.Status.ACTIVE))


class TestOriginMigration(TransactionTestCase):
    BEFORE = ("local_listings", "0041_listing_growth_fields")
    AFTER = ("local_listings", "0043_backfill_import_origin")

    def setUp(self):
        leaves = MigrationExecutor(connection).loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(leaves))
        loader = MigrationExecutor(connection).loader
        # An app whose migrations need the newer listing would drag its columns into the previous release.
        other_apps = [
            node for node in leaves
            if node[0] != self.BEFORE[0] and self.AFTER not in loader.graph.forwards_plan(node)
        ]
        self.previous_release = loader.project_state([*other_apps, self.BEFORE]).apps.get_model(
            "local_listings", "LocalListing"
        )

    def test_ticks_become_usa_and_the_previous_release_can_still_write(self):
        owner = make_user()
        region, city = make_region_city()
        MigrationExecutor(connection).migrate([self.BEFORE])

        def old_insert(**kw):
            return self.previous_release.objects.create(
                owner_id=owner.pk,
                region_id=region.pk,
                city_id=city.pk,
                make="Toyota",
                model="Camry",
                year=2020,
                mileage_km=1,
                fuel_type="petrol",
                transmission="auto",
                body_type="sedan",
                price="1",
                **kw,
            ).pk

        ticked, plain = old_insert(imported_from_usa=True), old_insert()

        MigrationExecutor(connection).migrate([self.AFTER])
        late = old_insert(imported_from_usa=True)
        origins = dict(LocalListing.objects.values_list("pk", "import_origin"))
        self.assertEqual((origins[ticked], origins[plain], origins[late]), ("usa", "", ""))
        reread = LocalListing.objects.defer("external_id")  # added after AFTER: the column is not there yet
        self.assertEqual(reread.get(pk=late).import_origin, "usa")

        MigrationExecutor(connection).migrate([self.BEFORE])
        ticks = dict(self.previous_release.objects.values_list("pk", "imported_from_usa"))
        self.assertEqual(ticks, {ticked: True, plain: False, late: True})
