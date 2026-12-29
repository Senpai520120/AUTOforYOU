"""A dialog about an imported lot goes to somebody who can still sign in."""
from tests.base import CleanCacheTestCase
from tests.factories import make_admin_role, make_broker

from .services import import_dialog_recipient


class ImportRecipientTests(CleanCacheTestCase):
    def test_deactivated_broker_is_passed_over(self):
        make_broker(is_active=False)
        working = make_broker()
        self.assertEqual(import_dialog_recipient(), working)

    def test_admin_replaces_a_deactivated_broker(self):
        make_broker(is_active=False)
        make_admin_role(is_active=False)
        working = make_admin_role()
        self.assertEqual(import_dialog_recipient(), working)
