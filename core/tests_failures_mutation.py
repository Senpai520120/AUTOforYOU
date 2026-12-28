"""What the shared code does when something around it fails, and the exact edges of its limits. Found untested by the
mutation run."""
import io
import json
import logging
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import models
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image
from rest_framework.exceptions import ParseError

from core import monitoring, safe_download, tasks, uploads, watchdog
from core.logging_filters import PiiScrubFilter, RequestPathFilter
from core.monitoring_views import MAX_BODY_BYTES, ClientErrorSerializer, _SizeLimitedJSONParser
from core.throttles import ALERT_INTERVAL, _alert_once, is_internal_ssr_request
from core.uploads import ImageUploadError, SanitizedImageField, UuidUploadTo, make_thumbnail, sanitize_image
from task_ledger.models import FailedTask
from tests.factories import make_photo

BROKEN = RuntimeError('cache is down')
CHANNEL = {'FAILED_TASK_ALERT_CHAT_ID': '1', 'FAILED_TASK_ALERT_EMAIL': ''}


@override_settings(**CHANNEL, DISK_ALERT_COOLDOWN_MINUTES=7, FAILED_TASK_ALERT_COOLDOWN_MINUTES=7, WATCHDOG_REMIND_HOURS=3,
                   DISK_ALERT_THRESHOLD_PERCENT=80, FAILED_TASK_ALERT_THRESHOLD=1, FAILED_TASK_ALERT_WINDOW_MINUTES=60)
class OwnerAlertTests(TestCase):
    """Three alerts of the owner share one behaviour: quiet for the pause, but never silent because of a broken cache."""

    @classmethod
    def setUpTestData(cls):
        FailedTask.objects.create(task_id='1', task_name='a.b')

    def runs(self):
        disk = patch('core.tasks.shutil.disk_usage', return_value=SimpleNamespace(used=90, free=10, total=200))
        self.enterContext(disk)
        return (
            ('failed tasks', tasks.alert_failed_task_growth, 7 * 60), ('disk', tasks.alert_disk_usage, 7 * 60),
            ('watchdog', lambda: tasks._report_watchdog('beat', watchdog.Problem('stale', 'x')), 3 * 3600),
        )

    def test_pause_is_as_long_as_the_setting_says(self):
        for name, run, seconds in self.runs():
            with self.subTest(name), patch('core.tasks.cache') as cache, patch('core.tasks._send_failed_task_alert') as send:
                run()
                self.assertEqual(cache.add.call_args.kwargs['timeout'], seconds)
                send.assert_called_once()
                cache.delete.assert_not_called()

    def test_alert_goes_out_when_the_cache_is_down(self):
        for name, run, _ in self.runs():
            with self.subTest(name), patch('core.tasks.cache') as cache, self.assertLogs('core.tasks', 'WARNING'), \
                    patch('core.tasks._send_failed_task_alert', return_value=False) as send:
                cache.add.side_effect = cache.delete.side_effect = BROKEN
                run()
                send.assert_called_once()

    def test_an_alert_that_reached_nobody_is_tried_again(self):
        for name, run, _ in self.runs():
            with self.subTest(name), patch('core.tasks.cache') as cache, \
                    patch('core.tasks._send_failed_task_alert', return_value=False):
                run()
                cache.delete.assert_called_once_with(cache.add.call_args.args[0])

    def test_recovery_survives_a_broken_cache(self):
        with patch('core.tasks.cache') as cache, self.assertLogs('core.tasks', 'WARNING'):
            cache.delete_many.side_effect = BROKEN
            tasks._report_watchdog('beat', None)

    def test_disk_share_leaves_out_the_reserved_part(self):
        for used, free, alerted in ((80, 20, True), (79, 21, False), (0, 0, False)):
            with self.subTest(used=used), patch('core.tasks.cache'), patch('core.tasks._send_failed_task_alert') as send, \
                    patch('core.tasks.shutil.disk_usage', return_value=SimpleNamespace(used=used, free=free, total=500)):
                tasks.alert_disk_usage()
                self.assertIs(send.called, alerted)

    def test_owner_alert_without_a_channel_says_so(self):
        with override_settings(FAILED_TASK_ALERT_CHAT_ID=''), self.assertLogs('core.tasks', 'WARNING'):
            self.assertIs(tasks.send_owner_alert('x', 'y'), False)

    def test_alert_by_email_is_queued_unless_asked_otherwise(self):
        with override_settings(FAILED_TASK_ALERT_CHAT_ID='', FAILED_TASK_ALERT_EMAIL='owner@mail.test'), \
                patch('integrations.email.send_email', return_value={'queued': True}) as send:
            self.assertIs(tasks._send_failed_task_alert('x'), True)
            self.assertIs(send.call_args.kwargs['sync'], False)


class WatchdogFailureTests(SimpleTestCase):
    def test_broken_cache_does_not_stop_the_heartbeat(self):
        with patch('core.watchdog.cache.set', side_effect=BROKEN), self.assertLogs('core.watchdog', 'WARNING'):
            watchdog.mark_beat_seen()

    @override_settings(WATCHDOG_BACKUP_MAX_AGE_HOURS=26)
    def test_first_backup_has_the_same_time_as_the_next_ones(self):
        with patch('core.watchdog.cache.get_or_set', return_value=1000), patch('core.watchdog.time.time') as now:
            now.return_value = 1000 + 26 * 3600
            self.assertIsNone(watchdog._check_missing_mark())
            now.return_value += 1
            self.assertEqual(watchdog._check_missing_mark().code, 'mark_missing')

    @override_settings(CELERY_BROKER_URL='redis://broker', WATCHDOG_QUEUE_MAX_LENGTH=100)
    def test_length_of_the_queue(self):
        with patch('core.watchdog.redis.Redis.from_url') as client:
            queue = client.return_value.__enter__.return_value
            for length, code in ((100, 'too_long'), (101, 'too_long'), (99, 'hold'), (0, None)):
                queue.llen.return_value = length
                with self.subTest(length=length):
                    self.assertEqual(getattr(watchdog.check_queue(), 'code', None), code)
            queue.llen.return_value = 100 * watchdog.QUEUE_RECOVERY_SHARE
            self.assertIs(watchdog.check_queue(), watchdog.HOLD)


class CacheDownAlertTests(SimpleTestCase):
    """One alert per ALERT_INTERVAL: the mark is a file, because the cache is what is broken."""

    def alerted(self, age=None, marker=None):
        with tempfile.TemporaryDirectory() as folder, patch('core.throttles.threading.Thread') as thread, \
                patch('core.throttles.time.time', return_value=1_000_000):
            path = marker or Path(folder) / 'mark'
            if age is not None:
                path.touch()
                os.utime(path, (1_000_000 - age,) * 2)
            with patch('core.throttles._marker_path', return_value=path):
                _alert_once()
            return thread.called

    def test_interval(self):
        self.assertIs(self.alerted(), True)
        self.assertIs(self.alerted(age=ALERT_INTERVAL - 1), False)
        self.assertIs(self.alerted(age=ALERT_INTERVAL), True)

    def test_without_a_place_for_the_mark_the_alert_still_goes(self):
        self.assertIs(self.alerted(marker=MagicMock(exists=MagicMock(side_effect=OSError))), True)

    def test_shortest_internal_key(self):
        for size, trusted in ((31, False), (32, True), (33, True)):
            key = 'k' * size
            with self.subTest(size=size), override_settings(INTERNAL_SSR_KEY=key):
                self.assertIs(is_internal_ssr_request(SimpleNamespace(META={'HTTP_X_INTERNAL_SSR_KEY': key})), trusted)


class ClientErrorBodyTests(SimpleTestCase):
    def parse(self, size, declared=None):
        body = json.dumps({'a': 'x' * (size - 9)}).encode()
        self.assertEqual(len(body), size)
        request = SimpleNamespace(META={'CONTENT_LENGTH': size if declared is None else declared})
        return _SizeLimitedJSONParser().parse(io.BytesIO(body), 'application/json', {'request': request, 'encoding': 'utf-8'})

    def test_size_of_the_body(self):
        self.assertIn('a', self.parse(MAX_BODY_BYTES))
        self.assertIn('a', self.parse(20, declared='not a number'))
        for size, declared in ((MAX_BODY_BYTES + 1, None), (20, MAX_BODY_BYTES + 1), (MAX_BODY_BYTES + 1, '5'),
                               (MAX_BODY_BYTES + 1, 'not a number')):
            with self.subTest(size=size, declared=declared), self.assertRaisesMessage(ParseError, 'Тіло запиту завелике.'):
                self.parse(size, declared)

    def test_path_loses_everything_after_the_address(self):
        for value in ('/a?b=1?c=2', '/a#b#c', '/a?x#y'):
            with self.subTest(value=value):
                self.assertEqual(ClientErrorSerializer().validate_path(value), '/a')


class MonitoringSwitchTests(SimpleTestCase):
    def setUp(self):
        self.addCleanup(setattr, monitoring, '_enabled', monitoring._enabled)
        monitoring._enabled = False

    def test_off_until_started(self):
        self.assertIs(monitoring.capture_message('x'), False)
        self.assertIs(monitoring.init_monitoring('web', env={}), False)

    def test_started_once_without_personal_data(self):
        with patch('sentry_sdk.init') as init, patch('sentry_sdk.set_tag'):
            for _ in range(2):
                self.assertIs(monitoring.init_monitoring('web', env={'SENTRY_DSN': 'https://k@sentry.test/1'}), True)
        init.assert_called_once()
        options = init.call_args.kwargs
        self.assertEqual((options['include_local_variables'], options['send_default_pii'], options['max_request_body_size']),
                         (False, False, 'never'))

    def test_message_with_and_without_details(self):
        monitoring._enabled = True
        with patch('sentry_sdk.new_scope') as new_scope, patch('sentry_sdk.capture_message'):
            scope = new_scope.return_value.__enter__.return_value
            self.assertIs(monitoring.capture_message('x'), True)
            scope.set_extra.assert_not_called()
            monitoring.capture_message('x', extra={'component': 'bot', 'mail': 'buyer@mail.test'})
        scope.set_tag.assert_called_once_with('component', 'bot')
        self.assertEqual(scope.set_extra.call_count, 2)
        self.assertNotIn('buyer@mail.test', str(scope.set_extra.call_args_list))


class LogFilterFailureTests(SimpleTestCase):
    def test_a_record_with_broken_arguments_is_kept(self):
        record = logging.LogRecord('app', logging.INFO, '', 0, 'text %s %s buyer@mail.test', ('one',), None)
        self.assertTrue(PiiScrubFilter().filter(record))
        self.assertTrue(record.msg.startswith('text'))
        self.assertNotIn('buyer@mail.test', record.msg)

    def test_only_the_log_of_requests_loses_the_query(self):
        for name, path in (('django.request', '/a'), ('django.server', '/a'), ('app', '/a?b=1?c=2')):
            record = logging.LogRecord(name, logging.INFO, '', 0, '%s %s', ('/a?b=1?c=2', 404), None)
            RequestPathFilter().filter(record)
            with self.subTest(name):
                self.assertEqual(record.args, (path, 404))


class NoSeek:
    """An upload that can be read once and cannot be rewound."""

    def __init__(self, data, error=None):
        self.read = io.BytesIO(data).read
        if error:
            self.seek = MagicMock(side_effect=error)


class UploadFailureTests(SimpleTestCase):
    def test_a_file_that_cannot_be_rewound(self):
        data = make_photo().read()
        for file in (NoSeek(data), NoSeek(data, OSError()), NoSeek(data, ValueError())):
            self.assertTrue(sanitize_image(file).name)
        self.assertTrue(make_thumbnail(NoSeek(data), max_side=10).name)
        for error in (OSError(), ValueError()):
            self.assertIsNone(uploads.validate_image_upload(NoSeek(data, error)))

    def test_the_file_is_rewound_before_and_after(self):
        file = make_photo()
        file.read()
        self.assertTrue(make_thumbnail(file, max_side=10).name)
        self.assertEqual(file.tell(), 0)
        file.read()
        uploads.validate_image_upload(file)
        self.assertEqual(file.tell(), 0)

    def test_size_limit_to_the_byte(self):
        data = make_photo().read()
        self.assertTrue(sanitize_image(NoSeek(data), max_bytes=len(data)).name)
        with self.assertRaisesMessage(ImageUploadError, 'Файл завеликий'):
            sanitize_image(NoSeek(data), max_bytes=len(data) - 1)

    def test_too_big_names_megabytes(self):
        with self.assertRaisesMessage(ImageUploadError, 'максимум 3 МБ.'):
            sanitize_image(SimpleNamespace(size=3 * 1024 * 1024 + 1), max_bytes=3 * 1024 * 1024)

    def test_a_thumbnail_ignores_the_limit_of_bytes(self):
        with override_settings(UPLOAD_IMAGE_MAX_SIZE_MB=0):
            self.assertTrue(make_thumbnail(make_photo(), max_side=10).name)

    def test_webp_with_white_and_black_keeps_its_format(self):
        out = io.BytesIO()
        Image.new('L', (4, 4)).save(out, format='WEBP')
        clean = sanitize_image(SimpleUploadedFile('p', out.getvalue()))
        image = Image.open(clean)
        self.assertEqual((image.format, image.mode), ('WEBP', 'RGB'))

    def test_quality_is_taken_from_the_settings(self):
        source = make_photo(seed=3, side=200, quality=100).read()
        for fmt in ('JPEG', 'WEBP'):
            out = io.BytesIO()
            Image.open(io.BytesIO(source)).save(out, format=fmt, quality=100)
            sizes = []
            for quality in (10, 95):
                with override_settings(UPLOAD_IMAGE_JPEG_QUALITY=quality):
                    sizes.append(sanitize_image(SimpleUploadedFile('p', out.getvalue())).size)
            with self.subTest(fmt):
                self.assertLess(sizes[0] * 2, sizes[1])

    def test_a_clean_file_is_not_encoded_twice(self):
        clean = sanitize_image(make_photo())
        with patch('core.uploads.sanitize_image') as again:
            uploads.validate_image_upload(clean)
            uploads.validate_image_upload(None)
        again.assert_not_called()

    def test_field_checks_only_a_new_file(self):
        field = SanitizedImageField(upload_to=UuidUploadTo('x'))
        with patch('core.uploads.validate_image_upload') as check, patch.object(models.ImageField, 'validate'):
            for value, checked in ((SimpleNamespace(_committed=True, file=1), False), (SimpleNamespace(file=1), False),
                                   (SimpleNamespace(_committed=False, file=1), True), (None, False)):
                check.reset_mock()
                field.validate(value, None)
                with self.subTest(value=value):
                    self.assertIs(check.called, checked)

    def test_two_paths_are_equal_only_for_one_folder(self):
        self.assertEqual(UuidUploadTo('b'), UuidUploadTo('/b/'))
        for other in (UuidUploadTo('a'), UuidUploadTo('c'), 'b'):
            self.assertNotEqual(UuidUploadTo('b'), other)

    def test_saving_through_a_field_reports_a_bad_file(self):
        field_file = SimpleNamespace(field=SimpleNamespace(max_size_setting=None))
        with self.assertRaises(ImageUploadError):
            uploads.SanitizedImageFieldFile.save(field_file, 'x', ContentFile(b'text', name='x'), save=False)


class DownloadAddressTests(SimpleTestCase):
    def test_every_address_of_a_host_is_looked_up(self):
        answer = [(2, 1, 6, '', ('93.184.216.34', 443)), (10, 1, 6, '', ('2606:4700::1111', 443, 0, 0))]
        with patch('core.safe_download.socket.getaddrinfo', return_value=answer):
            self.assertEqual([str(a) for a in safe_download._resolve('site.test', 443)],
                             ['93.184.216.34', '2606:4700::1111'])
