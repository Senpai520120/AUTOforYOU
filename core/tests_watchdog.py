"""Internal watchdog (9.34): checks, deduplicated alerts, beat stamp."""
import os
import tempfile
import time
from pathlib import Path
from unittest import mock

import redis
from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django_redis.cache import RedisCache

from core import watchdog
from core.tasks import run_watchdog, send_celery_heartbeat

SEND = 'core.tasks._send_failed_task_alert'
REDIS_URL = 'redis://:secret-pw@redis:6379/0'


class WatchdogCase(SimpleTestCase):
    def setUp(self):
        cache.clear()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mark = Path(folder.name) / 'last_success'
        overrides = override_settings(
            BACKUP_STATUS_FILE=str(self.mark), WATCHDOG_BACKUP_MAX_AGE_HOURS=26, WATCHDOG_QUEUE_MAX_LENGTH=10,
            CELERY_BROKER_URL='memory://', FAILED_TASK_ALERT_CHAT_ID='1', FAILED_TASK_ALERT_EMAIL='')
        overrides.enable()
        self.addCleanup(overrides.disable)
        # The rate check reads the database; it has its own tests in tests_critical_failures.
        no_database = mock.patch.dict(watchdog.CHECKS, {'rates': lambda: None})
        no_database.start()
        self.addCleanup(no_database.stop)

    def write_mark(self, age_hours=0):
        self.mark.write_text('x')
        moment = time.time() - age_hours * 3600
        os.utime(self.mark, (moment, moment))

    def run_task(self, delivered=True):
        with mock.patch(SEND, return_value=delivered) as send:
            run_watchdog()
        return [call.args[0] for call in send.call_args_list]


class BackupCheckTests(WatchdogCase):
    def test_fresh_backup_is_silent(self):
        self.write_mark(age_hours=25)
        self.assertEqual(self.run_task(), [])

    def test_stale_backup_is_reported(self):
        self.write_mark(age_hours=27)
        self.assertEqual(watchdog.check_backup().code, 'stale')

    def test_missing_mark_is_silent_until_the_first_backup_is_overdue(self):
        self.assertIsNone(watchdog.check_backup())
        later = time.time() + 27 * 3600
        with mock.patch('core.watchdog.time.time', return_value=later):
            self.assertEqual(watchdog.check_backup().code, 'mark_missing')

    def test_grace_starts_over_after_a_backup_was_seen(self):
        watchdog.check_backup()
        self.write_mark()
        watchdog.check_backup()
        self.mark.unlink()
        with mock.patch('core.watchdog.time.time', return_value=time.time() + 27 * 3600):
            self.assertIsNone(watchdog.check_backup())

    def test_missing_directory_is_reported(self):
        with override_settings(BACKUP_STATUS_FILE=str(self.mark.parent / 'no' / 'mark')):
            self.assertEqual(watchdog.check_backup().code, 'dir_missing')


class QueueCheckTests(WatchdogCase):
    def check(self, length=None, error=None):
        client = mock.MagicMock()
        client.__enter__.return_value = client
        client.llen.return_value = length
        client.llen.side_effect = error
        with override_settings(CELERY_BROKER_URL=REDIS_URL), \
                mock.patch('core.watchdog.redis.Redis.from_url', return_value=client):
            return watchdog.check_queue()

    def test_short_queue_is_fine(self):
        self.assertIsNone(self.check(length=7))

    def test_queue_just_below_the_limit_is_not_yet_recovered(self):
        self.assertIs(self.check(length=8), watchdog.HOLD)

    def test_long_queue_is_reported(self):
        self.assertEqual(self.check(length=10).code, 'too_long')

    def test_unavailable_redis_is_reported_without_the_password(self):
        problem = self.check(error=redis.ConnectionError(f'cannot reach {REDIS_URL}'))
        self.assertEqual(problem.code, 'unavailable')
        self.assertNotIn('secret-pw', problem.text)


class AlertTests(WatchdogCase):
    def setUp(self):
        super().setUp()
        self.write_mark(age_hours=27)  # a standing problem: the backup is stale

    def test_one_alert_until_recovery(self):
        self.assertEqual(len(self.run_task()), 1)
        self.assertEqual(self.run_task(), [])
        self.write_mark()
        self.assertEqual(self.run_task(), [])
        self.write_mark(age_hours=27)
        self.assertEqual(len(self.run_task()), 1)

    def test_lasting_problem_is_reminded_once_a_day(self):
        self.run_task()
        start = time.time()
        with mock.patch('django.core.cache.backends.locmem.time.time', return_value=start + 23 * 3600):
            self.assertEqual(self.run_task(), [])
        with mock.patch('django.core.cache.backends.locmem.time.time', return_value=start + 25 * 3600):
            self.assertEqual(len(self.run_task()), 1)

    def test_changed_problem_alerts_again(self):
        self.run_task()
        with override_settings(BACKUP_STATUS_FILE=str(self.mark.parent / 'no' / 'mark')):
            self.assertEqual(len(self.run_task()), 1)

    def test_hold_keeps_the_alert_state(self):
        answers = iter([watchdog.Problem('too_long', 'x'), watchdog.HOLD, watchdog.Problem('too_long', 'x')])
        self.write_mark()
        with mock.patch.dict(watchdog.CHECKS, {'queue': lambda: next(answers)}):
            self.assertEqual([len(self.run_task()) for _ in range(3)], [1, 0, 0])

    def test_undelivered_alert_is_retried(self):
        self.run_task(delivered=False)
        self.assertEqual(len(self.run_task()), 1)

    def test_email_is_sent_at_once_not_queued(self):
        with override_settings(FAILED_TASK_ALERT_CHAT_ID='', FAILED_TASK_ALERT_EMAIL='owner@example.com'), \
                mock.patch('integrations.email.send_email', return_value={'queued': True}) as send_email:
            run_watchdog()
        self.assertIs(send_email.call_args.kwargs['sync'], True)

    def test_crashed_check_is_reported_and_others_still_run(self):
        self.write_mark(age_hours=27)
        broken = mock.Mock(side_effect=PermissionError('/secret/path'))
        with mock.patch.dict(watchdog.CHECKS, {'backup': broken, 'queue': watchdog.check_backup}):
            texts = self.run_task()
        self.assertEqual(len(texts), 2)
        self.assertIn('PermissionError', texts[0])
        self.assertNotIn('/secret/path', texts[0])

    def test_broken_cache_does_not_silence_the_alert(self):
        with mock.patch('core.tasks.cache.add', side_effect=ConnectionError):
            self.assertEqual(len(self.run_task()), 1)

    def test_heartbeat_stamps_beat_without_an_external_url(self):
        with override_settings(CELERY_HEARTBEAT_URL=''):
            send_celery_heartbeat()
        self.assertTrue(watchdog.beat_is_fresh())

    def test_watchdog_is_scheduled(self):
        entry = settings.CELERY_BEAT_SCHEDULE['watchdog']
        self.assertEqual(entry['task'], run_watchdog.name)


class DelayTests(WatchdogCase):
    """A real publish to the in-memory broker: the stamp comes from the signal, the wait is real."""

    def setUp(self):
        super().setUp()
        self.write_mark()

    def publish(self):
        app = run_watchdog.app
        with app.connection_for_write() as connection:
            queue = connection.SimpleQueue('celery')
            queue.clear()
            app.send_task(run_watchdog.name)
            message = queue.get(timeout=5)
            message.ack()
            queue.close()
        return message.headers

    def consume(self, headers):
        run_watchdog.push_request(**headers)
        try:
            return self.run_published()
        finally:
            run_watchdog.pop_request()

    def run_published(self):
        with mock.patch(SEND, return_value=True) as send:
            run_watchdog.run()
        return [call.args[0] for call in send.call_args_list]

    @override_settings(WATCHDOG_MAX_DELAY_SECONDS=1)
    def test_wait_in_the_queue_is_reported(self):
        headers = self.publish()
        time.sleep(1.2)
        texts = self.consume(headers)
        self.assertEqual(len(texts), 1)
        self.assertIn('запізнюється', texts[0])

    @override_settings(WATCHDOG_MAX_DELAY_SECONDS=60)
    def test_prompt_run_is_silent(self):
        self.assertEqual(self.consume(self.publish()), [])


class CacheTimeoutTests(SimpleTestCase):
    def test_redis_cache_calls_cannot_hang(self):
        backend = RedisCache('redis://localhost:1/0', {'OPTIONS': settings.REDIS_CACHE_OPTIONS})
        options = backend.client.get_client().connection_pool.connection_kwargs  # no connection is opened
        self.assertEqual((options['socket_timeout'], options['socket_connect_timeout']), (1, 1))
