"""One visitor of the request limits: an IPv6 network, not each of its addresses."""
from unittest import mock

from django.test import RequestFactory, SimpleTestCase, override_settings
from rest_framework.settings import api_settings
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle

from core.client_address import visitor_address
from integrations.captcha import TurnstileVerifier
from local_listings.throttles import GuestContactThrottle
from users.throttles import EmailLinkThrottle


class VisitorAddressTests(SimpleTestCase):
    def test_addresses(self):
        for address, expected in (
            ('203.0.113.7', '203.0.113.7'),
            ('2001:db8:1:2:aaaa::1', '2001:db8:1:2::/64'),
            ('2001:db8:1:3::1', '2001:db8:1:3::/64'),
            ('::ffff:203.0.113.7', '203.0.113.7'),
            ('', ''),
            ('unknown', 'unknown'),
        ):
            with self.subTest(address=address):
                self.assertEqual(visitor_address(address), expected)

    @override_settings(PHONE_LOG_IP_SALT='test-salt')
    def test_limits_count_a_network_once(self):
        def ident(throttle, address):
            request = RequestFactory().get('/', REMOTE_ADDR=address)
            request.user = None
            throttle.scope = throttle.scope or 'any'
            return throttle.get_cache_key(request, None)

        with mock.patch.object(ScopedRateThrottle, 'rate', '1/min', create=True), \
                mock.patch.object(api_settings, 'NUM_PROXIES', 0, create=True):
            for throttle in (AnonRateThrottle, ScopedRateThrottle, GuestContactThrottle, EmailLinkThrottle):
                with self.subTest(throttle=throttle.__name__):
                    first = ident(throttle(), '2001:db8:1:2::1')
                    self.assertTrue(first)
                    self.assertEqual(first, ident(throttle(), '2001:db8:1:2:ffff::9'))
                    self.assertNotEqual(first, ident(throttle(), '2001:db8:1:3::1'))

    def test_cloudflare_gets_an_address_and_never_a_network(self):
        for ip, sent in (('203.0.113.7', '203.0.113.7'), ('2001:db8:1:2::/64', None)):
            with self.subTest(ip=ip), mock.patch('integrations.captcha.httpx.post') as post:
                post.return_value.json.return_value = {'success': True}
                self.assertTrue(TurnstileVerifier('secret').check('token', ip).ok)
                self.assertEqual(post.call_args.kwargs['data'].get('remoteip'), sent)
