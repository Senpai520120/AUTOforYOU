"""Common test data factories (task 0.6, 13-Q12).

Simple functions without third-party dependencies. Do not create new local `_make_user` /
`_auth_client` in tests — use this module.
"""
import io
import itertools
import random

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from listings.models import Listing
from local_listings.models import City, LocalListing, Region
from users.jwt import VersionedRefreshToken
from users.models import ExternalIdentity
from vehicles.models import Vehicle

TEST_PASSWORD = 'testpass123'

_counter = itertools.count(1)


def _next():
    return next(_counter)


def make_user(email=None, *, verified=True, password=TEST_PASSWORD, **kw):
    """Regular user. By default the email is confirmed (verified=False means unconfirmed)."""
    if email is None:
        email = f'user{_next()}@test.com'
    kw.setdefault('is_email_verified', verified)
    return get_user_model().objects.create_user(email=email, password=password, **kw)


def make_telegram_account(subject, **kw):
    """An account without an email and a password, signing in through this Telegram (9.94)."""
    user = get_user_model().objects.create_user_without_email(**kw)
    ExternalIdentity.objects.create(user=user, provider='telegram', subject=str(subject))
    return user


def make_dealer(email=None, **kw):
    """Verified dealer (B2B access)."""
    kw.setdefault('role', 'dealer')
    kw.setdefault('is_verified_dealer', True)
    return make_user(email, **kw)


def make_staff(email=None, superuser=False, **kw):
    """Staff member (is_staff). superuser=True — also a superuser."""
    kw.setdefault('is_staff', True)
    if superuser:
        kw['is_superuser'] = True
    return make_user(email, **kw)


def make_broker(email=None, **kw):
    """Broker: role + group «Брокери» + is_staff (as the admin action does)."""
    from users.services import assign_role
    user = make_user(email, **kw)
    assign_role(user, 'broker')
    return user


def make_moderator(email=None, **kw):
    """Moderator: role + group «Модератори» (permission moderate_locallisting) + is_staff."""
    from users.services import assign_role
    user = make_user(email, **kw)
    assign_role(user, 'moderator')
    return user


def make_admin_role(email=None, **kw):
    """Administrator by role: role='admin' + is_staff (without superuser rights)."""
    kw.setdefault('role', 'admin')
    kw.setdefault('is_staff', True)
    return make_user(email, **kw)


def auth_client(user) -> APIClient:
    """APIClient with the user's JWT header."""
    client = APIClient()
    token = VersionedRefreshToken.for_user(user).access_token
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
    return client


def make_region_city():
    """(Region, City) with fixed slugs — a repeated call returns the same objects."""
    region, _ = Region.objects.get_or_create(
        slug='test-region', defaults={'name': 'Тестова область'},
    )
    city, _ = City.objects.get_or_create(
        region=region, slug='test-city', defaults={'name': 'Тестове місто'},
    )
    return region, city


def make_photo(seed=1, side=64, quality=90, name='photo.jpg'):
    """A patterned JPEG upload: the same seed is the same picture at any size or quality."""
    rnd = random.Random(seed)
    cells = bytes(rnd.randrange(256) for _ in range(9 * 8))
    img = Image.frombytes('L', (9, 8), cells).resize((side, side), Image.Resampling.BICUBIC).convert('RGB')
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=quality)
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/jpeg')


def make_local_listing(owner, status=LocalListing.Status.ACTIVE, region=None, city=None, **kw):
    if region is None or city is None:
        region, city = make_region_city()
    defaults = dict(
        make='Toyota', model='Camry', year=2020, mileage_km=50000,
        fuel_type='petrol', transmission='auto', body_type='sedan',
        price='500000', currency='UAH', price_type='fixed',
        region=region, city=city, agreed_to_rules=True,
    )
    defaults.update(kw)
    return LocalListing.objects.create(owner=owner, status=status, **defaults)


def make_vehicle(**kw):
    n = _next()
    defaults = dict(
        make='Toyota', model='Camry', year=2020, vin=f'FACTVIN{n:010d}',
        fuel_type='petrol', engine_cc=2000, mileage_km=50000,
    )
    defaults.update(kw)
    return Vehicle.objects.create(**defaults)


def make_listing(vehicle, seller, channel='retail', status='in_stock', **kw):
    defaults = dict(price=10000, currency='USD')
    defaults.update(kw)
    return Listing.objects.create(
        vehicle=vehicle, seller=seller, channel=channel, status=status, **defaults,
    )


def make_lead(**kw):
    from django.utils import timezone

    from leads.models import Lead
    defaults = dict(name='Тест', phone='+380501234567', consent_at=timezone.now(), partner_consent_at=timezone.now(),
                    source='calculator')
    defaults.update(kw)
    return Lead.objects.create(**defaults)


def nhtsa_response(**fields):
    """Mock of the NHTSA vPIC response (DecodeVinValuesExtended) for `patch('httpx.get')`. ErrorCode defaults to
'0'."""
    from unittest.mock import MagicMock

    row = {'ErrorCode': '0', 'Make': 'HONDA', 'Model': 'Civic', 'ModelYear': '2021'}
    row.update(fields)
    resp = MagicMock()
    resp.json.return_value = {'Results': [row]}
    resp.raise_for_status = MagicMock()
    return resp


def nhtsa_recalls_response(rows=None):
    """Mock of NHTSA `recallsByVehicle` for `patch('httpx.get')`. Default: one campaign."""
    from unittest.mock import MagicMock

    if rows is None:
        rows = [{
            'NHTSACampaignNumber': '13V123000', 'Component': 'FUEL SYSTEM, GASOLINE',
            'Summary': 'Fuel  pump may fail.', 'ReportReceivedDate': '04/09/2013',
            'Manufacturer': 'Ford Motor Company', 'Remedy': 'Dealers will replace the pump.',
        }]
    resp = MagicMock()
    resp.json.return_value = {'Count': len(rows), 'Message': 'Results returned successfully', 'results': rows}
    resp.raise_for_status = MagicMock()
    return resp


def make_pro(user=None, *, status='published', category='avtoelektryk', price_from='500', **kw):
    """Master profile with one service (categories come from the services data migration)."""
    from services.models import ProProfile, ProService, ServiceCategory

    region, city = make_region_city()
    defaults = dict(display_name='Іван Майстер', kind='private', phone='+380501234567', region=region, city=city)
    defaults.update(kw)
    profile = ProProfile.objects.create(user=user or make_user(), status=status, **defaults)
    ProService.objects.create(
        profile=profile, category=ServiceCategory.objects.get(slug=category), price_from=price_from)
    return profile


def make_open_request(author=None, *, category='avtoelektryk', city=None, **kw):
    """Request published to all masters; open for three days by default."""
    from datetime import timedelta

    from django.utils import timezone

    from services.models import OpenRequest, ServiceCategory

    defaults = dict(description='Не заводиться вранці', visit='any')
    defaults.update(kw)
    defaults.setdefault('expires_at', timezone.now() + timedelta(days=3))
    return OpenRequest.objects.create(
        author=author or make_user(), category=ServiceCategory.objects.get(slug=category),
        city=city or make_region_city()[1], **defaults)


def make_offer(request, master=None, **kw):
    from services.models import RequestOffer

    defaults = dict(price_uah='800', price_type='from', text='Подивлюсь сьогодні')
    defaults.update(kw)
    return RequestOffer.objects.create(request=request, master=master or make_pro(), **defaults)


# 8.3: fields a listing POST cannot go without.
REQUIRED_SPECS = {'drive_type': 'front', 'color': 'black', 'customs_cleared': True, 'accident': False}


def make_catalog(make='Toyota', model='Camry'):
    """Catalogue records (8.1), created once per name. Returns (VehicleMake, VehicleModel)."""
    from vehicles.catalog import get_or_create_make, get_or_create_model
    from vehicles.models import VehicleMake, VehicleModel

    make_ref = get_or_create_make(make, VehicleMake)
    return make_ref, get_or_create_model(make_ref, model, VehicleModel)


def catalog_ids(make='Toyota', model='Camry'):
    """`make_id` / `model_id` for a listing POST or PATCH."""
    make_ref, model_ref = make_catalog(make, model)
    return {'make_id': make_ref.pk, 'model_id': model_ref.pk}


def make_subscription(user, max_active_listings=200, days_left=30, **kw):
    """A granted dealer package (9.19) that ends in ``days_left`` days; negative - already ended."""
    from datetime import timedelta
    from decimal import Decimal

    from django.utils import timezone

    from local_listings.models import DealerPlan, DealerSubscription

    plan = DealerPlan.objects.first() or DealerPlan.objects.create(
        name='Пакет дилера', price_uah=Decimal('1000.00'), max_active_listings=200)
    ends_at = timezone.now() + timedelta(days=days_left)
    kw.setdefault('starts_at', ends_at - timedelta(days=30))
    return DealerSubscription.objects.create(
        user=user, plan=plan, plan_name=plan.name, price_uah=plan.price_uah, duration_days=30,
        max_active_listings=max_active_listings, ends_at=ends_at, **kw)
