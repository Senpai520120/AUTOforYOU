"""
WSGI config for core project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.0/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')

application = get_wsgi_application()

# Error monitoring (7.6): only in the server process (not in manage.py commands and tests), after
# Django settings are configured - so that the line "monitoring disabled" gets into the log. Empty SENTRY_DSN
# - disabled.
from core.monitoring import init_monitoring  # noqa: E402

init_monitoring('web')
