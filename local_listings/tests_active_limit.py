"""9.19: no action of the seller may give more active and pending ads than the limit."""
from datetime import timedelta
from unittest import mock, skipUnless

from django.core.files.storage import default_storage
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_local_listing,
    make_moderator,
    make_photo,
    make_region_city,
    make_user,
)
from tests.races import overtaken
from tests.test_uploads import use_temp_media
from users.new_account import lock_users

from .models import LocalListing, LocalListingImage, PromotionTariff
from .services import active_listings_count, send_back_to_moderation, unblock_listing
from .status import ListingActionError, Trigger
from .tests import _listing_payload

Status = LocalListing.Status
LIMIT_TEXT = 'Досягнуто ліміт активних оголошень (1). Закрийте або видаліть існуючі перед подачею нового.'


def ad_url(listing, tail=''):
    return f'/api/v1/local/listings/{listing.pk}/{tail}'


def approved(owner, status, **kw):
    kw.setdefault('moderated_at', timezone.now())
    return make_local_listing(owner, status, **kw)


@override_settings(LOCAL_LISTING_MAX_ACTIVE=1)
class FullLimitTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        use_temp_media(self)
        self.owner = make_user()
        self.client = auth_client(self.owner)
        self.placed = make_local_listing(self.owner)  # takes the only place

    def patch(self, listing, client=None, **data):
        return (client or self.client).patch(ad_url(listing), data, format='json')

    def assert_untouched(self, listing, **values):
        stored = LocalListing.objects.get(pk=listing.pk)
        for name, value in {'status': listing.status, 'moderated_at': listing.moderated_at, **values}.items():
            self.assertEqual(getattr(stored, name), value, name)

    def photos(self, listing, count=2):
        return [LocalListingImage.objects.create(listing=listing, image=make_photo(), position=i, is_primary=i == 0)
                for i in range(count)]

    def test_a_hidden_ad_is_not_shown(self):
        for moderated_at in (timezone.now(), None):  # to the catalog, to the queue
            with self.subTest(moderated_at=moderated_at):
                listing = approved(self.owner, Status.HIDDEN, moderated_at=moderated_at)
                response = self.patch(listing, status='active')
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {'non_field_errors': [LIMIT_TEXT]})
                self.assert_untouched(listing)

    def test_an_expired_or_rejected_ad_is_not_sent_by_an_edit(self):
        for status in (Status.EXPIRED, Status.REJECTED):
            with self.subTest(status):
                listing = approved(self.owner, status, description='old')
                response = self.patch(listing, description='new')
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {'non_field_errors': [LIMIT_TEXT]})
                self.assert_untouched(listing, description='old')

    def test_a_hidden_ad_is_edited_in_place_and_moderated_when_shown(self):
        listing = approved(self.owner, Status.HIDDEN, description='old')
        self.assertEqual(self.patch(listing, description='new').status_code, 200)
        listing.refresh_from_db()
        self.assertEqual((listing.status, listing.moderated_at, listing.description), (Status.HIDDEN, None, 'new'))
        LocalListing.objects.filter(pk=self.placed.pk).update(status=Status.HIDDEN)
        self.assertEqual(self.patch(listing, status='active').status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Status.PENDING)

    def test_a_hidden_ad_is_not_edited_and_shown_in_one_request(self):
        listing = approved(self.owner, Status.HIDDEN, description='old')
        self.assertEqual(self.patch(listing, description='new', status='active').status_code, 400)
        self.assert_untouched(listing, description='old')

    def test_with_a_free_place_an_edit_is_sent_to_moderation(self):
        LocalListing.objects.filter(pk=self.placed.pk).update(status=Status.HIDDEN)
        listing = approved(self.owner, Status.HIDDEN)
        self.assertEqual(self.patch(listing, description='new').status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Status.PENDING)

    def test_an_ad_that_has_its_place_is_edited(self):
        self.assertEqual(self.patch(self.placed, description='new').status_code, 200)
        self.placed.refresh_from_db()
        self.assertEqual(self.placed.status, Status.PENDING)

    def test_a_moderator_edits_the_ad_of_a_full_seller(self):
        listing = approved(self.owner, Status.REJECTED)
        response = self.patch(listing, client=auth_client(make_moderator()), description='new')
        self.assertEqual(response.status_code, 200)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Status.PENDING)

    def photo_actions(self, listing):
        first, second = self.photos(listing)
        one = ad_url(listing, f'images/{second.pk}/')
        return {
            'add': lambda: self.client.post(
                ad_url(listing, 'images/'), {'images': make_photo()}, format='multipart'),
            'delete': lambda: self.client.delete(one),
            'main': lambda: self.client.patch(one),
            'order': lambda: self.client.put(
                ad_url(listing, 'images/order/'), {'ids': [second.pk, first.pk]}, format='json'),
            'rotate': lambda: self.client.post(ad_url(listing, f'images/{second.pk}/rotate/')),
        }

    def photo_state(self, listing):
        return list(listing.images.order_by('pk').values_list('pk', 'image', 'position', 'is_primary'))

    def stored_files(self, folder=''):
        folders, files = default_storage.listdir(folder)
        found = {f'{folder}/{name}' for name in files}
        return found.union(*(self.stored_files(f'{folder}/{name}'.strip('/')) for name in folders))

    @override_settings(LOCAL_LISTING_MIN_PHOTOS=0)
    def test_photos_of_an_expired_ad_do_not_change(self):
        for name in ('add', 'delete', 'main', 'order', 'rotate'):
            with self.subTest(name), self.captureOnCommitCallbacks(execute=True):
                listing = approved(self.owner, Status.EXPIRED)
                action = self.photo_actions(listing)[name]
                rows, files = self.photo_state(listing), self.stored_files()
                response = action()
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {'detail': LIMIT_TEXT})
                self.assertEqual(self.photo_state(listing), rows)
                self.assertEqual(self.stored_files(), files)
                self.assert_untouched(listing)

    @override_settings(LOCAL_LISTING_MIN_PHOTOS=0)
    def test_photos_of_a_hidden_ad_change_in_place_without_approval(self):
        codes = {'add': 201, 'delete': 204, 'main': 200, 'order': 200, 'rotate': 200}
        for name, code in codes.items():
            with self.subTest(name):
                listing = approved(self.owner, Status.HIDDEN)
                self.assertEqual(self.photo_actions(listing)[name]().status_code, code)
                self.assert_untouched(listing, moderated_at=None)

    def test_complaints_and_unblocking_do_not_ask_for_a_place(self):
        moderator = make_moderator()
        shown = make_local_listing(self.owner)
        self.assertTrue(send_back_to_moderation(shown, trigger=Trigger.COMPLAINTS))
        blocked = approved(self.owner, Status.BLOCKED, status_before_block=Status.ACTIVE)
        unblock_listing(blocked, moderator)
        self.assertEqual(blocked.status, Status.ACTIVE)

    def test_only_an_action_of_the_owner_is_refused(self):
        listing = approved(self.owner, Status.EXPIRED)
        with self.assertRaisesMessage(ListingActionError, LIMIT_TEXT):
            send_back_to_moderation(listing, actor=self.owner)
        self.assertTrue(send_back_to_moderation(listing, actor=make_moderator()))

    def test_a_paid_renewal_takes_effect_in_any_case(self):
        from payments.models import Payment
        from payments.services import apply_payment_effect

        listing = approved(self.owner, Status.EXPIRED, expires_at=timezone.now() - timedelta(days=1))
        tariff = PromotionTariff.objects.create(
            code='renew-full', name='Renew', type='renew', price='10', duration_days=30, is_confirmed=True)
        payment = Payment.objects.create(
            user=self.owner, local_listing=listing, tariff=tariff, status=Payment.Status.COMPLETED, amount='10',
            currency='UAH', purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE, order_id='renew-full')
        self.assertIs(apply_payment_effect(payment), True)
        listing.refresh_from_db()
        self.assertEqual(listing.status, Status.ACTIVE)


@override_settings(LOCAL_LISTING_MAX_ACTIVE=1)
class PlaceTakenMeanwhileTests(CleanCacheTestCase):
    """Another action of the seller commits while this one waits for the lock of the account."""

    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.client = auth_client(self.owner)

    def overtake(self, module):
        real = lock_users

        def lock(*ids):
            real(*ids)
            if not active_listings_count(self.owner):
                make_local_listing(self.owner)

        return mock.patch(f'local_listings.{module}.lock_users', lock)

    def test_a_new_ad(self):
        with self.overtake('submission'):
            response = self.client.post(
                '/api/v1/local/listings/', _listing_payload(*make_region_city()), format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {'non_field_errors': [LIMIT_TEXT]})
        self.assertFalse(LocalListing.objects.exists())  # the other one is in the same transaction here

    def test_a_show(self):
        listing = approved(self.owner, Status.HIDDEN)
        for module in ('views', 'transitions'):
            with self.subTest(module), self.overtake(module):
                response = self.client.patch(ad_url(listing), {'status': 'active'}, format='json')
                self.assertEqual(response.status_code, 400)
                listing.refresh_from_db()
                self.assertEqual(listing.status, Status.HIDDEN)

    def test_a_renewal(self):
        listing = approved(self.owner, Status.EXPIRED, expires_at=timezone.now() - timedelta(days=1))
        with self.overtake('services'):
            response = self.client.post(ad_url(listing, 'renew/'))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {'detail': LIMIT_TEXT})


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
@override_settings(LOCAL_LISTING_MAX_ACTIVE=1, LOCAL_LISTING_MIN_PHOTOS=0)
class LastPlaceRaceTests(TransactionTestCase):
    """Two actions of one seller at once: the last free place is taken by one of them."""

    def setUp(self):
        self.owner = make_user()

    def show(self):
        listing = approved(self.owner, Status.HIDDEN, moderated_at=None)
        return lambda: auth_client(self.owner).patch(ad_url(listing), {'status': 'active'}, format='json').status_code

    def renew(self):
        listing = approved(self.owner, Status.EXPIRED, expires_at=timezone.now() - timedelta(days=1))
        return lambda: auth_client(self.owner).post(ad_url(listing, 'renew/')).status_code

    def create(self):
        data = _listing_payload(*make_region_city())
        return lambda: auth_client(self.owner).post('/api/v1/local/listings/', data, format='json').status_code

    def race(self, first, second, pause_at):
        codes = overtaken(pause_at, first, second)
        self.assertEqual(codes[1], 400)
        self.assertEqual(active_listings_count(self.owner), 1)
        return codes[0]

    def test_two_shows(self):
        self.assertEqual(self.race(self.show(), self.show(), 'local_listings.transitions.notify_pending'), 200)

    def test_a_show_during_a_new_ad(self):
        self.assertEqual(self.race(self.create(), self.show(), 'local_listings.submission.check_new_ad'), 201)

    def test_a_new_ad_during_a_renewal(self):
        self.assertEqual(self.race(self.renew(), self.create(), 'local_listings.services.change_status'), 200)
