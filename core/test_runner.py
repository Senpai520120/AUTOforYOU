"""Test runner with a network fuse (task 0.2).

During tests outgoing connections are forbidden, except localhost and the DB host
from DATABASES['default']['HOST']. A test that accidentally went to an external API
fails with a clear error instead of a silent paid request.
"""
import socket
import sys

from django.conf import settings
from django.test.runner import DiscoverRunner, ParallelTestSuite

_LOCAL_HOSTS = frozenset({'localhost', '127.0.0.1', '::1', '0.0.0.0'})


class ExternalNetworkBlocked(RuntimeError):
    """A test tried to open a connection to an external host."""


def _allowed_hosts():
    allowed = set(_LOCAL_HOSTS)
    db_host = (settings.DATABASES.get('default', {}).get('HOST') or '').strip()
    if db_host:
        allowed.add(db_host)
    return allowed


def _check_address(address):
    # AF_UNIX and other non-tuple addresses are local - we skip them.
    if not isinstance(address, tuple) or len(address) < 2:
        return
    host, port = address[0], address[1]
    if isinstance(host, bytes):
        host = host.decode('ascii', 'ignore')
    if host in _allowed_hosts():
        return
    raise ExternalNetworkBlocked(
        f'External network request in a test: {host}:{port}. Mock the provider'
    )


_ORIGINALS: dict = {}


def install_network_guard() -> None:
    """Installs the fuse on socket. Idempotent: a repeated call changes nothing.

    Called both in the main process (setup_test_environment) and in each `--parallel` worker
    (ParallelTestSuite.process_setup). With fork the worker inherits the parent's patch; with spawn/forkserver
    (Windows, macOS) the worker starts clean - without an explicit install there it would have no fuse.
    """
    if _ORIGINALS:
        return
    _ORIGINALS.update(
        connect=socket.socket.connect, connect_ex=socket.socket.connect_ex, sendto=socket.socket.sendto,
        create_connection=socket.create_connection,
    )
    orig_connect, orig_connect_ex = _ORIGINALS['connect'], _ORIGINALS['connect_ex']
    orig_sendto, orig_create = _ORIGINALS['sendto'], _ORIGINALS['create_connection']

    def guarded_connect(sock, address):
        _check_address(address)
        return orig_connect(sock, address)

    def guarded_create_connection(address, *args, **kw):
        _check_address(address)
        return orig_create(address, *args, **kw)

    def guarded_connect_ex(sock, address):
        _check_address(address)
        return orig_connect_ex(sock, address)

    def guarded_sendto(sock, data, *args):
        # sendto(data, address) or sendto(data, flags, address): the address is the last argument.
        if args:
            _check_address(args[-1])
        return orig_sendto(sock, data, *args)

    socket.socket.connect = guarded_connect
    socket.socket.connect_ex = guarded_connect_ex
    socket.socket.sendto = guarded_sendto
    socket.create_connection = guarded_create_connection


def remove_network_guard() -> None:
    if not _ORIGINALS:
        return
    socket.socket.connect = _ORIGINALS['connect']
    socket.socket.connect_ex = _ORIGINALS['connect_ex']
    socket.socket.sendto = _ORIGINALS['sendto']
    socket.create_connection = _ORIGINALS['create_connection']
    _ORIGINALS.clear()


def _guard_process_setup(*args):
    """Hook of a `--parallel` worker (Django calls it in spawn/forkserver before django.setup()). Module-level,
picklable."""
    install_network_guard()


class GuardedParallelTestSuite(ParallelTestSuite):
    """Parallel suite: a network fuse is installed in each worker (task 9.47)."""
    process_setup = _guard_process_setup


def _update_event_type_getter():
    from aiogram.types import Update

    return Update.event_type.fget


def clear_aiogram_update_cache():
    """Reset the Update.event_type cache (23-D4). In aiogram >= 3.34 there is no cache - no-op."""
    clear = getattr(_update_event_type_getter(), 'cache_clear', None)
    if clear is not None:
        clear()


def aiogram_update_cache_size():
    """Size of the Update.event_type cache; 0 if the aiogram version does not cache it."""
    info = getattr(_update_event_type_getter(), 'cache_info', None)
    return info().currsize if info is not None else 0


class IsolatedDiscoverRunner(DiscoverRunner):
    parallel_test_suite = GuardedParallelTestSuite

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        install_network_guard()

    def teardown_test_environment(self, **kwargs):
        remove_network_guard()
        # aiogram trap (23-D4): the cache of Update.event_type after a run
        # leads to segfault 139 in CI. We clear it for all tests.
        if 'aiogram.types' in sys.modules:
            clear_aiogram_update_cache()
        super().teardown_test_environment(**kwargs)
