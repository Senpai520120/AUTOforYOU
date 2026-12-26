"""Download from an address the site does not control: photos of lots, open data, files of dealers.

What is allowed to be asked is the caller's rule; here is what holds for everybody: https on port 443, a public
address of the host, every redirect checked again, limits of size and time, no cookies and no proxy or credentials
from the environment. The address is checked twice: before the request and by the connection itself, which goes to
the very IP that was checked, so a DNS answer changed in between (DNS rebinding) leads nowhere.
"""
import io
import ipaddress
import socket
import time
from contextlib import contextmanager
from contextvars import ContextVar
from http.cookiejar import CookieJar, DefaultCookiePolicy
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

MAX_REDIRECTS = 3
TIMEOUT_SECONDS = 15.0
# The whole download (connecting, TLS, headers, redirects, body): a server that sends a byte at a time does not hold
# the worker. Only a DNS lookup has the time limit of the system.
TOTAL_DEADLINE_SECONDS = 30.0
HTTPS_PORT = 443

# Reasons of a refusal, for callers that must not show the text (it names hosts and addresses).
HOST, ADDRESS, SIZE, TIME, REDIRECTS, ENCODING = 'host', 'address', 'size', 'time', 'redirects', 'encoding'


# The deadline of the download going on: the connection pool of a client has no other way to learn it.
_deadline: ContextVar[float | None] = ContextVar('download_deadline', default=None)


class DownloadRejected(Exception):
    """Not downloaded because of the safety rules. ``code`` is one of the reasons above."""

    def __init__(self, text: str, code: str):
        super().__init__(text)
        self.code = code


def host_allowed(url, allowed_hosts) -> bool:
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname:
        return False
    host = parts.hostname.lower().rstrip('.')
    for entry in allowed_hosts:
        if entry.startswith('*.'):
            if host.endswith(entry[1:]):
                return True
        elif host == entry:
            return True
    return False


def _resolve(host, port):
    """IP addresses of the host (a function of its own: tests replace DNS)."""
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def _is_public(raw: str) -> bool:
    ip = ipaddress.ip_address(raw.split('%', 1)[0])
    if getattr(ip, 'ipv4_mapped', None):
        ip = ip.ipv4_mapped
    return ip.is_global and not (
        getattr(ip, 'is_site_local', False)  # fec0::/10, old internal IPv6: Python calls it global
        or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified)


def public_addresses(host, port=HTTPS_PORT) -> list[str]:
    """Addresses of the host; refused when any of them belongs to an internal network."""
    try:
        addresses = _resolve(host, port)
    except (OSError, UnicodeError):
        addresses = []
    if not addresses:
        raise DownloadRejected(f'хост {host} не резолвиться', ADDRESS)
    for address in addresses:
        if not _is_public(address):
            raise DownloadRejected(f'хост {host} веде на внутрішню адресу {address}', ADDRESS)
    return addresses


def _time_left(timeout: float | None) -> float | None:
    """``timeout`` cut to what is left of the whole download."""
    deadline = _deadline.get()
    if deadline is None:
        return timeout
    left = deadline - time.monotonic()
    if left <= 0:
        raise DownloadRejected('перевищено час завантаження', TIME)
    return left if timeout is None else min(timeout, left)


class _TimedStream(httpcore.NetworkStream):
    """httpx limits every read on its own, so a drip of bytes never ends; here each one gets only the time left."""

    def __init__(self, stream):
        self._stream = stream

    def read(self, max_bytes, timeout=None):
        return self._stream.read(max_bytes, _time_left(timeout))

    def write(self, buffer, timeout=None):
        self._stream.write(buffer, _time_left(timeout))

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        return _TimedStream(self._stream.start_tls(ssl_context, server_hostname, _time_left(timeout)))

    def close(self):
        self._stream.close()

    def get_extra_info(self, info):
        return self._stream.get_extra_info(info)


class _PublicOnlyBackend(httpcore.SyncBackend):
    """Opens the connection to an address checked right here. TLS still verifies the name of the host."""

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if port != HTTPS_PORT:
            raise DownloadRejected(f'порт {port} заборонено', HOST)
        error = None
        for address in public_addresses(host, port):
            try:
                return _TimedStream(
                    super().connect_tcp(address, port, _time_left(timeout), local_address, socket_options))
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                error = exc
        raise error


class _PublicOnlyTransport(httpx.HTTPTransport):
    def __init__(self):
        super().__init__()
        # httpx has no option for the network backend of its pool, httpcore does
        self._pool = httpcore.ConnectionPool(
            ssl_context=httpx.create_ssl_context(), network_backend=_PublicOnlyBackend())


def make_client() -> httpx.Client:
    """The only client to download with: redirects are followed by ``open_checked``, not by httpx."""
    return httpx.Client(
        transport=_PublicOnlyTransport(), follow_redirects=False, timeout=TIMEOUT_SECONDS, trust_env=False,
        cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[])),
        # a compressed answer could unpack into far more than the size limit
        headers={'Accept-Encoding': 'identity'},
    )


@contextmanager
def open_checked(client, url, url_allowed, *, deadline, headers=None):
    """GET ``url``; the answer is given with its body not read yet. ``url_allowed`` judges it and every redirect."""
    token = _deadline.set(deadline)
    try:
        with _followed(client, url, url_allowed, headers) as response:
            yield response
    finally:
        _deadline.reset(token)


@contextmanager
def _followed(client, url, url_allowed, headers):
    for _ in range(MAX_REDIRECTS + 1):
        _time_left(None)
        if not url_allowed(url):
            raise DownloadRejected(f'{urlsplit(url).hostname or "?"}: не https або хост не дозволено', HOST)
        parts = urlsplit(url)
        public_addresses(parts.hostname, parts.port or HTTPS_PORT)
        with client.stream('GET', url, headers=headers) as response:
            if response.has_redirect_location:
                url = urljoin(url, response.headers['location'])
                continue
            if response.headers.get('content-encoding', 'identity').strip().lower() not in ('', 'identity'):
                raise DownloadRejected('стиснена відповідь', ENCODING)
            yield response
            return
    raise DownloadRejected(f'більше {MAX_REDIRECTS} редиректів', REDIRECTS)


def body_chunks(response, *, max_bytes, deadline):
    """The body in parts; refused as soon as it is over the limit of size or time."""
    declared = response.headers.get('content-length')
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise DownloadRejected('файл більший за ліміт', SIZE)
    size = 0
    for chunk in response.iter_bytes():
        size += len(chunk)
        if size > max_bytes:
            raise DownloadRejected('файл більший за ліміт', SIZE)
        if time.monotonic() > deadline:
            raise DownloadRejected('перевищено час завантаження', TIME)
        yield chunk


def download_limited(client, url, allowed_hosts, max_bytes, deadline_seconds=TOTAL_DEADLINE_SECONDS) -> bytes:
    """The whole body of ``url`` from one of ``allowed_hosts``."""
    deadline = time.monotonic() + deadline_seconds
    with open_checked(client, url, lambda link: host_allowed(link, allowed_hosts), deadline=deadline) as response:
        response.raise_for_status()
        buffer = io.BytesIO()
        for chunk in body_chunks(response, max_bytes=max_bytes, deadline=deadline):
            buffer.write(chunk)
        return buffer.getvalue()
