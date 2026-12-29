"""An account made through Google has no password: the API says so and how to get one before deletion."""
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_user

URL = '/api/v1/auth/profile/'


class PasswordlessDeletionTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user('google@test.com', password=None)

    def test_profile_says_whether_there_is_a_password(self):
        self.assertIs(auth_client(self.user).get(URL).json()['has_password'], False)
        self.assertIs(auth_client(make_user('usual@test.com')).get(URL).json()['has_password'], True)

    def test_has_password_cannot_be_written(self):
        response = auth_client(self.user).patch(URL, {'has_password': True}, format='json')
        self.assertIs(response.json()['has_password'], False)

    def test_deletion_asks_to_set_a_password_first(self):
        for body in ({}, {'password': 'guess'}):
            with self.subTest(body=body):
                response = auth_client(self.user).delete(URL, body, format='json')
                self.assertEqual(response.status_code, 400)
                self.assertIn('задайте пароль', response.json()['detail'])
                self.assertIn('Google', response.json()['detail'])
        self.user.refresh_from_db()
        self.assertIsNone(self.user.deletion_scheduled_at)

    def test_anonymous_is_refused(self):
        self.assertEqual(self.client.delete(URL).status_code, 401)
