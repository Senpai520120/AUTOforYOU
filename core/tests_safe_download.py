"""core/safe_download.py: where a download may connect to. DNS and sockets are replaced, nothing leaves the process."""
import ssl
import time
from unittest import mock

import httpcore
import httpx
from django.test import SimpleTestCase

from core import safe_download
from core.safe_download import DownloadRejected, body_chunks, make_client, open_checked

PUBLIC = '93.184.216.34'
URL = 'https://files.dealer.test/cars.csv'


class Answers:
    """A server under httpx.MockTransport; remembers what it was asked."""

    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []

    def __call__(self, request):
        self.requests.append(request)
        return self.responses.pop(0)

    def client(self):
        client = make_client()
        client._transport = httpx.MockTransport(self)
        return client


def fetch(answers, url=URL, allowed=lambda url: True):
    deadline = time.monotonic() + 30
    with answers.client() as client, open_checked(client, url, allowed, deadline=deadline) as response:
        return b''.join(body_chunks(response, max_bytes=100, deadline=deadline))


class ConnectionTests(SimpleTestCase):
    """The real transport of make_client() down to the moment a socket would be opened."""

    def connect(self, resolved, url=URL):
        opened = mock.Mock(side_effect=httpcore.ConnectError('stop here'))
        with mock.patch.object(safe_download, '_resolve', side_effect=resolved), \
                mock.patch.object(httpcore.SyncBackend, 'connect_tcp', opened), make_client() as client:
            try:
                client.get(url)
            except (DownloadRejected, httpx.ConnectError) as error:
                return error, [call.args[0] for call in opened.call_args_list]
        raise AssertionError('no request may succeed here')

    def test_dns_changed_after_the_first_check_leads_nowhere(self):
        with mock.patch.object(safe_download, '_resolve', return_value=[PUBLIC]):
            self.assertEqual(safe_download.public_addresses('files.dealer.test'), [PUBLIC])
        error, opened = self.connect([['127.0.0.1']])
        self.assertIsInstance(error, DownloadRejected)
        self.assertEqual(opened, [])

    def test_the_connection_goes_to_the_checked_address_and_not_to_the_name(self):
        error, opened = self.connect([[PUBLIC, '1.1.1.1']])
        self.assertIsInstance(error, httpx.ConnectError)
        self.assertEqual(opened, [PUBLIC, '1.1.1.1'])

    def test_another_port_is_refused(self):
        error, opened = self.connect([[PUBLIC]], url='https://files.dealer.test:8443/cars.csv')
        self.assertIsInstance(error, DownloadRejected)
        self.assertEqual(opened, [])


class Clock:
    """Stands for the ``time`` module: moves only when the network makes the download wait."""

    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now


class FakeStream(httpcore.NetworkStream):
    """A connection that gives one byte of ``answer`` in every ``pause`` seconds, or a timeout."""

    def __init__(self, clock, answer=b'', pause=0.0):
        self.clock, self.answer, self.pause, self.tls = clock, answer, pause, None

    def _wait(self, timeout, error):
        if timeout is not None and self.pause > timeout:
            self.clock.now += timeout
            raise error('slow')
        self.clock.now += self.pause

    def read(self, max_bytes, timeout=None):
        self._wait(timeout, httpcore.ReadTimeout)
        byte, self.answer = self.answer[:1], self.answer[1:]
        return byte

    def write(self, buffer, timeout=None):
        pass

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        self._wait(timeout, httpcore.ConnectTimeout)
        self.tls = (ssl_context, server_hostname)
        return self

    def close(self):
        pass

    def get_extra_info(self, info):
        return None


class DeadlineTests(SimpleTestCase):
    """The real transport over a fake connection: the whole download takes 30 seconds at most."""

    def setUp(self):
        self.clock = Clock()
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(safe_download, 'time', self.clock).start()
        self.resolve = mock.patch.object(safe_download, '_resolve', return_value=[PUBLIC]).start()
        self.connect = mock.patch.object(httpcore.SyncBackend, 'connect_tcp').start()

    def download(self, stream=None):
        if stream:
            self.connect.return_value = stream
        started = self.clock.now
        try:
            with make_client() as client:
                return safe_download.download_limited(client, URL, ['files.dealer.test'], 10_000, 30)
        finally:
            self.spent = self.clock.now - started

    def assert_cut_off(self, stream=None):
        with self.assertRaises((DownloadRejected, httpx.TimeoutException)):
            self.download(stream)
        self.assertEqual(self.spent, 30)

    def test_tls_checks_the_name_of_the_host_and_not_the_address(self):
        stream = FakeStream(self.clock, b'HTTP/1.1 200 OK\r\ncontent-length: 2\r\n\r\nok')
        self.assertEqual(self.download(stream), b'ok')
        self.assertEqual(self.connect.call_args.args[0], PUBLIC)
        context, name = stream.tls
        self.assertEqual(name, 'files.dealer.test')
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_dripping_headers(self):
        self.assert_cut_off(FakeStream(self.clock, b'HTTP/1.1 200 OK\r\n' + b'x' * 1000, pause=4))

    def test_dripping_body(self):
        answer = b'HTTP/1.1 200 OK\r\ncontent-length: 900\r\n\r\n'
        self.assert_cut_off(FakeStream(self.clock, answer + b'x' * 900, pause=0.6))

    def test_several_dead_addresses(self):
        def dead(address, port, timeout, *args):
            self.clock.now += timeout
            raise httpcore.ConnectTimeout('dead')

        self.resolve.return_value = [PUBLIC, '1.1.1.1', '8.8.8.8', '9.9.9.9']
        self.connect.side_effect = dead
        self.assert_cut_off()
        self.assertEqual(self.connect.call_count, 2)  # 15 seconds each

    def test_slow_tls_after_a_slow_connection(self):
        stream = FakeStream(self.clock, pause=100)

        def slow(address, port, timeout, *args):
            self.clock.now += 14
            if address == PUBLIC:
                raise httpcore.ConnectError('refused')
            return stream

        self.resolve.return_value = [PUBLIC, '1.1.1.1']
        self.connect.side_effect = slow
        self.assert_cut_off()  # 14 + 14 and the 2 that are left

    def test_the_deadline_ends_with_the_download(self):
        self.assert_cut_off(FakeStream(self.clock, b'x' * 1000, pause=4))
        self.assertEqual(safe_download._time_left(15), 15)


class RulesTests(SimpleTestCase):
    def setUp(self):
        self.resolve = mock.patch.object(safe_download, '_resolve', return_value=[PUBLIC]).start()
        self.addCleanup(mock.patch.stopall)

    def test_internal_addresses_also_inside_ipv6_are_refused(self):
        for address in ('10.0.0.5', '169.254.169.254', '::1', 'fd00::1', 'fec0::1', '::ffff:10.0.0.5', '64:ff9b::a00:5',
                        '2002:a00:5::1'):
            with self.subTest(address=address):
                self.resolve.return_value = [PUBLIC, address]
                answers = Answers(httpx.Response(200, content=b'x'))
                with self.assertRaises(DownloadRejected) as caught:
                    fetch(answers)
                self.assertEqual(caught.exception.code, safe_download.ADDRESS)
                self.assertEqual(answers.requests, [])

    def test_every_redirect_is_judged_again(self):
        answers = Answers(httpx.Response(302, headers={'location': 'https://other.test/x'}))
        with self.assertRaises(DownloadRejected) as caught:
            fetch(answers, allowed=lambda url: 'other.test' not in url)
        self.assertEqual(caught.exception.code, safe_download.HOST)
        self.assertEqual(len(answers.requests), 1)

    def test_redirect_to_an_internal_address_is_not_followed(self):
        self.resolve.side_effect = lambda host, port: ['10.0.0.5'] if host == 'inside.test' else [PUBLIC]
        answers = Answers(httpx.Response(302, headers={'location': 'https://inside.test/x'}))
        with self.assertRaises(DownloadRejected) as caught:
            fetch(answers)
        self.assertEqual(caught.exception.code, safe_download.ADDRESS)
        self.assertEqual(len(answers.requests), 1)

    def test_cookies_are_neither_kept_nor_sent(self):
        answers = Answers(
            httpx.Response(302, headers={'location': '/2', 'set-cookie': 'sid=1'}), httpx.Response(200, content=b'ok'))
        self.assertEqual(fetch(answers), b'ok')
        self.assertNotIn('cookie', answers.requests[1].headers)

    def test_compressed_answer_is_refused(self):
        answers = Answers(httpx.Response(200, headers={'content-encoding': 'gzip'}, stream=httpx.ByteStream(b'x')))
        with self.assertRaises(DownloadRejected) as caught:
            fetch(answers)
        self.assertEqual(caught.exception.code, safe_download.ENCODING)
        self.assertEqual(answers.requests[0].headers['accept-encoding'], 'identity')

    def test_body_over_the_limit_without_a_declared_length_is_refused(self):
        with self.assertRaises(DownloadRejected) as caught:
            fetch(Answers(httpx.Response(200, stream=httpx.ByteStream(b'x' * 101))))
        self.assertEqual(caught.exception.code, safe_download.SIZE)
