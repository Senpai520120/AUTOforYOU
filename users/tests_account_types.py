"""Account types at registration: private self-declared profile data that grants no rights."""
import json

from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from tests.factories import auth_client, make_local_listing, make_user

from .models import CustomUser
from .services import anonymize_user

PASSWORD = 'Str0ng-pass-for-types!'
PRIVATE_KEYS = ('account_types', 'import_regions')


class RegisterAccountTypesTests(APITestCase):
    def setUp(self):
        cache.clear()

    def register(self, **extra):
        return self.client.post(reverse('auth-register'), {
            'email': 'types@example.com', 'password': PASSWORD, 'password2': PASSWORD,
            'agreed_to_terms': True, 'confirmed_age_18': True, **extra,
        }, format='json')

    def test_default_is_private_person(self):
        self.assertEqual(self.register().status_code, 201)
        user = CustomUser.objects.get(email='types@example.com')
        self.assertEqual(user.account_types, ['private'])
        self.assertEqual(user.import_regions, [])

    def test_types_are_stored_but_grant_no_rights(self):
        response = self.register(
            account_types=['importer', 'dealer', 'master', 'dealer'], import_regions=['asia', 'usa'],
            role='admin', is_staff=True, is_verified_dealer=True,
        )
        self.assertEqual(response.status_code, 201)
        user = CustomUser.objects.get(email='types@example.com')
        self.assertEqual(user.account_types, ['master', 'dealer', 'importer'])
        self.assertEqual(user.import_regions, ['usa', 'asia'])
        self.assertEqual(user.role, CustomUser.Role.BUYER)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.is_verified_dealer)
        self.assertEqual(user.groups.count(), 0)
        self.assertEqual(user.user_permissions.count(), 0)
        self.assertEqual(user.dealer_applications.count(), 0)

    def test_invalid_selection_is_rejected(self):
        cases = [
            ('account_types', {'account_types': ['admin']}),
            ('account_types', {'account_types': []}),
            ('import_regions', {'account_types': ['importer'], 'import_regions': ['africa']}),
            ('import_regions', {'account_types': ['importer']}),
            ('import_regions', {'account_types': ['private'], 'import_regions': ['usa']}),
            ('import_regions', {'import_regions': ['usa']}),
        ]
        for field, payload in cases:
            with self.subTest(payload=payload):
                cache.clear()  # register throttle
                response = self.register(**payload)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
        self.assertFalse(CustomUser.objects.filter(email='types@example.com').exists())


class ProfileAccountTypesTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user(account_types=['importer'], import_regions=['europe'])
        self.url = reverse('auth-profile')

    def patch(self, payload):
        return auth_client(self.user).patch(self.url, payload, format='json')

    def test_owner_reads_and_changes_types(self):
        self.assertEqual(auth_client(self.user).get(self.url).data['import_regions'], ['europe'])
        response = self.patch({'account_types': ['private', 'importer'], 'import_regions': ['usa']})
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.account_types, ['private', 'importer'])
        self.assertEqual(self.user.import_regions, ['usa'])

    def test_dropping_importer_drops_its_regions(self):
        self.assertEqual(self.patch({'account_types': ['master']}).status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.import_regions, [])

    def test_partial_update_is_validated_against_stored_types(self):
        self.assertEqual(self.patch({'import_regions': []}).status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.import_regions, ['europe'])

    def test_clients_without_the_fields_keep_working(self):
        self.assertEqual(self.patch({'first_name': 'Ivan'}).status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.account_types, ['importer'])
        self.assertEqual(self.user.import_regions, ['europe'])

    def test_role_stays_read_only(self):
        self.assertEqual(self.patch({'account_types': ['dealer'], 'role': 'admin'}).status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, CustomUser.Role.BUYER)
        self.assertFalse(self.user.is_verified_dealer)

    def test_anonymous_gets_401(self):
        self.assertEqual(APIClient().get(self.url).status_code, 401)
        self.assertEqual(APIClient().patch(self.url, {'account_types': ['master']}).status_code, 401)

    def test_types_are_not_public(self):
        make_local_listing(self.user)
        response = APIClient().get(reverse('local-seller', args=[self.user.pk]))
        self.assertEqual(response.status_code, 200)
        for key in PRIVATE_KEYS:
            self.assertNotIn(key, response.content.decode())
        other = auth_client(make_user()).get(self.url)
        self.assertEqual(other.data['account_types'], ['private'])

    def test_export_contains_types(self):
        response = auth_client(self.user).get(reverse('me-export'))
        profile = json.loads(response.content)['profile']
        self.assertEqual(profile['account_types'], ['importer'])
        self.assertEqual(profile['import_regions'], ['europe'])

    def test_account_deletion_resets_types(self):
        anonymize_user(self.user)
        self.user.refresh_from_db()
        self.assertEqual(self.user.account_types, ['private'])
        self.assertEqual(self.user.import_regions, [])
