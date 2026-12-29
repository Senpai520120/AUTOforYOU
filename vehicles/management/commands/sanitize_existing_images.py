"""
Management command: sanitize_existing_images (task 1.10)

Runs photos already uploaded through core.uploads.sanitize_image: a new uuid name,
without EXIF/GPS. Tracking photos also move from the public media/ to the private
storage (PRIVATE_MEDIA_ROOT). Models: LocalListingImage.image, VehicleImage.image,
TrackingEvent.photo. The legacy Car.image is not touched.

By default — only the plan (dry-run), nothing changes:
  python manage.py sanitize_existing_images
To execute:
  python manage.py sanitize_existing_images --apply
Broken/non-images only go into the report; delete their file and clear the field:
  python manage.py sanitize_existing_images --apply --delete-invalid

The old file is deleted only after the new one is saved successfully and the row is updated.
A missing file — into the report, without a crash. The byte limit is not applied (the files already
lie there), the pixel limit is.
"""
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand

from core.uploads import SANITIZED_NAME_RE, ImageUploadError, sanitize_image

BATCH = 200


def _targets():
    from local_listings.models import LocalListingImage
    from shipments.models import TrackingEvent
    from vehicles.models import VehicleImage

    return [(LocalListingImage, 'image'), (VehicleImage, 'image'), (TrackingEvent, 'photo')]


class Command(BaseCommand):
    help = 'Cleans already uploaded photos of EXIF and renames them to uuid (dry-run by default).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Apply the changes (without the flag — only the plan).')
        parser.add_argument('--dry-run', action='store_true', help='Only the plan (default behavior).')
        parser.add_argument('--delete-invalid', action='store_true',
                            help='With --apply: delete files that are not a valid image.')

    def handle(self, *args, **options):
        apply = options['apply'] and not options['dry_run']
        delete_invalid = apply and options['delete_invalid']
        if not apply:
            self.stdout.write('Dry-run mode: nothing changes. To execute: --apply.')

        totals = {'clean': 0, 'done': 0, 'missing': 0, 'invalid': 0, 'deleted': 0}
        for model, field_name in _targets():
            self._process_model(model, field_name, apply, delete_invalid, totals)

        self.stdout.write(self.style.SUCCESS(
            f"Total processed: {totals['done']}, already clean {totals['clean']}, "
            f"no file {totals['missing']}, broken {totals['invalid']} (deleted {totals['deleted']})."
        ))

    def _process_model(self, model, field_name, apply, delete_invalid, totals):
        label = f'{model._meta.label}.{field_name}'
        field = model._meta.get_field(field_name)
        target = field.storage
        qs = (model.objects.exclude(**{f'{field_name}__isnull': True}).exclude(**{field_name: ''})
              .order_by('pk').only('pk', field_name))
        for obj in qs.iterator(chunk_size=BATCH):
            name = getattr(obj, field_name).name
            source = self._locate(name, target)
            if source is None:
                totals['missing'] += 1
                self.stdout.write(self.style.WARNING(f'  [no file] {label} #{obj.pk}: {name}'))
                continue
            basename = name.rsplit('/', 1)[-1]
            if source is target and SANITIZED_NAME_RE.match(basename):
                totals['clean'] += 1
                continue
            try:
                with source.open(name, 'rb') as fh:
                    content = sanitize_image(fh, enforce_size=False)
            except ImageUploadError as exc:
                totals['invalid'] += 1
                self.stdout.write(self.style.WARNING(f'  [broken] {label} #{obj.pk}: {name} — {exc}'))
                if delete_invalid:
                    source.delete(name)
                    model.objects.filter(pk=obj.pk).update(**{field_name: ''})
                    totals['deleted'] += 1
                continue

            if not apply:
                totals['done'] += 1
                self.stdout.write(f'  [plan] {label} #{obj.pk}: {name} → EXIF cleanup, uuid name')
                continue

            new_name = target.save(field.generate_filename(obj, content.name), content)
            model.objects.filter(pk=obj.pk).update(**{field_name: new_name})
            # The old file — only after the new one is saved and the row is updated.
            if not (source is target and new_name == name):
                source.delete(name)
            totals['done'] += 1
            self.stdout.write(f'  ✓ {label} #{obj.pk}: {name} → {new_name}')

    @staticmethod
    def _locate(name, target):
        if target.exists(name):
            return target
        # Photos of tracking before 1.10 were in the public media/: move them to the private storage.
        if target is not default_storage and default_storage.exists(name):
            return default_storage
        return None
