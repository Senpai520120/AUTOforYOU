"""Crawls a running site and reports internal links that answer 4xx or 5xx.

    python scripts/check_links.py http://localhost --report links.md

Starts from ``/`` and ``/sitemap.xml``. Standard library only. Exit code 1 if a link is broken.
"""
import argparse
import sys
from collections import deque
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urldefrag, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
from xml.etree import ElementTree

START_PATHS = ('/', '/sitemap.xml')
MAX_PAGES = 2000
MAX_BODY_BYTES = 5_000_000
TIMEOUT_SECONDS = 30
# Characters that stay as they are: everything else (Cyrillic, spaces) is percent-encoded.
URL_SAFE = ":/?&=%+,;@!$'()*[]-._~"


class _LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag in ('a', 'area'):
            href = dict(attrs).get('href')
            if href:
                self.links.append(href.strip())


def html_links(text):
    parser = _LinkParser()
    parser.feed(text)
    return parser.links


def sitemap_links(text):
    """Addresses of a sitemap or a sitemap index; a map that cannot be parsed raises ParseError."""
    root = ElementTree.fromstring(text)  # noqa: S314 - the sitemap of our own stand, not a foreign file
    return [el.text.strip() for el in root.iter() if el.tag.rsplit('}', 1)[-1] == 'loc' and el.text]


def internal_url(base, page_url, href):
    """Absolute address of a link to the same site without the fragment, otherwise None."""
    url = urldefrag(urljoin(page_url, href))[0]
    parts = urlsplit(url)
    if parts.scheme not in ('http', 'https') or parts.netloc != urlsplit(base).netloc:
        return None
    return quote(url, safe=URL_SAFE)


class _NoRedirect(HTTPRedirectHandler):
    # A redirect is a link of its own: an external target must not be requested.
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url):
    """(status, content type, text, redirect target); status 0 means the server did not answer."""
    try:
        with build_opener(_NoRedirect).open(url, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(MAX_BODY_BYTES).decode('utf-8', 'replace')
            return response.status, response.headers.get_content_type(), body, None
    except HTTPError as error:
        return error.code, '', '', error.headers.get('Location')
    except (URLError, OSError):
        return 0, '', '', None


def crawl(base, get=fetch, max_pages=MAX_PAGES):
    """Returns (number of checked addresses, broken links, number left unchecked).

    A broken link is (address, status, page it was found on).
    """
    sources = {urljoin(base, path): '(start)' for path in START_PATHS}
    queue = deque(sources)
    broken, checked = [], 0
    while queue and checked < max_pages:
        url = queue.popleft()
        status, content_type, body, location = get(url)
        checked += 1
        links = []
        if status == 0 or status >= 400:
            broken.append((url, status, sources[url]))
        elif location:
            links = [location]
        elif content_type == 'text/html':
            links = html_links(body)
        elif urlsplit(url).path.endswith('.xml'):
            try:
                links = sitemap_links(body)
            except ElementTree.ParseError:
                broken.append((url, status, 'not a readable sitemap'))
        for href in links:
            target = internal_url(base, url, href)
            if target and target not in sources:
                sources[target] = url
                queue.append(target)
    return checked, broken, len(queue)


def report(checked, broken, unchecked):
    lines = [f'Checked: {checked}. Broken: {len(broken)}. Not checked (page limit): {unchecked}.']
    if broken:
        lines += ['', '| Status | Address | Found on |', '|---|---|---|']
        lines += [f'| {status or "no answer"} | {url} | {source} |' for url, status, source in broken]
    return '\n'.join(lines) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('base', help='site address, for example http://localhost')
    parser.add_argument('--report', help='also write the report to this file')
    parser.add_argument('--max-pages', type=int, default=MAX_PAGES)
    args = parser.parse_args(argv)
    checked, broken, unchecked = crawl(args.base, max_pages=args.max_pages)
    text = report(checked, broken, unchecked)
    if args.report:
        with open(args.report, 'w', encoding='utf-8') as out:
            out.write(text)
    sys.stdout.write(text)
    return 1 if broken else 0


if __name__ == '__main__':
    sys.exit(main())
