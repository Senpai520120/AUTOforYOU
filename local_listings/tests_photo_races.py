"""10.26: photo writes re-check the limit and the listing state under a row lock."""
import threading
import time
from unittest import mock, skipUnless

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, connections, transaction
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APITestCase

from core.uploads import sanitize_image
from tests.factories import auth_client, make_local_listing, make_user
from tests.test_uploads import image_bytes, use_temp_media

from .models import LocalListing, LocalListingImage


def photo(name='p.jpg'):
    return SimpleUploadedFile(name, image_bytes(), content_type='image/jpeg')


def images_url(listing):
    return f'/api/v1/local/listings/{listing.pk}/images/'


def upload(user, listing, count=1):
    return auth_client(user).post(
        images_url(listing), {'images': [photo(f'{i}.jpg') for i in range(count)]}, format='multipart')


class StateChangedWhileProcessingTests(APITestCase):
    """The state changes after the first check, while images are being decoded."""

    def setUp(self):
        use_temp_media(self)
        self.owner = make_user()
        self.listing = make_local_listing(self.owner)

    def _upload_with(self, change):
        def slow(*args, **kwargs):
            change()
            return sanitize_image(*args, **kwargs)

        with mock.patch('local_listings.submission.sanitize_image', side_effect=slow):
            return upload(self.owner, self.listing)

    @override_settings(LOCAL_LISTING_MAX_PHOTOS=1)
    def test_limit_filled_by_parallel_upload(self):
        response = self._upload_with(
            lambda: LocalListingImage.objects.create(listing=self.listing, image=photo(), is_primary=True))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['detail'], 'Перевищено ліміт 1 фото. Зараз: 1.')
        self.assertEqual(self.listing.images.count(), 1)

    def test_blocked_meanwhile(self):
        response = self._upload_with(
            lambda: LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.BLOCKED))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.listing.images.count(), 0)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.BLOCKED)


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
class PhotoRaceTests(TransactionTestCase):
    def setUp(self):
        use_temp_media(self)
        self.owner = make_user()
        self.listing = make_local_listing(self.owner)

    def _race(self, *jobs):
        """Start all jobs together; return their HTTP status codes in order."""
        barrier = threading.Barrier(len(jobs), timeout=30)
        results = [None] * len(jobs)

        def run(i, job):
            try:
                barrier.wait()
                results[i] = job().status_code
            finally:
                connections.close_all()

        threads = [threading.Thread(target=run, args=(i, job)) for i, job in enumerate(jobs)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return results

    @override_settings(LOCAL_LISTING_MAX_PHOTOS=3)
    def test_parallel_uploads_keep_limit_and_single_primary(self):
        codes = self._race(*[lambda: upload(self.owner, self.listing, 2)] * 4)
        self.assertEqual(sorted(codes), [201, 400, 400, 400])
        self.assertEqual(self.listing.images.count(), 2)
        self.assertEqual(self.listing.images.filter(is_primary=True).count(), 1)

    @override_settings(LOCAL_LISTING_MIN_PHOTOS=1)
    def test_parallel_deletes_keep_minimum(self):
        images = [LocalListingImage.objects.create(listing=self.listing, image=photo(), is_primary=i == 0)
                  for i in range(2)]
        client_urls = [f'{images_url(self.listing)}{img.pk}/' for img in images]
        codes = self._race(*[lambda url=url: auth_client(self.owner).delete(url) for url in client_urls])
        self.assertEqual(sorted(codes), [204, 400])
        self.assertEqual(self.listing.images.filter(is_primary=True).count(), 1)

    def test_patch_does_not_overwrite_status_set_meanwhile(self):
        """PATCH saves the whole object: without the lock it brings back the status it read before the change."""
        S = LocalListing.Status
        for meanwhile, code in ((S.BLOCKED, 403), (S.PENDING, 200)):
            with self.subTest(meanwhile):
                LocalListing.objects.filter(pk=self.listing.pk).update(status=S.ACTIVE)
                result = []

                def patch():
                    try:
                        result.append(auth_client(self.owner).patch(
                            f'/api/v1/local/listings/{self.listing.pk}/', {'price': '7777.00'}, format='json').status_code)
                    finally:
                        connections.close_all()

                thread = threading.Thread(target=patch)
                with transaction.atomic():
                    LocalListing.objects.filter(pk=self.listing.pk).update(status=meanwhile)
                    thread.start()
                    time.sleep(1)  # the request reaches the row lock and waits for this commit
                thread.join()
                self.assertEqual(result, [code])
                self.listing.refresh_from_db()
                self.assertEqual(self.listing.status, meanwhile)
