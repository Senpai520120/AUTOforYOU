"""9.28: the hint from Opendatabot on a moderator's card; the network is always mocked."""

import logging
from datetime import timedelta
from unittest.mock import patch

import httpx
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.forms.models import model_to_dict
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from integrations.models import IntegrationHealth, RegistryOutcome
from local_listings.models import ListingRegistryCheck, LocalListing
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_local_listing, make_moderator, make_staff, make_user
from users.services import anonymize_user

_CARD = "admin:local_listings_pendinglocallistingproxy_change"
_CHECK = "admin:local_listings_pendinglocallistingproxy_registry_check"
_MAIN_CARD = "admin:local_listings_locallisting_change"
_MAIN_CHECK = "admin:local_listings_locallisting_registry_check"

_KEY = 'SECRET123456'
_VIN = "WVWZZZ1JZXW000001"
_PLATE = "AE0908IX"  # stored with Latin letters
_PLATE_CYRILLIC = "\u0410\u04150908\u0406\u0425"
_OWNER = "Тестовий Власник Петрович"
_DEBTOR = "ПП Тестовий Боржник, 00000000"

_WANTED = "Реєстр повідомляє: транспортний засіб у розшуку"
_NOT_WANTED = "Реєстр не повідомляє про розшук"
_UNKNOWN_CAR = "реєстр не має запису за цим держномером"
_OTHER_VIN = "реєстр повертає інший VIN"
_PLEDGED = "є записи за цим держномером"
_NOT_PLEDGED = "записів про обтяження за цим держномером немає"
_DOWN = "Сервіс реєстру недоступний, відповіді немає"
_NOT_CHECKED = "Перевірку не виконано."


def _response(status=200, *, json=None, content=None):
    kwargs = {"content": content} if content is not None else {"json": json}
    return httpx.Response(status, request=httpx.Request("GET", f"https://odb.test/x?apiKey={_KEY}"), **kwargs)


def _items(*items):
    return _response(json={"status": "ok", "data": {"count": len(items), "items": list(items)}})


def _car(wanted=0, vin=_VIN):
    return {"Wanted": wanted, "Vin": vin, "Number": _PLATE_CYRILLIC, "Owner": _OWNER}


def _record():
    return {"lmType": "застава", "subjectsDbt": _DEBTOR, "link": f"opendatabot.com/x?apiKey={_KEY}"}


def _register(passport, drorm):
    """httpx.get stand-in: one answer per method; an exception instance is raised."""

    def get(url, **kwargs):
        answer = {"tech-passport": passport, "drorm": drorm}[url.rsplit("/", 1)[1]]
        if isinstance(answer, Exception):
            raise answer
        return answer

    return get


@override_settings(OPENDATABOT_MODE="auto", OPENDATABOT_API_KEY=_KEY)
class RegistryCheckTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.listing = make_local_listing(make_user(), status=LocalListing.Status.PENDING, plate_number=_PLATE, vin=_VIN)
        cls.moderator = make_moderator()

    def setUp(self):
        super().setUp()
        self.client.force_login(self.moderator)
        patcher = patch("httpx.get")
        self.get = patcher.start()
        self.addCleanup(patcher.stop)
        self.answer(_items(_car()), _items())

    def answer(self, passport, drorm):
        self.get.side_effect = _register(passport, drorm)

    def check(self, listing=None, name=_CHECK):
        return self.client.post(reverse(name, args=[(listing or self.listing).pk]), follow=True)

    def card(self, listing=None, name=_CARD):
        return self.client.get(reverse(name, args=[(listing or self.listing).pk]))

    def outcomes(self):
        row = ListingRegistryCheck.objects.get(listing=self.listing)
        return row.wanted, row.encumbrance

    def age_result(self, **delta):
        ListingRegistryCheck.objects.update(checked_at=timezone.now() - timedelta(**delta))
        cache.clear()  # the pause between checks is long over

    # --- answers ---------------------------------------------------------------

    def test_wanted_and_encumbrance_are_shown_with_date_and_the_hint_note(self):
        self.answer(_items(_car(wanted=1)), _items(_record()))
        response = self.check()
        self.assertEqual(self.outcomes(), (RegistryOutcome.FOUND, RegistryOutcome.FOUND))
        row = ListingRegistryCheck.objects.get()
        self.assertEqual(row.source, "opendatabot")
        self.assertContains(response, _WANTED)
        self.assertContains(response, _PLEDGED)
        self.assertContains(response, "Це підказка, а не доказ")
        self.assertContains(response, timezone.localtime(row.checked_at).strftime("%d.%m.%Y %H:%M"))
        self.assertNotContains(response, _NOT_CHECKED)

    def test_request_follows_the_documented_api(self):
        self.check()
        self.assertEqual(
            [(call.args[0], call.kwargs["params"]) for call in self.get.call_args_list],
            [
                (f"https://opendatabot.com/api/v3/{method}", {"apiKey": _KEY, "number": _PLATE_CYRILLIC})
                for method in ("tech-passport", "drorm")
            ],
        )

    def test_clear_answer_and_no_encumbrance_records(self):
        response = self.check()
        self.assertEqual(self.outcomes(), (RegistryOutcome.CLEAR, RegistryOutcome.NOT_FOUND))
        self.assertContains(response, _NOT_WANTED)
        self.assertContains(response, _NOT_PLEDGED)
        self.assertNotContains(response, _DOWN)

    def test_unknown_car_is_not_found(self):
        for passport in (_items(), _response(404, json={"status": "error"})):
            with self.subTest(status=passport.status_code):
                ListingRegistryCheck.objects.all().delete()
                cache.clear()  # no pause between the cases
                self.answer(passport, _items())
                response = self.check()
                self.assertEqual(self.outcomes()[0], RegistryOutcome.NOT_FOUND)
                self.assertContains(response, _UNKNOWN_CAR)

    def test_failures_read_as_unavailable(self):
        failures = {
            "timeout": httpx.ConnectTimeout("timed out"),
            "402": _response(402, json={}),
            "403": _response(403, json={}),
            "500": _response(500, json={}),
            "broken json": _response(content=b'{"data":'),
            "no data": _response(json={"status": "error"}),
            "data is a list": _response(json={"data": []}),
            "items are not objects": _response(json={"data": {"items": ["x"]}}),
        }
        for name, failure in failures.items():
            with self.subTest(name):
                ListingRegistryCheck.objects.all().delete()
                cache.clear()  # no pause between the cases
                self.answer(failure, failure)
                response = self.check()
                self.assertEqual(self.outcomes(), (RegistryOutcome.UNAVAILABLE, RegistryOutcome.UNAVAILABLE))
                self.assertContains(response, _DOWN, count=2)
                self.assertNotContains(response, _NOT_WANTED)
                self.assertNotContains(response, _NOT_PLEDGED)

    def test_404_of_the_encumbrance_method_is_not_an_empty_answer(self):
        self.answer(_items(_car()), _response(404, json={}))
        self.check()
        self.assertEqual(self.outcomes(), (RegistryOutcome.CLEAR, RegistryOutcome.UNAVAILABLE))

    def test_unexpected_wanted_value_does_not_read_as_not_wanted(self):
        self.answer(_items(_car(wanted=None)), _items())
        self.check()
        self.assertEqual(self.outcomes()[0], RegistryOutcome.UNAVAILABLE)

    def test_wanted_flag_of_another_car_is_not_attributed_to_the_ad(self):
        self.answer(_items(_car(wanted=1, vin="WVWZZZ1JZXW999999")), _items())
        response = self.check()
        self.assertEqual(self.outcomes()[0], RegistryOutcome.OTHER_VIN)
        self.assertContains(response, _OTHER_VIN)
        self.assertNotContains(response, _WANTED)

    def test_the_car_with_the_vin_of_the_ad_is_picked(self):
        self.answer(_items(_car(wanted=1, vin="WVWZZZ1JZXW999999"), _car(vin=_VIN.lower())), _items())
        self.check()
        self.assertEqual(self.outcomes()[0], RegistryOutcome.CLEAR)

    def test_check_never_changes_the_listing(self):
        before = model_to_dict(LocalListing.objects.get(pk=self.listing.pk))
        self.answer(_items(_car(wanted=1)), _items(_record()))
        self.check()
        after = LocalListing.objects.get(pk=self.listing.pk)
        self.assertEqual(model_to_dict(after), before)
        self.assertEqual(after.updated_at, self.listing.updated_at)

    def test_main_listing_card_has_the_same_check(self):
        self.assertContains(self.card(name=_MAIN_CARD), reverse(_MAIN_CHECK, args=[self.listing.pk]))
        response = self.check(name=_MAIN_CHECK)
        self.assertRedirects(response, reverse(_MAIN_CARD, args=[self.listing.pk]))
        self.assertContains(response, _NOT_WANTED)

    # --- not performed ---------------------------------------------------------

    def test_opening_the_card_asks_nothing(self):
        response = self.card()
        self.assertContains(response, _NOT_CHECKED)
        self.assertContains(response, '<button type="submit">Перевірити в реєстрі</button>')
        self.get.assert_not_called()

    def test_without_key_or_when_switched_off_the_button_is_disabled(self):
        cases = (
            ({"OPENDATABOT_API_KEY": ""}, "немає OPENDATABOT_API_KEY"),
            ({"OPENDATABOT_API_KEY": "your_opendatabot_api_key"}, "немає OPENDATABOT_API_KEY"),
            ({"OPENDATABOT_MODE": "off"}, "OPENDATABOT_MODE=off"),
            ({"OPENDATABOT_MODE": "demo"}, "демо-режим, реєстр не опитується"),
        )
        for settings, reason in cases:
            with self.subTest(settings), self.settings(**settings):
                card = self.card()
                self.assertContains(card, '<button type="submit" disabled>')
                self.assertContains(card, reason)
                response = self.check()
                self.assertContains(response, "Перевірку не виконано: ")
                self.assertContains(response, _NOT_CHECKED)
        self.get.assert_not_called()
        self.assertFalse(ListingRegistryCheck.objects.exists())

    def test_without_plate_nothing_is_asked(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(plate_number="")
        response = self.check()
        self.assertContains(response, "в оголошенні немає держномера")
        self.get.assert_not_called()
        self.assertFalse(ListingRegistryCheck.objects.exists())

    # --- access ----------------------------------------------------------------

    def test_staff_without_the_right_gets_403_and_no_panel(self):
        staff = make_staff()
        staff.user_permissions.add(
            *Permission.objects.filter(
                codename__in=["view_pendinglocallistingproxy", "change_pendinglocallistingproxy"]
            )
        )
        self.client.force_login(staff)
        response = self.client.post(reverse(_CHECK, args=[self.listing.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertNotContains(self.card(), "Перевірити в реєстрі")
        self.get.assert_not_called()

    def test_right_to_moderate_without_the_right_to_see_ads_is_not_enough(self):
        staff = make_staff()
        staff.user_permissions.add(Permission.objects.get(codename="moderate_locallisting"))
        self.client.force_login(staff)
        self.assertEqual(self.client.post(reverse(_CHECK, args=[self.listing.pk])).status_code, 403)
        self.get.assert_not_called()

    def test_outsiders_are_sent_to_the_admin_login(self):
        url = reverse(_CHECK, args=[self.listing.pk])
        for user in (None, make_user()):
            with self.subTest(user=user):
                self.client.logout()
                if user:
                    self.client.force_login(user)
                response = self.client.post(url)
                self.assertRedirects(response, f"{reverse('admin:login')}?next={url}", fetch_redirect_response=False)
        self.get.assert_not_called()

    def test_get_does_not_ask(self):
        response = self.client.get(reverse(_CHECK, args=[self.listing.pk]))
        self.assertEqual(response.status_code, 405)
        self.get.assert_not_called()

    def test_post_without_csrf_token_is_refused(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.moderator)
        response = client.post(reverse(_CHECK, args=[self.listing.pk]))
        self.assertEqual(response.status_code, 403)
        self.get.assert_not_called()

    # --- reuse and limit -------------------------------------------------------

    def test_fresh_result_is_reused(self):
        self.check()
        self.age_result(hours=23)
        response = self.check()
        self.assertContains(response, "новий запит до реєстру не надсилався")
        self.assertEqual(self.get.call_count, 2)

    def test_day_old_result_is_asked_again(self):
        self.check()
        self.age_result(hours=25)
        self.check()
        self.assertEqual(self.get.call_count, 4)

    def test_unavailable_result_is_not_reused(self):
        self.answer(_items(_car()), _response(500, json={}))
        self.check()
        self.answer(_response(500, json={}), _items())
        self.assertContains(self.check(), "щойно перевіряли")  # a register that is down is not hammered
        self.assertEqual(self.get.call_count, 2)
        cache.clear()  # the pause is over
        self.check()
        # The first answer stays: only the register that was down is asked and paid for again.
        self.assertEqual(self.outcomes(), (RegistryOutcome.CLEAR, RegistryOutcome.NOT_FOUND))
        self.assertEqual(self.get.call_count, 3)

    def test_click_during_a_running_check_does_not_pay_twice(self):
        answer = _register(_items(_car()), _items())
        inner = []

        def get(url, **kwargs):
            if not inner:
                inner.append(None)
                inner[0] = self.check()
            return answer(url, **kwargs)

        self.get.side_effect = get
        self.check()
        self.assertContains(inner[0], "щойно перевіряли")
        self.assertEqual(self.get.call_count, 2)

    def test_paid_check_is_in_the_audit_log_a_reused_one_is_not(self):
        self.check()
        self.check()
        entry = AuditLog.objects.get(action="listing.registry_check")
        self.assertEqual((entry.actor, entry.target_id), (self.moderator, str(self.listing.pk)))

    def test_clear_answer_without_a_vin_says_so(self):
        self.answer(_items(_car(vin=None)), _items())
        response = self.check()
        self.assertEqual(self.outcomes()[0], RegistryOutcome.CLEAR_VIN_UNKNOWN)
        self.assertContains(response, "VIN не звірено")

    def test_result_is_deleted_with_the_personal_data_of_the_owner(self):
        self.check()
        anonymize_user(self.listing.owner)
        self.assertFalse(ListingRegistryCheck.objects.exists())
        self.assertTrue(LocalListing.objects.filter(pk=self.listing.pk).exists())

    def test_result_does_not_survive_a_change_of_plate_or_vin(self):
        for field, value in (("plate_number", "AA1111AA"), ("vin", "WVWZZZ1JZXW000002")):
            with self.subTest(field):
                cache.clear()
                self.check()
                LocalListing.objects.filter(pk=self.listing.pk).update(**{field: value})
                card = self.card()
                self.assertContains(card, _NOT_CHECKED)
                self.assertNotContains(card, _NOT_PLEDGED)

    def test_daily_limit_stops_further_requests(self):
        other = make_local_listing(make_user(), status=LocalListing.Status.PENDING, plate_number="AA2222AA")
        with patch("local_listings.registry_check.MAX_CHECKS_PER_DAY", 1):
            self.check()
            response = self.check(other)
        self.assertContains(response, "вичерпано добовий ліміт")
        self.assertEqual(self.get.call_count, 2)
        self.assertFalse(ListingRegistryCheck.objects.filter(listing=other).exists())

    def test_reused_result_does_not_spend_the_limit(self):
        other = make_local_listing(make_user(), status=LocalListing.Status.PENDING, plate_number="AA3333AA")
        with patch("local_listings.registry_check.MAX_CHECKS_PER_DAY", 2):
            self.check()
            self.check()
            self.check(other)
        self.assertTrue(ListingRegistryCheck.objects.filter(listing=other).exists())

    # --- personal data ---------------------------------------------------------

    def test_answer_is_not_stored_or_shown(self):
        self.answer(_items(_car(wanted=1)), _items(_record()))
        response = self.check()
        stored = str(ListingRegistryCheck.objects.values().get())
        for secret in (_OWNER, _DEBTOR, _KEY, _PLATE, _PLATE_CYRILLIC, _VIN):
            self.assertNotIn(secret, stored)
        self.assertNotContains(response, _OWNER)
        self.assertNotContains(response, _DEBTOR)
        self.assertNotContains(response, _KEY)

    def test_failures_are_logged_without_key_plate_or_vin(self):
        url = f"https://opendatabot.com/api/v3/drorm?apiKey={_KEY}&number={_PLATE_CYRILLIC}"
        self.answer(
            httpx.ConnectError(f"{_PLATE_CYRILLIC} {_VIN} {_OWNER} {url}"),
            _response(content=f"{_OWNER} {_PLATE_CYRILLIC}".encode()),
        )
        with self.assertLogs(level=logging.DEBUG) as logs:
            self.check()
        written = "\n".join(logs.output) + IntegrationHealth.objects.get(provider_key="opendatabot").last_error
        self.assertIn("ConnectError", written)
        for secret in (_OWNER, _KEY, _PLATE, _PLATE_CYRILLIC, _VIN):
            self.assertNotIn(secret, written)

    def test_public_listing_api_does_not_show_the_result(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.ACTIVE)
        url = reverse("local-listing-detail", args=[self.listing.pk])
        buyer = auth_client(make_user())
        before = buyer.get(url).json()
        ListingRegistryCheck.objects.create(
            listing=self.listing,
            wanted=RegistryOutcome.FOUND,
            encumbrance=RegistryOutcome.FOUND,
            source="opendatabot",
            car_key="x",
            checked_at=timezone.now(),
        )
        after = buyer.get(url).json()
        self.assertEqual(after, before)
        self.assertNotIn("registry_check", after)
