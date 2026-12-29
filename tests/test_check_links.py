"""scripts/check_links.py: the crawler of the readiness check, without the network."""
import importlib.util
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError, URLError

from django.conf import settings
from django.test import SimpleTestCase

_spec = importlib.util.spec_from_file_location(
    'check_links', Path(settings.BASE_DIR) / 'scripts' / 'check_links.py')
check_links = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_links)

BASE = 'http://localhost'


def page(*hrefs):
    return 200, 'text/html', ''.join(f'<a href="{href}">x</a>' for href in hrefs), None


def sitemap(*urls):
    locs = ''.join(f'<url><loc>{url}</loc></url>' for url in urls)
    return 200, 'application/xml', f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{locs}</urlset>', None


def site(pages, home=page(), site_map=sitemap()):
    """A fake fetch; an address that is not listed answers 404. Every request is recorded."""
    known = {f'{BASE}/': home, f'{BASE}/sitemap.xml': site_map, **{BASE + path: answer for path, answer in pages.items()}}
    requested = []

    def get(url):
        requested.append(url)
        return known.get(url, (404, '', '', None))

    return get, requested


class CrawlTests(SimpleTestCase):
    def test_broken_link_is_reported_with_its_page(self):
        get, _ = site({'/a': page('/missing')}, home=page('/a'))
        self.assertEqual(
            check_links.crawl(BASE, get),
            (4, [(f'{BASE}/missing', 404, f'{BASE}/a')], 0),
        )

    def test_link_without_answer_is_broken(self):
        get, _ = site({'/a': (0, '', '', None)}, home=page('/a'))
        _, broken, _ = check_links.crawl(BASE, get)
        self.assertEqual(broken, [(f'{BASE}/a', 0, f'{BASE}/')])

    def test_server_error_from_sitemap_is_reported(self):
        get, _ = site({'/b': (500, '', '', None)}, site_map=sitemap(f'{BASE}/b'))
        _, broken, _ = check_links.crawl(BASE, get)
        self.assertEqual(broken, [(f'{BASE}/b', 500, f'{BASE}/sitemap.xml')])

    def test_external_links_and_fragments_are_not_requested(self):
        get, requested = site(
            {'/a': page()},
            home=page('https://example.com/x', 'mailto:a@e2e.test', 'tel:+380500000000', '/a#top', '/a', '#main'),
        )
        _, broken, _ = check_links.crawl(BASE, get)
        self.assertEqual(broken, [])
        self.assertEqual(requested, [f'{BASE}/', f'{BASE}/sitemap.xml', f'{BASE}/a'])

    def test_internal_redirect_is_followed_and_external_is_not(self):
        get, requested = site(
            {'/old': (308, '', '', '/gone'), '/out': (302, '', '', 'https://example.com/')},
            home=page('/old', '/out'),
        )
        _, broken, _ = check_links.crawl(BASE, get)
        self.assertEqual(broken, [(f'{BASE}/gone', 404, f'{BASE}/old')])
        self.assertNotIn('https://example.com/', requested)

    def test_cyrillic_address_is_percent_encoded_once(self):
        get, requested = site({}, home=page('/ua/київ', '/ua/%D0%BA%D0%B8%D1%97%D0%B2'))
        check_links.crawl(BASE, get)
        self.assertEqual(requested.count(f'{BASE}/ua/%D0%BA%D0%B8%D1%97%D0%B2'), 1)
        self.assertEqual(len(requested), 3)

    def test_unreadable_sitemap_is_broken(self):
        get, _ = site({}, site_map=(200, 'application/xml', '<urlset>', None))
        _, broken, _ = check_links.crawl(BASE, get)
        self.assertEqual(broken, [(f'{BASE}/sitemap.xml', 200, 'not a readable sitemap')])

    def test_page_limit_counts_the_rest_as_unchecked(self):
        get, _ = site({}, home=page('/a', '/b'))
        checked, _, unchecked = check_links.crawl(BASE, get, max_pages=1)
        self.assertEqual((checked, unchecked), (1, 3))


class FetchTests(SimpleTestCase):
    def _fetch_raising(self, error):
        opener = mock.Mock()
        opener.open.side_effect = error
        with mock.patch.object(check_links, 'build_opener', return_value=opener):
            return check_links.fetch(f'{BASE}/a')

    def test_error_status_and_redirect_target_are_returned(self):
        error = HTTPError(f'{BASE}/a', 302, 'Found', {'Location': '/b'}, None)
        self.assertEqual(self._fetch_raising(error), (302, '', '', '/b'))

    def test_no_answer_is_status_zero(self):
        self.assertEqual(self._fetch_raising(URLError('refused')), (0, '', '', None))


class MainTests(SimpleTestCase):
    def _run(self, result):
        with mock.patch.object(check_links, 'crawl', return_value=result), \
                mock.patch.object(check_links.sys, 'stdout') as stdout:
            code = check_links.main([BASE])
        return code, stdout.write.call_args.args[0]

    def test_exit_code_one_and_table_for_broken_links(self):
        code, text = self._run((2, [(f'{BASE}/x', 0, f'{BASE}/')], 0))
        self.assertEqual(code, 1)
        self.assertIn(f'| no answer | {BASE}/x | {BASE}/ |', text)

    def test_exit_code_zero_without_broken_links(self):
        code, text = self._run((2, [], 0))
        self.assertEqual(code, 0)
        self.assertEqual(text, 'Checked: 2. Broken: 0. Not checked (page limit): 0.\n')
