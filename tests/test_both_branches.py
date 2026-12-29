"""Both answers of a condition that could be reversed without a red test (live `AddNot` mutants)."""
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from core import launch
from core.secret_key import _dev_key
from favorites.models import Favorite
from favorites.serializers import FavoriteSerializer
from integrations.base import MODE_REAL
from landings.serializers import SelectionDetailSerializer
from leads import exports
from leads.serializers import BrokerStatusChangeSerializer
from listings.lifecycle import mark_unavailable
from listings.models import Listing, ListingAvailability
from listings.serializers import ListingSerializer
from local_listings import dealer_limits, filters, throttles
from local_listings import services as ads
from local_listings import tasks as ad_tasks
from local_listings.models import ContactView, LocalListing, LocalListingImage
from messaging.models import Conversation
from pricing.models import CustomsCalcRule, UaDeliveryRate
from reports.models import Report
from reports.views import ReportCreateView
from saved_searches import emails as search_emails
from services.models import ProReview
from shipments.models import Shipment, TrackingEvent
from shipments.serializers import ShipmentListSerializer, ShipmentSerializer
from shipments.services import apply_event_status
from tests.base import CleanCacheTestCase
from tests.factories import (
    make_admin_role,
    make_dealer,
    make_listing,
    make_local_listing,
    make_user,
    make_vehicle,
)
from users import emails, export
from users import services as accounts
from vehicles.models import VehicleImage, VehicleMake


class SavedAdTests(CleanCacheTestCase):
    def test_a_card_of_either_kind(self):
        user, view = make_user(), FavoriteSerializer(context={})
        ad = make_local_listing(user, price=100, currency='EUR')
        lot = make_listing(make_vehicle(), user, price=Decimal(200))
        VehicleImage.objects.create(vehicle=lot.vehicle, source_url='https://a.test/1.jpg')
        for row, url, title, price, currency in (
            (Favorite(local_listing=ad), f'/local/{ad.pk}', f'{ad.make} {ad.model} {ad.year}', 100, 'EUR'),
            (Favorite(imported_listing=lot), f'/listings/{lot.pk}', f'{lot.vehicle.make} {lot.vehicle.model} {lot.vehicle.year}', 200, lot.currency),
            (Favorite(), '/', '', None, None),
        ):
            with self.subTest(url=url):
                self.assertEqual([view.get_url(row), view.get_title(row), view.get_price(row), view.get_currency(row)], [url, title, price, currency])
        self.assertEqual(view.get_image_url(Favorite(imported_listing=lot)), 'https://a.test/1.jpg')

    def test_which_photo(self):
        def photo(url, main=False):
            return SimpleNamespace(is_primary=main, image=SimpleNamespace(url=url))
        view = FavoriteSerializer(context={})
        for photos, shown in (([], None), ([photo('/1')], '/1'), ([photo('/1'), photo('/2')], '/1'), ([photo('/1'), photo('/2', True)], '/2')):
            with self.subTest(photos=len(photos), shown=shown):
                self.assertEqual(view._photo_url(photos), shown)
        view = FavoriteSerializer(context={'request': SimpleNamespace(build_absolute_uri=lambda url: 'https://a.test' + url)})
        self.assertEqual(view._photo_url([photo('/1')]), 'https://a.test/1')


class LotTests(CleanCacheTestCase):
    def test_urgent_sale(self):
        now = timezone.now()
        for marked, until, active in ((False, None, False), (False, now + timedelta(1), False), (True, None, True), (True, now + timedelta(1), True), (True, now - timedelta(1), False)):
            with self.subTest(marked=marked, until=until):
                self.assertIs(ListingSerializer().get_is_express_active(Listing(is_express_buyout=marked, express_buyout_until=until)), active)

    def test_people_are_told_once_about_a_lost_lot(self):
        lot = make_listing(make_vehicle(), make_user())
        for told in (True, False):
            with self.subTest(told=told), patch('listings.lifecycle._notify_favorites') as tell, self.captureOnCommitCallbacks(execute=True):
                self.assertIs(mark_unavailable(lot.pk, ListingAvailability.SOLD), told)
            self.assertIs(tell.called, told)

    def test_a_shipment_moves_only_forward(self):
        states = Shipment.Status.values
        for now, event, after in ((states[0], states[1], states[1]), (states[2], states[1], states[2])):
            shipment = Shipment.objects.create(container_no=f'MSCU{states.index(now)}234567'[:11], status=now)
            step = TrackingEvent(shipment=shipment, status=event)
            with self.subTest(now=now):
                apply_event_status(step)
                self.assertEqual((step.shipment.status, Shipment.objects.get(pk=shipment.pk).status), (after, after))

    def test_cars_of_a_shipment(self):
        shipment = Shipment.objects.create(container_no='MSCU7654321')
        for view in (ShipmentListSerializer(), ShipmentSerializer()):
            with self.subTest(view=type(view).__name__):
                with self.assertNumQueries(1):
                    self.assertEqual(view.get_vehicle_count(shipment), 0)
                with self.assertNumQueries(0):
                    self.assertEqual(view.get_vehicle_count(SimpleNamespace(_prefetched_objects_cache={'vehicles': [1, 2]})), 2)


class AdTests(CleanCacheTestCase):
    def test_words_to_a_dealer_whose_partner_mark_is_gone(self):
        for paid, told in ((None, True), ('row', False)):
            dealer = make_dealer(is_partner_dealer=True)
            with self.subTest(paid=paid), patch('local_listings.dealer_limits.live_subscription', return_value=paid), patch('local_listings.dealer_limits.notify') as notify, \
                    patch('local_listings.dealer_limits.log_action') as log:
                self.assertIs(dealer_limits.set_partner(dealer, False, None), True)
                self.assertIs(notify.called, told)
                self.assertEqual(log.call_args.kwargs['before'], {'partner': True})

    def test_words_about_an_ended_package(self):
        for partner in (True, False):
            dealer = make_dealer(is_partner_dealer=partner)
            with self.subTest(partner=partner), patch('local_listings.dealer_limits.close_periods', return_value=[1]), patch('local_listings.dealer_limits.notify') as notify:
                dealer_limits.end_plans(dealer, make_admin_role(), 'x')
                self.assertIs('звичайного ліміту' in notify.call_args.kwargs['override'][1], not partner)

    def test_given_rates_are_used(self):
        make_local_listing(make_user(), price=10, currency='USD')
        with patch('local_listings.filters.catalog_rates', return_value=({'USD': Decimal(40)}, None)):
            self.assertEqual([filters.annotate_price_uah(LocalListing.objects.all(), rates).get().price_uah for rates in (None, {'USD': Decimal(50)}, {})], [400, 500, None])

    def test_telegram_button_only_for_an_approved_ad(self):
        ad = make_local_listing(make_user())
        for approved in (True, False):
            with self.subTest(approved=approved), patch('integrations.tasks.send_notification.delay') as sent:
                ads._notify_owner(ad, approved=approved)
                self.assertEqual('listing_id' in sent.call_args.kwargs, approved)

    def test_packages_wait_for_the_section(self):
        for opened in (True, False):
            with self.subTest(opened=opened), patch('local_listings.tasks.c2c_enabled', return_value=opened), patch('local_listings.dealer_limits.send_plan_notices', return_value={}) as send:
                ad_tasks.notify_dealer_plan_ends()
                self.assertIs(send.called, opened)

    def test_guest_limits_are_for_guests(self):
        for throttle in (throttles.GuestAnonThrottle, throttles.GuestContactThrottle):
            for user, limited in ((None, True), (AnonymousUser(), True), (make_user(), False)):
                with self.subTest(throttle=throttle.__name__, limited=limited), patch('local_listings.throttles.ip_hash', return_value='h'), \
                        patch.object(throttle, 'get_rate', return_value='1/day'):
                    self.assertIs(throttle().get_cache_key(SimpleNamespace(user=user, META={'REMOTE_ADDR': '1.1.1.1'}, headers={}), None) is not None, limited)


class NameTests(SimpleTestCase):
    """Names in the admin: the staff tells rows apart by them."""

    def test_rows(self):
        day = date(2026, 1, 1)
        for row, text in (
            (ContactView(is_guest=True, ip_hash='abcdefghij', listing_id=5), 'гість abcdefgh → оголошення #5'), (ContactView(user_id=7, listing_id=5), '#7 → оголошення #5'),
            (Conversation(pk=1, direct_key='x'), 'Conversation #1 — direct'), (Conversation(pk=1, local_listing=LocalListing(make='A', model='B', year=2020)), None),
            (UaDeliveryRate(destination='Київ', eu_port='Gdynia', cost_usd=5), 'Київ (з Gdynia): $5'), (UaDeliveryRate(destination='Київ', quote_on_request=True), 'Київ: уточнюйте'),
            (CustomsCalcRule(valid_from=day, confirmed_by_broker=True), 'Правило розмитнення з 2026-01-01 (✓ звірено)'),
            (CustomsCalcRule(valid_from=day), 'Правило розмитнення з 2026-01-01 (не звірено)'),
        ):
            with self.subTest(row=type(row).__name__, text=text):
                if text:
                    self.assertEqual(str(row), text)
                else:
                    self.assertNotIn('direct', str(row))
        person = get_user_model()(email='a@a.test')
        self.assertIn('оголошення #5', str(Report(reporter=person, listing_id=5)))
        self.assertIn('відгук про майстра #5', str(Report(reporter=person, pro_review_id=5)))

    def test_values_of_answers(self):
        view = BrokerStatusChangeSerializer()
        self.assertEqual([view.get_to_status_display(SimpleNamespace(to_status=status)) for status in ('zzz', 'aaa')], ['zzz', 'aaa'])
        self.assertNotEqual(view.get_to_status_display(SimpleNamespace(to_status='new')), 'new')
        self.assertEqual([exports._dt(value) for value in (None, datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC))], ['', '2026-01-02 03:04:05'])
        for limit, shown in ((None, None), (5000, '5000')):
            pair = (SimpleNamespace(max_total_usd=limit, intro=''), [])
            with self.subTest(limit=limit), patch('landings.serializers.SelectionListSerializer.to_representation', return_value={}):
                self.assertEqual(SelectionDetailSerializer().to_representation(pair)['max_total_usd'], shown)

    def test_wait_of_a_complaint(self):
        from rest_framework.exceptions import Throttled
        from rest_framework.throttling import ScopedRateThrottle
        for wait, seconds in ((None, None), (0.2, 1), (5.9, 5)):
            throttle = MagicMock(spec=ScopedRateThrottle)
            throttle.allow_request.return_value, throttle.wait.return_value = False, wait
            with self.subTest(wait=wait), patch.object(ReportCreateView, 'get_throttles', return_value=[throttle]), self.assertRaises(Throttled) as refused:
                ReportCreateView().check_throttles(None)
            self.assertEqual(refused.exception.wait, seconds)


class LetterTests(CleanCacheTestCase):
    def test_subjects(self):
        user = make_user()
        for send, yes, no in (
            (lambda flag: emails.send_sign_in_method_notice(user, 'x', connected=flag), 'підключено', 'відключено'),
            (lambda flag: emails.send_telegram_linked_notice(user, replaced=flag), 'змінено', 'прив\'язано'),
        ):
            for flag in (True, False):
                with self.subTest(word=yes, flag=flag), patch('users.emails._send') as sent:
                    send(flag)
                    self.assertTrue(sent.call_args.args[1].endswith(yes if flag else no))
        for approved, word in ((True, 'схвалено'), (False, 'відхилено')):
            with self.subTest(approved=approved), patch('users.services.send_email') as sent:
                with self.captureOnCommitCallbacks(execute=True):
                    accounts._notify(user, approved=approved, reason='r')
                self.assertIn(word, sent.call_args.args[1])

    def test_link_of_a_search(self):
        for params, link in (({}, '/ua'), ({'make': 'BMW'}, '/ua?make=BMW')):
            with self.subTest(params=params), patch('saved_searches.emails.email_matches') as sent:
                search_emails.email_new_ads(SimpleNamespace(user_id=1), [], 0, params)
                self.assertEqual(sent.call_args.args[-1], link)


class CopyOfDataTests(CleanCacheTestCase):
    def test_what_is_gone(self):
        self.assertEqual([export._listing_title(None), export._vehicle_title(None)], ['', ''])
        self.assertEqual(export._vehicle_title(SimpleNamespace(vehicle=SimpleNamespace(make='A', model='B', year=2020))), 'A B 2020')

    def test_photos_of_an_ad(self):
        user = make_user()
        LocalListingImage.objects.create(listing=make_local_listing(user), image='local/x.jpg')
        self.assertTrue(export._local_listings(user)[0]['photos'][0])


class StartTests(SimpleTestCase):
    def test_what_the_launch_check_says(self):
        for configured, word in ((True, 'налаштовано'), (False, 'вимкнено')):
            status = SimpleNamespace(key=sorted(launch.OPTIONAL_PROVIDERS)[0], configured=configured, title='x', mode_label='m', mode=MODE_REAL)
            with self.subTest(configured=configured), patch('integrations.registry.get_statuses', return_value=[status]):
                self.assertTrue(launch.check_integrations()[0].text.endswith(word))
        for debug in (True, False):
            with self.subTest(debug=debug), override_settings(DEBUG=debug):
                self.assertIs(any('DEBUG=true' in finding.text for finding in launch.check_flags()), debug)

    def test_the_key_of_a_developer_is_kept(self):
        path = MagicMock()
        for stored, kept in ((' abc ', True), ('  ', False)):
            path.read_text.return_value = stored
            with self.subTest(stored=stored), patch('core.secret_key.Path', return_value=path):
                self.assertIs(_dev_key({'DEV_SECRET_KEY_FILE': 'x'}, 'x') == 'abc', kept)


class CatalogueTests(CleanCacheTestCase):
    def test_a_name_twice(self):
        VehicleMake.objects.create(name='Skoda', slug='skoda')
        with self.assertRaises(ValidationError):
            VehicleMake(name='SKODA', slug='x').clean()
        VehicleMake(name='Seat', slug='seat').clean()
        self.assertEqual(ProReview(quality=3, politeness=3, punctuality=3).score, 3)
