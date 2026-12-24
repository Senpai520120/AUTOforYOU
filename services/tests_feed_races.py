"""9.70: two choices at once make one request; two offers at once cannot both take the fifth place."""
from unittest import skipUnless

from django.core.cache import cache
from django.db import connection, transaction
from django.test import TransactionTestCase

from services import feed
from services.models import (
    MAX_REQUEST_PHOTOS,
    OpenRequestPhoto,
    ProProfile,
    RequestOffer,
    ServiceCategory,
    ServiceRequest,
)
from services.workflow import TransitionError
from tests.factories import make_offer, make_open_request, make_pro, make_user
from tests.races import overtaken


def _before_commit():
    """Called inside the first transaction, after its write: the moment the other request arrives."""


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
class FeedRaceTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        # It comes from a data migration, and the flush of another transactional test may have removed it.
        ServiceCategory.objects.get_or_create(slug='avtoelektryk', defaults={'name': 'Автоелектрик'})
        self.client_user = make_user('client@test.com')
        self.request = make_open_request(self.client_user)

    def race(self, first, second):
        def held_open():
            with transaction.atomic():
                first()
                _before_commit()

        with self.assertRaises(TransitionError):
            overtaken(f'{__name__}._before_commit', held_open, second)

    def test_two_chooses(self):
        offers = [make_offer(self.request, make_pro(make_user())) for _ in range(2)]
        self.race(*[
            lambda offer=offer: feed.choose_offer(self.client_user, self.request.pk, offer.pk, '+380671112233')
            for offer in offers
        ])
        self.assertEqual(ServiceRequest.objects.count(), 1)

    def test_two_uploads_for_the_last_place_of_a_photo(self):
        for _ in range(MAX_REQUEST_PHOTOS - 1):
            OpenRequestPhoto.objects.create(request=self.request, image='a.jpg', thumbnail='a.jpg')
        upload = lambda: feed.add_photo(self.request.pk, 'b.jpg', 'b.jpg')  # noqa: E731
        self.race(upload, upload)
        self.assertEqual(OpenRequestPhoto.objects.count(), MAX_REQUEST_PHOTOS)

    def test_two_last_offers(self):
        for _ in range(4):
            make_offer(self.request, make_pro(make_user()))
        masters = [make_pro(make_user()) for _ in range(2)]
        data = {'price_uah': '900', 'price_type': 'from', 'text': 'Зможу'}
        self.race(*[
            lambda pk=master.pk: feed.create_offer(
                ProProfile.objects.select_related('user').get(pk=pk), self.request, dict(data))
            for master in masters
        ])
        self.assertEqual(RequestOffer.objects.count(), 5)
