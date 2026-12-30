"""«My data» holds the user's own blocks and phone reveals, without the other side's data."""
from local_listings.models import ContactView, DealerContactView, DealerPage
from services.models import ProContactView
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_dealer, make_local_listing, make_pro, make_staff, make_user

from .models import UserBlock

URL = '/api/v1/auth/me/export/'


class ExportBlocksAndViewsTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user()
        self.moderator = make_staff('staff@test.com')

    def export(self, user):
        return auth_client(user).get(URL).json()

    def test_own_blocks_without_staff_data_and_hidden_reasons(self):
        UserBlock.objects.create(user=self.user, reason='Внутрішня нотатка', blocked_by=self.moderator)
        UserBlock.objects.filter(user=self.user).update(unblocked_at='2026-01-02T00:00Z')
        UserBlock.objects.create(user=self.user, reason='Спам', reason_shown=True, blocked_by=self.moderator)
        blocks = self.export(self.user)['account_blocks']
        self.assertEqual([row['reason'] for row in blocks], ['', 'Спам'])
        self.assertEqual(set(blocks[0]), {'blocked_at', 'expires_at', 'unblocked_at', 'reason'})

    def test_own_phone_reveals(self):
        seller = make_dealer()
        listing = make_local_listing(seller, make='Skoda', model='Octavia', year=2019,
                                     contact_phone='+380501112233')
        page = DealerPage.objects.create(user=seller, name='Салон', slug='salon')
        master = make_pro(display_name='Майстер Ігор')
        ContactView.objects.create(user=self.user, listing=listing, ip_hash='abc')
        DealerContactView.objects.create(user=self.user, page=page)
        ProContactView.objects.create(user=self.user, profile=master)
        data = self.export(self.user)
        views = data['phone_views']
        self.assertEqual([row['of'] for row in views], ['Skoda Octavia 2019', 'Салон', 'Майстер Ігор'])
        self.assertEqual({frozenset(row) for row in views}, {frozenset({'of', 'created_at'})})
        self.assertEqual(self.export(make_user())['phone_views'], [])

    def test_anonymous_is_refused(self):
        self.assertEqual(self.client.get(URL).status_code, 401)
