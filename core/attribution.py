"""Cleaning of the visit source (UTM, referrer, entry page) - one function for all points (task 2.14).

Used by the broker lead (2.1), registration and listing submission. Never raises exceptions:
garbage in the attribution does not block sending the form, it is simply discarded.
- UTM: only the keys source/medium/campaign/content; values [letters, digits, _ . -] up to 100 characters.
- referrer: only http/https and only the origin (no path, query or fragment - tokens and personal data may be
  there).
- pages: only the path of our own site, without query and fragment.
"""
import re
from urllib.parse import urlsplit

UTM_KEYS = ('source', 'medium', 'campaign', 'content')
UTM_MAX_LEN = 100
URL_MAX_LEN = 500

_UTM_VALUE = re.compile(r'^[\w.\-]{1,100}$')
# Control characters (incl. \x00): PostgreSQL does not store NUL in text - registration would fail with 500.
_CONTROL = re.compile(r'[\x00-\x1f\x7f]')


def _clean_utm(value) -> dict:
    if not isinstance(value, dict):
        return {}
    result = {}
    for key in UTM_KEYS:
        v = value.get(key)
        if isinstance(v, str):
            v = v.strip()
            if _UTM_VALUE.fullmatch(v):
                result[key] = v
    return result


def _clean_referrer(value) -> str:
    if not isinstance(value, str) or _CONTROL.search(value):
        return ''
    try:
        parts = urlsplit(value.strip())
        host, port = parts.hostname, parts.port
    except ValueError:
        return ''
    if parts.scheme not in ('http', 'https') or not host:
        return ''
    # Only host and port: login and password from https://user:pass@host are not stored.
    return f'{parts.scheme}://{host}{f":{port}" if port else ""}'[:URL_MAX_LEN]


UNSUBSCRIBE_PATH = '/unsubscribe'


def _clean_page(value) -> str:
    if not isinstance(value, str) or _CONTROL.search(value):
        return ''
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return ''
    if parts.scheme:
        if parts.scheme not in ('http', 'https') or not parts.netloc:
            return ''
        path = parts.path or '/'
    elif parts.netloc:  # '//evil.test'
        return ''
    else:
        path = parts.path
    if not path.startswith('/') or path.startswith('//') or '\\' in path:
        return ''
    # The token of a letter is in the path itself and must not get into a lead.
    if path.startswith(UNSUBSCRIBE_PATH + '/'):
        path = UNSUBSCRIBE_PATH
    return path[:URL_MAX_LEN]


def clean_attribution(data) -> dict:
    """Quietly normalises the source fields; never raises exceptions.

    Returns exactly the keys utm, referrer, entry_page_url, page_url.
    """
    if not isinstance(data, dict):
        data = {}
    return {
        'utm': _clean_utm(data.get('utm')),
        'referrer': _clean_referrer(data.get('referrer')),
        'entry_page_url': _clean_page(data.get('entry_page_url')),
        'page_url': _clean_page(data.get('page_url')),
    }
