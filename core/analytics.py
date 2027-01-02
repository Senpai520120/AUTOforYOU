"""Public identifiers of web analytics from .env (task 3.5).

Counter IDs are public by nature (they are visible in the code of any page), there are no secrets here.
A value that fails the format check counts as not set: the provider is off, nothing is inserted
into the page and nothing gets into CSP. The same pattern is checked by the frontend
(`frontend/lib/analytics/`)
and by nginx.
"""
import re

from django.conf import settings

GA4_ID_RE = re.compile(r'^G-[A-Z0-9]{4,20}$')
CLOUDFLARE_TOKEN_RE = re.compile(r'^[A-Za-z0-9]{16,64}$')
POSTHOG_KEY_RE = re.compile(r'^phc_[A-Za-z0-9]{20,64}$')


def _clean(name: str, pattern: re.Pattern) -> str:
    value = str(getattr(settings, name, '') or '').strip()
    return value if pattern.match(value) else ''


def ga4_measurement_id() -> str:
    return _clean('GA4_MEASUREMENT_ID', GA4_ID_RE)


def cloudflare_analytics_token() -> str:
    return _clean('CLOUDFLARE_ANALYTICS_TOKEN', CLOUDFLARE_TOKEN_RE)


def posthog_project_key() -> str:
    return _clean('POSTHOG_PROJECT_KEY', POSTHOG_KEY_RE)


def public_analytics() -> dict:
    """Only non-empty and valid IDs. An empty object = no analytics."""
    out = {}
    if ga4_measurement_id():
        out['ga4_id'] = ga4_measurement_id()
    if cloudflare_analytics_token():
        out['cloudflare_token'] = cloudflare_analytics_token()
    if posthog_project_key():
        out['posthog_key'] = posthog_project_key()
    return out


def mask(value: str) -> str:
    """G-ABCD123456 -> G-AB…56; for the integration status (the whole ID is not shown)."""
    if len(value) <= 6:
        return '…'
    return f'{value[:4]}…{value[-2:]}'
