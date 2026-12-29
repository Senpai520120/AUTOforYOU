"""The backup image and the database server run the same PostgreSQL major version."""
import re

from django.conf import settings
from django.test import SimpleTestCase


def postgres_major(path: str, keyword: str) -> str:
    text = (settings.BASE_DIR / path).read_text(encoding='utf-8')
    return re.search(rf'^\s*{keyword} postgres:(\d+)\.', text, re.MULTILINE)[1]


class BackupImageTests(SimpleTestCase):
    def test_pg_dump_has_the_major_version_of_the_server(self):
        """A dump made by a newer pg_dump is not guaranteed to load into an older server."""
        self.assertEqual(postgres_major('docker/backup/Dockerfile', 'FROM'),
                         postgres_major('docker-compose.yml', 'image:'))
