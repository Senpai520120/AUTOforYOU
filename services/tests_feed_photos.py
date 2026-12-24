"""Photos of a request of the feed (9.74): private files, seen only by those who see the request."""
import os
import shutil
import tempfile
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models.signals import pre_delete
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient

from messaging.models import ContactBlock
from reports.models import Report
from services import feed
from services.account import anonymize_services_data, export_services_data
from services.models import (
    FeedStatus,
    OpenRequest,
    OpenRequestPhoto,
    ProProfile,
    ProStatus,
    RequestStatus,
    ServiceCategory,
    ServiceRequest,
)
from tests.factories import auth_client, make_offer, make_open_request, make_pro, make_staff, make_user
from tests.test_uploads import image_bytes
from users.services import block_user

from .tests_feed import CHOICE, FeedTestCase


def upload(content=None):
    return SimpleUploadedFile('car.jpg', content or image_bytes(gps=True), content_type='image/jpeg')


class PhotoTestCase(FeedTestCase):
    def setUp(self):
        super().setUp()
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        override = override_settings(PRIVATE_MEDIA_ROOT=root)
        override.enable()
        self.addCleanup(override.disable)
        self.request = make_open_request(self.client_user)

    def add(self, user=None, request=None, file=None):
        with self.captureOnCommitCallbacks(execute=True):
            return auth_client(user or self.client_user).post(
                reverse('service-open-request-photos', args=[(request or self.request).pk]),
                {'image': file or upload()}, format='multipart')

    def added(self):
        response = self.add()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return OpenRequestPhoto.objects.get(pk=response.data['id'])

    def fetch(self, user, photo, query=''):
        return auth_client(user).get(reverse('service-open-request-photo', args=[photo.pk]) + query)

    def files(self, photo):
        return [photo.image.path, photo.thumbnail.path]


class UploadTests(PhotoTestCase):
    def test_file_is_private_and_without_exif(self):
        photo = self.added()
        with Image.open(photo.image.path) as stored:
            self.assertFalse(stored.getexif())
        self.assertTrue(photo.image.url.startswith('/protected-media/request_photos/'))

    def test_no_more_than_five(self):
        for _ in range(5):
            self.added()
        response = self.add()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['detail'], feed.TOO_MANY_PHOTOS_TEXT)

    def test_not_an_image_is_refused(self):
        response = self.add(file=upload(b'<svg onload=alert(1)>'))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(OpenRequestPhoto.objects.exists())

    def test_only_the_author_and_only_while_open(self):
        self.assertEqual(self.add(self.master.user).status_code, status.HTTP_404_NOT_FOUND)
        closed = make_open_request(self.client_user, status='closed')
        self.assertEqual(self.add(request=closed).status_code, status.HTTP_400_BAD_REQUEST)
        response = APIClient().post(reverse('service-open-request-photos', args=[self.request.pk]))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_uploads_are_throttled(self):
        with patch.dict('rest_framework.throttling.ScopedRateThrottle.THROTTLE_RATES', {'uploads': '1/hour'}):
            self.added()
            self.assertEqual(self.add().status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    @override_settings(SERVICE_FEED_PHOTOS_ENABLED=False)
    def test_flag_off(self):
        self.assertEqual(self.add().status_code, status.HTTP_404_NOT_FOUND)


class VisibilityTests(PhotoTestCase):
    def setUp(self):
        super().setUp()
        self.photo = self.added()

    def assertSees(self, user, expected=status.HTTP_200_OK):
        self.assertEqual(self.fetch(user, self.photo).status_code, expected)

    def test_author_and_suitable_master(self):
        self.assertSees(self.client_user)
        self.assertSees(self.master.user)
        self.assertEqual(self.fetch(self.master.user, self.photo, '?thumb=1').status_code, status.HTTP_200_OK)
        row = self.get(self.master.user, 'feed/').data['results'][0]
        self.assertEqual([p['id'] for p in row['photos']], [self.photo.pk])

    def test_others_get_404(self):
        other_speciality = make_pro(
            make_user(), category=ServiceCategory.objects.exclude(slug='avtoelektryk').first().slug)
        for user in (make_user(), make_pro(make_user(), status='draft').user, other_speciality.user, make_staff()):
            self.assertSees(user, status.HTTP_404_NOT_FOUND)
        response = APIClient().get(reverse('service-open-request-photo', args=[self.photo.pk]))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_personal_block_and_hidden_request(self):
        ContactBlock.objects.create(blocker=self.client_user, blocked=self.master.user)
        self.assertSees(self.master.user, status.HTTP_404_NOT_FOUND)
        self.request.hidden_at = timezone.now()
        self.request.save()
        self.assertSees(self.other_master.user, status.HTTP_404_NOT_FOUND)
        self.assertSees(self.client_user)
        self.assertSees(make_staff(superuser=True))

    def test_after_the_choice_only_the_chosen_master(self):
        offer = make_offer(self.request, self.master)
        make_offer(self.request, self.other_master)
        self.post(self.client_user, f'open-requests/{self.request.pk}/offers/{offer.pk}/choose/', CHOICE)
        self.assertSees(self.master.user)
        self.assertSees(self.other_master.user, status.HTTP_404_NOT_FOUND)
        for master, expected in ((self.master, [self.photo.pk]), (self.other_master, [])):
            row = self.get(master.user, 'offers/').data['results'][0]
            self.assertEqual([p['id'] for p in row['request']['photos']], expected)

    def test_chosen_master_loses_the_photos_after_a_block_or_a_hide(self):
        offer = make_offer(self.request, self.master)
        self.post(self.client_user, f'open-requests/{self.request.pk}/offers/{offer.pk}/choose/', CHOICE)
        self.request.refresh_from_db()
        self.request.hidden_at = timezone.now()
        self.request.save()
        self.assertSees(self.master.user, status.HTTP_404_NOT_FOUND)
        self.request.hidden_at = None
        self.request.save()
        self.assertSees(self.master.user)
        ContactBlock.objects.create(blocker=self.client_user, blocked=self.master.user)
        self.assertSees(self.master.user, status.HTTP_404_NOT_FOUND)

    def test_delete_is_the_authors(self):
        url = reverse('service-open-request-photo', args=[self.photo.pk])
        self.assertEqual(auth_client(self.master.user).delete(url).status_code, status.HTTP_404_NOT_FOUND)
        paths = self.files(self.photo)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(auth_client(self.client_user).delete(url).status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(any(os.path.exists(path) for path in paths))


class ErasureTests(PhotoTestCase):
    def test_erased_with_the_texts_after_the_retention_period(self):
        paths = self.files(self.added())
        self.request.refresh_from_db()
        self.request.status, self.request.closed_at = 'closed', timezone.now() - timedelta(days=89)
        self.request.save()
        with self.captureOnCommitCallbacks(execute=True):
            feed.erase_old_texts()
        self.assertTrue(all(os.path.exists(path) for path in paths))
        self.request.closed_at = timezone.now() - timedelta(days=91)
        self.request.save()
        with self.captureOnCommitCallbacks(execute=True):
            feed.erase_old_texts()
        self.assertFalse(OpenRequestPhoto.objects.exists())
        self.assertFalse(any(os.path.exists(path) for path in paths))

    def test_exported_and_erased_with_the_account(self):
        photo = self.added()
        paths = self.files(photo)
        data = export_services_data(self.client_user)
        self.assertEqual(data['open_requests'][0]['photos'],
                         [reverse('service-open-request-photo', args=[photo.pk])])
        with self.captureOnCommitCallbacks(execute=True):
            anonymize_services_data(self.client_user)
        self.assertFalse(OpenRequestPhoto.objects.exists())
        self.assertFalse(any(os.path.exists(path) for path in paths))


class AdminTests(PhotoTestCase):
    def test_moderator_sees_thumbnails_through_the_checked_address(self):
        photo = self.added()
        staff = make_staff()
        staff.groups.add(Group.objects.get(name='Модератори'))
        self.client.force_login(staff)
        page = self.client.get(reverse('admin:services_openrequest_change', args=[self.request.pk]))
        url = reverse('service-open-request-photo', args=[photo.pk])
        self.assertContains(page, f'src="{url}?thumb=1"')
        self.assertNotContains(page, 'protected-media')
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

    def test_files_leave_with_a_cascade(self):
        photo = self.added()
        paths = self.files(photo)
        with self.captureOnCommitCallbacks(execute=True):
            self.request.delete()
        self.assertFalse(any(os.path.exists(path) for path in paths))


class ReviewFindingTests(PhotoTestCase):
    def job(self, photo_master=None):
        """The master is chosen; returns the request to him."""
        offer = make_offer(self.request, photo_master or self.master)
        return feed.choose_offer(self.client_user, self.request.pk, offer.pk, '+380671112233')

    def test_one_failing_file_does_not_keep_the_others(self):
        photo = self.added()
        image, thumbnail = self.files(photo)
        storage = photo.image.storage
        real = storage.delete

        def delete(name):
            if name == photo.image.name:
                raise OSError('locked')
            real(name)

        with patch.object(storage, 'delete', delete), self.captureOnCommitCallbacks(execute=True):
            anonymize_services_data(self.client_user)
        self.assertEqual([os.path.exists(image), os.path.exists(thumbnail)], [True, False])

    def test_chosen_master_keeps_the_words_and_photos_only_while_the_job_lives(self):
        photo = self.added()
        job = self.job()
        for job_status, code, words in (
            (RequestStatus.ACCEPTED, 200, self.request.description),
            (RequestStatus.DONE, 200, self.request.description),
            (RequestStatus.DECLINED, 404, ''),
            (RequestStatus.CANCELLED, 404, ''),
        ):
            ServiceRequest.objects.filter(pk=job.pk).update(status=job_status)
            self.assertEqual(self.fetch(self.master.user, photo).status_code, code, job_status)
            offer = self.get(self.master.user, 'offers/').data['results'][0]['request']
            self.assertEqual((offer['description'], len(offer['photos'])), (words, int(code == 200)), job_status)
            [incoming] = self.get(self.master.user, 'requests/incoming/').data['results']
            self.assertEqual(incoming['description'], words, job_status)
            self.assertEqual(bool(incoming['car_make']), code == 200 and bool(self.request.car_make), job_status)

    def test_photos_leave_the_feed_with_a_banned_author_and_an_unpublished_master(self):
        photo = self.added()
        ProProfile.objects.filter(pk=self.other_master.pk).update(status=ProStatus.DRAFT)
        self.assertEqual(self.fetch(self.other_master.user, photo).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.fetch(self.master.user, photo).status_code, status.HTTP_200_OK)
        block_user(self.client_user, make_staff(), 'обман')
        self.assertEqual(self.fetch(self.master.user, photo).status_code, status.HTTP_404_NOT_FOUND)

    def test_reported_photo_stays_until_the_moderator_decides(self):
        photo = self.added()
        self.post(self.master.user, f'feed/{self.request.pk}/report/', {'reason': 'fraud'})
        url = reverse('service-open-request-photo', args=[photo.pk])
        response = auth_client(self.client_user).delete(url)
        self.assertEqual(response.data['detail'], feed.REPORTED_PHOTO_TEXT)
        self.assertTrue(OpenRequestPhoto.objects.exists())
        Report.objects.update(status=Report.Status.DISMISSED)
        self.assertEqual(auth_client(self.client_user).delete(url).status_code, status.HTTP_204_NO_CONTENT)

    def test_leaving_author_closes_the_request_before_the_photos_go(self):
        self.added()
        seen = []

        def remember(sender, instance, **kwargs):
            seen.append(OpenRequest.objects.get(pk=instance.request_id).status)

        pre_delete.connect(remember, sender=OpenRequestPhoto)
        self.addCleanup(pre_delete.disconnect, remember, sender=OpenRequestPhoto)
        anonymize_services_data(self.client_user)
        self.assertEqual(seen, [FeedStatus.CLOSED])
