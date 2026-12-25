"""Absolute links to the site, for what leaves it: letters, Telegram messages, posts."""
from django.conf import settings


def site_url(path: str = '') -> str:
    """The public address of the site (`SITE_URL`) followed by `path`, which starts with a slash."""
    return str(settings.SITE_URL or '').strip().rstrip('/') + path
