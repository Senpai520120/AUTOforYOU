"""SECRET_KEY and DEBUG protection on a public host (task 7.2, 01-S10, 01-C8).

Pure functions without Django settings: settings.py calls them on import, tests call them directly
and via subprocess. There is no fixed key in the repository.
"""
import logging
import secrets
import string
from collections.abc import Mapping
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger(__name__)

MIN_PROD_KEY_LENGTH = 50
# Markers of placeholder keys from .env templates (same logic as in deploy.sh).
PLACEHOLDER_MARKERS = ('REPLACE', 'local-docker-dev', 'django-insecure', 'not-for-production', 'e2e-only', 'your-')
SAFE_DEBUG_HOSTS = {'localhost', '127.0.0.1', '0.0.0.0', 'backend', 'testserver'}  # noqa: S104 - a host name to compare with, nothing listens on it
GENERATE_HINT = (
    'Generate one: python -c "from django.core.management.utils import get_random_secret_key; '
    'print(get_random_secret_key())"'
)


def _truthy(value) -> bool:
    return str(value or '').lower() in ('true', '1', 'yes')


def _random_key() -> str:
    alphabet = string.ascii_letters + string.digits + '!@#$%^&*(-_=+)'
    return ''.join(secrets.choice(alphabet) for _ in range(50))


def _dev_key(env: Mapping, base_dir) -> str:
    """Developer key: created once in .dev_secret_key so that sessions survive a restart."""
    path = Path(env.get('DEV_SECRET_KEY_FILE', '') or Path(base_dir) / '.dev_secret_key')
    try:
        key = path.read_text(encoding='utf-8').strip()
        if key:
            return key
    except OSError:
        pass
    key = _random_key()
    try:
        path.write_text(key, encoding='utf-8')
        path.chmod(0o600)
    except OSError:
        # Read-only directory (container): the key lives until the process restarts.
        logger.warning('Could not save %s: SECRET_KEY was generated in memory only', path.name)
    return key


def resolve_secret_key(env: Mapping, *, debug: bool, testing: bool, base_dir) -> str:
    key = env.get('SECRET_KEY', '')
    if testing and not key:
        return _random_key()  # random per run
    if not key:
        if debug:
            return _dev_key(env, base_dir)
        raise ImproperlyConfigured(f'SECRET_KEY is not set. In production SECRET_KEY is required. {GENERATE_HINT}')
    if not debug and not testing:
        if len(key) < MIN_PROD_KEY_LENGTH or any(m.lower() in key.lower() for m in PLACEHOLDER_MARKERS):
            raise ImproperlyConfigured(
                f'SECRET_KEY looks like a template placeholder or is shorter than {MIN_PROD_KEY_LENGTH} characters. '
                f'{GENERATE_HINT}'
            )
    return key


def _url_hosts(value: str):
    from urllib.parse import urlsplit
    for item in (value or '').split(','):
        item = item.strip()
        if item:
            yield (urlsplit(item).hostname or '') if '://' in item else item


def check_debug_hosts(env: Mapping, *, debug: bool, allowed_hosts) -> None:
    """DEBUG=true with an external host is a startup error (all SECURE_* would be disabled, tracebacks visible).

    Besides ALLOWED_HOSTS we check the site addresses (SITE_URL, CSRF_TRUSTED_ORIGINS, CORS_ALLOWED_ORIGINS):
    with an empty ALLOWED_HOSTS the default localhost hosts would let a server with Host: localhost through.
    """
    if not debug or _truthy(env.get('ALLOW_DEBUG_ON_PUBLIC_HOST')):
        return
    hosts = set(allowed_hosts)
    for name in ('SITE_URL', 'CSRF_TRUSTED_ORIGINS', 'CORS_ALLOWED_ORIGINS'):
        hosts.update(_url_hosts(env.get(name, '')))
    public = sorted(h for h in hosts if h and h.lstrip('.') not in SAFE_DEBUG_HOSTS)
    if public:
        raise ImproperlyConfigured(
            f'DEBUG=true with a public host ({", ".join(public)}): on the server this '
            'disables protection (HTTPS headers, secure cookies) and shows tracebacks. '
            'Set DEBUG=false in .env.'
        )
