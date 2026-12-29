"""Common base test classes (task 0.2, 13-Q13)."""
from django.core.cache import cache
from django.test import TestCase, override_settings

from core import switches


class CleanCacheTestCase(TestCase):
    """TestCase that neither leaves nor inherits cache state.

    Rolling back a TestCase transaction does not touch the LocMem cache: the objects of deleted
    seed rows (e.g. auction fee tariffs) survive the class and "come back to life" in the next one. The cache
    is cleared on
    entering the class, before each test, and on leaving the class.

    Seed data must go into setUpTestData, not into setUpClass + call_command.
    If you override setUp / setUpClass / tearDownClass — call super().
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cache.clear()

    def setUp(self):
        super().setUp()
        cache.clear()

    @classmethod
    def tearDownClass(cls):
        cache.clear()
        super().tearDownClass()


class SectionPausesTestCase(CleanCacheTestCase):
    """The pauses of sections (9.36) are looked up as in production; other tests run without them."""

    def setUp(self):
        super().setUp()
        self.enterContext(override_settings(SECTION_PAUSES_ACTIVE=True))
        switches.forget()
        self.addCleanup(switches.forget)
