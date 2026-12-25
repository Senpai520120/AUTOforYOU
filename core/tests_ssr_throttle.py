"""Task 12.4: shared anonymous limit for server-side rendering (internal SSR key).

Next.js reaches the backend directly, so with NUM_PROXIES=1 every visitor shares the container's REMOTE_ADDR and
one ``anon`` counter. A request carrying ``X-Internal-SSR-Key`` skips only that default limit.
"""

import re
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from rest_framework.settings import api_settings
from rest_framework.test import APIClient

from core import launch
from core.throttles import InternalSsrAnonRateThrottle, InternalSsrUserRateThrottle
from tests.base import CleanCacheTestCase
from tests.factories import make_user

ROOT = Path(settings.BASE_DIR)
KEY = "test-only-ssr-key-0123456789-abcdefghijklmnop"  # 46 chars, not a real secret
FRONT_ADDR = "172.18.0.5"  # the frontend container as seen by the backend
ANON_LIMIT = 60
USER_LIMIT = 300  # DRF UserRateThrottle also keys anonymous requests by IP
PROXY_COMMON = ROOT / "nginx" / "snippets" / "proxy-common.conf"
LOCATIONS = ROOT / "nginx" / "templates" / "locations.conf.template"
DEFAULT_CONF = ROOT / "nginx" / "templates" / "default.conf.template"
REDIRECT_CONF = ROOT / "nginx" / "templates" / "server-redirect.conf.template"
ENTRYPOINT = ROOT / "nginx" / "docker-entrypoint.d" / "15-afy-nginx-setup.sh"


def _one_proxy_settings():
    return {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}


class SsrThrottleBase(CleanCacheTestCase):
    """NUM_PROXIES=1 like the docker stack; requests have no X-Forwarded-For (SSR bypasses nginx)."""

    def setUp(self):
        super().setUp()
        override = override_settings(REST_FRAMEWORK=_one_proxy_settings(), INTERNAL_SSR_KEY=KEY)
        override.enable()
        api_settings.reload()
        self.addCleanup(api_settings.reload)
        self.addCleanup(override.disable)
        self.url = reverse("local-listing-list")  # public view on the default throttles

    def _get(self, key=None, client=None):
        client = client or APIClient()
        extra = {"REMOTE_ADDR": FRONT_ADDR}
        if key is not None:
            extra["HTTP_X_INTERNAL_SSR_KEY"] = key
        return client.get(self.url, **extra)

    def _burn_anon_limit(self, key=None):
        for i in range(ANON_LIMIT):
            self.assertEqual(self._get(key).status_code, 200, f"request {i + 1}")


class SharedCounterTests(SsrThrottleBase):
    def test_visitors_without_key_share_one_counter(self):
        # Documents the original defect: "different visitors" behind one container address hit 429 at the 61st.
        self._burn_anon_limit()
        self.assertEqual(self._get().status_code, 429)

    def test_valid_key_is_not_limited(self):
        for i in range(USER_LIMIT + 20):  # past the anonymous AND the per-IP "user" budget
            self.assertEqual(self._get(KEY).status_code, 200, f"request {i + 1}")

    def test_valid_key_does_not_consume_the_counter(self):
        for _ in range(ANON_LIMIT + 5):
            self._get(KEY)
        self._burn_anon_limit()  # the keyless budget is still whole
        self.assertEqual(self._get().status_code, 429)

    def test_default_class_is_the_internal_ssr_throttle(self):
        classes = [c.__module__ + "." + c.__name__ for c in api_settings.DEFAULT_THROTTLE_CLASSES]
        self.assertEqual(
            classes,
            [
                f"{InternalSsrAnonRateThrottle.__module__}.InternalSsrAnonRateThrottle",
                f"{InternalSsrUserRateThrottle.__module__}.InternalSsrUserRateThrottle",
            ],
        )


class BypassTests(SsrThrottleBase):
    def _assert_limited(self, key):
        self._burn_anon_limit(key)
        self.assertEqual(self._get(key).status_code, 429)

    def test_wrong_key_is_limited(self):
        self._assert_limited("x" * len(KEY))

    def test_key_of_other_length_is_limited(self):
        self._assert_limited(KEY[:-1])
        cache.clear()
        self._assert_limited(KEY + "x")

    def test_empty_header_is_limited(self):
        self._assert_limited("")

    def test_case_changed_key_is_limited(self):
        self._assert_limited(KEY.upper())

    def test_non_ascii_key_is_limited_without_error(self):
        self._assert_limited("ключ-" * 10)

    def test_empty_configured_key_with_empty_header_is_limited(self):
        with override_settings(INTERNAL_SSR_KEY=""):
            self._assert_limited("")

    def test_short_configured_key_is_not_trusted(self):
        short = "a" * 31
        with override_settings(INTERNAL_SSR_KEY=short):
            self._assert_limited(short)

    def test_missing_setting_is_not_trusted(self):
        with override_settings():
            del settings.INTERNAL_SSR_KEY
            self._assert_limited(KEY)

    def test_minimum_length_key_is_trusted(self):
        edge = "b" * 32
        with override_settings(INTERNAL_SSR_KEY=edge):
            for _ in range(ANON_LIMIT + 5):
                self.assertEqual(self._get(edge).status_code, 200)

    def test_authenticated_user_with_key_is_still_counted_by_user_throttle(self):
        user = make_user()
        client = APIClient()
        client.force_authenticate(user)
        rates = {**settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "user": "3/hour"}
        with mock.patch.object(InternalSsrUserRateThrottle, "THROTTLE_RATES", rates):
            codes = [self._get(KEY, client).status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])

    def test_calculator_scope_still_limited_with_valid_key(self):
        url = reverse("pricing-calculate")
        limit = int(settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["calculator"].split("/")[0])
        client = APIClient()
        for i in range(limit):
            resp = client.post(url, {}, format="json", REMOTE_ADDR=FRONT_ADDR, HTTP_X_INTERNAL_SSR_KEY=KEY)
            self.assertNotEqual(resp.status_code, 429, f"request {i + 1}")
        resp = client.post(url, {}, format="json", REMOTE_ADDR=FRONT_ADDR, HTTP_X_INTERNAL_SSR_KEY=KEY)
        self.assertEqual(resp.status_code, 429)

    def test_register_scope_still_limited_with_valid_key(self):
        url = reverse("auth-register")
        limit = int(settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["register"].split("/")[0])
        client = APIClient()
        body = {}
        for i in range(limit):
            resp = client.post(url, body, format="json", REMOTE_ADDR=FRONT_ADDR, HTTP_X_INTERNAL_SSR_KEY=KEY)
            self.assertNotEqual(resp.status_code, 429, f"request {i + 1}")
        resp = client.post(url, body, format="json", REMOTE_ADDR=FRONT_ADDR, HTTP_X_INTERNAL_SSR_KEY=KEY)
        self.assertEqual(resp.status_code, 429)


class KeyConfigCheckTests(SimpleTestCase):
    def _findings(self, key, debug=False):
        with override_settings(DEBUG=debug, INTERNAL_SSR_KEY=key):
            return launch.check_internal_ssr_key()

    def test_empty_key_in_production_is_a_warning(self):
        findings = self._findings("")
        self.assertEqual([f.level for f in findings], [launch.WARNING])

    def test_short_key_in_production_is_an_error(self):
        findings = self._findings("s3cret-short-value")
        self.assertEqual([f.level for f in findings], [launch.ERROR])

    def test_31_chars_is_an_error_and_32_is_clean(self):
        self.assertEqual([f.level for f in self._findings("a" * 31)], [launch.ERROR])
        self.assertEqual([f.level for f in self._findings("a" * 32)], [launch.OK])

    def test_messages_never_contain_the_key(self):
        for key in ("s3cret-short-value", KEY, ""):
            for finding in self._findings(key):
                self.assertNotIn(key or "\0", finding.text)

    def test_debug_mode_does_not_fail_the_check(self):
        self.assertEqual([f.level for f in self._findings("", debug=True)], [launch.INFO])

    def test_tests_settings_have_no_key(self):
        self.assertEqual(settings.INTERNAL_SSR_KEY, "")


class KeyCheckIsWiredTests(CleanCacheTestCase):
    def test_check_is_part_of_run_checks(self):
        with override_settings(DEBUG=False, INTERNAL_SSR_KEY=""):
            texts = [f.text for f in launch.run_checks()]
        self.assertTrue(any("INTERNAL_SSR_KEY" in t for t in texts))


class NginxAndTemplatesTests(SimpleTestCase):
    HEADER_LINE = 'proxy_set_header X-Internal-SSR-Key "";'

    def test_proxy_common_strips_the_header(self):
        self.assertIn(self.HEADER_LINE, PROXY_COMMON.read_text(encoding="utf-8"))

    def test_every_backend_proxy_location_includes_proxy_common(self):
        text = LOCATIONS.read_text(encoding="utf-8")
        blocks = re.findall(r"^location [^{]+\{(.*?)^\}", text, flags=re.S | re.M)
        proxied = [b for b in blocks if "proxy_pass" in b]
        self.assertGreaterEqual(len(proxied), 5)  # healthz, auth, admin, api, frontend
        for block in proxied:
            self.assertIn("include /nginx-src/snippets/proxy-common.conf;", block)

    def test_env_templates_have_the_variable(self):
        for name in (".env.example", ".env.docker.example", ".env.e2e.example"):
            with self.subTest(name=name):
                self.assertRegex((ROOT / name).read_text(encoding="utf-8"), r"(?m)^#? ?INTERNAL_SSR_KEY=")

    def test_e2e_template_has_a_long_test_key(self):
        match = re.search(r"(?m)^INTERNAL_SSR_KEY=(\S+)", (ROOT / ".env.e2e.example").read_text(encoding="utf-8"))
        self.assertIsNotNone(match)
        self.assertGreaterEqual(len(match.group(1)), 32)

    def test_prod_templates_leave_the_key_empty(self):
        for name in (".env.example", ".env.docker.example"):
            with self.subTest(name=name):
                match = re.search(r"(?m)^#? ?INTERNAL_SSR_KEY=(\S*)", (ROOT / name).read_text(encoding="utf-8"))
                self.assertEqual(match.group(1), "")

    def test_key_is_never_public_in_frontend(self):
        for path in (ROOT / "frontend").rglob("*"):
            if path.suffix not in {".ts", ".tsx", ".js", ".mjs", ".example"} or set(path.parts) & {
                "node_modules",
                ".next",
            }:
                continue
            if path.is_file():
                self.assertNotIn(
                    "NEXT_PUBLIC_INTERNAL_SSR_KEY", path.read_text(encoding="utf-8", errors="ignore"), path
                )

    def test_frontend_key_helper_is_server_only(self):
        source = (ROOT / "frontend" / "lib" / "config.server.ts").read_text(encoding="utf-8")
        self.assertIn("import 'server-only'", source)
        self.assertIn("INTERNAL_SSR_KEY", source)


class RedirectServerStripsHeaderTests(SimpleTestCase):
    def test_redirect_server_healthz_strips_the_header(self):
        text = REDIRECT_CONF.read_text(encoding="utf-8")
        block = re.search(r"location = /healthz \{(.*?)\n    \}", text, flags=re.S).group(1)
        self.assertIn("proxy_pass", block)
        self.assertIn(NginxAndTemplatesTests.HEADER_LINE, block)


class PagesRateLimitTests(SimpleTestCase):
    """nginx limits pages per IP because SSR requests are not limited by the backend (12.4)."""

    def test_zone_declared_with_env_rate(self):
        text = DEFAULT_CONF.read_text(encoding="utf-8")
        self.assertRegex(text, r"limit_req_zone \$pages_key zone=pages:\w+ rate=\$\{NGINX_PAGES_RATE\};")

    def test_static_assets_have_empty_key_and_pages_are_keyed_by_ip(self):
        text = DEFAULT_CONF.read_text(encoding="utf-8")
        block = re.search(r"map \$uri \$page_client \{(.*?)\n\}", text, flags=re.S).group(1)
        self.assertRegex(block, r"default\s+\$visitor;")
        free = [rule[1:] if rule.startswith("~") else f"^{re.escape(rule)}$" for rule in re.findall(r'(\S+)\s+"";', block)]
        for path, counted in (("/_next/static/a.js", False), ("/favicon.ico", False), ("/random.svg", True),
                              ("/_next/image", False), ("/_next/imagezz", True), ("/ua/", True), ("/listings/1.css", True), ("/ua/a.svg", True)):
            with self.subTest(path):
                self.assertIs(not any(re.search(pattern, path) for pattern in free), counted)

    def test_pictures_have_a_limit_of_their_own(self):
        self.assertIn("limit_req_zone $image_key zone=images:", DEFAULT_CONF.read_text(encoding="utf-8"))
        self.assertRegex(LOCATIONS.read_text(encoding="utf-8"), r"limit_req zone=images burst=\d+ nodelay;")

    def test_ipv6_visitor_is_the_network(self):
        text = DEFAULT_CONF.read_text(encoding="utf-8")
        rules = [rule.replace("?<", "?P<") for rule in re.findall(r'"~(\S+)"', text)]
        def key(address):
            return next((match[1] for rule in rules if (match := re.search(rule, address))), address)
        self.assertEqual(key("2001:db8:1:2:3:4:5:6"), key("2001:db8:1:2::9"))
        self.assertEqual(key("2001:db8::1"), key("2001:db8::2"))
        self.assertNotEqual(key("2001:db8:1:2::9"), key("2001:db8:1:3::9"))
        self.assertEqual(key("203.0.113.5"), "203.0.113.5")

    def test_prefetch_is_limited_apart_from_the_pages(self):
        text = DEFAULT_CONF.read_text(encoding="utf-8")
        self.assertRegex(text, r'map \$http_next_router_prefetch \$pages_key \{\s+""\s+\$page_client;\s+default\s+"";')
        self.assertRegex(text, r'map \$http_next_router_prefetch \$prefetch_key \{\s+""\s+"";\s+default\s+\$page_client;')
        self.assertIn("limit_req_zone $prefetch_key zone=prefetch:10m rate=${NGINX_PAGES_RATE};", text)
        self.assertRegex(LOCATIONS.read_text(encoding="utf-8"), r"limit_req zone=prefetch burst=\d+ nodelay;")

    def test_frontend_location_uses_the_zone_with_burst_and_429(self):
        text = LOCATIONS.read_text(encoding="utf-8")
        block = re.search(r"^location / \{(.*?)^\}", text, flags=re.S | re.M).group(1)
        self.assertRegex(block, r"limit_req zone=pages burst=\d{2,} nodelay;")
        self.assertIn("limit_req_status 429;", block)

    def test_rate_is_validated_and_rendered_by_the_entrypoint(self):
        text = ENTRYPOINT.read_text(encoding="utf-8")
        self.assertIn("need_chars NGINX_PAGES_RATE", text)
        self.assertIn("${NGINX_PAGES_RATE}", text.split("VARS=", 1)[1])

    def test_rate_is_passed_to_nginx_in_compose(self):
        self.assertIn("NGINX_PAGES_RATE:", (ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
        self.assertIn("NGINX_PAGES_RATE:", (ROOT / "docker-compose.e2e.yml").read_text(encoding="utf-8"))


class LocalListingsListSsrTests(SsrThrottleBase):
    def setUp(self):
        super().setUp()
        self.url = reverse("local-listing-list")

    def test_list_with_key_is_not_limited(self):
        for i in range(ANON_LIMIT + 10):
            self.assertEqual(self._get(KEY).status_code, 200, f"request {i + 1}")

    def test_list_without_key_is_limited(self):
        self._burn_anon_limit()
        self.assertEqual(self._get().status_code, 429)

    def test_create_keeps_its_own_throttles(self):
        from local_listings.throttles import ListingCreateDailyThrottle, ListingCreateThrottle
        from local_listings.views import LocalListingListCreateView

        classes = LocalListingListCreateView.throttle_classes
        self.assertIn(ListingCreateThrottle, classes)
        self.assertIn(ListingCreateDailyThrottle, classes)
        self.assertIn(InternalSsrAnonRateThrottle, classes)


class InternalApiUrlCheckTests(SimpleTestCase):
    def _levels(self, url):
        with override_settings(DEBUG=False, INTERNAL_SSR_KEY=KEY), mock.patch.dict("os.environ", {"INTERNAL_API_URL": url}):
            findings = launch.check_internal_ssr_key()
        for f in findings:
            self.assertNotIn(KEY, f.text)
            self.assertNotIn(url, f.text) if url else None
        return [f.level for f in findings]

    def test_internal_docker_address_is_clean(self):
        self.assertEqual(self._levels("http://backend:8000"), [launch.OK])

    def test_https_address_warns(self):
        self.assertEqual(self._levels("https://api.example.test"), [launch.OK, launch.WARNING])

    def test_dotted_host_warns(self):
        self.assertEqual(self._levels("http://10.0.0.5:8000"), [launch.OK, launch.WARNING])

    def test_unset_url_does_not_warn(self):
        self.assertEqual(self._levels(""), [launch.OK])


class ClientErrorsSsrDetectionTests(SimpleTestCase):
    URL = "/api/v1/monitoring/client-errors/"

    def _component(self, settings_key, **headers):
        client = APIClient()
        body = {"message": "boom", "component": "frontend-ssr", "path": "/x"}
        with override_settings(INTERNAL_SSR_KEY=settings_key), mock.patch("core.monitoring_views.capture_message") as cap:
            client.post(self.URL, body, format="json", **headers)
        return cap.call_args.kwargs["extra"]["component"]

    def test_with_key_configured_the_key_decides(self):
        self.assertEqual(self._component(KEY, HTTP_X_INTERNAL_SSR_KEY=KEY), "frontend-ssr")

    def test_with_key_configured_no_key_means_not_ssr_even_without_xff(self):
        self.assertEqual(self._component(KEY), "frontend")

    def test_without_configured_key_the_xff_heuristic_remains(self):
        self.assertEqual(self._component(""), "frontend-ssr")
        self.assertEqual(self._component("", HTTP_X_FORWARDED_FOR="203.0.113.7"), "frontend")
