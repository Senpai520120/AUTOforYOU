"""
End-to-end integration tests — the critical "start to finish" paths.
All scenarios go through the real HTTP API (APIClient) and the real DB
(the test DB: SQLite locally, PostgreSQL in CI).
Point checks (B2B gating, wholesale, consent, 409, registry 401/429)
live in the tests of their applications: users, listings, integrations.
Run: python manage.py test tests.test_e2e
"""
import base64
import hashlib
import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from payments.models import Payment
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_listing, make_staff, make_user, make_vehicle
from users.models import DealerApplication
from users.services import apply_for_dealer, approve_application

User = get_user_model()

# ── URL constants ──────────────────────────────────────────────────────────────

REGISTER_URL = '/api/v1/auth/register/'
TOKEN_URL    = '/api/v1/auth/token/'
PROFILE_URL  = '/api/v1/auth/profile/'
CALC_URL     = '/api/v1/pricing/calculate/'
CHECKOUT_URL = '/api/v1/payments/liqpay/checkout/'
CALLBACK_URL = '/api/v1/payments/liqpay/callback/'
B2B_URL      = '/api/v1/b2b/board/'
LISTINGS_URL = '/api/v1/listings/'
APPLY_URL    = '/api/v1/dealers/apply/'

# ── Helper functions ────────────────────────────────────────────────────────────

_REG_DATA = {
    'email': 'e2e_main@test.com',
    'password': 'StrongPass123!',
    'password2': 'StrongPass123!',
    'role': 'buyer',
    'agreed_to_terms': True,
    'confirmed_age_18': True,
}


def _liqpay_sign(data_b64: str, private_key: str) -> str:
    raw = private_key + data_b64 + private_key
    return base64.b64encode(hashlib.sha1(raw.encode()).digest()).decode()


def _build_callback(order_id: str, liqpay_status: str, private_key: str, public_key: str,
                    amount: str = '100.00', currency: str = 'USD') -> dict:
    payload = {
        'version': 3,
        'public_key': public_key,
        'action': 'pay',
        'order_id': order_id,
        'status': liqpay_status,
        'payment_id': 99999,
        'amount': amount,
        'currency': currency,
    }
    data_b64 = base64.b64encode(json.dumps(payload).encode()).decode()
    return {'data': data_b64, 'signature': _liqpay_sign(data_b64, private_key)}


# ══════════════════════════════════════════════════════════════════════════════
# 1. Registration → login (JWT) → profile
# ══════════════════════════════════════════════════════════════════════════════

class TestRegisterLoginProfileFlow(APITestCase):
    """Full authentication chain: registration → token → profile."""

    def test_full_auth_chain(self):
        # Step 1: registration with consent
        resp = self.client.post(REGISTER_URL, _REG_DATA, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)

        user = User.objects.get(email=_REG_DATA['email'])
        self.assertIsNotNone(user.agreed_to_terms_at, 'agreed_to_terms_at must be recorded')

        # Step 2: getting the JWT
        resp = self.client.post(TOKEN_URL, {
            'email': _REG_DATA['email'],
            'password': _REG_DATA['password'],
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertEqual(resp.data, {'ok': True})  # tokens only in httpOnly cookie (1.4)
        self.assertIn('access', resp.cookies)

        # Step 3: profile request by cookie
        resp = self.client.get(PROFILE_URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertEqual(resp.data['email'], _REG_DATA['email'])
        self.assertEqual(resp.data['role'], 'buyer')

    def test_profile_without_token_returns_401(self):
        resp = self.client.get(PROFILE_URL)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_token_with_wrong_password_returns_401(self):
        self.client.post(REGISTER_URL, _REG_DATA, format='json')
        resp = self.client.post(TOKEN_URL, {
            'email': _REG_DATA['email'], 'password': 'WrongPassword!'
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


# ══════════════════════════════════════════════════════════════════════════════
# 2. Calculator: full landed cost via the API (real seed tariffs)
# ══════════════════════════════════════════════════════════════════════════════

class TestCalculatorAPIE2E(CleanCacheTestCase):
    """
    POST /api/v1/pricing/calculate/ with real seed tariffs.
    Scenario: Copart broker, petrol 2.0L 2018, $5 000.
    Expected: auction_fee=$535, customs_value=$6800, is_estimate=true.
    """

    @classmethod
    def setUpTestData(cls):
        call_command('seed_rates', verbosity=0)
        call_command('seed_auction_fees', '--clear', verbosity=0)

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self._payload = {
            'auction': 'copart',
            'auction_price_usd': '5000',
            'engine_cc': 2000,
            'fuel_type': 'petrol',
            'vehicle_year': 2018,
            'member_type': 'broker',
            'payment_type': 'secured',
            'title_type': 'salvage',
            'us_port': 'houston',
            'eu_port': 'klaipeda',
        }

    def _calc(self, **extra):
        return self.client.post(CALC_URL, {**self._payload, **extra}, format='json')

    def test_response_201_and_breakdown_present(self):
        resp = self._calc()
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        self.assertIn('breakdown', resp.data)

    def test_all_breakdown_fields_present(self):
        resp = self._calc()
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        bd = resp.data['breakdown']
        required = [
            'auction_price_usd', 'auction_fee_usd', 'us_land_usd',
            'ocean_freight_usd', 'eu_to_ua_usd', 'customs_value_usd',
            'excise_eur', 'excise_uah', 'duty_usd', 'duty_uah',
            'vat_base_uah', 'vat_uah', 'pension_fund_uah',
            'customs_total_uah', 'total_usd', 'total_uah',
        ]
        for f in required:
            self.assertIn(f, bd, f'Field {f!r} is missing in breakdown')

    def test_total_usd_equals_sum_of_usd_components(self):
        resp = self._calc()
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        bd = resp.data['breakdown']
        # total_usd = landed cost USD + import duty USD
        computed = (
            Decimal(bd['auction_price_usd'])
            + Decimal(bd['auction_fee_usd'])
            + Decimal(bd['us_land_usd'])
            + Decimal(bd['ocean_freight_usd'])
            + Decimal(bd['eu_to_ua_usd'])
            + Decimal(bd['duty_usd'])
        )
        self.assertEqual(Decimal(bd['total_usd']), computed,
                         'total_usd must equal the sum of the components')

    def test_is_estimate_always_true(self):
        resp = self._calc()
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(resp.data.get('is_estimate'),
                        'is_estimate must be True for demo tariffs')

    def test_known_auction_fee_copart_broker_5000(self):
        resp = self._calc()
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        # buyer $300 (baseline broker) + gate non-clean $95 + env $15 + live bid $125 = $535
        self.assertEqual(
            Decimal(resp.data['breakdown']['auction_fee_usd']),
            Decimal('535.00'),
            'Auction fee Copart broker $5000 salvage = $535',
        )

    def test_known_customs_value(self):
        resp = self._calc()
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        # auction $5000 + us_land $500 + ocean $1300 = $6800
        self.assertEqual(
            Decimal(resp.data['breakdown']['customs_value_usd']),
            Decimal('6800.00'),
        )

    def test_exchange_rate_date_in_response(self):
        from datetime import date
        resp = self._calc()
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        # The rate date - ISO YYYY-MM-DD (date.fromisoformat fails on another format).
        rate_date = resp.data['exchange_rate_date']
        self.assertRegex(rate_date, r'^\d{4}-\d{2}-\d{2}$')
        date.fromisoformat(rate_date)
        # The tariff date fixed in the frozen calculation snapshot (in the DB, not in the response).
        from pricing.models import Calculation
        rates_date = Calculation.objects.get(pk=resp.data['calculation_id']).rates_snapshot['rates_date']
        self.assertRegex(rates_date, r'^\d{4}-\d{2}-\d{2}$')
        date.fromisoformat(rates_date)

    def test_calculator_saves_calculation_to_db(self):
        from pricing.models import Calculation
        count_before = Calculation.objects.count()
        resp = self._calc()
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Calculation.objects.count(), count_before + 1)

    def test_missing_required_field_returns_400(self):
        payload = dict(self._payload)
        del payload['auction_price_usd']
        resp = self.client.post(CALC_URL, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


# ══════════════════════════════════════════════════════════════════════════════
# 3. LiqPay: checkout → valid callback → listing unlocked;
#    invalid sig → rejected; duplicate → idempotent
# ══════════════════════════════════════════════════════════════════════════════

_TEST_PUB = 'test-only-public-key'
_TEST_PRIV = 'test-only-private-key'

_LIQPAY_ENV = {
    'LIQPAY_PUBLIC_KEY': _TEST_PUB,
    'LIQPAY_PRIVATE_KEY': _TEST_PRIV,
    'LIQPAY_SANDBOX': True,
    'PAYMENTS_ENABLED': True,
}


@override_settings(**_LIQPAY_ENV)
class TestLiqPayPaymentFlow(TestCase):
    """
    E2E of the payment cycle (after 1.15 the only working entry is promote, price from the server):
    promote → simulate callback → verify outcome.
    The signature is formed by the same algorithms as LiqPayClient.
    """

    def setUp(self):
        from local_listings.models import PromotionTariff
        from tests.factories import make_local_listing

        self.owner = make_user('seller_liq@test.com')
        self.listing = make_local_listing(self.owner)
        self.tariff, _ = PromotionTariff.objects.update_or_create(
            code='e2e-top', defaults=dict(name='e2e', type='top', price=Decimal('99.00'), currency='UAH',
                                          duration_days=7, is_confirmed=True))
        self.owner_client = auth_client(self.owner)
        self.anon = APIClient()

    def _checkout(self):
        """Promote; order_id is generated by the server. Returns order_id."""
        resp = self.owner_client.post(
            f'/api/v1/local/listings/{self.listing.pk}/promote/', {'tariff': self.tariff.code}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        return resp.data['order_id']

    def _callback(self, order_id, liqpay_status='success', key=_TEST_PRIV):
        payload = _build_callback(order_id, liqpay_status, key, _TEST_PUB, amount='99.00', currency='UAH')
        return self.anon.post(CALLBACK_URL, payload, format='json')

    # ── Checkout ──────────────────────────────────────────────────────────────

    def test_checkout_returns_201_and_checkout_url(self):
        order_id = self._checkout()
        payment = Payment.objects.get(order_id=order_id)
        self.assertEqual(payment.amount, self.tariff.price)

    def test_checkout_creates_pending_payment(self):
        order_id = self._checkout()
        payment = Payment.objects.get(order_id=order_id)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.local_listing, self.listing)

    def test_checkout_requires_auth(self):
        resp = self.anon.post(f'/api/v1/local/listings/{self.listing.pk}/promote/',
                              {'tariff': self.tariff.code}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    # ── Valid callback ─────────────────────────────────────────────────────

    def test_valid_callback_completes_payment(self):
        order_id = self._checkout()
        resp = self._callback(order_id)
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertTrue(resp.data.get('ok'))
        self.assertEqual(Payment.objects.get(order_id=order_id).status, Payment.Status.COMPLETED)

    def test_valid_callback_promotes_listing(self):
        self._callback(self._checkout())
        self.listing.refresh_from_db()
        self.assertIsNotNone(self.listing.promoted_until, 'TOP must be applied after a successful payment')

    # ── Invalid callback ───────────────────────────────────────────────────

    def test_invalid_signature_rejected_with_400(self):
        resp = self._callback(self._checkout(), key='WRONG_PRIVATE_KEY')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST, 'An invalid signature must return 400')

    def test_invalid_signature_does_not_change_payment_status(self):
        order_id = self._checkout()
        self._callback(order_id, key='WRONG_KEY')
        self.assertEqual(Payment.objects.get(order_id=order_id).status, Payment.Status.PENDING)

    def test_invalid_signature_does_not_promote_listing(self):
        self._callback(self._checkout(), key='WRONG_KEY')
        self.listing.refresh_from_db()
        self.assertIsNone(self.listing.promoted_until)

    # ── Idempotency ───────────────────────────────────────────────────────

    def test_duplicate_valid_callback_idempotent(self):
        order_id = self._checkout()
        resp1 = self._callback(order_id)
        self.listing.refresh_from_db()
        first = self.listing.promoted_until
        resp2 = self._callback(order_id)

        self.assertEqual(resp1.status_code, status.HTTP_200_OK)
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertEqual(Payment.objects.filter(order_id=order_id).count(), 1)
        self.assertEqual(Payment.objects.get(order_id=order_id).status, Payment.Status.COMPLETED)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.promoted_until, first)

    def test_callback_missing_data_returns_400(self):
        resp = self.anon.post(CALLBACK_URL, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_legacy_checkout_closed_by_default(self):
        resp = self.owner_client.post(
            CHECKOUT_URL, {'order_id': 'x', 'amount': '0.01', 'listing_id': 1, 'purpose': 'listing_unlock'},
            format='json')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(Payment.objects.exists())


# ══════════════════════════════════════════════════════════════════════════════
# 4. Dealer application → approval → is_verified_dealer → access to wholesale
# ══════════════════════════════════════════════════════════════════════════════

class TestDealerApplicationFlowE2E(TestCase):
    """Full cycle: application submitted → admin approves → dealer gets B2B access."""

    def setUp(self):
        self.applicant = make_user('dealer_e2e@test.com')
        self.admin     = make_staff('admin_e2e@test.com', superuser=True)
        seller         = make_user('dealer_e2e_seller@test.com')
        self.wholesale = make_listing(
            make_vehicle(vin='DEALERVIN000001'), seller, channel='wholesale'
        )

    def test_full_dealer_verification_flow(self):
        # 1. Submitting the application via the service
        app = apply_for_dealer(self.applicant, 'ТОВ Тест', 'Іван Тест', '+380991234567')
        self.assertEqual(app.status, DealerApplication.Status.PENDING)

        # 2. Before approval — no access to B2B
        client_before = auth_client(self.applicant)
        self.assertEqual(client_before.get(B2B_URL).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            client_before.get(f'{LISTINGS_URL}{self.wholesale.pk}/').status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # 3. The administrator approves
        approve_application(app, self.admin)

        self.applicant.refresh_from_db()
        self.assertTrue(self.applicant.is_verified_dealer, 'is_verified_dealer must become True')
        self.assertEqual(self.applicant.role, 'dealer')

        # 4. After approval — access exists (the new token reflects the changes)
        client_after = auth_client(self.applicant)
        self.assertEqual(client_after.get(B2B_URL).status_code, status.HTTP_200_OK)
        self.assertEqual(
            client_after.get(f'{LISTINGS_URL}{self.wholesale.pk}/').status_code,
            status.HTTP_200_OK,
        )

    def test_dealer_application_api_flow(self):
        client = auth_client(self.applicant)
        resp = client.post(APPLY_URL, {
            'company_name': 'ТОВ Авто',
            'full_name': 'Іван Іванов',
            'contact_phone': '+380991234567',
            'documents': 'https://drive.google.com/doc123',
            'agreed_to_processing': True, 'confirmed_age_18': True,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['status'], 'pending')
