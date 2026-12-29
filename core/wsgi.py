"""
WSGI config for core project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.0/howto/deployment/wsgi/
"""

import os

from django.conf import settings
from django.core.cache import cache
from django.core.files.storage import storages
from django.core.wsgi import get_wsgi_application
from django.urls import get_resolver

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')

application = get_wsgi_application()

# Error monitoring (7.6): only in the server process (not in manage.py commands and tests), after
# Django settings are configured - so that the line "monitoring disabled" gets into the log. Empty SENTRY_DSN
# - disabled.
from core.monitoring import init_monitoring  # noqa: E402

init_monitoring('web')


def load_before_first_request():
    """Imports, in the one thread that loads the app, what Django would import while serving the first request.

    gthread workers (new ones too, after --max-requests) run that request in several threads at once: a parallel import
    of a package with internal cycles (redis) failed with "partially initialized module", and the worker then answered
    500 until it was replaced. Here an import error stops the worker from starting instead.
    """
    get_resolver().url_patterns  # imports the URLconf, and with it every include() and view module
    getattr(cache, 'client', None)  # django_redis: client, serializer and pool classes; nothing connects
    for alias in settings.STORAGES:
        storages[alias]  # S3 storage brings boto3


load_before_first_request()
