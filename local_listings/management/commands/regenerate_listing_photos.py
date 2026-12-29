"""Thumbnails (and, optionally, reduced originals) for already uploaded listing photos (task 8.4).

    python manage.py regenerate_listing_photos [--dry-run] [--batch N] [--resize-originals] [--hashes]

- without flags: a thumbnail is created only where there is none (a repeated run does nothing);
- ``--resize-originals``: an original larger than LOCAL_LISTING_PHOTO_MAX_SIDE is re-saved reduced,
  the old file is deleted only after the new one is successfully written;
- ``--hashes`` (9.3): compute the hash of photos uploaded before the moderator hints appeared;
- broken files go into the report and are not deleted; ``--dry-run`` - counting only.
"""
import io

from django.conf import settings
from django.core.management.base import BaseCommand
from PIL import Image

from core.uploads import ImageUploadError, make_thumbnail, sanitize_image
from local_listings.models import LocalListingImage
from local_listings.photo_hash import photo_hash


class Command(BaseCommand):
    help = 'Create thumbnails (and optionally shrink originals) for listing photos.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument('--batch', type=int, default=200)
        parser.add_argument('--resize-originals', action='store_true')
        parser.add_argument('--hashes', action='store_true')

    def handle(self, *args, **opts):
        thumb_side = int(settings.LOCAL_LISTING_THUMB_MAX_SIDE)
        max_side = int(settings.LOCAL_LISTING_PHOTO_MAX_SIDE)
        qs = LocalListingImage.objects.exclude(image='').exclude(image=None).order_by('pk')
        if opts['hashes']:
            qs = qs.filter(image_hash='')
        elif not opts['resize_originals']:
            qs = qs.filter(thumbnail__in=['', None])
        stats = {'thumbs': 0, 'resized': 0, 'skipped': 0}
        broken = []
        for img in qs.iterator(chunk_size=max(1, opts['batch'])):
            try:
                data = self._read(img.image)  # the file is closed before writing: on Windows an open file cannot be deleted
                if opts['resize_originals'] and self._too_big(data, max_side):
                    if not opts['dry_run']:
                        self._resize_original(img, data, max_side)
                        data = self._read(img.image)
                    stats['resized'] += 1
                if opts['hashes'] and not opts['dry_run']:
                    img.image_hash = photo_hash(io.BytesIO(data))
                    img.save(update_fields=['image_hash'])
                if not img.thumbnail:
                    if not opts['dry_run']:
                        img.thumbnail.save('thumb', make_thumbnail(io.BytesIO(data), max_side=thumb_side), save=False)
                        img.save(update_fields=['thumbnail'])
                    stats['thumbs'] += 1
                else:
                    stats['skipped'] += 1
            except (OSError, ImageUploadError) as exc:
                broken.append(f'#{img.pk} {img.image.name}: {exc}')
        prefix = 'Plan' if opts['dry_run'] else 'Done'
        self.stdout.write(self.style.SUCCESS(
            f'{prefix}: thumbnails {stats["thumbs"]}, originals shrunk {stats["resized"]}, '
            f'already with a thumbnail {stats["skipped"]}, damaged {len(broken)}.'
        ))
        for line in broken:
            self.stdout.write(f'  Damaged (not deleted): {line}')

    @staticmethod
    def _read(fieldfile):
        with fieldfile.open('rb') as fh:
            return fh.read()

    @staticmethod
    def _too_big(data, max_side):
        with Image.open(io.BytesIO(data)) as probe:
            return max(probe.size) > max_side

    @staticmethod
    def _resize_original(img, data, max_side):
        new = sanitize_image(io.BytesIO(data), enforce_size=False, max_side=max_side)
        old_name, storage = img.image.name, img.image.storage
        img.image.save('photo', new, save=False)
        img.save(update_fields=['image'])
        if old_name and old_name != img.image.name:
            storage.delete(old_name)  # only after the new one is successfully written
