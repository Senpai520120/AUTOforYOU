"""A state with non-ASCII characters is a refusal, not a server error."""
from tests.factories import make_user

from .tests_oidc import ALICE, OidcTestCase


class NonAsciiStateTests(OidcTestCase):
    def test_non_ascii_state_is_refused(self):
        make_user(ALICE)
        self.assertRefused(self.sign_in(state='стан'), 'failed')
        self.token_post.assert_not_called()
