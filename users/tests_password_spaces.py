"""Spaces at the ends of a password: every form drops them, as registration and sign-in do."""
from tests.base import CleanCacheTestCase
from tests.factories import TEST_PASSWORD, auth_client, make_user

from .social_views import PasswordProofSerializer

TYPED = f' {TEST_PASSWORD} '


class PasswordSpacesTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        # As registration and reset store it.
        self.user = make_user('spaces@test.com', password=TEST_PASSWORD)

    def test_login(self):
        response = self.client.post('/api/v1/auth/token/', {'email': self.user.email, 'password': TYPED},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_account_deletion(self):
        response = auth_client(self.user).delete('/api/v1/auth/profile/', {'password': TYPED}, format='json')
        self.assertEqual(response.status_code, 202)

    def test_email_change(self):
        response = auth_client(self.user).post(
            '/api/v1/auth/me/email/', {'password': TYPED, 'new_email': 'new@test.com'}, format='json')
        self.assertNotIn('password', response.json())

    def test_proof_for_sign_in_methods(self):
        serializer = PasswordProofSerializer(data={'password': TYPED})
        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data['password'], TEST_PASSWORD)
