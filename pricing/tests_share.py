"""9.24/10.14: a calculation shared by link - who may create and revoke it, and what the link shows."""
from datetime import timedelta
from decimal import Decimal
from importlib import import_module
from unittest import mock

from django.apps import apps
from django.conf import settings
from django.core.cache import cache
from django.core.management import call_command
from django.db.models import QuerySet
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken

from pricing.cache import invalidate_all
from pricing.models import AnalogPriceEstimate, Calculation, OceanFreightRate
from pricing.tasks import purge_anonymous_calculations
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_broker, make_lead, make_local_listing, make_moderator, make_user
from users.models import CustomUser
from users.services import anonymize_user

CALCULATE = '/api/v1/pricing/calculate/'
SHARED = '/api/v1/pricing/shared/'
PARAMS = {'auction_price_usd': '5000', 'fuel_type': 'petrol', 'engine_cc': '2000', 'vehicle_year': '2019'}


def share_url(pk):
    return f'/api/v1/pricing/calculations/{pk}/share/'


class ShareCase(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_rates', verbosity=0)
        call_command('seed_auction_fees', '--clear', verbosity=0)
        cls.owner = make_user()

    def setUp(self):
        super().setUp()
        invalidate_all()
        self.guest = APIClient()
        self.client = auth_client(self.owner)

    def calculate(self, client):
        response = client.post(CALCULATE, PARAMS)
        self.assertEqual(response.status_code, 201)
        return response.json()

    def shared_token(self):
        pk = self.calculate(self.client)['calculation_id']
        response = self.client.post(share_url(pk))
        self.assertEqual(response.status_code, 200)
        return pk, response.json()['share_token']

    def open(self, token):
        return self.guest.post(SHARED, {'share_token': token})


class ShareAccessTests(ShareCase):
    def test_owner_gets_a_random_token_and_the_same_one_again(self):
        pk, token = self.shared_token()
        self.assertEqual(len(token), 43)
        self.assertEqual(self.client.post(share_url(pk)).json()['share_token'], token)
        _, other = self.shared_token()
        self.assertNotEqual(other, token)

    def assertNotShared(self, pk):
        self.assertIsNone(Calculation.objects.get(pk=pk).share_token)

    def test_anonymous_without_proof_is_401(self):
        pk, token = self.shared_token()
        self.assertEqual(self.guest.post(share_url(pk)).status_code, 401)
        self.assertEqual(self.guest.delete(share_url(pk)).status_code, 401)
        self.assertEqual(self.open(token).status_code, 200)

    def test_stranger_gets_404_and_changes_nothing(self):
        pk, token = self.shared_token()
        stranger = auth_client(make_user())
        self.assertEqual(stranger.post(share_url(pk)).status_code, 404)
        self.assertEqual(stranger.delete(share_url(pk)).status_code, 404)
        self.assertEqual(self.open(token).status_code, 200)

    def test_missing_calculation_is_404(self):
        self.assertEqual(self.client.post(share_url(999999)).status_code, 404)

    def test_moderator_and_broker_get_404_on_someone_elses(self):
        pk, token = self.shared_token()
        for make in (make_moderator, make_broker):
            client = auth_client(make())
            self.assertEqual(client.post(share_url(pk)).status_code, 404)
            self.assertEqual(client.delete(share_url(pk)).status_code, 404)
        self.assertEqual(self.open(token).status_code, 200)

    def test_every_anonymous_refusal_is_the_same_401(self):
        mine = self.calculate(self.client)
        guest = self.calculate(self.guest)
        refusals = [
            self.guest.post(share_url(mine['calculation_id'])),
            self.guest.post(share_url(mine['calculation_id']), {'calculation_token': mine['calculation_token']}),
            self.guest.post(share_url(guest['calculation_id']), {'calculation_token': 'wrong'}),
            self.guest.post(share_url(999999), {'calculation_token': 'wrong'}),
        ]
        self.assertEqual([r.status_code for r in refusals], [401] * 4)
        self.assertEqual(len({r.content for r in refusals}), 1)

    def test_guest_shares_and_revokes_with_the_calculation_token(self):
        calc = self.calculate(self.guest)
        url = share_url(calc['calculation_id'])
        proof = {'calculation_token': calc['calculation_token']}
        token = self.guest.post(url, proof).json()['share_token']
        self.assertEqual(self.open(token).status_code, 200)
        self.assertEqual(self.guest.delete(url, proof).status_code, 204)
        self.assertEqual(self.open(token).status_code, 404)

    def test_wrong_calculation_token_is_401(self):
        calc = self.calculate(self.guest)
        response = self.guest.post(share_url(calc['calculation_id']), {'calculation_token': 'wrong'})
        self.assertEqual(response.status_code, 401)
        self.assertNotShared(calc['calculation_id'])

    def test_correct_calculation_token_does_not_give_away_a_users_calculation(self):
        calc = self.calculate(self.client)
        url, proof = share_url(calc['calculation_id']), {'calculation_token': calc['calculation_token']}
        self.assertEqual(self.guest.post(url, proof).status_code, 401)
        self.assertEqual(auth_client(make_user()).post(url, proof).status_code, 404)
        self.assertNotShared(calc['calculation_id'])

    def test_ad_estimate_cannot_be_shared(self):
        AnalogPriceEstimate.objects.create(
            make='Toyota', model='Camry', year_from=2015, year_to=2020, price_usd=Decimal('5000'),
            source_note='test', valid_from=timezone.localdate())
        ad = make_local_listing(self.owner, make='Toyota', model='Camry', year=2018, engine_cc=2000,
                                fuel_type='petrol')
        estimate = self.guest.get(f'/api/v1/local/listings/{ad.pk}/import-estimate/').json()['estimate']
        url, proof = share_url(estimate['calculation_id']), {'calculation_token': estimate['calculation_token']}
        self.assertEqual(self.guest.post(url, proof).status_code, 401)
        self.assertEqual(self.client.post(url, proof).status_code, 404)
        self.assertNotShared(estimate['calculation_id'])

    def test_migration_blocks_estimates_made_before_it(self):
        estimate, form = [
            Calculation.objects.create(inputs_snapshot=inputs, rates_snapshot={}, breakdown={},
                                       total_usd=1, total_uah=1)
            for inputs in ({'make': 'Toyota'}, {'vehicle_year': 2019})
        ]
        import_module('pricing.migrations.0018_calculation_share_token').block_ad_estimates(apps, None)
        estimate.refresh_from_db()
        form.refresh_from_db()
        self.assertEqual((estimate.is_shareable, form.is_shareable), (False, True))

    def test_deleted_account_cannot_get_a_link_again(self):
        calc = self.calculate(self.client)
        url, proof = share_url(calc['calculation_id']), {'calculation_token': calc['calculation_token']}
        self.assertTrue(anonymize_user(self.owner))
        self.assertEqual(self.guest.post(url, proof).status_code, 401)
        self.assertNotShared(calc['calculation_id'])

    def test_account_anonymized_after_authentication_is_refused(self):
        calc = self.calculate(self.guest)
        CustomUser.objects.filter(pk=self.owner.pk).update(deleted_at=timezone.now())
        response = self.client.post(share_url(calc['calculation_id']),
                                    {'calculation_token': calc['calculation_token']})
        self.assertEqual(response.status_code, 404)
        self.assertNotShared(calc['calculation_id'])

    def test_locks_the_user_and_then_the_calculation(self):
        pk = self.calculate(self.client)['calculation_id']
        lock = QuerySet.select_for_update
        for method in (self.client.post, self.client.delete):
            locked = []

            def spy(queryset, *args, **kwargs):
                locked.append(queryset.model)
                return lock(queryset, *args, **kwargs)

            with mock.patch.object(QuerySet, 'select_for_update', spy):
                method(share_url(pk))
            self.assertEqual(locked, [CustomUser, Calculation])

    def test_cookie_session_needs_the_csrf_token(self):
        pk = self.calculate(self.client)['calculation_id']
        browser = APIClient(enforce_csrf_checks=True)
        browser.cookies[settings.AUTH_COOKIE_ACCESS_NAME] = str(RefreshToken.for_user(self.owner).access_token)
        self.assertEqual(browser.post(share_url(pk)).status_code, 403)
        self.assertNotShared(pk)
        browser.get('/api/v1/auth/csrf/')
        response = browser.post(share_url(pk), HTTP_X_CSRFTOKEN=browser.cookies['csrftoken'].value)
        self.assertEqual(response.status_code, 200)

    def test_cabinet_does_not_give_out_the_tariffs(self):
        self.calculate(self.client)
        calculation = self.client.get('/api/v1/auth/me/calculations/').json()['results'][0]
        self.assertEqual(set(calculation), {
            'id', 'user', 'inputs_snapshot', 'breakdown', 'total_usd', 'total_uah', 'is_estimate', 'created_at',
            'share_token',
        })

    def test_cabinet_lists_the_token_to_the_owner_only(self):
        _, token = self.shared_token()
        mine = self.client.get('/api/v1/auth/me/calculations/').json()['results']
        self.assertEqual([c['share_token'] for c in mine], [token])
        self.assertEqual(auth_client(make_user()).get('/api/v1/auth/me/calculations/').json()['results'], [])


class SharedSnapshotTests(ShareCase):
    def test_only_allowlisted_fields(self):
        _, token = self.shared_token()
        Calculation.objects.filter(share_token=token).update(breakdown={
            **Calculation.objects.get(share_token=token).breakdown,
            'broker_services': [{'id': 7, 'title': 'Послуга', 'fee_mode': 'percent', 'percent': '3', 'amount_usd': '150'}],
            'repair': {'source': 'user', 'damage_type': '', 'min_usd': '100', 'max_usd': '200', 'currency': 'USD',
                       'id': 7},
        })
        body = self.open(token).json()
        self.assertEqual(set(body), {
            'created_at', 'is_estimate', 'is_demo', 'rates_date', 'rates_updated_on', 'exchange_rate_date',
            'usd_to_uah',
            'applied_rates', 'vehicle', 'breakdown', 'warning', 'estimate_note', 'demo_banner', 'exclusions',
        })
        self.assertEqual(set(body['vehicle']),
                         {'vehicle_year', 'fuel_type', 'hybrid_engine', 'engine_cc', 'battery_capacity_kwh', 'auction'})
        self.assertEqual(set(body['applied_rates']), {'duty_rate', 'vat_rate', 'pension_fund_rate'})
        self.assertEqual(set(body['breakdown']), {
            'auction_price_usd', 'auction_fee_usd', 'us_land_usd', 'ocean_freight_usd', 'eu_to_ua_usd',
            'excise_eur', 'excise_uah', 'duty_usd', 'duty_uah', 'vat_uah', 'pension_fund_uah', 'customs_total_uah',
            'total_usd', 'total_usd_full', 'total_uah', 'ua_delivery_usd', 'ua_delivery_pending',
            'broker_services', 'broker_services_pending', 'repair',
        })
        self.assertEqual(body['breakdown']['repair'],
                         {'source': 'user', 'damage_type': '', 'min_usd': '100', 'max_usd': '200', 'currency': 'USD'})
        self.assertEqual(body['breakdown']['broker_services'], [{'title': 'Послуга', 'amount_usd': '150'}])
        self.assertIs(body['is_estimate'], True)
        self.assertEqual(body['rates_date'], timezone.localdate().isoformat())
        self.assertIsInstance(body['breakdown']['total_uah'], str)

    def test_snapshot_does_not_move_with_the_tariffs(self):
        _, token = self.shared_token()
        before = self.open(token).json()
        for rate in OceanFreightRate.objects.all():
            rate.cost_usd += Decimal('500')
            rate.save()
        cache.clear()  # the signal invalidates on commit, which a TestCase never reaches
        fresh = self.calculate(self.guest)
        self.assertNotEqual(fresh['breakdown']['ocean_freight_usd'], before['breakdown']['ocean_freight_usd'])
        self.assertEqual(self.open(token).json(), before)

    def test_revoked_link_is_404_and_a_new_one_differs(self):
        pk, token = self.shared_token()
        self.assertEqual(self.client.delete(share_url(pk)).status_code, 204)
        self.assertEqual(self.open(token).status_code, 404)
        self.assertNotEqual(self.client.post(share_url(pk)).json()['share_token'], token)

    def test_deleted_calculation_is_404(self):
        pk, token = self.shared_token()
        Calculation.objects.filter(pk=pk).delete()
        self.assertEqual(self.open(token).status_code, 404)

    def test_purged_guest_calculation_is_404(self):
        calc = self.calculate(self.guest)
        token = self.guest.post(share_url(calc['calculation_id']),
                                {'calculation_token': calc['calculation_token']}).json()['share_token']
        Calculation.objects.update(created_at=timezone.now() - timedelta(days=400))
        purge_anonymous_calculations()
        self.assertEqual(self.open(token).status_code, 404)

    def test_account_deletion_stops_the_link(self):
        _, token = self.shared_token()
        self.assertTrue(anonymize_user(self.owner))
        self.assertEqual(self.open(token).status_code, 404)

    def test_empty_token_never_matches_an_unshared_calculation(self):
        self.calculate(self.guest)
        self.assertEqual(self.open('').status_code, 400)
        self.assertEqual(self.guest.post(SHARED, {'share_token': None}, format='json').status_code, 400)

    def test_list_and_dict_are_not_a_token(self):
        for value in (['a'], {'a': 'b'}):
            response = self.guest.post(SHARED, {'share_token': value}, format='json')
            self.assertEqual(response.status_code, 400)

    def test_answer_is_not_cached(self):
        _, token = self.shared_token()
        self.assertEqual(self.open(token)['Cache-Control'], 'no-store')

    def test_guest_link_ends_with_the_term_even_if_a_lead_keeps_the_calculation(self):
        calc = self.calculate(self.guest)
        url, proof = share_url(calc['calculation_id']), {'calculation_token': calc['calculation_token']}
        body = self.guest.post(url, proof).json()
        saved = Calculation.objects.get(pk=calc['calculation_id'])
        term = timedelta(days=settings.ANON_CALCULATION_TTL_DAYS)
        self.assertEqual(body['expires_on'], timezone.localdate(saved.created_at + term).isoformat())
        make_lead(calculation=saved)
        Calculation.objects.filter(pk=saved.pk).update(created_at=timezone.now() - term)
        purge_anonymous_calculations()
        self.assertTrue(Calculation.objects.filter(pk=saved.pk).exists())
        self.assertEqual(self.open(body['share_token']).status_code, 404)
        self.assertEqual(self.guest.post(url, proof).status_code, 401)

    def test_users_link_has_no_term(self):
        pk, token = self.shared_token()
        Calculation.objects.filter(pk=pk).update(created_at=timezone.now() - timedelta(days=400))
        self.assertEqual(self.open(token).status_code, 200)
        self.assertIsNone(self.client.post(share_url(pk)).json()['expires_on'])

    def test_views_are_limited_by_their_own_scope(self):
        _, token = self.shared_token()
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'anon': '1/min', 'shared_calculation': '2/min'}):
            self.assertEqual(self.open(token).status_code, 200)
            self.assertEqual(self.open(token).status_code, 200)
            self.assertEqual(self.open(token).status_code, 429)
