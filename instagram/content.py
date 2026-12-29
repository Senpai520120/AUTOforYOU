"""What leaves the server for one ad (task 5.6): the caption and the photo. Public data only."""
import io
import math
import re

from django.conf import settings
from django.core import signing
from PIL import Image, ImageOps

from core.links import site_url
from instagram.provider import public_site_url
from local_listings.antispam import detect_contacts

CAPTION_MAX = 2200
MIN_WIDTH, MAX_WIDTH = 320, 1440
MIN_RATIO, MAX_RATIO = 0.8, 1.91  # width / height: 4:5 .. 1.91:1
JPEG_QUALITY = 85
# What `caption` reads of the ad: a change of any of these replaces the post (a test compares).
CAPTION_FIELDS = ('make', 'model', 'year', 'mileage_km', 'price', 'currency', 'city_id')
_PHOTO_SALT = 'instagram.photo'
# make/model are free text: a VIN (17 chars) or a Ukrainian plate must not reach a post.
_IDENTIFIER_RE = re.compile(
    r'\b[A-HJ-NPR-Z0-9]{17}\b|\b[A-ZА-ЯІ]{2}[\s-]?\d{4}[\s-]?[A-ZА-ЯІ]{2}\b', re.IGNORECASE,
)


def has_private_text(listing) -> bool:
    title = f'{listing.make} {listing.model}'
    return bool(listing.has_contact_in_text or detect_contacts(title) or _IDENTIFIER_RE.search(title))


def fingerprint(listing) -> str:
    """Changes of these replace the post: an old price or photo must not stay on Instagram."""
    image = _main_image(listing)
    return f'{listing.price:.2f}|{listing.currency}|{listing.make}|{listing.model}|{image.pk if image else ""}'


def details(listing) -> str:
    """The rest of what the caption shows. Kept apart from `fingerprint`: posts made before have none."""
    return f'{listing.year}|{listing.mileage_km}|{listing.city_id}'


def is_outdated(post, listing) -> bool:
    """The text or the photo sent for `post` no longer matches the ad."""
    return post.fingerprint != fingerprint(listing) or bool(post.details and post.details != details(listing))


def listing_url(listing_id: int) -> str:
    return site_url(f'/local/{listing_id}')


def _plain(text: str) -> str:
    """User text without characters that would become mentions or hashtags."""
    return ' '.join(text.replace('@', ' ').replace('#', ' ').split())


def title(listing) -> str:
    return f'{_plain(listing.make)} {_plain(listing.model)} {listing.year}'


def _number(value) -> str:
    return f'{value:,}'.replace(',', ' ')


def caption(listing) -> str:
    price = listing.price
    amount = _number(int(price)) if price == int(price) else f'{price:,.2f}'.replace(',', ' ')
    lines = [
        title(listing),
        f'Пробіг: {_number(listing.mileage_km)} км',
        f'Ціна: {amount} {listing.currency}',
        f'Місто: {listing.city.name}',
    ]
    tail = f'\n\n{listing_url(listing.pk)}'
    return '\n'.join(lines)[:CAPTION_MAX - len(tail)] + tail


def _main_image(listing):
    images = [img for img in listing.images.all() if img.image or img.thumbnail]
    return next((i for i in images if i.is_primary), images[0]) if images else None


def photo_of(listing):
    """The uploaded primary photo (its thumbnail if only that exists) or None. `source_url` is never used."""
    img = _main_image(listing)
    return (img.image or img.thumbnail) if img else None


def instagram_jpeg(source) -> bytes:
    """JPEG within Instagram limits: white margins instead of cropping, no EXIF or other metadata."""
    with Image.open(source) as original:
        image = ImageOps.exif_transpose(original).convert('RGBA')
    width, height = image.size
    canvas_width = max(width, math.ceil(height * MIN_RATIO))
    canvas_height = max(height, math.ceil(width / MAX_RATIO))
    out_width = min(max(canvas_width, MIN_WIDTH), MAX_WIDTH)
    scale = out_width / canvas_width
    out_height = min(max(round(canvas_height * scale), math.ceil(out_width / MAX_RATIO)),
                     math.floor(out_width / MIN_RATIO))
    fitted = image.resize((min(out_width, max(1, round(width * scale))), min(out_height, max(1, round(height * scale)))),
                          Image.Resampling.LANCZOS)
    canvas = Image.new('RGB', (out_width, out_height), 'white')
    canvas.paste(fitted, ((out_width - fitted.width) // 2, (out_height - fitted.height) // 2), mask=fitted)
    buffer = io.BytesIO()
    canvas.save(buffer, format='JPEG', quality=JPEG_QUALITY)
    return buffer.getvalue()


def photo_token(post_id: int) -> str:
    return signing.dumps(post_id, salt=_PHOTO_SALT)


def post_id_from_token(token: str) -> int | None:
    """None for a forged or expired token."""
    try:
        return signing.loads(token, salt=_PHOTO_SALT, max_age=settings.INSTAGRAM_PHOTO_URL_TTL)
    except signing.BadSignature:
        return None


def photo_url(post_id: int) -> str:
    from django.urls import reverse

    return f'{public_site_url()}{reverse("instagram-photo", args=[photo_token(post_id)])}'
