"""The nginx limit on /api/ as a whole: what it covers and what it must never refuse.

The templates are read as text: the behaviour itself is checked in CI by scripts/tests/test_cloudflare_realip.sh.
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse

NGINX = Path(settings.BASE_DIR) / 'nginx'


def _read(*parts):
    return NGINX.joinpath(*parts).read_text(encoding='utf-8')


class ApiLimitTests(SimpleTestCase):
    def test_general_api_location_limits_rate_and_parallel_requests(self):
        block = re.search(r'^location /api/ \{(.*?)^\}', _read('templates', 'locations.conf.template'), re.M | re.S)[1]
        for directive in ('limit_req zone=api burst=150 nodelay;', 'limit_conn api_conn 100;',
                          'limit_req_status 429;', 'limit_conn_status 429;', 'api-errors.conf'):
            self.assertIn(directive, block)

    def test_payment_and_bot_deliveries_are_not_counted(self):
        conf = _read('templates', 'default.conf.template')
        entries = re.search(r'^map \$uri \$api_client \{(.*?)^\}', conf, re.M | re.S)[1]
        unlimited = re.findall(r'^\s*(\S+)\s+"";', entries, re.M)
        self.assertCountEqual(unlimited, [reverse('liqpay-callback'), reverse('telegram-webhook')])


class AdminSignInLimitTests(SimpleTestCase):
    def test_admin_opens_only_at_its_plain_address(self):
        # The behaviour is checked by scripts/check-infra.sh nginx.
        block = re.search(r'^location \^~ /admin/ \{(.*?)^\}', _read('templates', 'locations.conf.template'),
                          re.M | re.S)[1]
        self.assertIn('if ($request_uri !~ "^/admin/") { return 404; }', block)

    def test_password_and_code_pages_are_limited_by_one_key(self):
        template = _read('templates', 'default.conf.template')
        pattern = re.search(r'^map \$uri \$admin_login_key \{\n\s+~(\S+)\s+\$visitor;', template, re.M)[1]
        for uri in ('/admin/login/', '/admin/code/'):
            self.assertTrue(re.search(pattern, uri), uri)
        self.assertFalse(re.search(pattern, '/admin/users/customuser/'))


class ErrorLogTests(SimpleTestCase):
    """The nginx error log holds the full client IP and the query string: ordinary events must not reach it."""

    def test_refusals_and_missing_files_are_not_written(self):
        conf = _read('templates', 'default.conf.template')
        for directive in ('error_log /var/log/nginx/error.log error;', 'limit_req_log_level info;',
                          'limit_conn_log_level info;', 'log_not_found off;'):
            self.assertRegex(conf, rf'(?m)^{re.escape(directive)}\r?$')


class ProfilePhotoCacheTests(SimpleTestCase):
    def test_profile_photos_are_cached_privately_for_an_hour_with_the_media_headers(self):
        conf = _read('templates', 'media-location.conf.template')
        block = re.search(r'^location /media/avatars/ \{(.*?)^\}', conf, re.M | re.S)[1]
        for directive in ('alias /media/avatars/;', 'add_header Content-Disposition $media_disposition always;',
                          'add_header Cache-Control "private, max-age=3600" always;',
                          'include /etc/nginx/generated/security-headers-media.conf;'):
            self.assertIn(directive, block)
        self.assertNotIn('expires', block)
