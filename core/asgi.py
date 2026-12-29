"""
ASGI config for core project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.0/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')

application = get_asgi_application()

# Error monitoring (7.6): only in the server process (not in manage.py commands and tests), after
# Django settings are configured, so that the line "monitoring disabled" gets into the log.
# Empty SENTRY_DSN - disabled.
from core.monitoring import init_monitoring  # noqa: E402

init_monitoring('web')
