"""Shared rules that the mutation run found untested: phones by country, addresses, masks, error reports, uploads."""
import io
import os
import tempfile
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from PIL import Image
from PIL.JpegImagePlugin import JpegImageFile

from core import monitoring, safe_download, watchdog
from core.analytics import mask
from core.attribution import _clean_page, _clean_referrer
from core.phones import normalize_phone
from core.safe_download import make_client
from core.secret_key import check_debug_hosts
from core.throttles import PageDataThrottle
from core.uploads import ImageUploadError, private_media_storage, sanitize_image

# Code, the shortest and the longest number, may it begin with zero. Written out by hand: comparing the table of the
# code with itself would prove nothing.
PHONE_RULES = (
    ('380', 9, 9, False), ('48', 9, 9, True), ('49', 7, 11, False), ('420', 9, 9, True), ('421', 9, 9, False),
    ('373', 8, 8, False), ('40', 9, 9, False), ('370', 8, 8, False), ('371', 8, 8, True), ('372', 7, 8, True),
    ('36', 8, 9, False), ('359', 8, 9, False), ('43', 7, 13, False), ('39', 8, 11, True), ('34', 9, 9, True),
    ('351', 9, 9, True), ('33', 9, 9, False), ('31', 9, 9, False), ('44', 9, 10, False), ('995', 9, 9, False),
    ('90', 10, 10, False), ('972', 8, 9, False), ('1', 10, 10, True),
)


class PhoneCountriesTests(SimpleTestCase):
    def accepted(self, phone):
        try:
            return normalize_phone(phone) == phone
        except ValidationError:
            return False

    def test_length_and_leading_zero(self):
        for code, low, high, zero in PHONE_RULES:
            with self.subTest(code=code):
                self.assertEqual(
                    [self.accepted(f'+{code}{"6" * size}') for size in (low - 1, low, high, high + 1)],
                    [False, True, True, False])
                self.assertIs(self.accepted(f'+{code}0{"6" * (low - 1)}'), zero)


class AddressTests(SimpleTestCase):
    def test_referrer_keeps_only_the_site(self):
        for value, expected in (
            ('https://user:pass@site.test:8443/a?b=1', 'https://site.test:8443'), ('http://site.test/', 'http://site.test'),
            ('ftp://site.test/', ''), ('https:///path', ''), ('https://site.test:port/', ''), ('https://[broken', ''),
        ):
            with self.subTest(value=value):
                self.assertEqual(_clean_referrer(value), expected)

    def test_page_keeps_only_the_path(self):
        for value, expected in (
            ('/a?b=1', '/a'), ('https://site.test/a', '/a'), ('https://site.test', '/'), ('https:/a', ''), ('ftp://x/a', ''),
            ('//evil.test/a', ''), ('/a\\b', ''), ('a', ''), ('https://site.test//evil', ''), ('https://[broken', ''),
            ('/unsubscribe/secret-token', '/unsubscribe'),
        ):
            with self.subTest(value=value):
                self.assertEqual(_clean_page(value), expected)

    def test_mask_never_shows_a_short_value(self):
        self.assertEqual([mask(v) for v in ('', 'abc', 'abcdef', 'abcdefg')], ['…', '…', '…', 'abcd…fg'])

    def test_debug_is_refused_for_an_address_of_the_site(self):
        def check(debug=True, **env):
            check_debug_hosts(env, debug=debug, allowed_hosts=['localhost'])
        for env in ({'SITE_URL': 'https://site.test'}, {'CSRF_TRUSTED_ORIGINS': 'http://localhost, site.test'}):
            with self.subTest(env=env), self.assertRaises(ImproperlyConfigured):
                check(**env)
            check(debug=False, **env)
            check(ALLOW_DEBUG_ON_PUBLIC_HOST='true', **env)
        check(SITE_URL='http://localhost:3000')


class ErrorReportTests(SimpleTestCase):
    """Nothing personal leaves for the error tracker, whatever part of a report it is in."""

    def test_every_part_of_a_report_is_cleaned(self):
        secret = 'buyer@mail.test'
        event = monitoring.before_send({
            'request': {'url': f'https://site.test/a?email={secret}', 'headers': {'X-Note': secret}, 'data': secret},
            'message': secret,
            'logentry': {'message': secret, 'formatted': secret, 'params': [secret, (secret,), {'a': secret}]},
            'extra': {'list': [secret], 'request': secret}, 'user': {'id': 7, 'email': secret},
            'spans': [{'description': f'GET https://api.test/bot123/x?{secret}',
                       'data': {'url': f'https://api.test/bot123/x?{secret}'}}],
            'breadcrumbs': {'values': [{'message': secret, 'data': {'url': f'https://api.test/bot123/x?{secret}'}}]},
        })
        self.assertNotIn(secret, str(event))
        self.assertNotIn('bot123', str(event))
        self.assertEqual(event['request']['url'], 'https://site.test/a')
        self.assertEqual(event['user'], {'id': 7})
        self.assertEqual(len(event['logentry']['params']), 3)


class PageDataThrottleTests(SimpleTestCase):
    """Only the site's own server is free of the limit; a visitor is counted, signed in or not."""

    def test_who_is_counted(self):
        for signed_in, own_server, counted in ((False, True, False), (False, False, True), (True, True, True)):
            request = SimpleNamespace(user=SimpleNamespace(is_authenticated=signed_in))
            with self.subTest(signed_in=signed_in, own_server=own_server), \
                    patch('core.throttles.is_internal_ssr_request', return_value=own_server), \
                    patch('core.throttles.SimpleRateThrottle.allow_request', return_value='counted') as limit:
                self.assertEqual(PageDataThrottle().allow_request(request, None), 'counted' if counted else True)
                self.assertEqual(limit.call_count, int(counted))


def picture(fmt='PNG', size=(4, 3), mode='RGB', **kw):
    out = io.BytesIO()
    Image.new(mode, size, 1).save(out, format=fmt, **kw)
    return SimpleUploadedFile('p', out.getvalue())


class UploadLimitTests(SimpleTestCase):
    @override_settings(UPLOAD_IMAGE_MAX_PIXELS=12)
    def test_the_limit_of_pixels_itself_is_allowed(self):
        self.assertTrue(sanitize_image(picture()).name.endswith('.png'))
        with self.assertRaisesMessage(ImageUploadError, 'піксел'):
            sanitize_image(picture(size=(13, 1)))

    def test_animation_of_two_frames_is_refused(self):
        frames = [Image.new('RGB', (4, 4), color) for color in ('red', 'blue')]
        with self.assertRaisesMessage(ImageUploadError, 'Анімовані'):
            sanitize_image(picture('WEBP', size=(4, 4), save_all=True, append_images=frames))

    def test_modes_and_size(self):
        def result(**kw):
            options = {k: kw.pop(k) for k in ('max_side',) if k in kw}
            return Image.open(io.BytesIO(sanitize_image(picture(**kw), **options).read()))
        self.assertEqual(result(fmt='JPEG', mode='L').mode, 'L')
        self.assertEqual(result(fmt='PNG', mode='L').mode, 'L')
        self.assertEqual(result(fmt='PNG', mode='RGBA').mode, 'RGBA')
        self.assertEqual(result(size=(40, 20), max_side=10).size, (10, 5))
        self.assertEqual(result(size=(10, 5), max_side=10).size, (10, 5))


class WatchdogEdgeTests(SimpleTestCase):
    @override_settings(WATCHDOG_BEAT_MAX_AGE_MINUTES=10, WATCHDOG_MAX_DELAY_SECONDS=60)
    def test_age_of_the_schedule_and_of_the_queue(self):
        with patch('core.watchdog.time.time', return_value=10_000), patch('core.watchdog.cache.get') as seen:
            for mark, fresh in ((9_400, True), (9_399, False), (None, False)):
                seen.return_value = mark
                with self.subTest(mark=mark):
                    self.assertIs(watchdog.beat_is_fresh(), fresh)
            self.assertIsNone(watchdog.check_delay(9_940))
            self.assertEqual(watchdog.check_delay(9_939).code, 'delayed')

    @override_settings(WATCHDOG_BACKUP_MAX_AGE_HOURS=26)
    def test_age_of_the_backup(self):
        with tempfile.NamedTemporaryFile() as mark, override_settings(BACKUP_STATUS_FILE=mark.name), \
                patch('core.watchdog.cache.delete'), patch('core.watchdog.time.time', return_value=1_000_000):
            os.utime(mark.name, (1_000_000 - 26 * 3600,) * 2)
            self.assertIsNone(watchdog.check_backup())
            os.utime(mark.name, (1_000_000 - 26 * 3600 - 1,) * 2)
            self.assertEqual(watchdog.check_backup().code, 'stale')


class DownloadEdgeTests(SimpleTestCase):
    def test_which_addresses_are_public(self):
        for address in ('93.184.216.34', '2606:4700::1111', '::ffff:93.184.216.34'):
            with self.subTest(address=address):
                self.assertTrue(safe_download._is_public(address))
        for address in (
            '127.0.0.1', '10.0.0.1', '169.254.169.254', '100.64.0.1', '0.0.0.0', '224.0.0.1', '240.0.0.1', '::1', '::', 'fe80::1%eth0',
            'fec0::1', 'fc00::1', 'ff02::1', 'ff0e::1', '::ffff:127.0.0.1',
        ):
            with self.subTest(address=address):
                self.assertFalse(safe_download._is_public(address))

    def body(self, *chunks, declared=None, now=10):
        response = SimpleNamespace(headers={'content-length': declared} if declared else {}, iter_bytes=lambda: iter(chunks))
        with patch('core.safe_download.time.monotonic', return_value=now):
            return b''.join(safe_download.body_chunks(response, max_bytes=4, deadline=10))

    def test_size_and_time_of_the_body(self):
        self.assertEqual(self.body(b'ab', b'cd', declared='4'), b'abcd')
        for chunks, options in (((b'ab', b'cde'), {}), ((b'a',), {'declared': '5'}), ((b'a',), {'now': 10.1})):
            with self.subTest(options=options), self.assertRaises(safe_download.DownloadRejected):
                self.body(*chunks, **options)
        self.assertEqual(self.body(b'a', declared='x'), b'a')


def _upload(img, fmt='PNG'):
    buf = BytesIO()
    img.save(buf, format=fmt)
    return SimpleUploadedFile(f'p.{fmt.lower()}', buf.getvalue())


def _stripes(size, horizontal):
    """Red, green and blue thirds: the middle square of it is green only."""
    width, height = size
    img = Image.new('RGB', size)
    for index, colour in enumerate(('red', 'lime', 'blue')):
        box = ((index * width // 3, 0, (index + 1) * width // 3, height) if horizontal
               else (0, index * height // 3, width, (index + 1) * height // 3))
        img.paste(colour, box)
    return img


class UploadGeometryTests(SimpleTestCase):
    def test_the_square_is_cut_from_the_middle(self):
        for size, horizontal in (((300, 100), True), ((100, 300), False)):
            with self.subTest(size=size):
                result = sanitize_image(_upload(_stripes(size, horizontal)), square=True)
                with Image.open(result) as square:
                    self.assertEqual((square.size, square.getcolors()), ((100, 100), [(10000, (0, 255, 0))]))

    def test_a_picture_of_exactly_the_smallest_side_is_accepted(self):
        result = sanitize_image(_upload(Image.new('RGB', (64, 80))), min_side=64)
        with Image.open(result) as img:
            self.assertEqual(img.size, (64, 80))

    def test_a_large_jpeg_is_decoded_already_reduced(self):
        with patch.object(JpegImageFile, 'draft', autospec=True, side_effect=JpegImageFile.draft) as draft:
            sanitize_image(_upload(Image.new('RGB', (800, 600)), 'JPEG'), max_side=100)
        self.assertEqual(draft.call_args_list[0].args[1:], (None, (100, 100)))


class OutboundSafetyTests(SimpleTestCase):
    def test_the_download_client_ignores_proxy_and_netrc_settings_of_the_machine(self):
        with make_client() as client:
            self.assertIs(client.trust_env, False)

    @override_settings(USE_S3=True)
    def test_private_files_in_the_bucket_are_never_overwritten(self):
        self.assertIs(private_media_storage().file_overwrite, False)
