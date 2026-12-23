"""12.5: the switch of the public Swagger, both positions (the access itself: tests/test_authz_matrix.py)."""
import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase

CODE = 'import django; django.setup(); from django.conf import settings; ' \
       'print(settings.SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"])'


class ApiDocsSwitchTests(SimpleTestCase):
    def serve_permissions(self, value):
        env = {**os.environ, 'DJANGO_SETTINGS_MODULE': 'core.settings', 'DEBUG': 'True', 'ALLOWED_HOSTS': 'localhost',
               'API_DOCS_PUBLIC': value, 'DATABASE_URL': '', 'REDIS_URL': ''}
        return subprocess.run([sys.executable, '-c', CODE], env=env, cwd=settings.BASE_DIR,
                              capture_output=True, text=True, check=True).stdout.strip()

    def test_admin_only_by_default(self):
        self.assertEqual(self.serve_permissions(''), "['users.permissions.IsAdminRole']")

    def test_public_when_switched_on(self):
        self.assertEqual(self.serve_permissions('true'), "['rest_framework.permissions.AllowAny']")
