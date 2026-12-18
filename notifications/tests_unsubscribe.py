"""Task 4.9: one-click unsubscribe (signed token, endpoints) and `send_user_email`."""
from unittest import mock

from django.conf import settings
from django.core import mail
from django.core import signing as dj_signing
from django.test import override_settings
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken

from notifications.email import send_user_email
from notifications.email_kinds import KINDS, is_unsubscribable
from notifications.models import EmailUnsubscribe
from notifications.tokens import SALT, make_token, parse_token
from tests.base import CleanCacheTestCase
from tests.factories import make_user

KIND = 'listing_expiring'
INVALID = 'Недійсне посилання для відписки'


def url(token):
    return f'/api/v1/notifications/unsubscribe/{token}/'


class TokenTests(CleanCacheTestCase):
    def test_roundtrip(self):
        user = make_user()
        self.assertEqual(parse_token(make_token(user.pk, KIND)), (user.pk, KIND))

    def test_token_has_no_email(self):
        user = make_user('private.person@mail.test')
        token = make_token(user.pk, KIND)
        self.assertNotIn('private', token)
        self.assertNotIn('mail.test', dj_signing.b64_decode(token.split(':')[0].lstrip('.').encode()).decode('latin-1'))

    def test_tampered_or_garbage_is_rejected(self):
        user = make_user()
        token = make_token(user.pk, KIND)
        for bad in (token[:-3], token + 'x', 'garbage', '', token.replace(':', ';')):
            self.assertIsNone(parse_token(bad), bad)

    def test_other_salt_is_rejected(self):
        self.assertIsNone(parse_token(dj_signing.dumps({'u': 1, 'k': KIND}, salt='something-else')))

    def test_transactional_or_unknown_kind_is_rejected(self):
        for kind in ('password_reset', 'nonsense'):
            self.assertIsNone(parse_token(dj_signing.dumps({'u': 1, 'k': kind}, salt=SALT)))

    def test_wrong_payload_shape_is_rejected(self):
        for payload in ([1, KIND], {'u': '1', 'k': KIND}, {'u': True, 'k': KIND}, {'u': 1}):
            self.assertIsNone(parse_token(dj_signing.dumps(payload, salt=SALT)), payload)

    def test_forged_user_id_breaks_the_signature(self):
        a, b = make_user(), make_user()
        forged = dj_signing.dumps({'u': b.pk, 'k': KIND}, salt=SALT).split(':')
        genuine = make_token(a.pk, KIND).split(':')
        self.assertIsNone(parse_token(':'.join([forged[0], genuine[1], genuine[2]])))

    @override_settings(UNSUBSCRIBE_TOKEN_MAX_AGE_DAYS=1)
    def test_expired_token_is_rejected_when_max_age_set(self):
        user = make_user()
        token = make_token(user.pk, KIND)
        with mock.patch('time.time', return_value=__import__('time').time() + 2 * 86400):
            self.assertIsNone(parse_token(token))
        self.assertEqual(parse_token(token), (user.pk, KIND))

    @override_settings(UNSUBSCRIBE_TOKEN_MAX_AGE_DAYS=0)
    def test_old_token_works_when_max_age_is_zero(self):
        user = make_user()
        token = make_token(user.pk, KIND)
        with mock.patch('time.time', return_value=__import__('time').time() + 3650 * 86400):
            self.assertEqual(parse_token(token), (user.pk, KIND))


class UnsubscribeEndpointTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user()
        self.client = APIClient(enforce_csrf_checks=True)
        self.token = make_token(self.user.pk, KIND)

    def rows(self):
        return EmailUnsubscribe.objects.filter(user=self.user, kind=KIND).count()

    def test_get_describes_and_changes_nothing(self):
        resp = self.client.get(url(self.token))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {'kind': KIND, 'topic': KINDS[KIND].topic, 'unsubscribed': False})
        self.assertEqual(self.rows(), 0)

    def test_get_reports_existing_unsubscribe(self):
        EmailUnsubscribe.objects.create(user=self.user, kind=KIND)
        self.assertTrue(self.client.get(url(self.token)).json()['unsubscribed'])

    def test_post_unsubscribes_without_session_or_csrf(self):
        resp = self.client.post(url(self.token), {}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['unsubscribed'])
        self.assertEqual(self.rows(), 1)

    def test_post_is_idempotent(self):
        self.client.post(url(self.token))
        resp = self.client.post(url(self.token))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.rows(), 1)

    def test_post_works_for_a_browser_with_a_login_cookie_and_no_csrf_header(self):
        # a logged-in user opening the link from mail must not hit the cookie-auth CSRF check
        client = APIClient(enforce_csrf_checks=True)
        client.cookies[settings.AUTH_COOKIE_ACCESS_NAME] = str(RefreshToken.for_user(self.user).access_token)
        self.assertEqual(client.post(url(self.token)).status_code, 200)
        self.assertEqual(self.rows(), 1)

    def test_one_click_form_body_is_accepted(self):
        resp = self.client.post(url(self.token), 'List-Unsubscribe=One-Click', content_type='application/x-www-form-urlencoded')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.rows(), 1)

    def test_resubscribe_removes_the_record(self):
        EmailUnsubscribe.objects.create(user=self.user, kind=KIND)
        resp = self.client.post(url(self.token), {'action': 'resubscribe'}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json()['unsubscribed'])
        self.assertEqual(self.rows(), 0)

    def test_token_of_one_kind_does_not_unsubscribe_another(self):
        self.assertEqual(self.client.post(url(self.token)).status_code, 200)
        self.assertEqual(self.rows(), 1)
        self.assertFalse(EmailUnsubscribe.objects.filter(user=self.user, kind='saved_search').exists())

    def test_other_user_is_not_touched(self):
        other = make_user()
        self.assertEqual(self.client.post(url(self.token)).status_code, 200)
        self.assertEqual(self.rows(), 1)
        self.assertFalse(EmailUnsubscribe.objects.filter(user=other).exists())

    def test_bad_tokens_give_the_same_400(self):
        gone = make_user()
        gone_token = make_token(gone.pk, KIND)
        gone.delete()
        tokens = (self.token[:-2], 'garbage', make_token(10**9, KIND), gone_token,
                  dj_signing.dumps({'u': self.user.pk, 'k': 'password_reset'}, salt=SALT))
        bodies = set()
        for token in tokens:
            for method in ('get', 'post'):
                resp = getattr(self.client, method)(url(token))
                self.assertEqual(resp.status_code, 400, (method, token))
                bodies.add(resp.content)
        self.assertEqual(len(bodies), 1)
        self.assertIn(INVALID, next(iter(bodies)).decode('utf-8'))
        self.assertEqual(EmailUnsubscribe.objects.count(), 0)

    def test_inactive_user_gets_the_same_400(self):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.client.post(url(self.token)).status_code, 400)
        self.assertEqual(self.rows(), 0)

    def test_bad_tokens_are_throttled_on_get_and_post(self):
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'unsubscribe': '2/min'}):
            codes = [self.client.get(url('garbage')).status_code, self.client.post(url('garbage')).status_code,
                     self.client.post(url('garbage')).status_code]
        self.assertEqual(codes, [400, 400, 429])

    def test_valid_one_click_posts_from_one_ip_are_not_throttled(self):
        # mail providers send RFC 8058 POSTs for many recipients from a few IPs
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'unsubscribe': '2/min'}):
            codes = {self.client.post(url(make_token(make_user().pk, KIND)), 'List-Unsubscribe=One-Click',
                                      content_type='application/x-www-form-urlencoded').status_code
                     for _ in range(4)}
            self.client.post(url('garbage'))
            self.client.post(url('garbage'))
            self.assertEqual(self.client.post(url('garbage')).status_code, 429)
            # a valid link still works after the IP hit the limit with bad ones
            self.assertEqual(self.client.post(url(self.token)).status_code, 200)
        self.assertEqual(codes, {200})
        self.assertEqual(EmailUnsubscribe.objects.count(), 5)

    def test_response_has_no_personal_data(self):
        body = self.client.post(url(self.token)).content.decode()
        self.assertNotIn(self.user.email, body)


class SendUserEmailTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user('reader@mail.test')

    def send(self, kind=KIND):
        return send_user_email(self.user, kind, 'Тема', 'Текст листа')

    def test_unsubscribable_kind_has_link_and_headers(self):
        self.assertTrue(self.send())
        message = mail.outbox[0]
        self.assertEqual(message.to, ['reader@mail.test'])
        self.assertEqual(message.from_email, 'noreply@afy-mail.test')
        self.assertIn('Текст листа', message.body)
        self.assertIn('Відписатися від таких листів: http', message.body)
        self.assertIn('/unsubscribe/', message.body)
        self.assertEqual(message.extra_headers['List-Unsubscribe-Post'], 'List-Unsubscribe=One-Click')
        header = message.extra_headers['List-Unsubscribe']
        self.assertTrue(header.startswith('<http') and header.endswith('/>'))
        self.assertIn('/api/v1/notifications/unsubscribe/', header)

    def test_link_token_unsubscribes_the_right_user_and_has_no_email(self):
        self.send()
        token = mail.outbox[0].body.split('/unsubscribe/')[1].split()[0]
        self.assertEqual(parse_token(token), (self.user.pk, KIND))
        self.assertNotIn('reader', token)
        self.assertNotIn('reader', mail.outbox[0].extra_headers['List-Unsubscribe'])

    def test_unsubscribed_user_gets_nothing(self):
        EmailUnsubscribe.objects.create(user=self.user, kind=KIND)
        self.assertFalse(self.send())
        self.assertEqual(mail.outbox, [])

    def test_opt_out_of_one_kind_keeps_the_other(self):
        EmailUnsubscribe.objects.create(user=self.user, kind=KIND)
        self.assertTrue(self.send('saved_search'))
        self.assertEqual(len(mail.outbox), 1)

    def test_transactional_kind_is_sent_without_link_even_with_records(self):
        EmailUnsubscribe.objects.create(user=self.user, kind='password_reset')
        self.assertTrue(self.send('password_reset'))
        message = mail.outbox[0]
        self.assertNotIn('unsubscribe', message.body.lower())
        self.assertNotIn('List-Unsubscribe', message.extra_headers)

    def test_unverified_banned_or_deleting_user_gets_no_mailing(self):
        for field, value in (('is_email_verified', False), ('is_banned', True), ('is_active', False)):
            user = make_user()
            setattr(user, field, value)
            user.save()
            self.assertFalse(send_user_email(user, KIND, 'Тема', 'Текст'), field)
        from django.utils import timezone
        user = make_user()
        user.deletion_scheduled_at = timezone.now()
        user.save()
        self.assertFalse(send_user_email(user, KIND, 'Тема', 'Текст'))
        self.assertEqual(mail.outbox, [])

    def test_deleted_but_still_active_user_gets_nothing(self):
        # second line of defence: anonymization also deactivates, but a deleted account must never get mail
        from django.utils import timezone
        for kind in (KIND, 'password_reset'):
            user = make_user()
            user.deleted_at = timezone.now()
            user.save()
            self.assertFalse(send_user_email(user, kind, 'Тема', 'Текст'), kind)
        self.assertEqual(mail.outbox, [])

    def test_unknown_kind_is_a_programming_error(self):
        with self.assertRaisesMessage(ValueError, 'unknown email kind'):
            self.send('nonsense')

    def test_skip_log_has_no_address(self):
        EmailUnsubscribe.objects.create(user=self.user, kind=KIND)
        with self.assertLogs('notifications.email', level='INFO') as logs:
            self.send()
        self.assertNotIn('reader@mail.test', '\n'.join(logs.output))

    def test_kinds_registry(self):
        self.assertTrue(is_unsubscribable('listing_expiring'))
        self.assertTrue(is_unsubscribable('saved_search'))
        for code in ('email_verification', 'password_reset', 'moderation_decision', 'payment', 'nonsense'):
            self.assertFalse(is_unsubscribable(code), code)
