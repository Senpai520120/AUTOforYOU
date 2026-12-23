"""ROADMAP 9.14: photos in a dialog. The files are private: only those who can read the dialog get them."""
import io
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APIClient
from rest_framework.throttling import UserRateThrottle

from notifications.models import Notification
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_broker,
    make_listing,
    make_local_listing,
    make_staff,
    make_user,
    make_vehicle,
)
from tests.test_uploads import image_bytes, use_temp_media
from users.export import build_user_export
from users.services import anonymize_user

from .models import ContactBlock, Message, MessageImage
from .services import get_or_create_conversation


def _photo(name='p.jpg'):
    return SimpleUploadedFile(name, image_bytes(), content_type='image/jpeg')


def _url(conv):
    return f'/api/v1/messages/conversations/{conv.pk}/'


class PhotoTestCase(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = make_user('seller@test.com')
        cls.buyer = make_user('buyer@test.com')
        cls.stranger = make_user('stranger@test.com')
        cls.listing = make_local_listing(cls.seller)
        cls.conv, _, _ = get_or_create_conversation(cls.buyer, 'local', cls.listing.pk, 'Привіт')

    def setUp(self):
        super().setUp()
        self.media = use_temp_media(self)
        self.private = settings.PRIVATE_MEDIA_ROOT

    def send(self, user=None, conv=None, **data):
        return auth_client(user or self.buyer).post(_url(conv or self.conv), data, format='multipart')

    def sent_photo(self, **kwargs):
        response = self.send(images=[_photo()], **kwargs)
        self.assertEqual(response.status_code, 201)
        return MessageImage.objects.get(pk=response.data['images'][0]['id'])

    def files(self):
        return sorted(p for folder in (self.media, self.private) for p in Path(folder).rglob('*') if p.is_file())


class SendPhotoTests(PhotoTestCase):
    def test_photos_without_text_are_stored_privately(self):
        response = self.send(images=[_photo(), _photo()])
        self.assertEqual(response.status_code, 201)
        self.assertEqual((response.data['text'], len(response.data['images'])), ('', 2))
        first = response.data['images'][0]
        self.assertEqual(first['url'], f'/api/v1/messages/photos/{first["id"]}/')
        self.assertEqual(first['thumbnail_url'], f'/api/v1/messages/photos/{first["id"]}/?thumb=1')
        self.assertEqual(len(self.files()), 4)
        self.assertEqual({p.is_relative_to(self.private) for p in self.files()}, {True})

    def test_text_with_a_photo_is_kept(self):
        response = self.send(text=' Ось подряпина ', images=[_photo()])
        self.assertEqual((response.status_code, response.data['text']), (201, 'Ось подряпина'))

    def test_dialog_returns_the_photos_and_the_limits(self):
        image = self.sent_photo()
        data = auth_client(self.seller).get(_url(self.conv)).data
        self.assertEqual([photo['id'] for photo in data['messages'][-1]['images']], [image.pk])
        self.assertEqual(data['photo_limits'], {
            'max_count': settings.MESSAGE_MAX_PHOTOS, 'max_size_mb': 8.0, 'max_total_mb': 18,
            'allowed_types': ['image/jpeg', 'image/png', 'image/webp'],
        })

    def test_neither_text_nor_photo_is_refused(self):
        response = self.send(text='  ')
        self.assertEqual(response.status_code, 400)
        self.assertIn('text', response.data)

    @override_settings(MESSAGE_MAX_PHOTOS=2)
    def test_too_many_photos_are_refused(self):
        response = self.send(images=[_photo(), _photo(), _photo()])
        self.assertEqual(response.status_code, 400)
        self.assertIn('images', response.data)
        self.assertEqual(self.files(), [])

    def test_a_file_that_is_not_an_image_saves_nothing(self):
        fake = SimpleUploadedFile('p.jpg', b'<script>alert(1)</script>', content_type='image/jpeg')
        response = self.send(images=[_photo(), fake])
        self.assertEqual(response.status_code, 400)
        self.assertIn('images', response.data)
        self.assertEqual(Message.objects.count(), 1)
        self.assertEqual(self.files(), [])

    @override_settings(LOCAL_LISTING_PHOTO_MAX_SIZE_MB=1)
    def test_the_size_limit_of_ad_photos_applies(self):
        big = SimpleUploadedFile('p.jpg', image_bytes() + b'0' * (1024 * 1024), content_type='image/jpeg')
        response = self.send(images=[big])
        self.assertEqual(response.status_code, 400)
        self.assertIn('images', response.data)

    @override_settings(MESSAGE_PHOTOS_MAX_TOTAL_MB=1)
    def test_the_size_of_all_photos_together_is_limited(self):
        def photo():
            return SimpleUploadedFile('p.jpg', image_bytes() + b'0' * (600 * 1024), content_type='image/jpeg')

        self.assertEqual(self.send(images=[photo()]).status_code, 201)
        response = self.send(images=[photo(), photo()])
        self.assertEqual(response.status_code, 400)
        self.assertIn('images', response.data)

    def test_a_png_is_stored_as_jpeg_on_white(self):
        source = io.BytesIO()
        Image.new('RGBA', (40, 30), (0, 0, 0, 0)).save(source, 'PNG')
        png = SimpleUploadedFile('p.png', source.getvalue(), content_type='image/png')
        self.assertEqual(self.send(images=[png]).status_code, 201)
        photo = MessageImage.objects.get()
        for file in (photo.image, photo.thumbnail):
            with file.open(), Image.open(file) as stored:
                self.assertEqual((stored.format, stored.getpixel((5, 5))), ('JPEG', (255, 255, 255)))

    def test_blocked_person_cannot_send_a_photo(self):
        ContactBlock.objects.create(blocker=self.seller, blocked=self.buyer)
        with patch('messaging.views.prepare_photo') as prepare:
            self.assertEqual(self.send(images=[_photo()]).status_code, 403)
        prepare.assert_not_called()  # a refusal costs no image processing
        self.assertEqual(self.files(), [])

    def test_unverified_email_cannot_send_a_photo(self):
        self.buyer.is_email_verified = False
        self.buyer.save(update_fields=['is_email_verified'])
        self.assertEqual(self.send(images=[_photo()]).status_code, 403)

    def test_guest_and_stranger_cannot_send(self):
        guest = APIClient().post(_url(self.conv), {'images': [_photo()]}, format='multipart')
        self.assertEqual(guest.status_code, 401)
        self.assertEqual(self.send(self.stranger, images=[_photo()]).status_code, 404)
        self.assertEqual(self.files(), [])

    def test_a_failure_after_writing_leaves_no_files(self):
        with patch('messaging.services._notify_recipients', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                self.send(images=[_photo()])
        self.assertEqual(self.files(), [])

    def test_photo_messages_have_their_own_limit(self):
        for scope, rate in (('message_photos', '1/hour'), ('message_photos_day', '1/day')):
            with self.subTest(scope), patch.dict(UserRateThrottle.THROTTLE_RATES, {scope: rate}):
                cache.clear()
                codes = [self.send(images=[_photo()]).status_code for _ in range(2)]
                text = self.send(text='Текст').status_code
                self.assertEqual((codes, text), ([201, 429], 201))

    def test_list_and_notification_say_photo_when_there_is_no_text(self):
        self.sent_photo()
        rows = auth_client(self.seller).get('/api/v1/messages/conversations/').data['results']
        self.assertEqual(rows[0]['last_message_text'], 'Фото')
        notice = Notification.objects.filter(user=self.seller).order_by('-pk').first()
        self.assertIn('Фото', notice.text)


class PhotoAccessTests(PhotoTestCase):
    def get(self, image, client, tail=''):
        return client.get(f'/api/v1/messages/photos/{image.pk}/{tail}')

    def test_both_participants_get_the_file_and_the_thumbnail(self):
        image = self.sent_photo()
        for user in (self.buyer, self.seller):
            with self.subTest(user=user.email):
                response = self.get(image, auth_client(user))
                self.assertEqual((response.status_code, response['Cache-Control']), (200, 'private, no-store'))
                self.assertEqual(b''.join(response.streaming_content), image.image.read())
                image.image.seek(0)
        thumb = self.get(image, auth_client(self.seller), '?thumb=1')
        self.assertIn(Path(image.thumbnail.name).name, thumb['Content-Disposition'])

    def test_guest_gets_401_and_strangers_get_404(self):
        image = self.sent_photo()
        self.assertEqual(self.get(image, APIClient()).status_code, 401)
        # A broker reads the dialogs about lots only, staff needs the permission to read messages in the admin.
        for user in (self.stranger, make_broker(), make_staff()):
            with self.subTest(user=user.email):
                self.assertEqual(self.get(image, auth_client(user)).status_code, 404)

    def test_staff_who_reads_messages_in_the_admin_gets_the_file(self):
        image = self.sent_photo()
        moderator = make_staff()
        moderator.user_permissions.add(
            Permission.objects.get(content_type__app_label='messaging', codename='view_message'))
        client = APIClient()
        client.force_login(moderator)  # the thumbnail in the admin is asked for with the session
        self.assertEqual(self.get(image, client, '?thumb=1').status_code, 200)

    def test_the_admin_shows_the_photo_of_a_message(self):
        image = self.sent_photo()
        client = APIClient()
        client.force_login(make_staff(superuser=True))
        response = client.get(f'/admin/messaging/conversation/{self.conv.pk}/change/')
        self.assertContains(response, f'/api/v1/messages/photos/{image.pk}/?thumb=1')

    def test_any_broker_reads_the_photos_of_a_dialog_about_a_lot(self):
        broker = make_broker()
        lot = make_listing(make_vehicle(), self.seller)
        conv, _, _ = get_or_create_conversation(self.buyer, 'imported', lot.pk, 'Про лот')
        image = self.sent_photo(conv=conv)
        self.assertEqual(self.get(image, auth_client(broker)).status_code, 200)
        self.assertEqual(self.get(image, auth_client(make_broker())).status_code, 200)
        self.assertEqual(self.get(image, auth_client(self.stranger)).status_code, 404)


class PhotoCleanupTests(PhotoTestCase):
    def assert_files_leave_with(self, delete):
        self.sent_photo()
        with self.captureOnCommitCallbacks(execute=True):
            delete()
        self.assertEqual(self.files(), [])

    def test_files_go_with_the_message(self):
        self.assert_files_leave_with(lambda: Message.objects.get(images__isnull=False).delete())

    def test_files_go_with_the_dialog(self):
        self.assert_files_leave_with(self.conv.delete)

    def test_files_stay_until_the_commit(self):
        self.sent_photo()
        with self.captureOnCommitCallbacks(execute=False):
            self.conv.delete()
        self.assertEqual(len(self.files()), 2)

    def test_account_deletion_removes_own_photos_only(self):
        self.sent_photo()
        theirs = self.sent_photo(user=self.seller)
        with self.captureOnCommitCallbacks(execute=True):
            anonymize_user(self.buyer)
        self.assertEqual(list(MessageImage.objects.all()), [theirs])
        self.assertEqual({p.name for p in self.files()},
                         {Path(theirs.image.name).name, Path(theirs.thumbnail.name).name})

    def test_export_lists_the_photos_of_the_dialog(self):
        image = self.sent_photo()
        messages = build_user_export(self.seller)['conversations'][0]['messages']
        self.assertEqual(messages[-1]['photos'], [f'/api/v1/messages/photos/{image.pk}/'])
