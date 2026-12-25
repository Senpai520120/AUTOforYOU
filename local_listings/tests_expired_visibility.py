"""An ad past its term is closed to the public before the nightly job switches its status; a chosen sort wins."""
from datetime import timedelta

from django.utils import timezone

from deals.models import Review
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_dealer, make_local_listing, make_user

LIST = '/api/v1/local/listings/'


class ExpiredAdVisibilityTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dealer = make_dealer()
        cls.buyer = make_user()
        cls.live = make_local_listing(cls.dealer)
        cls.expired = make_local_listing(cls.dealer, expires_at=timezone.now() - timedelta(minutes=1))

    def get(self, url, user=None):
        return auth_client(user or self.buyer).get(url)

    def test_seller_page_lists_and_counts_live_ads_only(self):
        data = self.get(f'/api/v1/local/sellers/{self.dealer.pk}/').data

        self.assertEqual(data['active_listings_count'], 1)
        self.assertEqual([row['id'] for row in data['listings']['results']], [self.live.pk])

    def test_seller_with_expired_ads_only_has_no_page(self):
        seller = make_user()
        make_local_listing(seller, expires_at=timezone.now() - timedelta(minutes=1))

        self.assertEqual(self.get(f'/api/v1/local/sellers/{seller.pk}/').status_code, 404)

    def test_count_on_the_ad_page(self):
        self.assertEqual(self.get(f'{LIST}{self.live.pk}/').data['seller_active_listings_count'], 1)

    def test_expired_ad_is_closed_to_others_and_open_to_its_owner(self):
        url = f'{LIST}{self.expired.pk}/'

        self.assertEqual(self.get(url).status_code, 404)
        self.assertEqual(self.get(url, self.dealer).status_code, 200)

    def test_no_phone_for_an_expired_ad(self):
        self.assertEqual(self.get(f'{LIST}{self.expired.pk}/contact/').status_code, 404)

    def test_dealer_page_and_addresses(self):
        from local_listings.models import DealerPage, DealerPageStatus

        page = DealerPage.objects.create(
            user=self.dealer, name='Auto', slug='auto', status=DealerPageStatus.PUBLISHED,
        )
        Review.objects.all().delete()

        data = self.get(f'/api/v1/local/dealers/{page.slug}/').data
        self.assertEqual([row['id'] for row in data['listings']['results']], [self.live.pk])
        self.live.expires_at = timezone.now() - timedelta(minutes=1)
        self.live.save(update_fields=['expires_at'])
        self.assertEqual(self.get('/api/v1/local/dealers/').data['count'], 0)


class ChosenOrderingTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        owner = make_user()
        cls.cheap = make_local_listing(owner, price=1000)
        cls.bumped = make_local_listing(owner, price=9000, bumped_at=timezone.now())
        cls.newest = make_local_listing(owner, price=5000)

    def ids(self, query=''):
        return [row['id'] for row in self.client.get(f'{LIST}{query}').json()['results']]

    def test_default_feed_keeps_the_bumped_ad_first(self):
        self.assertEqual(self.ids(), [self.bumped.pk, self.newest.pk, self.cheap.pk])

    def test_chosen_ordering_ignores_the_bump(self):
        self.assertEqual(self.ids('?ordering=price'), [self.cheap.pk, self.newest.pk, self.bumped.pk])
        self.assertEqual(self.ids('?ordering=-created_at'), [self.newest.pk, self.bumped.pk, self.cheap.pk])
