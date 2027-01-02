"""
Tests of dealer verification: DealerApplication, B2B gating, wholesale filtering.
"""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from tests.base import CleanCacheTestCase
from tests.factories import (
    REQUIRED_SPECS,
    TEST_PASSWORD,
    auth_client,
    catalog_ids,
    make_admin_role,
    make_broker,
    make_dealer,
    make_listing,
    make_local_listing,
    make_moderator,
    make_region_city,
    make_staff,
    make_user,
    make_vehicle,
)

from .models import ConsentDocument, ConsentMethod, ConsentRecord, DealerApplication, ImmutableError
from .services import DuplicatePendingError, apply_for_dealer, approve_application, reject_application

User = get_user_model()

APPLY_URL = '/api/v1/dealers/apply/'
STATUS_URL = '/api/v1/dealers/application/'


_APPLY_DATA = {
    'company_name': 'ТОВ Авто',
    'full_name': 'Іван Іванов',
    'contact_phone': '+380991234567',
    'documents': 'https://drive.google.com/doc123',
    'agreed_to_processing': True,
    'confirmed_age_18': True,
}


# ── Manager and string representations of models ────────────────────────────────

class TestUserModel(APITestCase):
    def test_create_user_without_email_raises(self):
        with self.assertRaisesMessage(ValueError, 'Email обов’язковий'):
            User.objects.create_user(email='')

    def test_create_superuser_sets_admin_flags(self):
        admin = User.objects.create_superuser(email='root@test.com', password='x-Pass-12345')
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)
        self.assertEqual(admin.role, 'admin')

    def test_str_is_email(self):
        self.assertEqual(str(make_user('s@test.com')), 's@test.com')

    # The test settings use MD5 for speed; the production hasher is checked here.
    @override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.PBKDF2PasswordHasher'])
    def test_password_is_stored_hashed(self):
        # Brief §3, item 7: standard Django hashing, the password is not stored in plain text in the DB.
        user = make_user('hash@test.com')
        stored = User.objects.values_list('password', flat=True).get(pk=user.pk)
        self.assertNotIn(TEST_PASSWORD, stored)
        self.assertRegex(stored, r'^(pbkdf2_sha256|argon2|bcrypt_sha256|scrypt)[$]')

    def test_dealer_application_str_contains_company_and_email(self):
        user = make_user('d@test.com')
        app = apply_for_dealer(user, _APPLY_DATA['company_name'], 'Іван', '+380991234567')
        self.assertIn('d@test.com', str(app))
        self.assertIn(_APPLY_DATA['company_name'], str(app))


# ── Service layer ────────────────────────────────────────────────────────────

class TestDealerApplicationService(APITestCase):

    def setUp(self):
        self.user = make_user()
        self.admin = make_staff(superuser=True)

    def test_apply_creates_pending(self):
        app = apply_for_dealer(self.user, 'ТОВ Авто', 'Іван', '+380991234567')
        self.assertEqual(app.status, DealerApplication.Status.PENDING)
        self.assertEqual(app.user, self.user)

    def test_duplicate_pending_raises(self):
        apply_for_dealer(self.user, 'ТОВ Авто', 'Іван', '+380')
        with self.assertRaises(DuplicatePendingError):
            apply_for_dealer(self.user, 'ТОВ Авто 2', 'Іван', '+380')

    def test_second_apply_allowed_after_rejection(self):
        app = apply_for_dealer(self.user, 'ТОВ Авто', 'Іван', '+380')
        reject_application(app, self.admin, 'Немає документів')
        app2 = apply_for_dealer(self.user, 'ТОВ Авто 2', 'Іван', '+380')
        self.assertEqual(app2.status, DealerApplication.Status.PENDING)

    def test_approve_sets_is_verified_dealer(self):
        app = apply_for_dealer(self.user, 'ТОВ Авто', 'Іван', '+380')
        approve_application(app, self.admin)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_verified_dealer)
        self.assertEqual(self.user.role, 'dealer')

    def test_approve_sets_reviewed_by_and_at(self):
        app = apply_for_dealer(self.user, 'ТОВ Авто', 'Іван', '+380')
        approve_application(app, self.admin)
        app.refresh_from_db()
        self.assertEqual(app.status, DealerApplication.Status.APPROVED)
        self.assertEqual(app.reviewed_by, self.admin)
        self.assertIsNotNone(app.reviewed_at)

    def test_the_first_decision_stays(self):
        app = apply_for_dealer(self.user, 'ТОВ Авто', 'Іван', '+380')
        opened_by_another_admin = DealerApplication.objects.get(pk=app.pk)
        self.assertTrue(approve_application(app, self.admin))
        self.assertFalse(reject_application(opened_by_another_admin, self.admin, 'Пізно'))
        self.assertFalse(approve_application(opened_by_another_admin, self.admin))
        app.refresh_from_db()
        self.assertEqual(app.status, DealerApplication.Status.APPROVED)

    def test_the_applicant_reads_the_reason(self):
        app = apply_for_dealer(self.user, 'ТОВ Авто', 'Іван', '+380')
        reject_application(app, self.admin, 'Немає виписки')
        self.client.force_authenticate(self.user)
        with override_settings(DEALERS_ENABLED=True):
            response = self.client.get('/api/v1/dealers/application/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['review_notes'], 'Немає виписки')

    def test_reject_saves_notes(self):
        app = apply_for_dealer(self.user, 'ТОВ Авто', 'Іван', '+380')
        reject_application(app, self.admin, 'Недостаточно документов')
        app.refresh_from_db()
        self.assertEqual(app.status, DealerApplication.Status.REJECTED)
        self.assertEqual(app.review_notes, 'Недостаточно документов')
        self.assertFalse(self.user.is_verified_dealer)


# ── API endpoints ─────────────────────────────────────────────────────────────

class TestDealerApplyAPI(APITestCase):

    def setUp(self):
        self.user = make_user()
        self.client.force_authenticate(self.user)

    def test_apply_returns_201(self):
        resp = self.client.post(APPLY_URL, _APPLY_DATA)
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['status'], 'pending')

    def test_duplicate_pending_returns_409(self):
        self.client.post(APPLY_URL, _APPLY_DATA)
        resp = self.client.post(APPLY_URL, _APPLY_DATA)
        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)

    def test_unauthenticated_returns_401(self):
        self.client.logout()
        resp = self.client.post(APPLY_URL, _APPLY_DATA)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_wrong_phone_returns_400(self):
        resp = self.client.post(APPLY_URL, {**_APPLY_DATA, 'contact_phone': '12345'})
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(list(resp.json()), ['contact_phone'])

    def test_missing_fields_returns_400(self):
        resp = self.client.post(APPLY_URL, {'company_name': 'only'})
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class TestDealerApplicationStatusAPI(APITestCase):

    def setUp(self):
        self.user = make_user()
        self.client.force_authenticate(self.user)

    def test_no_application_returns_404(self):
        resp = self.client.get(STATUS_URL)
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_returns_application_status(self):
        apply_for_dealer(self.user, 'ТОВ Авто', 'Іван', '+380')
        resp = self.client.get(STATUS_URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['status'], 'pending')


# ── B2B gating ──────────────────────────────────────────────────────────────

class TestB2BGating(APITestCase):

    B2B_URL = '/api/v1/b2b/board/'

    def test_unauthenticated_gets_401(self):
        resp = self.client.get(self.B2B_URL)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_regular_user_gets_403(self):
        user = make_user('plain@test.com')
        self.client.force_authenticate(user)
        resp = self.client.get(self.B2B_URL)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_verified_dealer_gets_200(self):
        user = make_dealer('dealer@test.com')
        self.client.force_authenticate(user)
        resp = self.client.get(self.B2B_URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_admin_gets_200(self):
        admin = make_staff('admin2@test.com', superuser=True)
        self.client.force_authenticate(admin)
        resp = self.client.get(self.B2B_URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)


# ── Wholesale filtering in the catalog ──────────────────────────────────────────

class TestWholesaleCatalogFilter(APITestCase):

    LISTINGS_URL = '/api/v1/listings/'

    def setUp(self):
        self.seller = make_user('seller@test.com')
        self.retail = make_listing(make_vehicle(), self.seller, channel='retail')
        self.wholesale = make_listing(make_vehicle(), self.seller, channel='wholesale')

    def test_anonymous_sees_only_retail(self):
        resp = self.client.get(self.LISTINGS_URL)
        ids = [r['id'] for r in resp.data['results']] if 'results' in resp.data else [r['id'] for r in resp.data]
        self.assertIn(self.retail.id, ids)
        self.assertNotIn(self.wholesale.id, ids)

    def test_regular_user_sees_only_retail(self):
        user = make_user('buyer@test.com')
        self.client.force_authenticate(user)
        resp = self.client.get(self.LISTINGS_URL)
        ids = [r['id'] for r in resp.data['results']] if 'results' in resp.data else [r['id'] for r in resp.data]
        self.assertIn(self.retail.id, ids)
        self.assertNotIn(self.wholesale.id, ids)

    def test_verified_dealer_sees_wholesale(self):
        dealer = make_dealer('dea@test.com')
        self.client.force_authenticate(dealer)
        resp = self.client.get(self.LISTINGS_URL)
        ids = [r['id'] for r in resp.data['results']] if 'results' in resp.data else [r['id'] for r in resp.data]
        self.assertIn(self.retail.id, ids)
        self.assertIn(self.wholesale.id, ids)


# ── JWT Blacklist (logout) ────────────────────────────────────────────────────

LOGOUT_URL = '/api/v1/auth/token/logout/'
TOKEN_REFRESH_URL = '/api/v1/auth/token/refresh/'
TOKEN_URL = '/api/v1/auth/token/'


class TestJWTLogout(APITestCase):

    def setUp(self):
        self.user = make_user('jwt@test.com')
        from rest_framework_simplejwt.tokens import RefreshToken
        self.refresh = RefreshToken.for_user(self.user)
        self.access = str(self.refresh.access_token)
        self.refresh_str = str(self.refresh)

    def test_logout_returns_ok(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access}')
        resp = self.client.post(LOGOUT_URL, {'refresh': self.refresh_str}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data['ok'])

    def test_logout_blacklists_refresh(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access}')
        self.client.post(LOGOUT_URL, {'refresh': self.refresh_str}, format='json')
        # A revoked refresh does not allow getting a new access token
        resp = self.client.post(TOKEN_REFRESH_URL, {'refresh': self.refresh_str}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_without_access_still_revokes(self):
        # Task 1.3: logout — AllowAny, so one can log out even with an expired access.
        resp = self.client.post(LOGOUT_URL, {'refresh': self.refresh_str}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        resp = self.client.post(TOKEN_REFRESH_URL, {'refresh': self.refresh_str}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_missing_refresh_returns_400(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access}')
        resp = self.client.post(LOGOUT_URL, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


# ── Registration: consent to the terms ──────────────────────────────────────────

REGISTER_URL = '/api/v1/auth/register/'

_REG_BASE = {
    'email': 'newuser@test.com',
    'password': 'StrongPass123!',
    'password2': 'StrongPass123!',
    'role': 'buyer',
}


class TestRegistrationConsent(APITestCase):

    def test_register_without_consent_returns_400(self):
        resp = self.client.post(REGISTER_URL, {**_REG_BASE, 'agreed_to_terms': False, 'confirmed_age_18': True}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('agreed_to_terms', resp.data)

    def test_register_without_consent_field_returns_400(self):
        resp = self.client.post(REGISTER_URL, _REG_BASE, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_with_consent_sets_agreed_to_terms_at(self):
        resp = self.client.post(REGISTER_URL, {**_REG_BASE, 'agreed_to_terms': True, 'confirmed_age_18': True}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email=_REG_BASE['email'])
        self.assertIsNotNone(user.agreed_to_terms_at)

    def test_register_with_consent_returns_201(self):
        resp = self.client.post(REGISTER_URL, {**_REG_BASE, 'agreed_to_terms': True, 'confirmed_age_18': True}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)


# ── Privilege escalation via the role field ──────────────────────────────────────

PROFILE_URL = '/api/v1/auth/profile/'
B2B_URL = '/api/v1/b2b/board/'


class TestRoleIsNotSelfAssignable(APITestCase):
    """
    The role is set by the user at registration, so it must not grant privileges. Previously the value 'admin'
    opened the B2B board and reading other people's correspondence on import listings.
    """

    def setUp(self):
        super().setUp()
        cache.clear()  # throttle register (5/hour) accumulates in the LocMem cache between tests

    def test_register_ignores_role_admin(self):
        # Decision 1.2: the role field in the request is silently ignored (not 400): the user is always a buyer.
        resp = self.client.post(
            REGISTER_URL,
            {**_REG_BASE, 'role': 'admin', 'agreed_to_terms': True, 'confirmed_age_18': True},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email=_REG_BASE['email'])
        self.assertEqual(user.role, 'buyer')
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_register_ignores_role_dealer(self):
        # Previously a self-selected dealer was allowed; now only approve_application sets dealer.
        resp = self.client.post(
            REGISTER_URL,
            {**_REG_BASE, 'role': 'dealer', 'agreed_to_terms': True, 'confirmed_age_18': True},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email=_REG_BASE['email'])
        self.assertEqual(user.role, 'buyer')
        self.assertFalse(user.is_verified_dealer)
        self.assertFalse(user.is_staff)

    def test_register_ignores_role_broker(self):
        resp = self.client.post(
            REGISTER_URL,
            {**_REG_BASE, 'role': 'broker', 'agreed_to_terms': True, 'confirmed_age_18': True},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(User.objects.get(email=_REG_BASE['email']).role, 'buyer')

    def test_register_ignores_role_moderator(self):
        resp = self.client.post(
            REGISTER_URL,
            {**_REG_BASE, 'role': 'moderator', 'agreed_to_terms': True, 'confirmed_age_18': True},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(User.objects.get(email=_REG_BASE['email']).role, 'buyer')

    def test_patch_profile_cannot_change_role(self):
        user = make_user('selfpromote@test.com')
        self.client.force_authenticate(user=user)

        resp = self.client.patch(PROFILE_URL, {'role': 'admin'}, format='json')

        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertEqual(user.role, 'buyer')

    def test_role_admin_without_is_staff_has_no_b2b_access(self):
        # The role is set directly in the DB — we emulate a state that
        # could previously be obtained via the API.
        user = make_user('fakeadmin@test.com', role='admin')
        self.assertFalse(user.is_staff)
        self.client.force_authenticate(user=user)

        resp = self.client.get(B2B_URL)

        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_real_admin_has_b2b_access(self):
        self.client.force_authenticate(user=make_staff('realadmin@test.com', superuser=True))

        resp = self.client.get(B2B_URL)

        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_profile_exposes_is_staff(self):
        # The front end shows admin sections by the same flag by which
        # the backend checks them. Previously is_staff was not returned in the profile, and the header
        # relied on role — the user saw the B2B link and got 403.
        self.client.force_authenticate(user=make_staff('staffflag@test.com', superuser=True))
        resp = self.client.get(PROFILE_URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data['is_staff'])

    def test_profile_exposes_is_admin_role(self):
        self.client.force_authenticate(user=make_admin_role('adminflag@test.com'))
        resp = self.client.get(PROFILE_URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIs(resp.data['is_admin_role'], True)

    def test_profile_is_admin_role_false_for_broker_with_is_staff(self):
        self.client.force_authenticate(user=make_broker('brokerflag@test.com'))
        resp = self.client.get(PROFILE_URL)
        self.assertIs(resp.data['is_staff'], True)
        self.assertIs(resp.data['is_admin_role'], False)

    def test_patch_profile_cannot_set_is_admin_role(self):
        user = make_user('escalate_adminrole@test.com')
        self.client.force_authenticate(user=user)
        resp = self.client.patch(PROFILE_URL, {'is_admin_role': True}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIs(resp.data['is_admin_role'], False)

    def test_profile_is_staff_false_for_regular_user(self):
        self.client.force_authenticate(user=make_user('plain@test.com'))
        resp = self.client.get(PROFILE_URL)
        self.assertFalse(resp.data['is_staff'])

    def test_patch_profile_cannot_grant_is_staff(self):
        user = make_user('escalate_staff@test.com')
        self.client.force_authenticate(user=user)

        self.client.patch(PROFILE_URL, {'is_staff': True}, format='json')

        user.refresh_from_db()
        self.assertFalse(user.is_staff)


# ── Consent to personal data processing in the dealer application ──────────────────────────────────

class TestDealerApplicationConsent(APITestCase):

    def test_apply_without_consent_returns_400(self):
        # The checkbox on the front end showed consent, but a direct POST to the API passed
        # by it — consent was not recorded anywhere and could not be proven.
        self.client.force_authenticate(user=make_user('noconsent@test.com'))
        payload = {k: v for k, v in _APPLY_DATA.items() if k != 'agreed_to_processing'}

        resp = self.client.post(APPLY_URL, payload, format='json')

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('agreed_to_processing', resp.data)
        self.assertFalse(DealerApplication.objects.exists())

    def test_apply_with_consent_false_returns_400(self):
        self.client.force_authenticate(user=make_user('falseconsent@test.com'))

        resp = self.client.post(
            APPLY_URL, {**_APPLY_DATA, 'agreed_to_processing': False}, format='json',
        )

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(DealerApplication.objects.exists())

    def test_apply_records_consent_timestamp(self):
        self.client.force_authenticate(user=make_user('withconsent@test.com'))

        resp = self.client.post(APPLY_URL, _APPLY_DATA, format='json')

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        application = DealerApplication.objects.get()
        # A timestamp, not a boolean flag: one must prove the moment too.
        self.assertIsNotNone(application.agreed_to_processing_at)
        self.assertIsNotNone(resp.data['agreed_to_processing_at'])


# ── Roles and rights (task 1.2) ─────────────────────────────────────────────────

CONVERSATIONS_URL = '/api/v1/messages/conversations/'
LOCAL_DETAIL = '/api/v1/local/listings/{}/'


class TestRoleHelpers(TestCase):
    def test_role_helpers(self):
        broker = make_user(role='broker')
        moderator = make_user(role='moderator')
        admin = make_admin_role()
        superuser = make_staff(superuser=True)  # role remains buyer
        buyer = make_user()
        self.assertTrue(broker.is_broker)
        self.assertFalse(broker.is_admin_role)
        self.assertTrue(moderator.is_moderator)
        self.assertFalse(moderator.is_broker)
        self.assertTrue(admin.is_admin_role)
        self.assertTrue(superuser.is_admin_role)
        self.assertFalse(buyer.is_admin_role)
        self.assertFalse(buyer.is_broker)

    def test_brokers_and_admins_manager(self):
        broker = make_user(role='broker')
        admin = make_admin_role()
        make_user(role='moderator')
        make_user(role='dealer')
        make_staff()  # is_staff without a role
        self.assertEqual(set(User.objects.brokers_and_admins()), {broker, admin})


class TestImportedConversationsVisibility(TestCase):
    """06-S9: import dialogs are seen only by broker and admin."""

    def setUp(self):
        from messaging.services import get_or_create_conversation
        self.broker = make_broker()
        self.admin = make_admin_role()
        self.buyer = make_user()
        self.other = make_user()
        self.dealer = make_dealer()
        self.staff_only = make_staff()
        listing = make_listing(make_vehicle(), make_user())
        with mock.patch('integrations.tasks.send_notification'):
            self.conv, _, _ = get_or_create_conversation(
                self.buyer, 'imported', listing.pk, 'Цікавить авто',
            )

    def _ids(self, user):
        resp = auth_client(user).get(CONVERSATIONS_URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        return [c['id'] for c in resp.data['results']]  # 4.7: the list is paginated

    def test_broker_sees_imported_conversation(self):
        self.assertEqual(self._ids(self.broker), [self.conv.pk])

    def test_admin_sees_imported_conversation(self):
        self.assertEqual(self._ids(self.admin), [self.conv.pk])

    def test_buyer_does_not_see_foreign_imported_conversation(self):
        self.assertEqual(self._ids(self.other), [])

    def test_dealer_does_not_see_foreign_imported_conversation(self):
        self.assertEqual(self._ids(self.dealer), [])

    def test_is_staff_without_role_does_not_see(self):
        self.assertEqual(self._ids(self.staff_only), [])

    def test_buyer_cannot_open_foreign_imported_conversation(self):
        resp = auth_client(self.other).get(f'{CONVERSATIONS_URL}{self.conv.pk}/')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_dealer_cannot_open_foreign_imported_conversation(self):
        resp = auth_client(self.dealer).get(f'{CONVERSATIONS_URL}{self.conv.pk}/')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_is_staff_without_role_cannot_open(self):
        resp = auth_client(self.staff_only).get(f'{CONVERSATIONS_URL}{self.conv.pk}/')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_broker_can_open(self):
        resp = auth_client(self.broker).get(f'{CONVERSATIONS_URL}{self.conv.pk}/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_anonymous_gets_401(self):
        resp = self.client.get(CONVERSATIONS_URL)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)


class TestImportedConversationNotifications(TestCase):
    def test_import_conversation_notifies_only_brokers_and_admins(self):
        from messaging.services import get_or_create_conversation
        broker = make_broker()
        admin = make_admin_role()
        make_staff()  # is_staff without a role
        make_moderator()
        make_dealer()
        buyer = make_user()
        listing = make_listing(make_vehicle(), make_user())
        # 4.7: Telegram goes after the commit (transaction.on_commit).
        with mock.patch('integrations.tasks.send_notification') as task, self.captureOnCommitCallbacks(execute=True):
            get_or_create_conversation(buyer, 'imported', listing.pk, 'Привіт')
        recipients = [c.args[0] for c in task.delay.call_args_list]
        self.assertCountEqual(recipients, [broker.pk, admin.pk])

    def test_participant_is_first_broker_then_admin(self):
        from messaging.services import get_or_create_conversation
        admin = make_admin_role()
        broker = make_broker()
        buyer = make_user()
        listing = make_listing(make_vehicle(), make_user())
        with mock.patch('integrations.tasks.send_notification'):
            conv, _, _ = get_or_create_conversation(buyer, 'imported', listing.pk, 'Привіт')
        self.assertEqual(set(conv.participants.all()), {buyer, broker})
        broker.delete()
        listing2 = make_listing(make_vehicle(), make_user())
        with mock.patch('integrations.tasks.send_notification'):
            conv2, _, _ = get_or_create_conversation(buyer, 'imported', listing2.pk, 'Привіт')
        self.assertEqual(set(conv2.participants.all()), {buyer, admin})


class TestDealerApplicationAdmin(TestCase):
    def setUp(self):
        self.admin = make_staff(superuser=True)
        self.user = make_user()
        self.app = apply_for_dealer(self.user, 'ТОВ Авто', 'Іван', '+380991234567')
        self.client.force_login(self.admin)

    def test_approve_via_admin_form_is_not_possible(self):
        from django.contrib import admin as dj_admin
        model_admin = dj_admin.site._registry[DealerApplication]
        self.assertIn('status', model_admin.readonly_fields)
        self.assertIn('agreed_to_processing_at', model_admin.readonly_fields)
        # POST of the form with status=approved does not change the status
        url = f'/admin/users/dealerapplication/{self.app.pk}/change/'
        self.client.post(url, {
            'user': self.user.pk, 'company_name': 'ТОВ Авто', 'full_name': 'Іван',
            'contact_phone': '+380', 'documents': '', 'status': 'approved',
            'review_notes': 'Внутрішня нотатка',
        })
        self.app.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(self.app.status, DealerApplication.Status.PENDING)
        self.assertEqual(self.app.review_notes, '')
        self.assertFalse(self.user.is_verified_dealer)

    def test_approve_action_sets_dealer(self):
        with self.captureOnCommitCallbacks(execute=True):  # the email goes after the commit (3.4a)
            resp = self.client.post('/admin/users/dealerapplication/', {
                'action': '_approve', '_selected_action': [self.app.pk],
            })
        self.assertEqual(resp.status_code, status.HTTP_302_FOUND)
        self.app.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(self.app.status, DealerApplication.Status.APPROVED)
        self.assertTrue(self.user.is_verified_dealer)
        self.assertEqual(self.user.role, 'dealer')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])

    def _reject(self, **extra):
        return self.client.post('/admin/users/dealerapplication/', {
            'action': '_reject', '_selected_action': [self.app.pk], **extra,
        })

    def test_reject_action_asks_for_the_reason_first(self):
        for extra in ({}, {'apply': '1', 'reason': '  '}):
            with self.subTest(extra=extra):
                self.assertContains(self._reject(**extra), 'її побачить заявник')
                self.app.refresh_from_db()
                self.assertEqual(self.app.status, DealerApplication.Status.PENDING)

    def test_reject_action_stores_the_reason(self):
        self.assertEqual(self._reject(apply='1', reason='Немає виписки').status_code, status.HTTP_302_FOUND)
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, DealerApplication.Status.REJECTED)
        self.assertEqual(self.app.review_notes, 'Немає виписки')

    def test_reject_action_leaves_a_decided_application(self):
        approve_application(self.app, self.admin)
        self.assertEqual(self._reject(apply='1', reason='Пізно').status_code, status.HTTP_302_FOUND)
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, DealerApplication.Status.APPROVED)

    def test_view_only_staff_cannot_decide(self):
        viewer = make_staff('viewer@test.com')
        viewer.user_permissions.add(Permission.objects.get(codename='view_dealerapplication'))
        self.client.force_login(viewer)
        for data in ({'action': '_approve'}, {'action': '_reject', 'apply': '1', 'reason': 'Ні'}):
            with self.subTest(data=data):
                self.client.post('/admin/users/dealerapplication/', {**data, '_selected_action': [self.app.pk]})
                self.app.refresh_from_db()
                self.assertEqual(self.app.status, DealerApplication.Status.PENDING)

    def test_approve_is_atomic(self):
        with mock.patch('users.services._notify', side_effect=RuntimeError('boom')):
            with self.assertRaisesMessage(RuntimeError, 'boom'):
                approve_application(self.app, self.admin)
        self.app.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(self.app.status, DealerApplication.Status.PENDING)
        self.assertFalse(self.user.is_verified_dealer)


class TestAssignRoleActions(TestCase):
    def setUp(self):
        self.admin = make_staff(superuser=True)
        self.client.force_login(self.admin)

    def _run(self, action, user):
        resp = self.client.post('/admin/users/customuser/', {
            'action': action, '_selected_action': [user.pk],
        })
        self.assertEqual(resp.status_code, status.HTTP_302_FOUND)
        user.refresh_from_db()

    def test_assign_moderator_action(self):
        user = make_user()
        self._run('assign_moderator', user)
        self.assertEqual(user.role, 'moderator')
        self.assertTrue(user.is_staff)
        self.assertEqual(list(user.groups.values_list('name', flat=True)), ['Модератори'])
        self.assertTrue(user.has_perm('local_listings.moderate_locallisting'))
        # repeated run is idempotent
        self._run('assign_moderator', user)
        self.assertEqual(user.groups.count(), 1)
        self.assertEqual(user.role, 'moderator')

    def test_revoke_moderator_action(self):
        user = make_moderator()
        self._run('revoke_moderator', user)
        self.assertEqual(user.role, 'buyer')
        self.assertFalse(user.is_staff)
        self.assertEqual(user.groups.count(), 0)
        self._run('revoke_moderator', user)
        self.assertEqual(user.role, 'buyer')

    def test_assign_and_revoke_broker_action(self):
        user = make_user()
        self._run('assign_broker', user)
        self.assertEqual(user.role, 'broker')
        self.assertTrue(user.is_staff)
        self.assertEqual(list(user.groups.values_list('name', flat=True)), ['Брокери'])
        self._run('assign_broker', user)
        self.assertEqual(user.groups.count(), 1)
        self._run('revoke_broker', user)
        self.assertEqual(user.role, 'buyer')
        self.assertFalse(user.is_staff)

    def test_revoke_returns_verified_dealer_to_dealer(self):
        user = make_user(role='moderator', is_verified_dealer=True)
        self._run('revoke_moderator', user)
        self.assertEqual(user.role, 'dealer')


class TestRoleGroupsMigration(TestCase):
    def test_groups_and_permissions(self):
        names = {
            g.name: set(g.permissions.values_list('codename', flat=True))
            for g in Group.objects.all()
        }
        self.assertIn('moderate_locallisting', names['Модератори'])
        self.assertIn('moderate_locallisting', names['Адміністратори'])
        self.assertIn('change_locallisting', names['Модератори'])
        self.assertEqual(
            names['Брокери'],
            {'view_calculation', 'view_lead', 'change_lead', 'view_leadstatuschange'},
        )
        self.assertFalse({c for c in names['Модератори'] if c.endswith('lead')})


class TestModerationRequiresPermission(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.listing = make_local_listing(self.owner, status='pending')
        self.url = LOCAL_DETAIL.format(self.listing.pk)

    def test_regular_user_does_not_see_foreign_pending(self):
        resp = auth_client(make_user()).get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_moderator_sees_pending(self):
        resp = auth_client(make_moderator()).get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_broker_without_permission_does_not_see_pending(self):
        resp = auth_client(make_broker()).get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_is_staff_without_permission_does_not_see_pending(self):
        resp = auth_client(make_staff()).get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_admin_action_without_permission_changes_nothing(self):
        user = make_staff()
        user.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='local_listings',
            codename__in=['view_locallisting', 'change_locallisting'],
        ))
        self.client.force_login(user)
        resp = self.client.post('/admin/local_listings/locallisting/', {
            'action': 'approve_listings', '_selected_action': [self.listing.pk],
        })
        self.assertEqual(resp.status_code, status.HTTP_302_FOUND)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, 'pending')

    def test_admin_action_with_permission_approves(self):
        self.client.force_login(make_moderator())
        self.client.get(f'/admin/local_listings/locallisting/{self.listing.pk}/change/')  # only a seen ad is approved
        resp = self.client.post('/admin/local_listings/locallisting/', {
            'action': 'approve_listings', '_selected_action': [self.listing.pk],
        })
        self.assertEqual(resp.status_code, status.HTTP_302_FOUND)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, 'active')


class TestModeratorBoundaries(TestCase):
    """Q10: a moderator does not see payments, tariffs, Calculation, users and others' import dialogs.

    SiteSettings (1.12): a moderator and a broker do not open site settings. Lead (2.1) does not exist yet.
    """

    def setUp(self):
        self.moderator = make_moderator()
        self.client.force_login(self.moderator)

    def test_payments_forbidden(self):
        resp = self.client.get('/admin/payments/payment/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_pricing_calculation_forbidden(self):
        resp = self.client.get('/admin/pricing/calculation/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_pricing_tariffs_forbidden(self):
        resp = self.client.get('/admin/pricing/exchangerate/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_users_forbidden(self):
        resp = self.client.get('/admin/users/customuser/')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_moderation_queue_visible(self):
        resp = self.client.get('/admin/local_listings/locallisting/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_group_has_no_forbidden_permissions(self):
        perms = Group.objects.get(name='Модератори').permissions.values_list(
            'content_type__app_label', flat=True,
        )
        self.assertEqual(set(perms) & {'payments', 'pricing', 'users', 'site_settings'}, set())

    def test_site_settings_change_get_forbidden(self):
        from django.urls import reverse
        url = reverse('admin:site_settings_sitesettings_change', args=[1])
        for user in (self.moderator, make_broker()):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

    def test_site_settings_change_post_forbidden(self):
        from django.urls import reverse
        url = reverse('admin:site_settings_sitesettings_change', args=[1])
        for user in (self.moderator, make_broker()):
            self.client.force_login(user)
            self.assertEqual(self.client.post(url, {'phone': '+380500000000'}).status_code,
                             status.HTTP_403_FORBIDDEN)

    def test_cannot_open_foreign_imported_conversation(self):
        from messaging.services import get_or_create_conversation
        listing = make_listing(make_vehicle(), make_user())
        with mock.patch('integrations.tasks.send_notification'):
            conv, _, _ = get_or_create_conversation(make_user(), 'imported', listing.pk, 'Hi')
        resp = auth_client(self.moderator).get(f'{CONVERSATIONS_URL}{conv.pk}/')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class TestSellerTypeDealer(TestCase):
    """05-Q22: seller_type=dealer only for a verified dealer."""

    def _payload(self):
        region, city = make_region_city()
        return dict(
            **REQUIRED_SPECS, **catalog_ids(), year=2020, mileage_km=50000,
            fuel_type='petrol', transmission='auto', body_type='sedan',
            price='500000', currency='UAH', price_type='fixed',
            region=region.pk, city=city.pk, agreed_to_rules=True, legal_confirmed=True, seller_type='dealer',
        )

    def test_unverified_user_dealer_claim_is_ignored(self):
        # 8.6 (D1.1): the server determines the seller type - an application "dealer" gives not 400 but a private
        # listing
        resp = auth_client(make_user()).post('/api/v1/local/listings/', self._payload(), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data['seller_type'], 'private')

    def test_verified_dealer_gets_201(self):
        resp = auth_client(make_dealer()).post('/api/v1/local/listings/', self._payload(), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)


# ── Security review of 1.2 ────────────────────────────────────────────────────

class TestBareAdminRoleGivesNothing(TestCase):
    """role='admin' without is_staff/is_superuser gives no rights (a self-appointed admin)."""

    def setUp(self):
        self.fake = make_user(role='admin')

    def test_is_admin_role_false(self):
        self.assertFalse(self.fake.is_admin_role)

    def test_not_in_brokers_and_admins(self):
        self.assertNotIn(self.fake, User.objects.brokers_and_admins())

    def test_cannot_open_imported_conversation(self):
        from messaging.services import get_or_create_conversation
        listing = make_listing(make_vehicle(), make_user())
        with mock.patch('integrations.tasks.send_notification'):
            conv, _, _ = get_or_create_conversation(make_user(), 'imported', listing.pk, 'Hi')
        resp = auth_client(self.fake).get(f'{CONVERSATIONS_URL}{conv.pk}/')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_not_notified_about_imported_conversation(self):
        from messaging.services import get_or_create_conversation
        listing = make_listing(make_vehicle(), make_user())
        with mock.patch('integrations.tasks.send_notification') as task:
            get_or_create_conversation(make_user(), 'imported', listing.pk, 'Hi')
        self.assertNotIn(self.fake.pk, [c.args[0] for c in task.delay.call_args_list])

    def test_deals_listing_buyers_hidden(self):
        listing = make_local_listing(make_user())
        resp = auth_client(self.fake).get(f'/api/v1/deals/listing-buyers/{listing.pk}/')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class TestRevokeBrokerReleasesConversations(TestCase):
    def test_former_broker_removed_and_successor_added(self):
        from messaging.services import get_or_create_conversation
        from users.services import revoke_role
        broker = make_broker()
        admin = make_admin_role()
        listing = make_listing(make_vehicle(), make_user())
        with mock.patch('integrations.tasks.send_notification'):
            conv, _, _ = get_or_create_conversation(make_user(), 'imported', listing.pk, 'Hi')
        self.assertTrue(conv.participants.filter(pk=broker.pk).exists())
        revoke_role(broker, 'broker')
        self.assertFalse(conv.participants.filter(pk=broker.pk).exists())
        self.assertTrue(conv.participants.filter(pk=admin.pk).exists())


class TestRoleAdminHardening(TestCase):
    def _viewonly_staff(self):
        from django.contrib.auth.models import Permission
        user = make_staff()
        user.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='users', content_type__model='customuser',
            codename__in=['view_customuser', 'change_customuser'],
        ))
        return user

    def test_non_superuser_cannot_assign_role_via_action(self):
        target = make_user()
        self.client.force_login(self._viewonly_staff())
        self.client.post('/admin/users/customuser/', {
            'action': 'assign_broker', '_selected_action': [target.pk],
        })
        target.refresh_from_db()
        self.assertEqual(target.role, 'buyer')

    def test_staff_without_change_permission_has_no_role_actions(self):
        from django.contrib.auth.models import Permission
        user = make_staff()
        user.user_permissions.add(Permission.objects.get(codename='view_customuser'))
        self.client.force_login(user)
        target = make_user()
        resp = self.client.post('/admin/users/customuser/', {
            'action': 'assign_broker', '_selected_action': [target.pk],
        })
        # 1.13: all actions require change - there is no action form, a POST just shows the list.
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertNotContains(resp, 'name="action"')
        target.refresh_from_db()
        self.assertEqual(target.role, 'buyer')

    def test_role_and_verified_dealer_readonly_in_form(self):
        from django.contrib import admin as dj_admin
        ma = dj_admin.site._registry[User]
        self.assertIn('role', ma.readonly_fields)
        self.assertIn('is_verified_dealer', ma.readonly_fields)

    def test_assign_moderator_removes_broker_group(self):
        from users.services import assign_role
        user = make_broker()
        assign_role(user, 'moderator')
        self.assertEqual(list(user.groups.values_list('name', flat=True)), ['Модератори'])

    def test_ban_skips_staff_and_superusers(self):
        # 1.13: staff and superusers are not blocked (first remove the role).
        from users.admin import ban_users
        request = mock.MagicMock()
        request.POST = {'apply': '1', 'reason': 'Спам'}
        request.user = make_staff(superuser=True)
        staff = make_staff()
        su = make_staff(superuser=True)
        ban_users(mock.MagicMock(), request, User.objects.filter(pk__in=[staff.pk, su.pk]))
        staff.refresh_from_db()
        su.refresh_from_db()
        self.assertFalse(staff.is_banned)
        self.assertFalse(su.is_banned)

    def test_moderator_cannot_change_owner_via_change_form(self):
        owner = make_user()
        thief = make_user()
        listing = make_local_listing(owner, status='pending')
        self.client.force_login(make_moderator())
        url = f'/admin/local_listings/locallisting/{listing.pk}/change/'
        seen_state = self.client.get(url).context['adminform'].form['seen_state'].value()
        resp = self.client.post(url, {
            'owner': thief.pk, 'status': 'active', 'make': 'Toyota', 'model': 'Camry',
            'year': 2020, 'mileage_km': 1, 'fuel_type': 'petrol', 'transmission': 'auto',
            'body_type': 'sedan', 'condition': listing.condition, 'price': '1', 'currency': 'UAH', 'price_type': 'fixed',
            'region': listing.region_id, 'city': listing.city_id,
            'images-TOTAL_FORMS': 0, 'images-INITIAL_FORMS': 0, 'seen_state': seen_state,
        })
        # the form was saved (302), but owner/status from the POST were ignored
        self.assertEqual(resp.status_code, status.HTTP_302_FOUND)
        listing.refresh_from_db()
        self.assertEqual(listing.year, 2020)
        self.assertEqual(listing.owner_id, owner.pk)
        self.assertEqual(listing.status, 'pending')


class TestDemoteBareAdminMigration(TestCase):
    def test_demotes_only_non_superusers(self):
        import importlib

        from django.apps import apps
        mod = importlib.import_module('users.migrations.0011_demote_bare_admin_role')
        fake = make_user(role='admin')
        dealer_fake = make_user(role='admin', is_verified_dealer=True)
        real = make_staff(superuser=True, role='admin')
        mod.demote(apps, None)
        for u in (fake, dealer_fake, real):
            u.refresh_from_db()
        self.assertEqual(
            (fake.role, dealer_fake.role, real.role), ('buyer', 'dealer', 'admin'),
        )


# ─── Task 1.3: JWT in httpOnly cookie + CSRF ────────────────────────────────

REFRESH_URL = TOKEN_REFRESH_URL
CSRF_URL = '/api/v1/auth/csrf/'
PROFILE_URL = '/api/v1/auth/profile/'
SHOPS_URL = '/api/v1/auth/me/trusted-shops/'


def _expired_access(user):
    from datetime import timedelta

    from rest_framework_simplejwt.tokens import AccessToken
    token = AccessToken.for_user(user)
    token.set_exp(lifetime=-timedelta(minutes=1))
    return str(token)


def _load_settings(env):
    """A separate copy of core/settings.py with a substituted environment (does not touch the Django settings)."""
    import importlib.util
    import os

    from django.conf import settings as dj_settings
    path = os.path.join(dj_settings.BASE_DIR, 'core', 'settings.py')
    spec = importlib.util.spec_from_file_location('settings_env_probe', path)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(os.environ, env):
        spec.loader.exec_module(module)
    return module


def _blacklisted(token):
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
    return BlacklistedToken.objects.filter(token__jti=token['jti']).exists()


class CookieAuthTests(CleanCacheTestCase):

    def setUp(self):
        super().setUp()
        self.user = make_user()
        self.client = APIClient(enforce_csrf_checks=True)

    def _login(self):
        resp = self.client.post(TOKEN_URL, {'email': self.user.email, 'password': TEST_PASSWORD}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        return resp

    def _csrf(self):
        resp = self.client.get(CSRF_URL)
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)
        return {'HTTP_X_CSRFTOKEN': self.client.cookies['csrftoken'].value}

    # 23-D20 (part 1)
    def test_login_sets_httponly_cookies(self):
        resp = self._login()
        access, refresh = resp.cookies['access'], resp.cookies['refresh']
        self.assertTrue(access['httponly'])
        self.assertTrue(refresh['httponly'])
        self.assertEqual(access['samesite'], 'Lax')
        self.assertEqual(refresh['samesite'], 'Lax')
        self.assertEqual(access['path'], '/')
        self.assertEqual(refresh['path'], '/api/v1/auth/')
        self.assertEqual(access['max-age'], 15 * 60)
        self.assertEqual(refresh['max-age'], 7 * 24 * 3600)

    def test_login_updates_last_login(self):
        self._login()
        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.last_login)

    @override_settings(AUTH_COOKIE_SECURE=True)
    def test_secure_flag_from_settings(self):
        resp = self._login()
        self.assertTrue(resp.cookies['access']['secure'])
        self.assertTrue(resp.cookies['refresh']['secure'])

    @override_settings(AUTH_COOKIE_SECURE=False)
    def test_no_secure_flag_when_disabled(self):
        resp = self._login()
        self.assertEqual(resp.cookies['access']['secure'], '')

    # Session mark for the front end (1.4): read by JS, contains no token.
    def test_login_sets_readable_session_hint(self):
        resp = self._login()
        hint = resp.cookies['has_session']
        self.assertEqual(hint.value, '1')
        self.assertEqual(hint['httponly'], '')
        self.assertEqual(hint['path'], '/')
        self.assertEqual(hint['max-age'], 7 * 24 * 3600)

    def test_refresh_failure_clears_session_hint(self):
        resp = APIClient().post(REFRESH_URL, {'refresh': 'garbage'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(resp.cookies['has_session']['max-age'], 0)

    # 23-D20 (part 2): from task 1.4 tokens only in cookies, not in the body.
    def test_token_body_has_no_tokens(self):
        resp = self._login()
        self.assertEqual(resp.data, {'ok': True})
        self.assertIn('access', resp.cookies)
        self.assertIn('refresh', resp.cookies)

        resp = self.client.post(REFRESH_URL, **self._csrf())
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertEqual(resp.data, {'ok': True})
        self.assertIn('access', resp.cookies)
        self.assertIn('refresh', resp.cookies)

    def test_csrf_endpoint_sets_readable_cookie(self):
        resp = self.client.get(CSRF_URL)
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(resp.cookies['csrftoken']['httponly'], '')

    def test_cookie_auth_get_profile(self):
        self._login()
        self.client.credentials()  # only cookie, without Bearer
        resp = self.client.get(PROFILE_URL)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['email'], self.user.email)

    def test_cookie_auth_post_without_csrf_forbidden(self):
        self._login()
        resp = self.client.post(SHOPS_URL, {'name': 'Shop'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn('CSRF', str(resp.data['detail']))

    def test_cookie_auth_post_with_csrf_ok(self):
        self._login()
        resp = self.client.post(SHOPS_URL, {'name': 'Shop'}, format='json', **self._csrf())
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)

    def test_bearer_post_without_csrf_ok(self):
        from rest_framework_simplejwt.tokens import AccessToken
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {AccessToken.for_user(self.user)}')
        resp = self.client.post(SHOPS_URL, {'name': 'Shop'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)

    def test_bearer_invalid_still_401(self):
        # An explicit API client with a bad token — 401, as in SimpleJWT.
        self.client.credentials(HTTP_AUTHORIZATION='Bearer garbage')
        resp = self.client.get('/api/v1/pricing/rates/')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_expired_cookie_on_protected_is_401(self):
        self.client.cookies['access'] = _expired_access(self.user)
        resp = self.client.get(PROFILE_URL)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn('Bearer', resp['WWW-Authenticate'])

    def test_forged_signature_cookie_on_protected_is_401(self):
        # C4: a token with a valid payload but signed with someone else's key is not accepted (PyJWT 2.15).
        import jwt
        from rest_framework_simplejwt.tokens import AccessToken
        payload = dict(AccessToken.for_user(self.user).payload)
        self.client.cookies['access'] = jwt.encode(payload, 'x' * 64, algorithm='HS256')
        resp = self.client.get(PROFILE_URL)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_garbage_cookie_on_allowany_get_is_anonymous(self):
        self.client.cookies['access'] = 'garbage'
        resp = self.client.get('/api/v1/pricing/rates/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_banned_user_cookie_is_anonymous(self):
        self._login()
        self.user.is_banned = True
        self.user.save(update_fields=['is_banned'])
        resp = self.client.get(PROFILE_URL)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    # 23-D21
    def test_refresh_from_cookie_rotates(self):
        login = self._login()
        old_refresh = login.cookies['refresh'].value
        old_access = login.cookies['access'].value
        resp = self.client.post(REFRESH_URL, **self._csrf())
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertNotEqual(resp.cookies['refresh'].value, old_refresh)
        self.assertNotEqual(resp.cookies['access'].value, old_access)
        self.assertEqual(resp.cookies['refresh']['path'], '/api/v1/auth/')

        # past the few minutes in which a lost answer may be asked for again (tests_sessions)
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
        BlacklistedToken.objects.update(blacklisted_at=timezone.now() - timedelta(days=1))
        reuse = APIClient().post(REFRESH_URL, {'refresh': old_refresh}, format='json')
        self.assertEqual(reuse.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(reuse.cookies['access']['max-age'], 0)

    def test_refresh_from_cookie_without_csrf_forbidden(self):
        self._login()
        resp = self.client.post(REFRESH_URL)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_refresh_from_body_without_csrf_ok(self):
        # Bearer clients send the refresh in the body without X-CSRFToken.
        refresh = RefreshToken.for_user(self.user)
        resp = APIClient(enforce_csrf_checks=True).post(REFRESH_URL, {'refresh': str(refresh)}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertIn('access', resp.cookies)

    def test_refresh_garbage_is_neutral_401(self):
        resp = APIClient().post(REFRESH_URL, {'refresh': 'garbage'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(resp.data, {'detail': 'Сесія завершилась. Увійдіть знову.'})

    # Logout (01-S13)
    def test_logout_with_expired_access_and_refresh_cookie(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.user)
        self.client.cookies['access'] = _expired_access(self.user)
        self.client.cookies['refresh'] = str(refresh)
        resp = self.client.post(LOGOUT_URL, **self._csrf())
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.assertTrue(_blacklisted(refresh))
        self.assertEqual(resp.cookies['access']['max-age'], 0)
        self.assertEqual(resp.cookies['refresh']['max-age'], 0)
        self.assertEqual(resp.cookies['refresh']['path'], '/api/v1/auth/')
        self.assertEqual(resp.cookies['has_session']['max-age'], 0)

    def test_logout_refresh_cookie_without_csrf_forbidden(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.user)
        self.client.cookies['refresh'] = str(refresh)
        resp = self.client.post(LOGOUT_URL)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(_blacklisted(refresh))

    def test_logout_foreign_refresh_rejected(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        foreign = RefreshToken.for_user(make_user())
        resp = auth_client(self.user).post(LOGOUT_URL, {'refresh': str(foreign)}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(_blacklisted(foreign))

    def test_logout_own_refresh_in_body(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        own = RefreshToken.for_user(self.user)
        resp = auth_client(self.user).post(LOGOUT_URL, {'refresh': str(own)}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(_blacklisted(own))

    def test_logout_garbage_refresh_neutral_text(self):
        resp = APIClient().post(LOGOUT_URL, {'refresh': 'garbage'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp.data, {'detail': 'Сесію вже завершено.'})

    def test_jwt_lifetimes_from_env(self):
        from datetime import timedelta
        module = _load_settings({'JWT_ACCESS_MINUTES': '30', 'JWT_REFRESH_DAYS': '14'})
        self.assertEqual(module.SIMPLE_JWT['ACCESS_TOKEN_LIFETIME'], timedelta(minutes=30))
        self.assertEqual(module.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'], timedelta(days=14))

    def test_open_cors_disables_credentials(self):
        # Review 1.3: "all origins" + credentials = any site reads data via the cookie.
        self.assertTrue(_load_settings({'CORS_ALLOW_ALL_ORIGINS': 'false'}).CORS_ALLOW_CREDENTIALS)
        self.assertFalse(_load_settings({'CORS_ALLOW_ALL_ORIGINS': 'true'}).CORS_ALLOW_CREDENTIALS)

    def test_samesite_none_rejected(self):
        from django.core.exceptions import ImproperlyConfigured
        with self.assertRaisesMessage(ImproperlyConfigured, 'AUTH_COOKIE_SAMESITE'):
            _load_settings({'AUTH_COOKIE_SAMESITE': 'None'})

    # Review 1.3: login CSRF via a cross-site HTML form.
    def test_login_form_encoded_rejected(self):
        resp = self.client.post(TOKEN_URL, {'email': self.user.email, 'password': TEST_PASSWORD})
        self.assertEqual(resp.status_code, status.HTTP_415_UNSUPPORTED_MEDIA_TYPE)
        self.assertNotIn('access', resp.cookies)

    def test_logout_form_encoded_rejected(self):
        resp = self.client.post(LOGOUT_URL, {'refresh': 'garbage'})
        self.assertEqual(resp.status_code, status.HTTP_415_UNSUPPORTED_MEDIA_TYPE)
        self.assertNotIn('access', resp.cookies)

    def test_login_rotates_csrf_token(self):
        before = self._csrf()['HTTP_X_CSRFTOKEN']
        resp = self._login()
        self.assertNotEqual(resp.cookies['csrftoken'].value, before)

    def test_cookie_post_on_allowany_without_csrf_forbidden(self):
        # An action on behalf of the logged-in user (the calculation will land in their history) — only with CSRF.
        self._login()
        resp = self.client.post('/api/v1/pricing/calculate/', {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_cookie_post_foreign_origin_forbidden(self):
        self._login()
        resp = self.client.post(
            SHOPS_URL, {'name': 'Shop'}, format='json',
            HTTP_ORIGIN='https://evil.example', **self._csrf(),
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn('Origin', str(resp.data['detail']))

    def test_refresh_for_deleted_user_is_401(self):
        refresh = RefreshToken.for_user(self.user)
        self.user.delete()
        resp = APIClient().post(REFRESH_URL, {'refresh': str(refresh)}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    # Regression: an endpoint without DRF cookie authentication does not touch the cookie and CSRF.
    # The keys are needed: without them the callback answers 503 before the field check (6.7).
    @override_settings(LIQPAY_PUBLIC_KEY='test_pub', LIQPAY_PRIVATE_KEY='test_priv')
    def test_liqpay_callback_ignores_cookie_and_csrf(self):
        self._login()
        resp = self.client.post('/api/v1/payments/liqpay/callback/', {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp.data, {'detail': 'invalid'})


class CookieAuthAllowAnyTests(CleanCacheTestCase):
    """09-Q7: an expired cookie does not break AllowAny endpoints."""

    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command
        call_command('seed_rates', verbosity=0)
        call_command('seed_auction_fees', '--clear', verbosity=0)
        cls.user = make_user()

    def test_expired_cookie_on_allowany_is_anonymous(self):
        client = APIClient(enforce_csrf_checks=True)
        client.cookies['access'] = _expired_access(self.user)
        resp = client.post('/api/v1/pricing/calculate/', {
            'auction': 'copart', 'auction_price_usd': '5000', 'engine_cc': 2000,
            'fuel_type': 'petrol', 'vehicle_year': 2018, 'member_type': 'broker',
            'payment_type': 'secured', 'title_type': 'salvage',
            'us_port': 'houston', 'eu_port': 'klaipeda',
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, getattr(resp, 'data', None))


# ── Consent journal (task 1.14) ─────────────────────────────────────────────

class TestConsentLogRegistration(APITestCase):
    PAYLOAD = {**_REG_BASE, 'agreed_to_terms': True, 'confirmed_age_18': True}

    def setUp(self):
        super().setUp()
        cache.clear()

    def _set_version(self, version):
        from site_settings.models import SiteSettings
        s = SiteSettings.load()
        s.legal_docs_version = version
        s.save()

    def test_without_age_confirmation_400_and_nothing_created(self):
        payload = {k: v for k, v in self.PAYLOAD.items() if k != 'confirmed_age_18'}
        resp = self.client.post(REGISTER_URL, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('confirmed_age_18', resp.data)
        self.assertFalse(User.objects.filter(email=_REG_BASE['email']).exists())
        self.assertEqual(ConsentRecord.objects.count(), 0)

    def test_age_false_400(self):
        resp = self.client.post(REGISTER_URL, {**self.PAYLOAD, 'confirmed_age_18': False}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(ConsentRecord.objects.count(), 0)

    def test_register_writes_three_records_with_version(self):
        self._set_version('2026-10-01')
        resp = self.client.post(REGISTER_URL, self.PAYLOAD, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email=_REG_BASE['email'])
        records = ConsentRecord.objects.all()
        self.assertEqual(records.count(), 3)
        self.assertEqual(
            sorted(r.document for r in records),
            [ConsentDocument.AGE_18, ConsentDocument.PRIVACY, ConsentDocument.TERMS],
        )
        for r in records:
            self.assertEqual(r.user, user)
            self.assertEqual(r.method, ConsentMethod.REGISTER)
            self.assertEqual(r.doc_version, '2026-10-01')
        self.assertIsNotNone(user.agreed_to_terms_at)

    def test_new_version_does_not_change_old_records(self):
        self._set_version('v1')
        self.client.post(REGISTER_URL, self.PAYLOAD, format='json')
        self._set_version('v2')
        self.client.post(REGISTER_URL, {**self.PAYLOAD, 'email': 'second@test.com'}, format='json')
        self.assertEqual(ConsentRecord.objects.filter(doc_version='v1').count(), 3)
        self.assertEqual(ConsentRecord.objects.filter(doc_version='v2', user__email='second@test.com').count(), 3)

    def test_empty_version_allowed(self):
        self.client.post(REGISTER_URL, self.PAYLOAD, format='json')
        self.assertEqual(ConsentRecord.objects.filter(doc_version='').count(), 3)

    def test_consent_failure_rolls_back_user(self):
        with mock.patch('users.serializers.record_consents', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                self.client.post(REGISTER_URL, self.PAYLOAD, format='json')
        self.assertFalse(User.objects.filter(email=_REG_BASE['email']).exists())

    def test_queryset_update_bulk_update_delete_forbidden(self):
        self.client.post(REGISTER_URL, self.PAYLOAD, format='json')
        with self.assertRaises(ImmutableError):
            ConsentRecord.objects.update(doc_version='x')
        with self.assertRaises(ImmutableError):
            ConsentRecord.objects.filter(document='terms').update(doc_version='x')
        with self.assertRaises(ImmutableError):
            ConsentRecord.objects.bulk_update(list(ConsentRecord.objects.all()), ['doc_version'])
        with self.assertRaises(ImmutableError):
            ConsentRecord.objects.all().delete()
        with self.assertRaises(ImmutableError):
            ConsentRecord.objects.first().delete()
        self.assertEqual(ConsentRecord.objects.count(), 3)
        self.assertEqual(ConsentRecord.objects.exclude(doc_version='').count(), 0)

    def test_record_is_immutable(self):
        self.client.post(REGISTER_URL, self.PAYLOAD, format='json')
        record = ConsentRecord.objects.first()
        record.doc_version = 'hacked'
        with self.assertRaises(ImmutableError):
            record.save()

    def test_no_ip_or_user_agent_fields(self):
        names = {f.name for f in ConsentRecord._meta.get_fields()}
        for forbidden in ('ip', 'ip_address', 'user_agent', 'text', 'consent_text'):
            self.assertNotIn(forbidden, names)


class TestConsentLogDealer(APITestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user('dealerconsent@test.com')
        self.client.force_authenticate(self.user)

    def test_without_age_400(self):
        payload = {k: v for k, v in _APPLY_DATA.items() if k != 'confirmed_age_18'}
        resp = self.client.post(APPLY_URL, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('confirmed_age_18', resp.data)
        self.assertFalse(DealerApplication.objects.exists())
        self.assertEqual(ConsentRecord.objects.count(), 0)

    def test_age_false_400(self):
        resp = self.client.post(APPLY_URL, {**_APPLY_DATA, 'confirmed_age_18': False}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(DealerApplication.objects.exists())
        self.assertEqual(ConsentRecord.objects.count(), 0)

    def test_with_age_two_records(self):
        resp = self.client.post(APPLY_URL, _APPLY_DATA, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        records = ConsentRecord.objects.all()
        self.assertEqual(
            sorted(r.document for r in records), [ConsentDocument.AGE_18, ConsentDocument.DEALER_PROCESSING],
        )
        self.assertTrue(all(r.method == ConsentMethod.DEALER_FORM and r.user == self.user for r in records))
        self.assertIsNotNone(DealerApplication.objects.get().agreed_to_processing_at)


class TestConsentRecordAdmin(TestCase):
    URL = '/admin/users/consentrecord/'

    def setUp(self):
        self.user = make_user()
        self.record = ConsentRecord.objects.create(
            user=self.user, document=ConsentDocument.TERMS, method=ConsentMethod.REGISTER,
        )

    def test_admin_can_view_but_not_add_change_delete(self):
        self.client.force_login(make_staff(superuser=True))
        self.assertEqual(self.client.get(self.URL).status_code, 200)
        self.assertEqual(self.client.get(self.URL + 'add/').status_code, 403)
        self.assertEqual(self.client.get(f'{self.URL}{self.record.pk}/change/').status_code, 200)  # view-only
        self.assertEqual(self.client.post(f'{self.URL}{self.record.pk}/change/', {}).status_code, 403)
        self.assertEqual(self.client.get(f'{self.URL}{self.record.pk}/delete/').status_code, 403)
        self.assertEqual(self.client.post(f'{self.URL}{self.record.pk}/delete/', {'post': 'yes'}).status_code, 403)
        self.assertTrue(ConsentRecord.objects.filter(pk=self.record.pk).exists())

    def test_admin_role_staff_can_view(self):
        self.client.force_login(make_admin_role())
        self.assertEqual(self.client.get(self.URL).status_code, 200)

    def test_moderator_and_broker_denied(self):
        for maker in (make_moderator, make_broker):
            with self.subTest(maker=maker.__name__):
                self.client.force_login(maker())
                self.assertEqual(self.client.get(self.URL).status_code, 403)

    def test_regular_user_redirected_to_login(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.URL).status_code, 302)

    def test_moderator_does_not_see_section_in_index(self):
        self.client.force_login(make_moderator())
        self.assertNotContains(self.client.get('/admin/'), 'consentrecord')


class TestConsentRecordUserDeletion(TestCase):
    def test_deleting_user_keeps_record_with_null_user(self):
        user = make_user()
        ConsentRecord.objects.create(user=user, document=ConsentDocument.TERMS, method=ConsentMethod.REGISTER)
        user.delete()
        record = ConsentRecord.objects.get()
        self.assertIsNone(record.user)
        self.assertEqual(record.document, ConsentDocument.TERMS)

    def test_deleting_lead_keeps_record_with_public_id(self):
        from leads.models import Lead
        from leads.services import create_lead
        from site_settings.models import SiteSettings
        s = SiteSettings.load()
        s.partner_name = 'Партнер'
        s.save()
        lead = create_lead(user=None, data={'name': 'Іван', 'phone': '0671234567', 'contact_method': 'telegram'})
        public_id = lead.public_id
        Lead.objects.filter(pk=lead.pk).delete()
        records = ConsentRecord.objects.all()
        self.assertEqual(records.count(), 2)
        for r in records:
            self.assertIsNone(r.lead)
            self.assertEqual(r.lead_public_id, public_id)


class PublicDisplayNameTest(TestCase):
    """Task 1.9: the public name is never derived from an email or a phone."""

    def _user(self, **kw):
        from tests.factories import make_user
        return make_user('secret.person@example.com', **kw)

    def test_first_and_last_name(self):
        from users.display import public_display_name
        self.assertEqual(public_display_name(self._user(first_name='Олена', last_name='Коваль')), 'Олена К.')

    def test_first_name_only(self):
        from users.display import public_display_name
        self.assertEqual(public_display_name(self._user(first_name='Олена')), 'Олена')

    def test_full_name_in_first_name_field_is_trimmed(self):
        from users.display import public_display_name
        user = self._user(first_name='Іван Петренко Іванович', last_name='Сидоренко Інший')
        self.assertEqual(public_display_name(user), 'Іван С.')
        user.first_name, user.last_name = 'Іван Петренко', ''
        self.assertEqual(public_display_name(user), 'Іван')

    def test_empty_is_anonymous_not_email(self):
        from users.display import public_display_name
        self.assertEqual(public_display_name(self._user()), 'Користувач')

    def test_last_name_only_is_anonymous(self):
        from users.display import public_display_name
        self.assertEqual(public_display_name(self._user(last_name='Коваль')), 'Користувач')

    def test_deleted_user(self):
        from types import SimpleNamespace

        from users.display import public_display_name
        gone = SimpleNamespace(first_name='Олена', last_name='Коваль', deleted_at=object())
        self.assertEqual(public_display_name(gone), 'Користувач видалений')
        self.assertEqual(public_display_name(None), 'Користувач видалений')


# ── Task 6.4: message language (LANGUAGE_CODE = 'uk') ───────────────────────

_RU_LETTERS = '[ыэъё]'


class UkrainianMessagesTests(CleanCacheTestCase):
    client_class = APIClient

    def test_weak_password_error_is_ukrainian(self):
        resp = self.client.post(
            REGISTER_URL,
            {**_REG_BASE, 'password': '12345678', 'agreed_to_terms': True, 'confirmed_age_18': True},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        text = str(resp.data['password'])
        self.assertRegex(text, '[іїєґ]')
        self.assertNotRegex(text, _RU_LETTERS)

    def test_logout_without_refresh_is_ukrainian(self):
        resp = self.client.post(LOGOUT_URL, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp.data['detail'], 'Сесію вже завершено.')

    def test_drf_401_is_ukrainian(self):
        resp = self.client.get(PROFILE_URL)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertRegex(str(resp.data['detail']), '[іїєґ]')
        self.assertNotRegex(str(resp.data['detail']), _RU_LETTERS)

    def test_drf_405_is_ukrainian(self):
        resp = self.client.put(LOGOUT_URL, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(str(resp.data['detail']), 'Метод "PUT" не дозволений.')


# ─── Blocks and journal (1.13) ──────────────────────────────────────────────

@override_settings(CAPTCHA_PROVIDER='off', CAPTCHA_ON_LOGIN=False)
class TestUserBlock(CleanCacheTestCase):

    def setUp(self):
        super().setUp()
        from local_listings.models import LocalListing
        self.LL = LocalListing
        self.admin = make_admin_role()
        self.victim = make_user('victim-block@test.com')

    def _block(self, reason='Спам'):
        from users.services import block_user
        return block_user(self.victim, self.admin, reason)

    def test_block_sets_flags_revokes_hides_and_logs(self):
        from audit.models import AuditAction, AuditLog
        from users.models import UserBlock
        active = make_local_listing(self.victim, status=self.LL.Status.ACTIVE)
        pending = make_local_listing(self.victim, status=self.LL.Status.PENDING)
        sold = make_local_listing(self.victim, status=self.LL.Status.SOLD)
        version = self.victim.session_version
        block = self._block()
        self.victim.refresh_from_db()
        self.assertTrue(self.victim.is_banned)
        self.assertFalse(self.victim.is_active)
        self.assertGreater(self.victim.session_version, version)
        self.assertEqual(block.reason, 'Спам')
        self.assertEqual(block.blocked_by, self.admin)
        self.assertEqual(UserBlock.objects.get(user=self.victim, unblocked_at__isnull=True), block)
        for listing, expected in ((active, 'blocked'), (pending, 'blocked'), (sold, 'sold')):
            listing.refresh_from_db()
            self.assertEqual(listing.status, expected)
        row = AuditLog.objects.get(action=AuditAction.USER_BLOCK)
        self.assertEqual(row.actor, self.admin)
        self.assertEqual(row.reason, 'Спам')
        self.assertEqual(row.after['hidden_listings'], 2)

    def test_empty_reason_rejected(self):
        from django.core.exceptions import ValidationError
        with self.assertRaisesMessage(ValidationError, "Причину блокування вказати обов'язково"):
            self._block('   ')
        self.victim.refresh_from_db()
        self.assertFalse(self.victim.is_banned)

    def test_staff_superuser_and_self_rejected(self):
        from django.core.exceptions import ValidationError

        from users.services import block_user
        with self.assertRaisesMessage(ValidationError, 'Співробітника не можна заблокувати'):
            block_user(make_staff(), self.admin, 'x')
        with self.assertRaisesMessage(ValidationError, 'Співробітника не можна заблокувати'):
            block_user(make_staff(superuser=True), self.admin, 'x')
        with self.assertRaisesMessage(ValidationError, 'самого себе'):
            block_user(self.admin, self.admin, 'x')

    def test_repeat_block_does_not_create_second_active(self):
        from users.models import UserBlock
        self.assertIsNotNone(self._block())
        self.assertIsNone(self._block('Ще раз'))
        self.assertEqual(UserBlock.objects.filter(user=self.victim, unblocked_at__isnull=True).count(), 1)

    def test_db_constraint_one_active_block(self):
        from django.db import IntegrityError, transaction

        from users.models import UserBlock
        UserBlock.objects.create(user=self.victim, reason='a')
        with self.assertRaises(IntegrityError), transaction.atomic():
            UserBlock.objects.create(user=self.victim, reason='b')

    def test_db_constraint_reason_not_empty(self):
        from django.db import IntegrityError, transaction

        from users.models import UserBlock
        with self.assertRaises(IntegrityError), transaction.atomic():
            UserBlock.objects.create(user=self.victim, reason='')

    def test_unblock_closes_block_logs_and_restores_ban_blocked_listings(self):
        from django.utils import timezone as django_timezone

        from audit.models import AuditAction, AuditLog
        from users.services import unblock_user
        listing = make_local_listing(self.victim, status=self.LL.Status.ACTIVE, moderated_at=django_timezone.now())  # approved
        block = self._block()
        self.assertTrue(unblock_user(self.victim, self.admin, 'Помилка модератора'))
        block.refresh_from_db()
        self.victim.refresh_from_db()
        listing.refresh_from_db()
        self.assertIsNotNone(block.unblocked_at)
        self.assertEqual(block.unblocked_by, self.admin)
        self.assertEqual(block.unblock_reason, 'Помилка модератора')
        self.assertFalse(self.victim.is_banned)
        self.assertTrue(self.victim.is_active)
        self.assertEqual(listing.status, 'active')  # 4.3a: the ban block is lifted together with the ban
        self.assertEqual(AuditLog.objects.get(action=AuditAction.USER_UNBLOCK).reason, 'Помилка модератора')
        # history is kept, a new block is possible
        self.assertIsNotNone(self._block('Знову'))
        self.assertEqual(self.victim.blocks.count(), 2)

    def test_unblock_requires_reason_and_skips_not_blocked(self):
        from django.core.exceptions import ValidationError

        from users.services import unblock_user
        with self.assertRaisesMessage(ValidationError, "Причину розблокування вказати обов'язково"):
            unblock_user(self.victim, self.admin, '')
        self.assertFalse(unblock_user(self.victim, self.admin, 'x'))

    def test_audit_failure_rolls_back_block(self):
        from users.models import UserBlock
        with mock.patch('audit.services.AuditLog.objects.create', side_effect=RuntimeError('db down')):
            with self.assertRaisesMessage(RuntimeError, 'db down'):
                self._block()
        self.victim.refresh_from_db()
        self.assertFalse(self.victim.is_banned)
        self.assertFalse(UserBlock.objects.exists())

    def test_login_blocked_before_9_5_shows_text_without_reason(self):
        from users.models import UserBlock

        self._block('Секретна причина')
        UserBlock.objects.update(reason_shown=False)  # as the rows written before the field
        resp = self.client.post('/api/v1/auth/token/', {'email': self.victim.email, 'password': TEST_PASSWORD},
                                content_type='application/json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(resp.json()['detail'], 'Акаунт заблоковано. Зверніться до підтримки')
        self.assertEqual(resp.json()['code'], 'account_blocked')
        self.assertNotIn('Секретна', resp.content.decode())

    def test_login_blocked_wrong_password_is_generic(self):
        self._block()
        resp = self.client.post('/api/v1/auth/token/', {'email': self.victim.email, 'password': 'wrong-pass-1'},
                                content_type='application/json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertNotIn('заблоковано', resp.content.decode())
        self.assertEqual(resp.json()['code'], 'no_active_account')

    def test_old_access_token_rejected_after_block(self):
        client = auth_client(self.victim)
        self.assertEqual(client.get('/api/v1/auth/profile/').status_code, status.HTTP_200_OK)
        self._block()
        self.assertEqual(client.get('/api/v1/auth/profile/').status_code, status.HTTP_401_UNAUTHORIZED)

    def test_role_assign_and_revoke_logged(self):
        from audit.models import AuditAction, AuditLog
        from users.services import assign_role, revoke_role
        user = make_user()
        assign_role(user, 'moderator', self.admin)
        revoke_role(user, 'moderator', self.admin)
        assign = AuditLog.objects.get(action=AuditAction.USER_ROLE_ASSIGN, target_id=str(user.pk))
        self.assertEqual(assign.actor, self.admin)
        self.assertEqual(assign.after['role'], 'moderator')
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.USER_ROLE_REVOKE, target_id=str(user.pk)).exists())


class TestUserBlockBackfillMigration(TestCase):

    def test_backfill_creates_block_for_banned_only_once(self):
        import importlib

        from django.apps import apps

        from users.models import UserBlock
        mig = importlib.import_module('users.migrations.0023_userblock_backfill')
        banned = make_user(is_banned=True, is_active=False)
        make_user()
        mig.backfill(apps, None)
        mig.backfill(apps, None)  # a repeated run does not duplicate
        block = UserBlock.objects.get()
        self.assertEqual(block.user, banned)
        self.assertEqual(block.reason, 'Заблоковано до впровадження журналу')
        self.assertIsNone(block.blocked_by)
        mig.unbackfill(apps, None)
        self.assertFalse(UserBlock.objects.exists())


class TestBlockAdminAction(CleanCacheTestCase):
    URL = '/admin/users/customuser/'

    def setUp(self):
        super().setUp()
        self.admin = make_staff(superuser=True)
        self.victim = make_user('victim-admin@test.com')
        self.client.force_login(self.admin)

    def _post(self, **extra):
        return self.client.post(self.URL, {'action': 'ban_users', '_selected_action': [self.victim.pk], **extra})

    def test_first_step_shows_reason_form(self):
        resp = self._post()
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Вкажіть причину блокування')
        self.victim.refresh_from_db()
        self.assertFalse(self.victim.is_banned)

    def test_empty_reason_shows_error_and_blocks_nobody(self):
        resp = self._post(apply='1', reason='  ')
        self.assertContains(resp, 'Причину блокування вказати обов&#x27;язково')
        self.victim.refresh_from_db()
        self.assertFalse(self.victim.is_banned)

    def test_with_reason_blocks_and_logs_actor(self):
        from audit.models import AuditAction, AuditLog
        resp = self._post(apply='1', reason='Шахрайство')
        self.assertEqual(resp.status_code, 302)
        self.victim.refresh_from_db()
        self.assertTrue(self.victim.is_banned)
        row = AuditLog.objects.get(action=AuditAction.USER_BLOCK)
        self.assertEqual(row.actor, self.admin)
        self.assertEqual(row.reason, 'Шахрайство')
        self.assertEqual(len(row.ip_hash), 64)

    def test_change_page_shows_block_history(self):
        self._post(apply='1', reason='Шахрайство')
        resp = self.client.get(f'{self.URL}{self.victim.pk}/change/')
        self.assertContains(resp, 'Шахрайство')

    def test_unban_action_with_reason(self):
        self._post(apply='1', reason='Шахрайство')
        resp = self.client.post(self.URL, {'action': 'unban_users', '_selected_action': [self.victim.pk],
                                           'apply': '1', 'reason': 'Оскаржено'})
        self.assertEqual(resp.status_code, 302)
        self.victim.refresh_from_db()
        self.assertFalse(self.victim.is_banned)


@override_settings(CAPTCHA_PROVIDER='off', CAPTCHA_ON_LOGIN=False)
class TestBlockedLoginTiming(CleanCacheTestCase):
    """Review 1.13: a failed login hashes the password the same number of times for any email."""

    def _hashes(self, email):
        from django.contrib.auth.hashers import PBKDF2PasswordHasher
        cache.clear()
        with mock.patch.object(PBKDF2PasswordHasher, 'encode', autospec=True,
                               side_effect=PBKDF2PasswordHasher.encode) as enc:
            resp = self.client.post('/api/v1/auth/token/', {'email': email, 'password': 'wrong-pass-1'},
                                    content_type='application/json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
        return enc.call_count

    @override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.PBKDF2PasswordHasher'])
    def test_same_hash_count_for_blocked_plain_and_missing(self):
        from users.services import block_user
        plain = make_user('plain-timing@test.com')
        blocked = make_user('blocked-timing@test.com')
        block_user(blocked, None, 'Спам')
        counts = {self._hashes(e) for e in (plain.email, blocked.email, 'missing-timing@test.com')}
        self.assertEqual(len(counts), 1, counts)


class TestUnblockAnonymized(TestCase):

    def test_unblock_keeps_anonymized_inactive(self):
        from django.utils import timezone

        from users.services import block_user, unblock_user
        user = make_user()
        block_user(user, None, 'Спам')
        User.objects.filter(pk=user.pk).update(deleted_at=timezone.now())
        self.assertTrue(unblock_user(user, None, 'Помилка'))
        user.refresh_from_db()
        self.assertFalse(user.is_banned)
        self.assertFalse(user.is_active)
        self.assertIsNotNone(user.blocks.get().unblocked_at)


class TestBanActionsNeedChangePermission(CleanCacheTestCase):

    def test_view_only_staff_cannot_block(self):
        staff = make_staff()
        staff.user_permissions.add(Permission.objects.get(codename='view_customuser'))
        victim = make_user()
        self.client.force_login(staff)
        resp = self.client.post('/admin/users/customuser/', {
            'action': 'ban_users', '_selected_action': [victim.pk], 'apply': '1', 'reason': 'x',
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertNotContains(resp, 'ban_users')
        victim.refresh_from_db()
        self.assertFalse(victim.is_banned)


class ProductionPasswordHasherTests(SimpleTestCase):
    """The fast MD5 hasher must stay inside the `if _TESTING:` block of core/settings.py."""

    def test_non_test_run_uses_default_pbkdf2_hasher(self):
        import os
        import subprocess
        import sys
        env = {**os.environ, 'DATABASE_URL': '', 'REDIS_URL': '', 'DEBUG': 'True',
               'ALLOWED_HOSTS': 'localhost', 'DJANGO_SETTINGS_MODULE': 'core.settings'}
        # `python -c` has no `test` in argv[1], so settings load as in production.
        code = 'from django.conf import settings; print(settings.PASSWORD_HASHERS[0])'
        out = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.strip(), 'django.contrib.auth.hashers.PBKDF2PasswordHasher')
