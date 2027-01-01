"""core/settings.py read with different environments, without starting Django.

No list of numbers is repeated here: a default is compared with what `.env.example` promises, with the same setting of
the test run, or with a rule (a task expires before its next run).
"""
import re
import runpy
from datetime import datetime, timedelta
from unittest.mock import patch

from celery.schedules import crontab
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

PROD = {'SECRET_KEY': 'k' * 20 + 'Zx9!q' * 8, 'ALLOWED_HOSTS': 'example.com', 'SITE_URL': 'https://example.com'}
PATH = settings.BASE_DIR / 'core' / 'settings.py'
# The template shows an example or a recommended value, not the default.
EXAMPLES = {'EMAIL_PORT', 'ANTISPAM_MODE', 'KATOTTG_FILE'}
TEMPLATE = (settings.BASE_DIR / '.env.example').read_text(encoding='utf-8')
READ = set(re.findall(r"(?:environ\.get|_positive_int_env)\(\s*'([A-Z][A-Z0-9_]+)'", PATH.read_text(encoding='utf-8')))


def load(argv=('gunicorn',), **env) -> dict:
    """Settings of a server with this environment; nothing is taken from the local .env."""
    with patch.dict('os.environ', {**PROD, **env}, clear=True), patch('sys.argv', list(argv)), patch('dotenv.load_dotenv'):
        return runpy.run_path(str(PATH))


def numbers(values: dict) -> dict:
    return {name: value for name, value in values.items() if name in READ and type(value) is int}


class DatabaseConnectionTests(SimpleTestCase):
    def test_a_kept_connection_is_checked_before_reuse(self):
        """Without the check a restarted PostgreSQL leaves web and bot with a dead connection."""
        database = load(DATABASE_URL='postgres://u:p@db:5432/app')['DATABASES']['default']
        self.assertEqual((database['CONN_MAX_AGE'], database['CONN_HEALTH_CHECKS']), (600, True))


class CacheTimeoutTests(SimpleTestCase):
    def test_a_hung_redis_holds_a_cache_call_for_about_a_second(self):
        options = load(REDIS_URL='redis://redis:6379/0')['CACHES']['default']['OPTIONS']
        self.assertEqual((options['SOCKET_CONNECT_TIMEOUT'], options['SOCKET_TIMEOUT']), (1, 1))


class DefaultTests(SimpleTestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.prod = load()

    def test_defaults_are_those_of_the_template(self):
        documented = dict(re.findall(r'^#? ?([A-Z][A-Z0-9_]+)=(\d+)$', TEMPLATE, re.MULTILINE))
        shown = {name: value for name, value in numbers(self.prod).items() if name in documented and name not in EXAMPLES}
        self.assertEqual(shown, {name: int(documented[name]) for name in shown})
        self.assertGreater(len(shown), 30)

    def test_modes_are_those_of_the_template(self):
        documented = dict(re.findall(r'^#? ?([A-Z][A-Z0-9_]+(?:_MODE|_RATE_LIMIT|_VERSION|_PATH|_FILE|_API_URL))=(\S+)$', TEMPLATE, re.MULTILINE))
        shown = {name: self.prod[name] for name in documented if name in self.prod and name not in EXAMPLES}
        self.assertEqual(shown, {name: documented[name] for name in shown})
        self.assertGreater(len(shown), 10)

    def test_an_empty_variable_is_the_same_as_none(self):
        """docker compose passes a variable that is not set as an empty one."""
        source = PATH.read_text(encoding='utf-8')
        strict = set(re.findall(r"environ\.get\(\s*'([A-Z0-9_]+)',\s*'[^']+'", source)) - set(re.findall(r"environ\.get\('([A-Z0-9_]+)', '[^']*'\)(?:\.\w+\(\))* or ", source))
        blank = load(**dict.fromkeys(READ - strict - set(PROD), ''))
        names = [name for name in READ - strict if name in self.prod]
        self.assertEqual({name: blank[name] for name in names}, {name: self.prod[name] for name in names})
        self.assertGreater(len(names), 60)

    def test_tests_use_the_limits_of_the_site(self):
        ours, theirs = numbers(load(('manage.py', 'test'))), numbers(self.prod)
        # Photos are required on the site; the tests that need them say so.
        self.assertEqual({name for name in theirs if ours[name] != theirs[name]}, {'LOCAL_LISTING_MIN_PHOTOS'})

    def test_every_section_is_on_in_the_tests(self):
        ours = load(('manage.py', 'test'))
        left_off = {name for name in ours if name.endswith('_ENABLED') and ours[name] is False}
        self.assertEqual(left_off, {'GOOGLE_LOGIN_ENABLED', 'TELEGRAM_LOGIN_ENABLED', 'OIDC_ENABLED', 'SMS_VERIFY_ENABLED', 'LEGACY_CARS_API_ENABLED', 'PAYMENTS_LEGACY_CHECKOUT_ENABLED', 'ADMIN_EMAIL_CODE_ENABLED'})
        self.assertEqual([ours[name] for name in ('SECTION_PAUSES_ACTIVE', 'LIQPAY_SANDBOX', 'PHONE_VERIFICATION_REQUIRED', 'CAPTCHA_ON_LOGIN', 'OIDC_CREATE_USERS', 'PRIVATE_MEDIA_USE_X_ACCEL')], [False] * 6)
        self.assertEqual(ours['LOG_LEVEL'], 'WARNING')

    def test_protection_of_a_session(self):
        prod = self.prod
        self.assertEqual([prod['SIMPLE_JWT'][name] for name in ('ROTATE_REFRESH_TOKENS', 'BLACKLIST_AFTER_ROTATION', 'UPDATE_LAST_LOGIN')], [True] * 3)
        self.assertEqual([prod[name] for name in ('AUTH_TOKENS_IN_BODY', 'CSRF_COOKIE_HTTPONLY', 'CORS_ALLOW_ALL_ORIGINS', 'DEBUG')], [False] * 4)
        self.assertEqual([prod[name] for name in ('AUTH_COOKIE_SECURE', 'SECTION_PAUSES_ACTIVE', 'CELERY_TASK_IGNORE_RESULT', 'CORS_ALLOW_CREDENTIALS')], [True] * 4)
        self.assertIsNone(prod['AUTH_COOKIE_DOMAIN'])
        self.assertEqual(load(AUTH_COOKIE_DOMAIN='example.com')['AUTH_COOKIE_DOMAIN'], 'example.com')

    def test_a_line_is_logged_once(self):
        loggers = self.prod['LOGGING']['loggers']
        self.assertEqual([loggers[name]['propagate'] for name in ('django', 'django.request')], [False, False])
        self.assertEqual((self.prod['LOG_LEVEL'], load(LOG_LEVEL='debug')['LOG_LEVEL']), ('INFO', 'DEBUG'))


class WrongValueTests(SimpleTestCase):
    def test_below_the_lowest(self):
        """No limit goes below zero, and those that would stop the work at zero have a lowest value of their own."""
        clipped = re.findall(r"^([A-Z_]+) = max\(", PATH.read_text(encoding='utf-8'), re.MULTILINE)
        special = {
            **dict.fromkeys(('DEALER_FEED_MAX_FAILURES', 'LOCAL_LISTING_SUBMIT_BATCH', 'MESSAGES_PAGE_SIZE', 'SAVED_SEARCH_MAX_ITEMS', 'SAVED_SEARCH_MAX_PER_USER'), 1),
            'USER_REPORT_ATTENTION_THRESHOLD': 2, 'SAVED_SEARCH_MAX_FILTERS_BYTES': 2,
        }
        self.assertGreater(len(clipped), 15)
        self.assertLessEqual(set(special), set(clipped))
        for given in (-5, 0, 1, 2, 3):
            values = load(**dict.fromkeys(clipped, str(given)))
            with self.subTest(given=given):
                self.assertEqual({name: values[name] for name in clipped}, {name: max(special.get(name, 0), given) for name in clipped})

    def test_a_number_that_is_not_one(self):
        source = PATH.read_text(encoding='utf-8')
        forgiving = {*re.findall(r"_positive_int_env\('([A-Z0-9_]+)'", source), 'INTEGRATIONS_HTTP_TIMEOUT', 'LEAD_DUPLICATE_WINDOW_MINUTES'}
        prod = load()
        for wrong in ('zzz', '-1', '0'):
            values = load(**dict.fromkeys(forgiving, wrong))
            with self.subTest(wrong=wrong):
                changed = {name for name in forgiving if name in prod and values[name] != prod[name]}
                self.assertEqual(changed, set() if wrong == 'zzz' else {'LEAD_DUPLICATE_WINDOW_MINUTES'})
        self.assertEqual({name: value for name, value in load(**dict.fromkeys(forgiving, '1')).items() if name in forgiving and value != 1}, {})

    def test_photo_size(self):
        for given, size in (('', None), ('0', None), ('1', 1), ('5', 5)):
            with self.subTest(given=given):
                self.assertEqual(load(LOCAL_LISTING_PHOTO_MAX_SIZE_MB=given)['LOCAL_LISTING_PHOTO_MAX_SIZE_MB'], size)

    def test_vin_is_shown_only_when_asked_for(self):
        for given, shown in (('', False), ('false', False), ('true', True), (' TRUE ', True), ('zzz', False), ('1', False)):
            with self.subTest(given=given):
                self.assertIs(load(LISTING_SHOW_VIN=given)['LISTING_SHOW_VIN'], shown)

    def test_sign_in_through_others_needs_all_its_keys(self):
        for flag, keys in (
            ('OIDC_ENABLED', ('OIDC_CLIENT_ID', 'OIDC_CLIENT_SECRET', 'OIDC_BROWSER_URL', 'OIDC_REDIRECT_URI')),
            ('GOOGLE_LOGIN_ENABLED', ('GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET')),
            ('TELEGRAM_LOGIN_ENABLED', ('TELEGRAM_LOGIN_CLIENT_ID', 'TELEGRAM_LOGIN_CLIENT_SECRET')),
        ):
            full = dict.fromkeys(keys, 'x')
            self.assertIs(load(**{flag: 'true'}, **full)[flag], True)
            for key in keys:
                with self.subTest(flag=flag, key=key), self.assertRaisesMessage(ImproperlyConfigured, f'not set: {key}'):
                    load(**{flag: 'true'}, **{**full, key: ''})

    def test_addresses_of_the_sign_in_server(self):
        given = {'OIDC_BROWSER_URL': 'https://a.test/'}
        for name in ('OIDC_BACKEND_URL', 'OIDC_ISSUER'):
            with self.subTest(name=name):
                self.assertEqual((load(**given)[name], load(**given, **{name: 'https://b.test/'})[name]), ('https://a.test', 'https://b.test'))


class PlaceTests(SimpleTestCase):
    def test_redis_and_the_queue(self):
        redis = 'redis://r:6379/0'
        for env, waits, cache in (({}, True, 'LocMemCache'), ({'REDIS_URL': redis}, False, 'RedisCache'), ({'REDIS_URL': redis, 'CELERY_EAGER': 'true'}, True, 'RedisCache'), ({'CELERY_EAGER': 'false'}, True, 'LocMemCache')):
            values = load(**env)
            with self.subTest(env=env):
                self.assertIs(values['CELERY_TASK_ALWAYS_EAGER'], waits)
                self.assertEqual(values['CELERY_BROKER_URL'], 'memory://' if waits else redis)
                self.assertTrue(values['CACHES']['default']['BACKEND'].endswith(cache))
                self.assertIs(values.get('CELERY_TASK_EAGER_PROPAGATES', False), waits)

    def test_origins(self):
        values = load(CORS_ALLOWED_ORIGINS='https://a.test, https://b.test', CSRF_TRUSTED_ORIGINS='https://c.test')
        self.assertEqual((values['CORS_ALLOWED_ORIGINS'], values['CSRF_TRUSTED_ORIGINS']), (['https://a.test', 'https://b.test'], ['https://c.test']))
        local = load(DEBUG='true', ALLOWED_HOSTS='localhost', SITE_URL='http://localhost')
        self.assertTrue(all('localhost' in origins[0] for origins in (local['CORS_ALLOWED_ORIGINS'], local['CSRF_TRUSTED_ORIGINS'])))
        self.assertEqual(load(DOMAIN='example.com')['CSRF_TRUSTED_ORIGINS'][0], 'https://example.com')

    def test_folder_of_private_files(self):
        self.assertTrue(load()['PRIVATE_MEDIA_ROOT'].endswith('private_media'))
        self.assertEqual(load(PRIVATE_MEDIA_ROOT='/x')['PRIVATE_MEDIA_ROOT'], '/x')

    def test_documentation_of_the_api_is_for_the_administrator(self):
        for given, allowed in (('true', 'rest_framework.permissions.AllowAny'), ('false', 'users.permissions.IsAdminRole')):
            with self.subTest(given=given):
                self.assertEqual(load(API_DOCS_PUBLIC=given)['SPECTACULAR_SETTINGS']['SERVE_PERMISSIONS'], [allowed])

    def test_letters_that_would_lead_to_localhost(self):
        for env, warned in (({'SITE_URL': 'http://localhost'}, True), ({'SITE_URL': ''}, True), ({}, False), ({'SITE_URL': 'http://localhost', 'DEBUG': 'true', 'ALLOWED_HOSTS': 'localhost'}, False)):
            with self.subTest(env=env):
                if warned:
                    with self.assertLogs('core.settings', 'WARNING'):
                        load(**env)
                else:
                    with self.assertNoLogs('core.settings', 'WARNING'):
                        load(**env)

    def test_private_photos_in_a_public_bucket(self):
        bucket = {'S3_BUCKET_NAME': 'b', 'AWS_ACCESS_KEY_ID': 'x', 'AWS_SECRET_ACCESS_KEY': 'x'}
        for env, warned in ((bucket, False), ({**bucket, 'S3_CUSTOM_DOMAIN': 'm.test'}, True), ({**bucket, 'S3_CUSTOM_DOMAIN': 'm.test', 'PRIVATE_S3_BUCKET_NAME': 'p'}, False)):
            with self.subTest(env=sorted(env)):
                if warned:
                    with self.assertLogs('core.settings', 'WARNING'):
                        load(**env)
                else:
                    with self.assertNoLogs('core.settings', 'WARNING'):
                        load(**env)


def shortest_pause(schedule) -> float:
    """Seconds between two runs that stand nearest to each other within a week."""
    if not isinstance(schedule, crontab):
        return schedule.total_seconds() if isinstance(schedule, timedelta) else float(schedule)
    runs = [datetime(2026, 1, 4) + timedelta(days=day, hours=hour, minutes=minute) for day in range(8) if day % 7 in schedule.day_of_week
            for hour in sorted(schedule.hour) for minute in sorted(schedule.minute)]
    return min((later - sooner).total_seconds() for sooner, later in zip(runs, runs[1:], strict=False)) if len(runs) > 1 else 7 * 86400


class ScheduleTests(SimpleTestCase):
    def test_a_task_expires_before_its_next_run(self):
        """Otherwise after a stop of the worker several copies of one task run in a row."""
        for minutes in ('10', '3'):
            schedule = load(LOT_ALERTS_INTERVAL_MINUTES=minutes, LEAD_NOTIFY_RETRY_MINUTES=minutes)['CELERY_BEAT_SCHEDULE']
            for name, task in schedule.items():
                expires = task.get('options', {}).get('expire_seconds')
                if expires is not None:
                    with self.subTest(name=name, minutes=minutes):
                        self.assertGreater(expires, 0)
                        self.assertLessEqual(expires, shortest_pause(task['schedule']))

    def test_pauses_that_are_set_in_minutes(self):
        """A pause in seconds, not in minutes, would start the task sixty times more often."""
        runs = {name: task['schedule'] for name, task in load(LOT_ALERTS_INTERVAL_MINUTES='7', LEAD_NOTIFY_RETRY_MINUTES='11')['CELERY_BEAT_SCHEDULE'].items()}
        self.assertEqual(sorted(value for value in runs.values() if isinstance(value, float) and value in (420.0, 660.0)), [420.0, 420.0, 660.0])

    def test_a_hard_limit_leaves_time_to_finish(self):
        prod = load()
        self.assertGreater(prod['CELERY_TASK_TIME_LIMIT'], prod['CELERY_TASK_SOFT_TIME_LIMIT'])
