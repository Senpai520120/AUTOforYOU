"""Runs the tests listed in the file AFY_TESTS and writes the failed ones to AFY_OUT."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from django.core import management

from core.test_runner import IsolatedDiscoverRunner


class Result(unittest.TextTestResult):
    bad = []

    def addError(self, test, err):
        self.bad.append(test.id())
        super().addError(test, err)

    def addFailure(self, test, err):
        self.bad.append(test.id())
        super().addFailure(test, err)

    def addSubTest(self, test, subtest, err):
        if err:
            self.bad.append(test.id())
        super().addSubTest(test, subtest, err)


class Runner(IsolatedDiscoverRunner):
    def get_resultclass(self):
        return Result

    def build_suite(self, test_labels=None, **kwargs):
        return super().build_suite(json.loads(Path(os.environ['AFY_TESTS']).read_text()), **kwargs)

    def setup_databases(self, **kwargs):
        if os.environ.get('AFY_MIGRATE'):
            return super().setup_databases(**kwargs)
        # The ready database already has every migration.
        real = management.call_command

        def without_migrate(name, *args, **options):
            return None if name == 'migrate' else real(name, *args, **options)

        with mock.patch.object(management, 'call_command', without_migrate):
            return super().setup_databases(**kwargs)

    def run_suite(self, suite, **kwargs):
        result = super().run_suite(suite, **kwargs)
        Path(os.environ['AFY_OUT']).write_text(json.dumps({'bad': Result.bad}))
        return result
