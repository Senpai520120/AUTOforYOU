"""Project settings with the test database in a ready file."""
import os

from core.settings import *  # noqa: F403
from core.settings import DATABASES

DATABASES['default']['TEST'] = {'NAME': os.environ['AFY_DB']}
DATABASES['default']['OPTIONS'] = {'init_command': 'PRAGMA synchronous=OFF; PRAGMA journal_mode=MEMORY;'}
TEST_RUNNER = 'afy_mut_runner.Runner'
