"""Probe for tests/test_parallel_guard.py (task 9.47). The name does not start with test, so a regular run
does not collect it.

Run as a separate process: `manage.py test tests.probe_parallel_guard --parallel 2`. Two classes are needed so
that
Django really spreads the tests across workers. Each test proves that it runs in a worker and that the
connection
to an external host is blocked by the safeguard.
"""
import multiprocessing
import socket

from django.test import SimpleTestCase

from core.test_runner import ExternalNetworkBlocked


class _Probe:
    def test_runs_in_worker_and_blocks_external_connection(self):
        self.assertIsNotNone(multiprocessing.parent_process(), 'the test is not running in a --parallel worker')
        with self.assertRaises(ExternalNetworkBlocked):
            socket.create_connection(('example.com', 80), timeout=1)
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(s.close)
        with self.assertRaises(ExternalNetworkBlocked):
            s.connect(('93.184.216.34', 80))


class ProbeA(_Probe, SimpleTestCase):
    pass


class ProbeB(_Probe, SimpleTestCase):
    pass
