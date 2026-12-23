"""9.3: the perceptual hash of listing photos."""
import io
import shutil
import tempfile

from django.core.management import call_command
from django.test import TestCase, override_settings
from PIL import Image

from local_listings.models import LocalListingImage
from local_listings.photo_hash import photo_hash
from tests.factories import make_local_listing, make_photo, make_user

_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=_MEDIA)
class PhotoHashTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(_MEDIA, ignore_errors=True)

    def setUp(self):
        self.listing = make_local_listing(make_user())

    def _upload(self, **kw):
        return LocalListingImage.objects.create(listing=self.listing, image=make_photo(**kw))

    def test_resized_and_recompressed_copy_has_the_same_hash(self):
        first = self._upload(seed=7, side=640, quality=95)
        second = self._upload(seed=7, side=200, quality=60)
        self.assertEqual(second.image_hash, first.image_hash)

    def test_stored_hash_is_the_hash_of_the_picture(self):
        self.assertEqual(self._upload(seed=7).image_hash, photo_hash(make_photo(seed=7)))

    def test_different_pictures_differ(self):
        self.assertNotEqual(photo_hash(make_photo(seed=1)), photo_hash(make_photo(seed=2)))

    def test_flat_picture_has_no_hash(self):
        buf = io.BytesIO()
        Image.new('RGB', (64, 64), 'red').save(buf, format='JPEG')
        self.assertEqual(photo_hash(buf), '')

    def test_unreadable_file_has_no_hash(self):
        self.assertEqual(photo_hash(io.BytesIO(b'not a picture')), '')

    def test_command_fills_missing_hashes(self):
        image = self._upload(seed=7)
        LocalListingImage.objects.update(image_hash='')
        call_command('regenerate_listing_photos', '--hashes', stdout=io.StringIO())
        image.refresh_from_db()
        self.assertEqual(image.image_hash, photo_hash(make_photo(seed=7)))
