"""Demo C2C listings with real photos for the local stand.

Works only with DEMO_SEED_ALLOWED=true (do not set it in production). Photos are taken from --photos-dir
(files `<slug>-1.jpg`, `<slug>-2.jpg`; they are not in the repository: CC BY-SA licenses). The optional
CREDITS.txt (columns separated by TAB: file, license, link) gives an attribution link in the description.
Idempotent: the key is (demo seller, make, model, year); a repeated run extends the expired ones.
`--clear` deletes only `[DEMO]` listings.
"""
import os
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import get_random_string

from core.uploads import ImageUploadError, make_thumbnail, max_bytes_from_setting, sanitize_image
from local_listings.models import City, LocalListing, LocalListingImage
from local_listings.services import expiry_days
from local_listings.status import Trigger, change_status
from vehicles.catalog import adopt_listing_texts
from vehicles.models import VehicleMake, VehicleModel

DEMO_PREFIX = '[DEMO]'
DEMO_EMAIL = 'demo-seller@demo.test'
DEMO_PHONE = '+380500000123'

L = LocalListing
# photo slug, make, model, year, mileage, cc, fuel, gearbox, body, price, currency, note
DEMO_CARS = [
    ('toyota-camry-xv70', 'Toyota', 'Camry', 2019, 62000, 2500, L.FuelType.PETROL, L.Transmission.AUTO,
     L.BodyType.SEDAN, '21500', 'USD', ''),
    ('volkswagen-golf-vii', 'Volkswagen', 'Golf', 2017, 98000, 1400, L.FuelType.PETROL, L.Transmission.MANUAL,
     L.BodyType.HATCHBACK, '520000', 'UAH', ''),
    ('skoda-octavia-iii', 'Skoda', 'Octavia', 2018, 143000, 1600, L.FuelType.DIESEL, L.Transmission.ROBOT,
     L.BodyType.HATCHBACK, '14200', 'USD', ''),
    ('ford-focus-iii', 'Ford', 'Focus', 2016, 121000, 1600, L.FuelType.PETROL, L.Transmission.MANUAL,
     L.BodyType.HATCHBACK, '8900', 'EUR', ''),
    ('hyundai-tucson-tl', 'Hyundai', 'Tucson', 2018, 87000, 2000, L.FuelType.PETROL, L.Transmission.AUTO,
     L.BodyType.SUV, '19800', 'USD', ''),
    ('kia-sportage-ql', 'Kia', 'Sportage', 2019, 91000, 1700, L.FuelType.DIESEL, L.Transmission.AUTO,
     L.BodyType.SUV, '780000', 'UAH', ''),
    ('renault-megane-iv', 'Renault', 'Megane', 2018, 110000, 1500, L.FuelType.DIESEL, L.Transmission.MANUAL,
     L.BodyType.HATCHBACK, '11900', 'USD', ''),
    ('nissan-leaf-ze1', 'Nissan', 'Leaf', 2019, 54000, None, L.FuelType.ELECTRIC, L.Transmission.AUTO,
     L.BodyType.HATCHBACK, '15500', 'USD', 'Електро, батарея 40 кВт·год.'),
    ('tesla-model-3', 'Tesla', 'Model 3', 2021, 38000, None, L.FuelType.ELECTRIC, L.Transmission.AUTO,
     L.BodyType.SEDAN, '29900', 'USD', 'Електро.'),
    ('bmw-f30', 'BMW', '320d (F30)', 2016, 156000, 2000, L.FuelType.DIESEL, L.Transmission.AUTO,
     L.BodyType.SEDAN, '16800', 'USD', ''),
    # The same models in other years: photos are shared by slug, so no extra files are needed.
    ('toyota-camry-xv70', 'Toyota', 'Camry', 2021, 41000, 2500, L.FuelType.HYBRID, L.Transmission.CVT,
     L.BodyType.SEDAN, '27800', 'USD', 'Гібрид.'),
    ('volkswagen-golf-vii', 'Volkswagen', 'Golf', 2014, 167000, 1600, L.FuelType.DIESEL, L.Transmission.MANUAL,
     L.BodyType.HATCHBACK, '9700', 'EUR', ''),
    ('skoda-octavia-iii', 'Skoda', 'Octavia', 2015, 189000, 2000, L.FuelType.DIESEL, L.Transmission.ROBOT,
     L.BodyType.HATCHBACK, '490000', 'UAH', ''),
    ('ford-focus-iii', 'Ford', 'Focus', 2013, 158000, 2000, L.FuelType.PETROL, L.Transmission.ROBOT,
     L.BodyType.HATCHBACK, '7600', 'USD', ''),
    ('hyundai-tucson-tl', 'Hyundai', 'Tucson', 2016, 124000, 1700, L.FuelType.DIESEL, L.Transmission.MANUAL,
     L.BodyType.SUV, '690000', 'UAH', ''),
    ('kia-sportage-ql', 'Kia', 'Sportage', 2017, 118000, 2000, L.FuelType.PETROL, L.Transmission.AUTO,
     L.BodyType.SUV, '17300', 'USD', ''),
    ('renault-megane-iv', 'Renault', 'Megane', 2016, 149000, 1500, L.FuelType.DIESEL, L.Transmission.ROBOT,
     L.BodyType.HATCHBACK, '9200', 'EUR', ''),
    ('nissan-leaf-ze1', 'Nissan', 'Leaf', 2018, 73000, None, L.FuelType.ELECTRIC, L.Transmission.AUTO,
     L.BodyType.HATCHBACK, '560000', 'UAH', 'Електро, батарея 40 кВт·год.'),
    ('tesla-model-3', 'Tesla', 'Model 3', 2019, 82000, None, L.FuelType.ELECTRIC, L.Transmission.AUTO,
     L.BodyType.SEDAN, '22400', 'USD', 'Електро.'),
    ('bmw-f30', 'BMW', '320d (F30)', 2013, 212000, 2000, L.FuelType.DIESEL, L.Transmission.MANUAL,
     L.BodyType.SEDAN, '12900', 'USD', ''),
]


def require_demo_allowed():
    """Safety fuse: demo data must not reach production."""
    if os.environ.get('DEMO_SEED_ALLOWED', '').strip().lower() != 'true':
        raise CommandError(
            'DEMO_SEED_ALLOWED is not true: the command is allowed only for a local/test stand.'
        )


def _read_credits(photos_dir: Path) -> dict:
    """{file name: (license, link)}; no file or a broken line — skipped."""
    path = photos_dir / 'CREDITS.txt'
    result = {}
    if not path.is_file():
        return result
    for line in path.read_text(encoding='utf-8').splitlines()[1:]:
        parts = line.split('\t')
        if len(parts) >= 3:
            result[parts[0].strip()] = (parts[1].strip(), parts[2].strip())
    return result


class Command(BaseCommand):
    help = 'Creates 20 demo listings [DEMO] with photos (only DEMO_SEED_ALLOWED=true).'

    def add_arguments(self, parser):
        parser.add_argument('--photos-dir', required=True, help='Photo folder: <slug>-1.jpg, <slug>-2.jpg')
        parser.add_argument('--clear', action='store_true', help='Delete only [DEMO] listings and their photos')

    def handle(self, *args, **options):
        require_demo_allowed()
        photos_dir = Path(options['photos_dir'])
        if not photos_dir.is_dir():
            raise CommandError(f'Photo folder not found: {photos_dir}')

        if options['clear']:
            with transaction.atomic():
                deleted = 0
                for listing in LocalListing.objects.filter(description__startswith=DEMO_PREFIX):
                    listing.delete()  # photo records by cascade, files — by the post_delete signal
                    deleted += 1
            self.stdout.write(f'deleted: {deleted}')
            return

        cities = list(City.objects.filter(is_active=True, region__is_active=True, is_major=True)
                      .select_related('region').order_by('pk')[:5])
        if not cities:
            cities = list(City.objects.filter(is_active=True, region__is_active=True)
                          .select_related('region').order_by('pk')[:5])
        if not cities:
            raise CommandError('No cities in the DB: run seed_regions first.')

        credits = _read_credits(photos_dir)
        created = existed = photos = 0
        with transaction.atomic():
            seller = self._seller()
            for i, spec in enumerate(DEMO_CARS):
                listing, is_new = self._listing(seller, spec, cities[i % len(cities)], photos_dir, credits)
                created += is_new
                existed += not is_new
                if not listing.images.exists():
                    photos += self._photos(listing, photos_dir, spec[0])
            adopt_listing_texts(seller.local_listings.all(), VehicleMake, VehicleModel)  # 8.1
        self.stdout.write(f'created: {created}, was: {existed}, photos: {photos}')

    def _seller(self):
        user_model = get_user_model()
        user = user_model.objects.filter(email=DEMO_EMAIL).first()
        if user is None:
            user = user_model.objects.create_user(
                email=DEMO_EMAIL, password=get_random_string(32), first_name='Демо', last_name='Продавець',
                is_email_verified=True, verified_phone=DEMO_PHONE, phone_verified_at=timezone.now(),
            )
        return user

    def _listing(self, seller, spec, city, photos_dir, credits):
        slug, make, model, year, mileage, cc, fuel, gearbox, body, price, currency, note = spec
        existing = LocalListing.objects.filter(owner=seller, make=make, model=model, year=year).first()
        if existing is not None:
            self._revive(existing)
            return existing, False
        links = [
            f'{credits[name][1]} ({credits[name][0]})'
            for name in (f'{slug}-1.jpg', f'{slug}-2.jpg') if name in credits
        ]
        description = (
            f'{DEMO_PREFIX} Тестове оголошення, фото: Wikimedia Commons, ліцензія в CREDITS. '
            f'{note}'.strip()
        )
        if links:
            description += '\nДжерело фото: ' + '; '.join(links)
        now = timezone.now()
        listing = LocalListing.objects.create(
            owner=seller, make=make, model=model, year=year, mileage_km=mileage, engine_cc=cc,
            fuel_type=fuel, transmission=gearbox, body_type=body, condition=L.Condition.USED,
            price=Decimal(price), currency=currency, price_type=L.PriceType.NEGOTIABLE,
            region=city.region, city=city, description=description, status=L.Status.ACTIVE,
            seller_type=L.SellerType.PRIVATE, contact_phone=seller.verified_phone or DEMO_PHONE,
            moderated_at=now, agreed_to_rules=True, agreed_to_rules_at=now,
            legal_confirmed=True, legal_confirmed_at=now,
        )
        return listing, True

    def _revive(self, listing):
        """Expired demo ads disappear from the catalogue, so a repeated run brings them back."""
        if listing.status != L.Status.EXPIRED:
            return
        listing.expires_at = timezone.now() + timedelta(days=expiry_days())
        listing.expiry_warned = listing.expiry_final_warned = False
        change_status(
            listing, L.Status.ACTIVE, Trigger.DEMO_SEED,
            update_fields=['expires_at', 'expiry_warned', 'expiry_final_warned'],
        )

    def _photos(self, listing, photos_dir, slug) -> int:
        max_bytes = max_bytes_from_setting('LOCAL_LISTING_PHOTO_MAX_SIZE_MB')
        max_side = int(settings.LOCAL_LISTING_PHOTO_MAX_SIDE)
        thumb_side = int(settings.LOCAL_LISTING_THUMB_MAX_SIDE)
        count = 0
        for n in (1, 2):
            path = photos_dir / f'{slug}-{n}.jpg'
            if not path.is_file():
                continue
            try:
                with open(path, 'rb') as fh:
                    f = File(fh, name=path.name)
                    content = sanitize_image(f, max_bytes=max_bytes, max_side=max_side)
                thumb = make_thumbnail(content, max_side=thumb_side)
            except ImageUploadError as exc:
                raise CommandError(f'{path.name}: {exc}') from exc
            LocalListingImage.objects.create(
                listing=listing, image=content, thumbnail=thumb, is_primary=(count == 0),
            )
            count += 1
        return count
