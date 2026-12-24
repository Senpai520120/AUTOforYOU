"""9.66: how a rejected ad gets back to the moderator, and what the owner is told on the site."""
from django.test import TestCase

from local_listings.models import LocalListing
from local_listings.services import approve_listing, reject_listing
from notifications.models import Notification
from tests.factories import auth_client, make_local_listing, make_moderator, make_user


class RejectedResubmitTests(TestCase):
    def setUp(self):
        self.owner = make_user(verified_phone='+380671112200')
        self.listing = make_local_listing(self.owner, status=LocalListing.Status.PENDING, description='Опис авто')
        reject_listing(self.listing, make_moderator(), 'Темні фото')

    def patch(self, data):
        response = auth_client(self.owner).patch(f'/api/v1/local/listings/{self.listing.pk}/', data, format='json')
        self.listing.refresh_from_db()
        return response

    def test_an_unchanged_field_sends_it_to_the_moderator_not_to_the_catalog(self):
        # The form does this when only the photos were changed: they are saved by their own requests.
        self.assertEqual(self.patch({'description': 'Опис авто'}).status_code, 200)
        self.assertEqual(self.listing.status, LocalListing.Status.PENDING)
        self.assertIsNone(self.listing.moderated_at)

    def test_the_owner_cannot_publish_it_himself(self):
        self.assertEqual(self.patch({'status': 'active'}).status_code, 400)
        self.assertEqual(self.listing.status, LocalListing.Status.REJECTED)


class ModerationSiteNoticeTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.listing = make_local_listing(
            self.owner, status=LocalListing.Status.PENDING, make='Skoda', model='Fabia', year=2011)

    def notice(self):
        return Notification.objects.get(user=self.owner, type__in=('listing_approved', 'listing_rejected'))

    def test_approval_has_the_link_apart_from_the_text(self):
        approve_listing(self.listing, make_moderator())
        notice = self.notice()
        self.assertEqual(notice.title, 'Оголошення «Skoda Fabia 2011» опубліковано')
        self.assertNotIn('http', notice.text)
        self.assertEqual(notice.link, f'/local/{self.listing.pk}')

    def test_rejection_tells_the_reason_and_the_next_step(self):
        reject_listing(self.listing, make_moderator(), 'Темні фото')
        notice = self.notice()
        self.assertEqual(notice.title, 'Оголошення «Skoda Fabia 2011» відхилено')
        self.assertEqual(notice.text, 'Причина: Темні фото\nВідредагуйте оголошення й надішліть його знову.')
