"""Safe image upload (task 1.10).

One layer for all points where pictures enter the project: the API of C2C photos, the admin,
`Shipment.advance_status(photo=...)`, `upload_lot_photos`, `e2e_seed`.

- `sanitize_image()` — type by content (Pillow, not the client's `content_type` nor the extension), byte and
  pixel limits, `exif_transpose`, re-saving without EXIF/XMP/GPS/ICC, name `uuid4().hex` + the extension
  of the real format.
- `SanitizedImageField` — `ImageField` where each new file passes `sanitize_image()` on save
  (`FieldFile.save`,
  called both by `pre_save` and by a direct `instance.image.save(...)`). Already stored values are not
  touched.
- `validate_image_upload` — the field validator: the admin shows a field error, not a 500.
- `private_media_storage` / `private_file_response` — the private storage (tracking photos) and delivery via
  `X-Accel-Redirect` / `FileResponse` / a signed URL.

`core` is not an application (see ARCHITECTURE.md), it is an ordinary module.
"""
import io
import os
import posixpath
import re
import threading
import warnings
from urllib.parse import quote
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.db.models.fields.files import ImageField, ImageFieldFile
from django.http import FileResponse, Http404, HttpResponse, HttpResponseRedirect
from django.utils.deconstruct import deconstructible
from PIL import Image, ImageFile, ImageOps, UnidentifiedImageError

# Formats the service can re-save. The setting can only narrow the list.
SUPPORTED_FORMATS = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp'}
# Must match the internal location in nginx/templates/locations.conf.template.
X_ACCEL_PREFIX = '/protected-media/'
SANITIZED_NAME_RE = re.compile(r'^[0-9a-f]{32}\.(jpg|png|webp)$')


def _max_pixels():
    return int(getattr(settings, 'UPLOAD_IMAGE_MAX_PIXELS', 25_000_000))


# The global Pillow guard (decompression bomb) - once at import, not on every call:
# > MAX - a warning (for us a refusal), > 2×MAX - an error already in Image.open.
Image.MAX_IMAGE_PIXELS = _max_pixels()


class ImageUploadError(ValueError):
    """The file failed the check. The text is for the user, without internal paths."""


def _mb_to_bytes(mb):
    return int(mb) * 1024 * 1024


def default_max_bytes():
    return _mb_to_bytes(getattr(settings, 'UPLOAD_IMAGE_MAX_SIZE_MB', 8))


def max_bytes_from_setting(setting_name=None):
    """The limit from a named setting (for example LOCAL_LISTING_PHOTO_MAX_SIZE_MB), otherwise the general one."""
    if setting_name:
        value = getattr(settings, setting_name, None)
        if value:
            return _mb_to_bytes(value)
    return default_max_bytes()


def allowed_formats():
    raw = getattr(settings, 'UPLOAD_IMAGE_ALLOWED_FORMATS', None) or list(SUPPORTED_FORMATS)
    return [f for f in (s.strip().upper() for s in raw) if f in SUPPORTED_FORMATS]


def _allowed_human(formats):
    return '/'.join(SUPPORTED_FORMATS[f] for f in formats)


def _read_limited(file, max_bytes):
    size = getattr(file, 'size', None)
    if max_bytes is not None and isinstance(size, int) and size > max_bytes:
        raise ImageUploadError(_too_big(max_bytes))
    if hasattr(file, 'seek'):
        try:
            file.seek(0)
        except (OSError, ValueError):
            pass
    data = file.read() if max_bytes is None else file.read(max_bytes + 1)
    if max_bytes is not None and len(data) > max_bytes:
        raise ImageUploadError(_too_big(max_bytes))
    if not data:
        raise ImageUploadError('Файл порожній.')
    return data


def _too_big(max_bytes):
    return f'Файл завеликий: максимум {max_bytes // (1024 * 1024)} МБ.'


def _target_mode(img, fmt):
    has_alpha = img.mode in ('RGBA', 'LA', 'PA') or 'transparency' in img.info
    if fmt == 'JPEG':
        return 'L' if img.mode == 'L' else 'RGB'
    if has_alpha:
        return 'RGBA'
    if fmt == 'PNG' and img.mode == 'L':
        return 'L'
    return 'RGB'


def sanitize_image(file, *, max_bytes=None, subdir='', enforce_size=True, max_side=None, quarter_turn=False,
                   as_jpeg=False, square=False, min_side=None):
    """Check and re-save the picture. Returns a ContentFile with a safe name.

    max_bytes=None — the general limit UPLOAD_IMAGE_MAX_SIZE_MB; enforce_size=False — no byte limit
    (only for files already lying in sanitize_existing_images). The pixel limit always applies.
    max_side (8.4) — reduce to this maximum side after exif_transpose, without enlarging small ones
    and keeping the proportions; None — no resize (tracking, lots, admin).
    quarter_turn turns the picture 90 degrees clockwise (after exif_transpose).
    as_jpeg stores any format as JPEG, transparent parts on white: a small PNG can grow many times when
    re-encoded.
    square cuts the middle square out (profile photos); min_side refuses a picture whose shorter side is less.
    """
    if enforce_size and max_bytes is None:
        max_bytes = default_max_bytes()
    data = _read_limited(file, max_bytes if enforce_size else None)

    formats = allowed_formats()
    max_pixels = _max_pixels()
    bad_type = f'Файл не є зображенням допустимого формату ({_allowed_human(formats)}).'

    with _decoding, warnings.catch_warnings():
        # DecompressionBombWarning (> MAX_IMAGE_PIXELS) - also a refusal, not a warning.
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        try:
            with Image.open(io.BytesIO(data), formats=formats) as probe:
                probe.verify()
            img = Image.open(io.BytesIO(data), formats=formats)
        except (Image.DecompressionBombError, Image.DecompressionBombWarning):
            raise ImageUploadError(_too_many_pixels(max_pixels)) from None
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError, TypeError, EOFError):
            raise ImageUploadError(bad_type) from None

        fmt = img.format
        if fmt not in formats:
            raise ImageUploadError(bad_type)
        width, height = img.size
        if width < 1 or height < 1:
            raise ImageUploadError(bad_type)
        if width * height > max_pixels:
            raise ImageUploadError(_too_many_pixels(max_pixels))
        if min_side and min(width, height) < min_side:
            raise ImageUploadError(f'Зображення замале: потрібно щонайменше {min_side}×{min_side} пікселів.')
        if getattr(img, 'is_animated', False) or getattr(img, 'n_frames', 1) > 1:
            raise ImageUploadError('Анімовані зображення не підтримуються.')
        if max_side and not quarter_turn:
            img.draft(None, (max_side, max_side))  # JPEG only: decoded at 1/2, 1/4 or 1/8, never below max_side
        try:
            img.load()  # a truncated file fails here, verify() does not catch it
            img = ImageOps.exif_transpose(img)
            if quarter_turn:
                img = img.transpose(Image.Transpose.ROTATE_270)  # Pillow counts counter-clockwise
            mode = _target_mode(img, fmt)
            if img.mode != mode:
                img = img.convert(mode)
            # exif_transpose/convert returned a new Image object (not *ImageFile: no applist, text, file tail).
            # The metadata lives only in info - we clear it; save() below is called without
            # exif=/icc_profile=/pnginfo=/xmp=, and Pillow takes them from info (PNG icc, JPEG/WEBP xmp).
            clean = img if not isinstance(img, ImageFile.ImageFile) else img.copy()
            clean.info = {}
            if square:
                clean = _middle_square(clean)
            if max_side:
                _shrink(clean, max_side)
            if as_jpeg and fmt != 'JPEG':
                clean, fmt = _on_white(clean), 'JPEG'
        except (Image.DecompressionBombError, Image.DecompressionBombWarning):
            raise ImageUploadError(_too_many_pixels(max_pixels)) from None
        except (OSError, SyntaxError, ValueError, TypeError, EOFError):
            raise ImageUploadError('Файл пошкоджений або обрізаний.') from None

    return _to_content(clean, fmt, subdir)


# A picture of 25 MP takes ~100 MB decoded, and a request brings up to ten: one at a time in a process.
_decoding = threading.Lock()


def _middle_square(img):
    side = min(img.size)
    left, top = (img.width - side) // 2, (img.height - side) // 2
    return img.crop((left, top, left + side, top + side))


def _shrink(img, max_side):
    """In place: the maximum side not larger than max_side, no enlarging (Image.thumbnail)."""
    if max(img.size) > int(max_side):
        img.thumbnail((int(max_side), int(max_side)), Image.Resampling.LANCZOS)


def _on_white(img):
    rgba = img.convert('RGBA')
    flat = Image.new('RGB', rgba.size, 'white')
    flat.paste(rgba, mask=rgba.getchannel('A'))
    return flat


def _to_content(img, fmt, subdir=''):
    out = io.BytesIO()
    save_kwargs = {}
    if fmt == 'JPEG':
        save_kwargs = {'quality': int(getattr(settings, 'UPLOAD_IMAGE_JPEG_QUALITY', 85)), 'optimize': True}
    elif fmt == 'WEBP':
        save_kwargs = {'quality': int(getattr(settings, 'UPLOAD_IMAGE_JPEG_QUALITY', 85))}
    img.save(out, format=fmt, **save_kwargs)

    name = f'{uuid4().hex}.{SUPPORTED_FORMATS[fmt]}'
    if subdir:
        name = posixpath.join(subdir.strip('/'), name)
    content = ContentFile(out.getvalue(), name=name)
    content.afy_sanitized = True
    return content


def make_thumbnail(file, *, max_side, subdir=''):
    """Thumbnail for lists (8.4): the same format, without EXIF, a uuid name in a subdir.

    ``file`` — an already cleaned sanitize_image ContentFile or a stored field file. The picture is checked
    again
    (type, pixels, animation) via sanitize_image without a byte limit, then reduced to max_side.
    The error is ImageUploadError, as in sanitize_image.
    """
    if hasattr(file, 'seek'):
        file.seek(0)
    content = sanitize_image(file, enforce_size=False, max_side=max_side, subdir=subdir)
    if hasattr(file, 'seek'):
        file.seek(0)
    return content


def _too_many_pixels(max_pixels):
    return f'Зображення завелике за роздільністю: максимум {max_pixels:,} пікселів.'.replace(',', ' ')


# ─── Model field ──────────────────────────────────────────────────────────────

@deconstructible
class UuidUploadTo:
    """upload_to: a subfolder + uuid name. The extension - only from the allowed ones (the name is already
cleaned)."""

    def __init__(self, subdir):
        self.subdir = subdir.strip('/')

    def __call__(self, instance, filename):
        ext = os.path.splitext(filename)[1].lower().lstrip('.')
        if ext not in SUPPORTED_FORMATS.values():
            ext = 'jpg'
        return f'{self.subdir}/{uuid4().hex}.{ext}'

    def __eq__(self, other):
        return isinstance(other, UuidUploadTo) and other.subdir == self.subdir


class SanitizedImageFieldFile(ImageFieldFile):
    def save(self, name, content, save=True):
        # Both FileField.pre_save (admin, objects.create, advance_status) and a direct
        # instance.image.save(...) (upload_lot_photos, e2e_seed) come here.
        if not getattr(content, 'afy_sanitized', False):
            content = sanitize_image(content, max_bytes=max_bytes_from_setting(self.field.max_size_setting))
        super().save(content.name, content, save=save)

    save.alters_data = True


class SanitizedImageField(ImageField):
    """ImageField that passes each new file through sanitize_image()."""

    attr_class = SanitizedImageFieldFile

    def __init__(self, *args, max_size_setting=None, **kwargs):
        # Name of the setting with the limit in MB (for example LOCAL_LISTING_PHOTO_MAX_SIZE_MB); empty - the general
        # one.
        self.max_size_setting = max_size_setting
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        if self.max_size_setting:
            kwargs['max_size_setting'] = self.max_size_setting
        return name, path, args, kwargs

    def validate(self, value, model_instance):
        super().validate(value, model_instance)
        if value and not getattr(value, '_committed', True):
            validate_image_upload(value.file, max_size_setting=self.max_size_setting)


def validate_image_upload(file, max_size_setting=None):
    """Form/field validator on the same service. Saves nothing."""
    if not file or getattr(file, 'afy_sanitized', False):
        return
    try:
        sanitize_image(file, max_bytes=max_bytes_from_setting(max_size_setting))
    except ImageUploadError as exc:
        raise ValidationError(str(exc), code='unsafe_image') from None
    finally:
        if hasattr(file, 'seek'):
            try:
                file.seek(0)
            except (OSError, ValueError):
                pass


# ─── Private storage ──────────────────────────────────────────────────────────

class PrivateMediaStorage(FileSystemStorage):
    """Files outside MEDIA_ROOT; the path is read from PRIVATE_MEDIA_ROOT on every access
    (override_settings works in tests). url() is the internal nginx path; from outside it is a 404."""

    def __init__(self):
        super().__init__(base_url=X_ACCEL_PREFIX)

    @property
    def base_location(self):
        return str(settings.PRIVATE_MEDIA_ROOT)

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    def deconstruct(self):
        return ('core.uploads.PrivateMediaStorage', (), {})


def private_media_storage():
    """Callable for storage= (migrations do not depend on the environment)."""
    if getattr(settings, 'USE_S3', False):
        from storages.backends.s3boto3 import S3Boto3Storage

        # The same private bucket, a separate prefix, only signed URLs.
        # custom_domain=None: the public CDN domain (S3_CUSTOM_DOMAIN) must not give unsigned links.
        extra = {}
        if getattr(settings, 'PRIVATE_S3_BUCKET_NAME', ''):
            extra['bucket_name'] = settings.PRIVATE_S3_BUCKET_NAME  # a separate bucket without a public domain
        return S3Boto3Storage(**extra, location='private', default_acl='private', querystring_auth=True, custom_domain=None,
                              querystring_expire=int(getattr(settings, 'PRIVATE_MEDIA_URL_EXPIRE', 300)),
                              file_overwrite=False)
    return PrivateMediaStorage()


def private_file_response(fieldfile):
    """Response with a private file. The permissions are checked by the calling view."""
    storage = fieldfile.storage
    name = fieldfile.name
    if not isinstance(storage, FileSystemStorage):
        return HttpResponseRedirect(storage.url(name))  # signed S3 URL with a short lifetime
    if not storage.exists(name):
        raise Http404
    ext = os.path.splitext(name)[1].lower().lstrip('.')
    content_type = {'jpg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}.get(ext)
    if content_type is None:
        # Files before sanitize_existing_images: we do not serve them as inline content of an unknown type.
        content_type = 'application/octet-stream'
    if getattr(settings, 'PRIVATE_MEDIA_USE_X_ACCEL', False):
        response = HttpResponse(content_type=content_type)
        response['X-Accel-Redirect'] = X_ACCEL_PREFIX + quote(name)
    else:
        response = FileResponse(storage.open(name, 'rb'), content_type=content_type)
    disposition = 'inline' if content_type.startswith('image/') else 'attachment'
    response['Content-Disposition'] = f'{disposition}; filename="{posixpath.basename(name)}"'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store'
    return response
