import importlib
import sys
import types
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase


class _Logger:
    """Stands for gunicorn's logger, which cannot be imported on Windows (fcntl)."""

    def atoms(self, path):
        return {'U': path, 's': 200}


class AccessLogTests(SimpleTestCase):
    def atoms(self, path):
        fake = types.ModuleType('gunicorn.glogging')
        fake.Logger = _Logger
        with mock.patch.dict(sys.modules, {'gunicorn.glogging': fake}):
            sys.modules.pop('core.gunicorn_log', None)
            module = importlib.import_module('core.gunicorn_log')
            return module.ScrubbedAccessLogger().atoms(path)

    def test_the_unsubscribe_token_is_masked_and_the_rest_stays(self):
        atoms = self.atoms('/api/v1/notifications/unsubscribe/abc:1vX:sig/')
        self.assertEqual(atoms, {'U': '/api/v1/notifications/unsubscribe/***/', 's': 200})

    def test_an_ordinary_path_is_not_touched(self):
        self.assertEqual(self.atoms('/api/v1/local/listings/123/')['U'], '/api/v1/local/listings/123/')

    def test_gunicorn_is_started_with_this_logger(self):
        script = (settings.BASE_DIR / 'docker' / 'entrypoint.sh').read_text(encoding='utf-8')
        self.assertIn('--logger-class core.gunicorn_log.ScrubbedAccessLogger', script)
