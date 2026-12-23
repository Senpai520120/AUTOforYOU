"""9.2: the seller orders the photos of an ad and turns a photo by 90 degrees."""
import io
from pathlib import Path
from unittest import mock

from django.core.files.base import ContentFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APIClient, APITestCase

from tests.factories import auth_client, make_local_listing, make_user
from tests.test_uploads import use_temp_media

from .models import LocalListing, LocalListingImage
from .photo_hash import photo_hash
from .tests_photos import files_in

ORDER_ERROR = 'Передайте всі фото цього оголошення, кожне по одному разу.'
ROTATE_ERROR = 'Це фото не вдається повернути. Видаліть його та завантажте знову.'


def picture(size=(80, 40)):
    """Red left half, blue right half: a turn is visible in the pixels."""
    img = Image.new('RGB', size, (0, 0, 255))
    img.paste((255, 0, 0), (0, 0, size[0] // 2, size[1]))
    out = io.BytesIO()
    img.save(out, format='JPEG')
    return ContentFile(out.getvalue(), name='p.jpg')


def add_photo(listing, **kw):
    return LocalListingImage.objects.create(listing=listing, image=picture(), thumbnail=picture((20, 10)), **kw)


def url(listing, suffix=''):
    return f'/api/v1/local/listings/{listing.pk}/images/{suffix}'


def read_image(fieldfile):
    with fieldfile.open('rb') as fh:
        img = Image.open(io.BytesIO(fh.read()))
        img.load()
    return img


class Base(APITestCase):
    def setUp(self):
        self.media = use_temp_media(self)
        self.owner = make_user()
        self.listing = make_local_listing(self.owner)
        self.client = auth_client(self.owner)

    def shown(self):
        return [(img.pk, img.is_primary) for img in self.listing.images.all()]

    def status(self):
        self.listing.refresh_from_db()
        return self.listing.status


class PhotoOrderTests(Base):
    def setUp(self):
        super().setUp()
        self.a = add_photo(self.listing, is_primary=True)
        self.b = add_photo(self.listing)
        self.c = add_photo(self.listing)

    def put(self, ids, client=None):
        return (client or self.client).put(url(self.listing, 'order/'), {'ids': ids}, format='json')

    def test_new_photos_go_to_the_end(self):
        self.assertEqual([p.position for p in self.listing.images.all()], [0, 1, 2])

    def test_reorder_sets_order_and_main_photo_and_remoderates(self):
        response = self.put([self.c.pk, self.a.pk, self.b.pk])
        self.assertEqual(response.status_code, 200)
        self.assertEqual([p['id'] for p in response.json()], [self.c.pk, self.a.pk, self.b.pk])
        self.assertEqual(self.shown(), [(self.c.pk, True), (self.a.pk, False), (self.b.pk, False)])
        self.assertEqual(self.status(), LocalListing.Status.PENDING)
        public = self.client.get(f'/api/v1/local/my-listings/{self.listing.pk}/').json()['images']
        self.assertEqual([p['id'] for p in public], [self.c.pk, self.a.pk, self.b.pk])

    def test_same_order_keeps_the_ad_published(self):
        self.assertEqual(self.put([self.a.pk, self.b.pk, self.c.pk]).status_code, 200)
        self.assertEqual(self.status(), LocalListing.Status.ACTIVE)

    def test_incomplete_foreign_or_repeated_ids_are_refused(self):
        foreign = add_photo(make_local_listing(self.owner))
        a, b, c = self.a.pk, self.b.pk, self.c.pk
        for ids in ([c, a], [c, a, foreign.pk], [c, a, b, foreign.pk], [c, c, a, b]):
            with self.subTest(ids=ids):
                response = self.put(ids)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()['detail'], ORDER_ERROR)
        self.assertEqual(self.shown(), [(a, True), (b, False), (c, False)])
        self.assertEqual(self.status(), LocalListing.Status.ACTIVE)

    def test_make_main_moves_the_photo_first(self):
        self.assertEqual(self.client.patch(url(self.listing, f'{self.c.pk}/')).status_code, 200)
        self.assertEqual(self.shown(), [(self.c.pk, True), (self.a.pk, False), (self.b.pk, False)])
        self.assertEqual(self.client.patch(url(self.listing, f'{self.b.pk}/')).status_code, 200)
        # the former main photo stays where the seller saw it
        self.assertEqual(self.shown(), [(self.b.pk, True), (self.c.pk, False), (self.a.pk, False)])

    def test_deleting_the_main_photo_promotes_the_next_in_order(self):
        self.put([self.a.pk, self.c.pk, self.b.pk])
        self.assertEqual(self.client.delete(url(self.listing, f'{self.a.pk}/')).status_code, 204)
        self.assertEqual(self.shown(), [(self.c.pk, True), (self.b.pk, False)])

    def test_guest_gets_401(self):
        self.assertEqual(self.put([self.c.pk, self.a.pk, self.b.pk], APIClient()).status_code, 401)
        self.assertEqual(self.shown()[0][0], self.a.pk)

    def test_someone_else_gets_404(self):
        response = self.put([self.c.pk, self.a.pk, self.b.pk], auth_client(make_user()))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.shown()[0][0], self.a.pk)

    def test_blocked_ad_is_refused(self):
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.BLOCKED)
        self.assertEqual(self.put([self.c.pk, self.a.pk, self.b.pk]).status_code, 403)
        self.assertEqual(self.shown()[0][0], self.a.pk)


class PhotoRotateTests(Base):
    def setUp(self):
        super().setUp()
        self.img = add_photo(self.listing, is_primary=True)

    def rotate(self, client=None, img=None):
        return (client or self.client).post(url(self.listing, f'{(img or self.img).pk}/rotate/'))

    def names(self):
        self.img.refresh_from_db()
        return self.img.image.name, self.img.thumbnail.name

    def test_turns_clockwise_into_new_files_and_removes_the_old(self):
        old = self.names()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.rotate()
        self.assertEqual(response.status_code, 200)
        new = self.names()
        self.assertFalse(set(new) & set(old))
        self.assertEqual(files_in(self.media), sorted(str(Path(name)) for name in new))
        full, thumb = read_image(self.img.image), read_image(self.img.thumbnail)
        self.assertEqual((full.size, thumb.size), ((40, 80), (40, 80)))
        top, bottom = full.getpixel((20, 5)), full.getpixel((20, 75))
        self.assertGreater(top[0], 200)  # the red left half is on top now
        self.assertGreater(bottom[2], 200)
        self.assertNotIn(b'Exif', self.img.image.open('rb').read())
        self.assertTrue(response.json()['image'].endswith(new[0]))
        self.assertEqual(self.status(), LocalListing.Status.PENDING)

    def test_old_files_stay_until_commit(self):
        old = self.names()
        with self.captureOnCommitCallbacks(execute=False):
            self.rotate()
        self.assertTrue(all(self.img.image.storage.exists(name) for name in old))

    def test_hash_follows_the_new_picture(self):
        gradient = Image.effect_mandelbrot((90, 60), (-2, -1.5, 1, 1.5), 50).convert('RGB')
        out = io.BytesIO()
        gradient.save(out, format='JPEG')
        self.img.image = ContentFile(out.getvalue(), name='m.jpg')
        self.img.save()
        before = self.img.image_hash
        self.rotate()
        self.img.refresh_from_db()
        with self.img.image.open('rb') as fh:
            self.assertEqual(self.img.image_hash, photo_hash(fh))
        self.assertNotEqual(self.img.image_hash, before)

    def test_failure_leaves_the_photo_and_no_new_files(self):
        old, before = self.names(), files_in(self.media)
        with mock.patch('local_listings.submission.send_back_to_moderation', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.rotate()
        self.assertEqual(self.names(), old)
        self.assertEqual(files_in(self.media), before)

    def assert_refused(self):
        old, before = self.names(), files_in(self.media)
        response = self.rotate()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['detail'], ROTATE_ERROR)
        self.assertEqual(self.names(), old)
        self.assertEqual(files_in(self.media), before)  # the only copy of the photo
        self.assertEqual(self.status(), LocalListing.Status.ACTIVE)

    def test_broken_file_is_refused(self):
        with open(self.img.image.path, 'wb') as fh:
            fh.write(b'not a picture')
        self.assert_refused()

    def test_missing_file_is_refused(self):
        self.img.image.storage.delete(self.img.image.name)
        self.assert_refused()

    def test_pixel_limit_of_an_upload_applies(self):
        with override_settings(UPLOAD_IMAGE_MAX_PIXELS=100):
            self.assert_refused()

    def test_guest_gets_401(self):
        old = self.names()
        self.assertEqual(self.rotate(APIClient()).status_code, 401)
        self.assertEqual(self.names(), old)

    def test_someone_else_gets_404(self):
        old = self.names()
        self.assertEqual(self.rotate(auth_client(make_user())).status_code, 404)
        self.assertEqual(self.names(), old)

    def test_photo_of_another_ad_gets_404(self):
        other = add_photo(make_local_listing(self.owner))
        self.assertEqual(self.rotate(img=other).status_code, 404)

    def test_blocked_ad_is_refused(self):
        old = self.names()
        LocalListing.objects.filter(pk=self.listing.pk).update(status=LocalListing.Status.BLOCKED)
        self.assertEqual(self.rotate().status_code, 403)
        self.assertEqual(self.names(), old)
