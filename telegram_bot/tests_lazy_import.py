"""aiogram takes about 130 MB in a process: the web workers start without it."""
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase

# argv of a test run: the settings then clear the keys of every provider.
START = ('import os, sys, django; sys.argv = ["manage.py", "test"]; '
         'os.environ["DJANGO_SETTINGS_MODULE"] = "core.settings"; django.setup(); ')


class LazyAiogramTests(SimpleTestCase):
    def _run(self, code: str) -> str:
        done = subprocess.run([sys.executable, '-c', START + code], cwd=settings.BASE_DIR, capture_output=True,
                              text=True, encoding='utf-8', timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip().splitlines()[-1]

    def test_web_process_starts_and_queues_posts_without_aiogram(self):
        code = ('import core.urls; from django.contrib import admin; admin.autodiscover(); '
                'import telegram_bot.tasks, telegram_bot.channel, telegram_bot.sender; print("aiogram" in sys.modules)')
        self.assertEqual(self._run(code), 'False')

    def test_worker_still_registers_the_ad_and_channel_tasks(self):
        code = ('from core.celery import app; app.loader.import_default_modules(); '
                'print({"telegram_bot.ad_tasks.submit_ad", "telegram_bot.tasks.publish_to_channel"} <= set(app.tasks))')
        self.assertEqual(self._run(code), 'True')
