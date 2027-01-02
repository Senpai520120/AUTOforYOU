"""Django test runner of the plan: tells coverage.py which test runs each line, and records seconds and failures.

Everything else is the library's: `--parallel`, `addDuration`, coverage's data files.
"""
import importlib
import json
import os
import unittest
from pathlib import Path

import coverage
from django.test import SimpleTestCase
from django.test.runner import RemoteTestResult, RemoteTestRunner

from core.test_runner import GuardedParallelTestSuite, IsolatedDiscoverRunner

CLASS_PREFIX = 'class:'


def switch(context):
    current = coverage.Coverage.current()
    if current:
        current.switch_context(context)


def preload():
    """A module first imported inside a test would credit its constants and fields to that one test only."""
    for name in json.loads(Path(os.environ['AFY_MODULES']).read_text()):
        try:
            importlib.import_module(name)
        except ImportError as error:
            # A module of another platform (gunicorn needs fcntl): the tests that need it will import it.
            print('Not preloaded:', name, error)


_set_up_class = SimpleTestCase.setUpClass.__func__


def _set_up_class_in_context(cls):
    # setUpTestData runs outside any test: its lines belong to every test of the class.
    switch(f'{CLASS_PREFIX}{cls.__module__}.{cls.__qualname__}')
    _set_up_class(cls)


SimpleTestCase.setUpClass = classmethod(_set_up_class_in_context)


class WorkerResult(RemoteTestResult):
    def startTest(self, test):
        switch(test.id())
        super().startTest(test)

    def stopTest(self, test):
        super().stopTest(test)
        switch('')


class WorkerRunner(RemoteTestRunner):
    resultclass = WorkerResult

    def run(self, test):
        preload()
        return super().run(test)


class Suite(GuardedParallelTestSuite):
    runner_class = WorkerRunner


class Result(unittest.TextTestResult):
    seen, bad, times = set(), set(), {}

    def startTest(self, test):
        # With --parallel the parent only replays events: switching here changes nothing in the workers.
        switch(test.id())
        self.seen.add(test.id())
        super().startTest(test)

    def stopTest(self, test):
        super().stopTest(test)
        switch('')

    def addDuration(self, test, elapsed):
        self.times[test.id()] = round(elapsed, 4)
        super().addDuration(test, elapsed)

    def addError(self, test, err):
        self.bad.add(test.id())
        super().addError(test, err)

    def addFailure(self, test, err):
        self.bad.add(test.id())
        super().addFailure(test, err)

    def addSubTest(self, test, subtest, err):
        if err:
            self.bad.add(test.id())
        super().addSubTest(test, subtest, err)

    def addUnexpectedSuccess(self, test):
        self.bad.add(test.id())
        super().addUnexpectedSuccess(test)


class Runner(IsolatedDiscoverRunner):
    parallel_test_suite = Suite

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        preload()

    def get_resultclass(self):
        return Result

    def run_suite(self, suite, **kwargs):
        result = super().run_suite(suite, **kwargs)
        Path(os.environ['AFY_OUT']).write_text(json.dumps(
            {'seen': sorted(Result.seen), 'bad': sorted(Result.bad), 'times': Result.times}))
        return result
