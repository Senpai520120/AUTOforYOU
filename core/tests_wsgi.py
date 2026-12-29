"""core/wsgi.py loads the request path before the first request: threads of a new worker must not import it."""
import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import URLResolver, get_resolver

PROBE = 'import sys, core.wsgi; print(*sys.modules, sep=chr(10))'


def _urlconf_modules(resolver):
    """Names of the URLconf module of a resolver and of every include() below it that has one."""
    names = set()
    module = resolver.urlconf_name
    if not isinstance(module, list):
        names.add(getattr(module, '__name__', module))
    for pattern in resolver.url_patterns:
        if isinstance(pattern, URLResolver):
            names |= _urlconf_modules(pattern)
    return names


class WsgiPreloadTests(SimpleTestCase):
    def test_importing_the_app_loads_urlconfs_and_redis(self):
        # A clean interpreter: here everything is imported already. The Redis address is never connected to.
        env = {**os.environ, 'DEBUG': 'true', 'DATABASE_URL': '', 'REDIS_URL': 'redis://127.0.0.1:1/0',
               'ALLOWED_HOSTS': 'localhost', 'SENTRY_DSN': ''}
        result = subprocess.run([sys.executable, '-c', PROBE], env=env, cwd=settings.BASE_DIR,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-1000:])
        expected = _urlconf_modules(get_resolver()) | {
            'redis', 'redis.exceptions', 'django_redis.client.default', 'django_redis.exceptions'}
        self.assertEqual(expected - set(result.stdout.split()), set())
