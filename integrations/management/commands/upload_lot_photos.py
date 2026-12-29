"""
Management command: upload_lot_photos

Moves lot photos from external URLs (VehicleImage.source_url) to the main storage
(S3 or local), filling the field VehicleImage.image.

Run ONLY when a storage is configured.
With USE_S3=False the photos are saved to media/ locally (only for tests).

Usage:
  python manage.py upload_lot_photos              # all photos without image
  python manage.py upload_lot_photos --limit 50   # the first 50
  python manage.py upload_lot_photos --dry-run     # show what would be done, do not download

Security (task 1.10, 03-S5): we download only from the hosts in LOT_PHOTO_ALLOWED_HOSTS
(and redirects - also only there, no more than 3), streaming with a cut-off after the byte limit
UPLOAD_IMAGE_MAX_SIZE_MB; the type is determined by content, EXIF is removed, the name is a uuid
(core/uploads.py).
Only https; the host (and the host after a redirect) must not resolve to private/loopback/link-local/
reserved/multicast; one common deadline per photo. The checks themselves are in core/safe_download.py.
An empty LOT_PHOTO_ALLOWED_HOSTS - the command downloads nothing.

⚠ S3 transfer of photos is prompt 7. For production set S3_BUCKET_NAME, AWS_ACCESS_KEY_ID,
  AWS_SECRET_ACCESS_KEY (and S3_REGION) in .env.
"""

import io

import httpx
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.safe_download import DownloadRejected, download_limited, make_client
from core.uploads import ImageUploadError, default_max_bytes, sanitize_image
from vehicles.models import VehicleImage


class Command(BaseCommand):
    help = 'Downloads lot photos from source_url and saves them to storage (S3 or local).'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=0, help='Maximum photos per run (0=all)')
        parser.add_argument('--dry-run', action='store_true', help='Show the list without downloading')

    def handle(self, *args, **options):
        from core.modules import module_enabled
        if not module_enabled('lots'):
            raise CommandError('The lots module is frozen (LOTS_ENABLED=false). Photo transfer is disabled.')
        allowed_hosts = list(getattr(settings, 'LOT_PHOTO_ALLOWED_HOSTS', []) or [])
        if not allowed_hosts:
            self.stdout.write(self.style.WARNING(
                'Lot photo transfer is not configured: LOT_PHOTO_ALLOWED_HOSTS is empty. Nothing was downloaded.'
            ))
            return

        use_s3 = getattr(settings, 'USE_S3', False)
        storage_label = 'S3' if use_s3 else 'local folder media/'

        qs = VehicleImage.objects.filter(source_url__gt='', image='').order_by('id')
        limit = options['limit']
        if limit:
            qs = qs[:limit]

        total = qs.count()
        if total == 0:
            self.stdout.write(self.style.SUCCESS('No photos to transfer.'))
            return

        self.stdout.write(f'Found {total} photos to transfer → {storage_label}')

        if options['dry_run']:
            for img in qs:
                self.stdout.write(f'  [dry-run] #{img.pk}: {img.source_url}')
            return

        max_bytes = default_max_bytes()
        ok = 0
        fail = 0
        with make_client() as client:
            for img in qs:
                try:
                    data = download_limited(client, img.source_url, allowed_hosts, max_bytes)
                    content = sanitize_image(io.BytesIO(data), max_bytes=max_bytes)
                    img.image.save(content.name, content, save=True)
                    ok += 1
                    self.stdout.write(f'  ✓ #{img.pk} → {img.image.name}')
                except (DownloadRejected, ImageUploadError, httpx.HTTPError, OSError) as exc:
                    fail += 1
                    self.stdout.write(self.style.WARNING(f'  ✗ #{img.pk} {img.source_url}: {exc}'))

        style = self.style.SUCCESS if fail == 0 else self.style.WARNING
        self.stdout.write(style(f'Done: {ok} succeeded, {fail} errors.'))
