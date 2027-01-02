"""List of signed-in devices (ROADMAP 9.15)."""
import re
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import AccessToken

from tests.base import CleanCacheTestCase
from tests.factories import TEST_PASSWORD, auth_client, make_user

from .email_change import confirm_email_change, request_email_change
from .export import build_user_export
from .jwt import VersionedRefreshToken
from .models import UserSession
from .services import revoke_all_sessions
from .sessions import UNKNOWN_DEVICE, device_label
from .tasks import flush_expired_tokens

LOGIN_URL = '/api/v1/auth/token/'
REFRESH_URL = '/api/v1/auth/token/refresh/'
LOGOUT_URL = '/api/v1/auth/token/logout/'
PROFILE_URL = '/api/v1/auth/profile/'
CHANGE_URL = '/api/v1/auth/password-change/'
URL = '/api/v1/auth/me/sessions/'
END_OTHERS_URL = f'{URL}end-others/'
OIDC_LOGOUT_URL = '/api/v1/auth/oidc/logout/'
EMAIL_URL = '/api/v1/auth/me/email/'
CONFIRM_URL = '/api/v1/auth/email-change/confirm/'

LAPTOP = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
          'Chrome/140.0 Safari/537.36')
PHONE = ('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) '
         'Version/18.0 Mobile/15E148 Safari/604.1')


class SessionTestCase(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(
            SimpleRateThrottle.THROTTLE_RATES,
            {'login': '1000/min', 'refresh': '1000/min', 'anon': '1000/hour', 'user': '1000/hour'})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = make_user('owner@test.com')

    def sign_in(self, user_agent=LAPTOP, email='owner@test.com'):
        client = APIClient(HTTP_USER_AGENT=user_agent)
        response = client.post(LOGIN_URL, {'email': email, 'password': TEST_PASSWORD}, format='json')
        self.assertEqual(response.status_code, 200)
        return client

    def refresh_token(self, client):
        return client.cookies['refresh'].value

    def refresh(self, token):
        return APIClient().post(REFRESH_URL, {'refresh': token}, format='json')

    def session_id(self, client):
        return next(row['id'] for row in client.get(URL).data if row['current'])


class ListTests(SessionTestCase):
    def test_every_sign_in_is_listed_and_this_device_is_marked(self):
        laptop = self.sign_in(LAPTOP)
        self.sign_in(PHONE)
        rows = laptop.get(URL).data
        self.assertEqual(
            [(row['device'], row['current']) for row in rows],
            [('Safari, iPhone', False), ('Chrome, Windows', True)],
        )
        self.assertEqual(set(rows[0]), {'id', 'device', 'last_seen_at', 'current'})

    def test_refresh_keeps_one_session_and_moves_its_activity(self):
        client = self.sign_in()
        UserSession.objects.update(last_seen_at=timezone.now() - timedelta(days=2))
        response = client.post(REFRESH_URL, {}, format='json', HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
        self.assertEqual(response.status_code, 200)
        session = UserSession.objects.get()
        self.assertGreater(session.last_seen_at, timezone.now() - timedelta(minutes=1))
        self.assertIs(client.get(URL).data[0]['current'], True)

    def test_token_issued_before_sessions_is_listed_after_refresh(self):
        response = self.refresh(str(VersionedRefreshToken.for_user(self.user)))
        self.assertEqual(response.status_code, 200)
        client = APIClient()
        client.cookies['access'] = response.cookies['access'].value
        self.assertEqual([row['current'] for row in client.get(URL).data], [True])
        self.assertEqual(self.refresh(response.cookies['refresh'].value).status_code, 200)
        self.assertEqual(UserSession.objects.count(), 1)

    def test_expired_sessions_are_not_listed(self):
        self.sign_in()
        UserSession.objects.update(last_seen_at=timezone.now() - timedelta(days=8))
        self.assertEqual(auth_client(self.user).get(URL).data, [])

    def test_only_my_sessions_are_listed(self):
        make_user('other@test.com')
        self.sign_in(email='other@test.com')
        self.assertEqual(self.sign_in().get(URL).data[0]['current'], True)
        self.assertEqual(len(auth_client(self.user).get(URL).data), 1)

    def test_guest_gets_401(self):
        guest = APIClient()
        self.assertEqual(guest.get(URL).status_code, 401)
        self.assertEqual(guest.delete(f'{URL}1/').status_code, 401)
        self.assertEqual(guest.post(END_OTHERS_URL).status_code, 401)

    def test_export_has_device_and_activity_only(self):
        self.sign_in(PHONE)
        rows = build_user_export(self.user)['sessions']
        self.assertEqual([(row['device'], set(row)) for row in rows], [('Safari, iPhone', {'device', 'last_seen_at'})])

    def test_daily_cleanup_drops_expired_sessions_only(self):
        self.sign_in(LAPTOP)
        self.sign_in(PHONE)
        UserSession.objects.filter(device='Safari, iPhone').update(last_seen_at=timezone.now() - timedelta(days=8))
        flush_expired_tokens()
        self.assertEqual(list(UserSession.objects.values_list('device', flat=True)), ['Chrome, Windows'])


class EndTests(SessionTestCase):
    def setUp(self):
        super().setUp()
        self.laptop = self.sign_in(LAPTOP)
        self.phone = self.sign_in(PHONE)
        self.phone_id = self.session_id(self.phone)

    def end(self, client, pk):
        return client.delete(f'{URL}{pk}/', HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)

    def end_others(self, client):
        return client.post(END_OTHERS_URL, format='json', HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)

    def test_ended_session_cannot_refresh_or_use_its_access(self):
        phone_refresh = self.refresh_token(self.phone)
        self.assertEqual(self.end(self.laptop, self.phone_id).status_code, 204)
        self.assertEqual(self.phone.get(PROFILE_URL).status_code, 401)
        self.assertEqual(self.refresh(phone_refresh).status_code, 401)
        self.assertEqual(self.laptop.get(PROFILE_URL).status_code, 200)

    def test_ending_another_users_session_is_404(self):
        make_user('other@test.com')
        stranger = self.sign_in(email='other@test.com')
        self.assertEqual(self.end(stranger, self.phone_id).status_code, 404)
        self.assertEqual(self.phone.get(PROFILE_URL).status_code, 200)

    def test_ending_this_session_clears_its_cookies(self):
        response = self.end(self.phone, self.phone_id)
        self.assertEqual(response.cookies['refresh'].value, '')

    def test_ending_another_session_keeps_my_cookies(self):
        response = self.end(self.laptop, self.phone_id)
        self.assertNotIn('refresh', response.cookies)

    def test_end_others_keeps_this_device_only(self):
        phone_refresh = self.refresh_token(self.phone)
        untracked = str(VersionedRefreshToken.for_user(self.user))
        self.assertEqual(self.end_others(self.laptop).status_code, 200)
        self.assertEqual(self.refresh(phone_refresh).status_code, 401)
        self.assertEqual(self.refresh(untracked).status_code, 401)
        self.assertEqual([(row['device'], row['current']) for row in self.laptop.get(URL).data],
                         [('Chrome, Windows', True)])
        self.assertEqual(self.refresh(self.refresh_token(self.laptop)).status_code, 200)

    def assert_end_others_refused(self, access, **body):
        response = APIClient().post(END_OTHERS_URL, body, format='json', HTTP_AUTHORIZATION=f'Bearer {access}')
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('refresh', response.cookies)
        self.assertEqual(self.phone.get(PROFILE_URL).status_code, 200)
        self.assertEqual(UserSession.objects.count(), 2)

    def test_end_others_refuses_a_bare_access_token(self):
        self.assert_end_others_refused(self.laptop.cookies['access'].value)

    def test_end_others_refuses_the_refresh_of_another_session(self):
        self.assert_end_others_refused(self.laptop.cookies['access'].value, refresh=self.refresh_token(self.phone))

    def test_end_others_refuses_a_broken_refresh(self):
        self.assert_end_others_refused(self.laptop.cookies['access'].value, refresh='not-a-token')

    def test_end_others_refuses_a_used_refresh(self):
        used = self.refresh_token(self.laptop)
        self.assertEqual(self.refresh(used).status_code, 200)
        self.assert_end_others_refused(self.laptop.cookies['access'].value, refresh=used)

    def test_end_others_refuses_the_refresh_of_another_user(self):
        make_user('other@test.com')
        theirs = VersionedRefreshToken(self.refresh_token(self.sign_in(email='other@test.com')))
        theirs['sid'] = VersionedRefreshToken(self.refresh_token(self.laptop))['sid']
        response = APIClient().post(
            END_OTHERS_URL, {'refresh': str(theirs)}, format='json',
            HTTP_AUTHORIZATION=f"Bearer {self.laptop.cookies['access'].value}")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.phone.get(PROFILE_URL).status_code, 200)

    def test_end_others_refuses_tokens_without_a_session(self):
        legacy = VersionedRefreshToken.for_user(self.user)
        self.assert_end_others_refused(str(legacy.access_token), refresh=str(legacy))

    def test_end_others_takes_the_refresh_from_the_body(self):
        response = APIClient().post(
            END_OTHERS_URL, {'refresh': self.refresh_token(self.laptop)}, format='json',
            HTTP_AUTHORIZATION=f"Bearer {self.laptop.cookies['access'].value}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.phone.get(PROFILE_URL).status_code, 401)

    def test_end_others_needs_csrf_with_cookies(self):
        strict = APIClient(enforce_csrf_checks=True)
        strict.cookies['access'] = self.laptop.cookies['access'].value
        self.assertEqual(strict.post(END_OTHERS_URL, format='json').status_code, 403)

    def test_logout_removes_the_session_and_kills_its_access(self):
        access = self.phone.cookies['access'].value
        self.assertEqual(APIClient().post(LOGOUT_URL, {'refresh': self.refresh_token(self.phone)}, format='json').status_code, 200)
        self.assertEqual(APIClient().get(PROFILE_URL, HTTP_AUTHORIZATION=f'Bearer {access}').status_code, 401)
        self.assertEqual([row['device'] for row in self.laptop.get(URL).data], ['Chrome, Windows'])

    @override_settings(OIDC_ENABLED=True)
    def test_sso_logout_removes_the_session(self):
        response = self.phone.post(
            OIDC_LOGOUT_URL, format='json', HTTP_X_CSRFTOKEN=self.phone.cookies['csrftoken'].value)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row['device'] for row in self.laptop.get(URL).data], ['Chrome, Windows'])

    @override_settings(SITE_URL='https://site.test')
    def test_confirming_the_new_email_leaves_one_listed_session(self):
        self.laptop.post(
            EMAIL_URL, {'new_email': 'new@test.com', 'password': TEST_PASSWORD}, format='json',
            HTTP_X_CSRFTOKEN=self.laptop.cookies['csrftoken'].value)
        token = re.search(r'confirm\?token=([\w-]+)', mail.outbox[-1].body).group(1)
        response = self.laptop.post(
            CONFIRM_URL, {'token': token}, format='json', HTTP_X_CSRFTOKEN=self.laptop.cookies['csrftoken'].value)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row['current'] for row in self.laptop.get(URL).data], [True])

    def test_password_change_leaves_one_new_session(self):
        response = self.laptop.post(
            CHANGE_URL, {'old_password': TEST_PASSWORD, 'new_password': TEST_PASSWORD * 2,
                         'new_password2': TEST_PASSWORD * 2},
            format='json', HTTP_X_CSRFTOKEN=self.laptop.cookies['csrftoken'].value)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row['current'] for row in self.laptop.get(URL).data], [True])


@override_settings(REFRESH_REUSE_GRACE_SECONDS=120)
class LostRefreshAnswerTests(SessionTestCase):
    """The server rotated the token but the answer never arrived: the browser still holds the old one."""

    def setUp(self):
        super().setUp()
        self.client = self.sign_in()
        self.old = self.refresh_token(self.client)
        self.lost = self.refresh(self.old)
        self.assertEqual(self.lost.status_code, 200)

    def age_rotation(self, seconds):
        BlacklistedToken.objects.update(blacklisted_at=timezone.now() - timedelta(seconds=seconds))

    def assert_refused(self, token):
        response = self.refresh(token)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.cookies['refresh'].value, '')

    def test_the_old_token_works_once_more_and_gives_working_cookies(self):
        response = self.refresh(self.old)
        self.assertEqual(response.status_code, 200)
        client = APIClient()
        client.cookies['access'] = response.cookies['access'].value
        self.assertEqual(client.get(PROFILE_URL).status_code, 200)
        self.assertEqual(self.refresh(response.cookies['refresh'].value).status_code, 200)
        self.assertEqual(UserSession.objects.count(), 1)
        self.assert_refused(self.old)

    def test_refused_after_the_window(self):
        self.age_rotation(121)
        self.assert_refused(self.old)

    def test_still_accepted_just_inside_the_window(self):
        self.age_rotation(100)
        self.assertEqual(self.refresh(self.old).status_code, 200)

    @override_settings(REFRESH_REUSE_GRACE_SECONDS=0)
    def test_zero_switches_it_off(self):
        self.assert_refused(self.old)

    def test_refused_after_logout(self):
        current = self.lost.cookies['refresh'].value
        self.assertEqual(APIClient().post(LOGOUT_URL, {'refresh': current}, format='json').status_code, 200)
        self.assert_refused(self.old)
        self.assert_refused(current)

    def test_the_token_whose_answer_was_lost_is_dead_after_the_second_chance(self):
        self.assertEqual(self.refresh(self.old).status_code, 200)
        self.assert_refused(self.lost.cookies['refresh'].value)

    def test_one_extra_chance_only(self):
        self.assertEqual(self.refresh(self.old).status_code, 200)
        self.assert_refused(self.old)

    def test_refused_once_the_newer_token_was_used(self):
        self.assertEqual(self.refresh(self.lost.cookies['refresh'].value).status_code, 200)
        self.assert_refused(self.old)

    def test_a_session_without_a_stored_token_waits_for_a_rotation(self):
        UserSession.objects.update(refresh_jti='', previous_refresh_jti='')
        self.assert_refused(self.old)
        newer = self.refresh(self.lost.cookies['refresh'].value).cookies['refresh'].value
        self.assertEqual(self.refresh(newer).status_code, 200)
        self.assertEqual(self.refresh(newer).status_code, 200)

    def test_logout_with_the_rotated_token_ends_the_session(self):
        for url in (LOGOUT_URL, OIDC_LOGOUT_URL):
            with self.subTest(url=url), override_settings(OIDC_ENABLED=True):
                client = self.sign_in()
                old = self.refresh_token(client)
                current = self.refresh(old).cookies['refresh'].value
                client.cookies['refresh'] = old
                response = client.post(
                    url, {}, format='json', HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.cookies['refresh'].value, '')
                self.assert_refused(old)
                self.assert_refused(current)

    def test_a_stranger_cannot_end_the_session_with_the_rotated_token(self):
        stranger = auth_client(make_user())
        response = stranger.post(LOGOUT_URL, {'refresh': self.old}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.refresh(self.lost.cookies['refresh'].value).status_code, 200)

    def test_refused_when_this_device_is_ended(self):
        UserSession.objects.all().delete()
        self.assert_refused(self.old)

    def test_refused_after_logout_everywhere_or_a_ban(self):
        revoke_all_sessions(self.user)
        self.assert_refused(self.old)

    def test_refused_after_a_password_change(self):
        response = self.client.post(
            CHANGE_URL, {'old_password': TEST_PASSWORD, 'new_password': 'Brand-new-Pass-7391',
                         'new_password2': 'Brand-new-Pass-7391'},
            format='json', HTTP_X_CSRFTOKEN=self.client.cookies['csrftoken'].value)
        self.assertEqual(response.status_code, 200)
        self.assert_refused(self.old)

    def test_refused_for_a_newer_session_version_alone(self):
        type(self.user).objects.filter(pk=self.user.pk).update(session_version=self.user.session_version + 1)
        self.assert_refused(self.old)

    def test_refused_for_an_inactive_user(self):
        type(self.user).objects.filter(pk=self.user.pk).update(is_active=False)
        self.assert_refused(self.old)

    def test_refused_for_a_deleted_user(self):
        self.user.delete()
        self.assert_refused(self.old)

    def test_a_token_without_a_session_gets_no_second_chance(self):
        legacy = str(VersionedRefreshToken.for_user(self.user))
        # listed from its first refresh: the old token itself still carries no session
        self.assertEqual(self.refresh(legacy).status_code, 200)
        self.assert_refused(legacy)


class DeviceLabelTests(CleanCacheTestCase):
    def test_browser_and_system_in_plain_words(self):
        cases = {
            LAPTOP: 'Chrome, Windows',
            PHONE: 'Safari, iPhone',
            f'{LAPTOP} Edg/140.0': 'Edge, Windows',
            'Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0': 'Firefox, Linux',
            'Mozilla/5.0 (Linux; Android 15) SamsungBrowser/28.0 Chrome/130.0 Safari/537.36': 'Samsung Internet, Android',
            'curl/8.0': UNKNOWN_DEVICE,
            '': UNKNOWN_DEVICE,
        }
        for user_agent, expected in cases.items():
            with self.subTest(user_agent=user_agent):
                self.assertEqual(device_label(user_agent), expected)


class AdminSessionTests(CleanCacheTestCase):
    """Django Admin keeps its own session: whatever ends all sessions must end it too."""

    def setUp(self):
        super().setUp()
        self.admin = make_user('admin@test.com', is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.assertEqual(self.admin_status(), 200)

    def admin_status(self):
        return self.client.get('/admin/').status_code

    def test_revoking_all_sessions_ends_it(self):
        revoke_all_sessions(self.admin)
        self.assertEqual(self.admin_status(), 302)

    def test_password_change_ends_it(self):
        self.admin.set_password(TEST_PASSWORD * 2)
        self.admin.save(update_fields=['password'])
        self.assertEqual(self.admin_status(), 302)

    def test_password_change_in_the_admin_keeps_the_one_who_changed_it(self):
        response = self.client.post('/admin/password_change/', {
            'old_password': TEST_PASSWORD, 'new_password1': TEST_PASSWORD * 2, 'new_password2': TEST_PASSWORD * 2,
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.admin_status(), 200)

    @override_settings(SITE_URL='https://site.test')
    def test_email_change_ends_it(self):
        request_email_change(self.admin, 'moved@test.com', TEST_PASSWORD)
        token = re.search(r'confirm\?token=([\w-]+)', mail.outbox[-1].body).group(1)
        self.assertIsNotNone(confirm_email_change(token))
        self.assertEqual(self.admin_status(), 302)


class TokensWithoutSessionTests(SessionTestCase):
    def setUp(self):
        super().setUp()
        self.legacy = VersionedRefreshToken.for_user(self.user)

    def with_access(self):
        return APIClient().get(PROFILE_URL, HTTP_AUTHORIZATION=f'Bearer {self.legacy.access_token}')

    def test_refused_from_the_date(self):
        with override_settings(SID_REQUIRED_FROM=timezone.now().date()):
            self.assertEqual(self.with_access().status_code, 401)
            self.assertEqual(self.refresh(str(self.legacy)).status_code, 401)
        self.assertEqual(UserSession.objects.count(), 0)

    def test_accepted_before_the_date(self):
        with override_settings(SID_REQUIRED_FROM=timezone.now().date() + timedelta(days=1)):
            self.assertEqual(self.with_access().status_code, 200)
            self.assertEqual(self.refresh(str(self.legacy)).status_code, 200)

    def test_a_new_sign_in_is_not_affected(self):
        with override_settings(SID_REQUIRED_FROM=timezone.now().date()):
            client = self.sign_in()
            self.assertEqual(client.get(PROFILE_URL).status_code, 200)
            self.assertEqual(self.refresh(self.refresh_token(client)).status_code, 200)


class EveryIssuedTokenHasASessionTests(SessionTestCase):
    """The suite runs with SID_REQUIRED_FROM off, so a way of issuing tokens without `sid` would go unnoticed."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'password_reset': '1000/hour'})
        patcher.start()
        self.addCleanup(patcher.stop)
        required = override_settings(SID_REQUIRED_FROM=timezone.now().date())
        required.enable()
        self.addCleanup(required.disable)

    def csrf(self, client):
        return {'HTTP_X_CSRFTOKEN': client.cookies['csrftoken'].value}

    def assert_pair_has_one_session(self, response):
        access = AccessToken(response.cookies['access'].value)
        refresh = VersionedRefreshToken(response.cookies['refresh'].value)
        self.assertEqual(access['sid'], refresh['sid'])
        self.assertTrue(UserSession.objects.filter(user=self.user, sid=access['sid']).exists())

    def test_login(self):
        response = APIClient().post(LOGIN_URL, {'email': 'owner@test.com', 'password': TEST_PASSWORD}, format='json')
        self.assert_pair_has_one_session(response)

    def test_refresh(self):
        self.assert_pair_has_one_session(self.refresh(self.refresh_token(self.sign_in())))

    def test_password_change(self):
        client = self.sign_in()
        new_password = 'Brand-new-Pass-7391'
        response = client.post(CHANGE_URL, {
            'old_password': TEST_PASSWORD, 'new_password': new_password, 'new_password2': new_password,
        }, format='json', **self.csrf(client))
        self.assert_pair_has_one_session(response)

    def test_end_other_sessions(self):
        client = self.sign_in()
        self.assert_pair_has_one_session(client.post(END_OTHERS_URL, {}, format='json', **self.csrf(client)))

    @override_settings(SITE_URL='https://site.test')
    def test_email_change_confirmed_on_a_signed_in_device(self):
        client = self.sign_in()
        request_email_change(self.user, 'moved@test.com', TEST_PASSWORD)
        token = re.search(r'confirm\?token=([\w-]+)', mail.outbox[-1].body).group(1)
        response = client.post(CONFIRM_URL, {'token': token}, format='json', **self.csrf(client))
        self.assert_pair_has_one_session(response)
