"""Seed of test data for e2e (task 0.4).

Works only when E2E_SEED_ALLOWED=true and E2E_PASSWORD is set.
Idempotent: everything is created via get_or_create by email / title / VIN.
All records are marked: users at @e2e.test, listings with the prefix [E2E].
"""
import os
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from users.services import assign_role

E2E_DOMAIN = '@e2e.test'
# SSO-1: the ad_alice account from the Active Directory of the Users & Roles stack (not @e2e.test — see
# _sso_user).
SSO_E2E_EMAIL = 'ad_alice@corp.example.test'
E2E_PREFIX = '[E2E]'
E2E_VIN_PREFIX = 'E2E'
E2E_CONTAINER_PREFIX = 'E2E-'
E2E_PAYMENT_PREFIX = 'E2E-PAY-'  # order_id of seeded payments (4.9, e2e/unsubscribe-payments.spec.ts)

E2E_SITE_SETTINGS = {
    'announcement_text': '[E2E] Оголошення на всіх сторінках',
    'announcement_url': '/calculator',
    'owner_legal_form': 'fop',
    'owner_legal_name': f'{E2E_PREFIX} Тестовий Власник',
    'owner_code': '1234567890',
    'owner_address': 'м. Київ, вул. Тестова, 1',
    'support_email': 'support@e2e.test',
    'privacy_email': 'privacy@e2e.test',
    'phone': '+380500000000',
    'telegram_channel_url': 'https://t.me/e2e_channel',
    'partner_name': f'{E2E_PREFIX} Партнер',
    'about_text': f'{E2E_PREFIX} Ми допомагаємо підібрати та привезти авто зі США.\n\n{E2E_PREFIX} Другий абзац.',
    'lead_response_hours': 4,
    'lead_next_steps': f"{E2E_PREFIX} Менеджер зв'яжеться з вами\n{E2E_PREFIX} Уточнимо бюджет і побажання",
    'listing_check_tips': f"{E2E_PREFIX} Перевірте VIN за базою\n{E2E_PREFIX} Огляньте авто на СТО",
    'listing_moderation_hours': 24,
    'legal_docs_approved': True,
    'legal_docs_updated_at': date(2026, 10, 1),
    'legal_docs_version': '2026-10-01',
}

FIXTURE_PHOTOS = ('car-1.jpg', 'car-2.jpg')


def require_e2e_allowed():
    """Safeguard: e2e commands must not work on production."""
    if os.environ.get('E2E_SEED_ALLOWED', '').strip().lower() != 'true':
        raise CommandError(
            'E2E_SEED_ALLOWED is not true: the command is allowed only for the test stack.'
        )


class Command(BaseCommand):
    help = 'Создаёт тестовые данные для e2e (только E2E_SEED_ALLOWED=true, пароль из E2E_PASSWORD).'

    def handle(self, *args, **options):
        require_e2e_allowed()
        password = os.environ.get('E2E_PASSWORD', '')
        if not password:
            raise CommandError('E2E_PASSWORD is empty: there is no default password.')

        self.created = {}
        self.existing = {}

        # Reference data for calculation and forms (idempotent commands).
        with open(os.devnull, 'w') as sink:
            for name in ('seed_regions', 'seed_rates', 'seed_auction_fees'):
                call_command(name, stdout=sink)
            # 2.18: on a stand with old tiers (without clean) bring the grids to the CSV; on a fresh stand — no-op.
            call_command('seed_auction_fees', '--update', stdout=sink)

        with transaction.atomic():
            users = self._users(password)
            self._local_listings(users['seller'], users['dealer'])
            self._dealer_page(users['dealer'])
            self._lifecycle_listings(users['lifecycle'], users['buyer'])
            self._vehicle_catalog()
            vehicles = self._listings(users['seller'])
            self._shipment(users['buyer'], vehicles['retail'])
            self._conversation(users['buyer'], users['seller'])
            self._direct_writers(password)
            self._payments(users['buyer'], users['seller'])
            self._site_settings()
            self._leads(users['buyer'])
            self._ua_delivery_and_broker()
            self._repair_ranges()
            self._content()
            self._us_states()
            self._landings()
            self._article()
            self._services(users['seller'])
            self._prices()
            self._cases()
            self._blog()
            self._sso_user()

        self.stdout.write('E2E seed: summary (created / already existed)')
        for key in sorted(set(self.created) | set(self.existing)):
            self.stdout.write(f'  {key}: {self.created.get(key, 0)} / {self.existing.get(key, 0)}')

    def _note(self, key, created):
        bucket = self.created if created else self.existing
        bucket[key] = bucket.get(key, 0) + 1

    def _users(self, password):
        User = get_user_model()
        spec = {
            # 4.10: buyer and seller submit listings in e2e — the phone is confirmed; dealer — not
            # (e2e/phone-verify.spec.ts)
            'buyer': {'role': 'buyer', 'verified_phone': '+380670000002', 'phone_verified_at': timezone.now()},
            'seller': {'role': 'buyer', 'verified_phone': '+380670000001', 'phone_verified_at': timezone.now()},
            'dealer': {'role': 'dealer', 'is_verified_dealer': True},
            # 4.3b: owner of the mutating lifecycle listings (e2e/c2c-lifecycle.spec.ts), keeps the seller's cabinet short
            'lifecycle': {'role': 'buyer', 'verified_phone': '+380670000003', 'phone_verified_at': timezone.now()},
            'staff': {'role': 'buyer', 'is_staff': True},
            'broker': {'role': 'broker', 'is_staff': True},
            # 4.8: approves ads in the admin (e2e/helpers/moderation.ts)
            'moderator': {},
            # a self-appointed admin role without is_staff and without verification: regression 09-S2
            'fakeadmin': {'role': 'admin'},
        }
        result = {}
        for name, extra in spec.items():
            user, created = User.objects.get_or_create(
                email=f'{name}{E2E_DOMAIN}',
                defaults={**extra, 'is_email_verified': True},
            )
            if created:
                user.set_password(password)
                user.save()
            self._note('users', created)
            result[name] = user
        assign_role(result['moderator'], User.Role.MODERATOR)  # the group is what gives the right to moderate
        return result

    def _dealer_page(self, dealer):
        """9.21: the published page of the dealer (e2e/dealer-page.spec.ts); the dealer's ad makes it indexable."""
        from local_listings.models import DealerPage, DealerPageStatus, LocalListing

        ad = LocalListing.objects.filter(owner=dealer, description__startswith=E2E_PREFIX).first()
        _, created = DealerPage.objects.update_or_create(
            user=dealer,
            defaults={
                'slug': 'e2e-avtosalon', 'name': f'{E2E_PREFIX} Автосалон', 'city': ad.city,
                'address': 'вул. Тестова, 1', 'working_hours': 'Пн-Пт 9-18', 'description': 'Тестовий салон.',
                'status': DealerPageStatus.PUBLISHED,
            },
        )
        self._note('dealer_pages', created)

    def _direct_writers(self, password):
        """9.71: verified accounts that have written to nobody, one per mobile project and retry.

        e2e/direct-messages.spec.ts needs the window of the first message each run, so their dialogs are removed.
        """
        from messaging.models import Conversation

        User = get_user_model()
        for project in ('mobile-chrome', 'mobile-safari'):
            for retry in range(3):
                user, created = User.objects.get_or_create(
                    email=f'writer-{project}-{retry}{E2E_DOMAIN}', defaults={'is_email_verified': True})
                if created:
                    user.set_password(password)
                    user.save()
                self._note('users', created)
                Conversation.objects.filter(initiator=user, direct_key__isnull=False).delete()

    def _sso_user(self):
        """User for the @sso scenario (frontend/e2e/sso.spec.ts), only when OIDC_ENABLED.

        An exception to the `@e2e.test` rule: the email must match the ad_alice account in AD, otherwise SSO
        will not find it. No password (login only via Keycloak); e2e_cleanup does not touch it.
        """
        if not settings.OIDC_ENABLED:
            return
        user, created = get_user_model().objects.get_or_create(
            email=SSO_E2E_EMAIL, defaults={'role': 'buyer', 'is_email_verified': True},
        )
        if created:
            user.set_unusable_password()
            user.save(update_fields=['password'])
        self._note('sso_users', created)

    def _photo_bytes(self, name):
        path = settings.BASE_DIR / 'frontend' / 'e2e' / 'fixtures' / name
        try:
            return path.read_bytes()
        except OSError:
            self.stderr.write(f'Photo {path} not found, the listing is created without a photo.')
            return None

    def _local_listings(self, seller, dealer):
        from local_listings.models import City, LocalListing, LocalListingImage, Region

        region = Region.objects.order_by('id').first()
        city = City.objects.filter(region=region).order_by('id').first() if region else None
        if not city:
            raise CommandError('No regions/cities: seed_regions did not run.')
        private, dealer_type = LocalListing.SellerType.PRIVATE, LocalListing.SellerType.DEALER
        spec = (
            (seller, 'Skoda', 'Octavia', LocalListing.Status.ACTIVE, FIXTURE_PHOTOS[0], dealer_type),
            (seller, 'Toyota', 'Camry', LocalListing.Status.PENDING, FIXTURE_PHOTOS[1], private),
            # 8.6: an active listing of a verified dealer — the badge «Перевірений дилер» (e2e/c2c-seller-trust.spec.ts)
            (dealer, 'Ford', 'Focus', LocalListing.Status.ACTIVE, FIXTURE_PHOTOS[0], dealer_type),
        )
        for owner, make, model, status, photo, seller_type in spec:
            # LocalListing has no title: the [E2E] marker goes into the description,
            # get_or_create and cleanup use it too.
            marker = f'{E2E_PREFIX} {make} {model} ({status})'
            listing, created = LocalListing.objects.get_or_create(
                owner=owner, description=marker,
                defaults={
                    'seller_type': seller_type,
                    'make': make, 'model': model, 'year': 2018, 'mileage_km': 120000,
                    'engine_cc': 1600, 'fuel_type': 'petrol', 'transmission': 'auto',
                    'body_type': 'sedan', 'price': Decimal('9000'), 'currency': 'USD',
                    'region': region, 'city': city, 'status': status,
                    'agreed_to_rules': True,
                    # 8.3: e2e/c2c-listing-fields.spec.ts
                    'drive_type': 'front', 'color': 'black', 'customs_cleared': True, 'accident': False,
                    # 4.5a: a number for e2e/c2c-phone.spec.ts (shown to the logged-in user and to a guest after a captcha)
                    'contact_phone': '+380671112233',
                    # 9.57: the badge «від @канал» on the card (e2e/channel-badge.spec.ts)
                    'source_channel': 'afy_e2e_channel' if owner == seller and status == LocalListing.Status.ACTIVE else '',
                },
            )
            if created:
                data = self._photo_bytes(photo)
                if data:
                    img = LocalListingImage(listing=listing, is_primary=True)
                    img.image.save(f'e2e-{photo}', ContentFile(data), save=True)
            self._note('local_listings', created)

        # 4.1: own active listing for e2e/c2c-promotion.spec.ts, so a paid TOP does not reorder shared fixtures.
        marker = f'{E2E_PREFIX} Mazda CX-5 promo (active)'
        promo, created = LocalListing.objects.get_or_create(
            owner=seller, description=marker,
            defaults={
                'seller_type': private, 'make': 'Mazda', 'model': 'CX-5', 'year': 2016,
                'mileage_km': 140000, 'engine_cc': 2000, 'fuel_type': 'petrol', 'transmission': 'auto',
                'body_type': 'suv', 'price': Decimal('11000'), 'currency': 'USD',
                'region': region, 'city': city, 'status': LocalListing.Status.ACTIVE,
                'agreed_to_rules': True, 'contact_phone': '+380671112233',
            },
        )
        if created:
            data = self._photo_bytes(FIXTURE_PHOTOS[1])
            if data:
                img = LocalListingImage(listing=promo, is_primary=True)
                img.image.save(f'e2e-{FIXTURE_PHOTOS[1]}', ContentFile(data), save=True)
        self._note('local_listings', created)

        # 10.24: an active listing in hryvnias - the card shows «≈ $» (e2e/catalog-mobile.spec.ts).
        # price_usd (editable=False) is set explicitly: there may be no rate on the e2e stack.
        marker = f'{E2E_PREFIX} Renault Duster UAH (active)'
        uah, created = LocalListing.objects.get_or_create(
            owner=seller, description=marker,
            defaults={
                'seller_type': private, 'make': 'Renault', 'model': 'Duster', 'year': 2017,
                'mileage_km': 90000, 'engine_cc': 1500, 'fuel_type': 'diesel', 'transmission': 'manual',
                'body_type': 'suv', 'price': Decimal('400000'), 'currency': 'UAH',
                'region': region, 'city': city, 'status': LocalListing.Status.ACTIVE,
                'agreed_to_rules': True, 'contact_phone': '+380671112233',
            },
        )
        LocalListing.objects.filter(pk=uah.pk).update(price_usd=Decimal('9500.00'))
        if created:
            data = self._photo_bytes(FIXTURE_PHOTOS[0])
            if data:
                img = LocalListingImage(listing=uah, is_primary=True)
                img.image.save(f'e2e-{FIXTURE_PHOTOS[0]}', ContentFile(data), save=True)
        self._note('local_listings', created)

    def _vehicle_catalog(self):
        """8.1: catalogue for the listing form and its filters, built from the seeded listings."""
        from local_listings.models import LocalListing
        from vehicles.catalog import adopt_listing_texts, get_or_create_make, get_or_create_model
        from vehicles.models import VehicleMake, VehicleMakeAlias, VehicleModel

        adopt_listing_texts(LocalListing.objects.filter(owner__email__endswith=E2E_DOMAIN), VehicleMake, VehicleModel)
        for make_name, model_names in (('Skoda', ('Octavia', 'Fabia')), ('Volkswagen', ('Golf',)),
                                       ('Renault', ('Duster',))):
            make = get_or_create_make(make_name, VehicleMake)
            for model_name in model_names:
                get_or_create_model(make, model_name, VehicleModel)
        VehicleModel.objects.filter(make__name='Volkswagen', name='Golf').update(usual_bodies=['hatchback', 'wagon'])
        VehicleMakeAlias.objects.get_or_create(
            alias='vw', defaults={'make': get_or_create_make('Volkswagen', VehicleMake)})

    def _lifecycle_listings(self, seller, buyer):  # `seller` = the dedicated lifecycle user
        """4.3b: own `[E2E] Lifecycle` listings, one per mutating scenario of e2e/c2c-lifecycle.spec.ts.

        Each is consumed by exactly one test (hide, renew, sold, delete...), so the shared seed of other specs
        is untouched. The e2e stack is rebuilt for each run (e2e-cleanup.sh), hence no reset logic.
        """
        from datetime import timedelta

        from django.utils import timezone

        from deals.models import Deal
        from local_listings.models import City, LocalListing, LocalListingImage, Region, SoldWhereOption

        region = Region.objects.order_by('id').first()
        city = City.objects.filter(region=region).order_by('id').first() if region else None
        if not city:
            raise CommandError('No regions/cities: seed_regions did not run.')
        now = timezone.now()
        Status = LocalListing.Status
        spec = (
            # model, status, extra fields
            ('LcHide', Status.ACTIVE, {}),
            ('LcHidden', Status.HIDDEN, {'expires_at': now + timedelta(days=30)}),
            ('LcRenew', Status.EXPIRED, {'expires_at': now - timedelta(days=2)}),
            ('LcSoldPoll', Status.ACTIVE, {}),
            ('LcSoldSkip', Status.ACTIVE, {}),
            ('LcSoldOpts', Status.ACTIVE, {}),
            ('LcDelete', Status.ACTIVE, {}),
            ('LcPending', Status.PENDING, {}),
            ('LcBlocked', Status.BLOCKED, {
                'blocked_reason': '[E2E] Підозра на шахрайство', 'blocked_at': now,
                'status_before_block': 'active', 'blocked_source': 'moderator',
                'expires_at': now - timedelta(days=1)}),
            ('LcSoldFresh', Status.SOLD, {'sold_at': now - timedelta(days=1), 'sold_channel': 'off_site'}),
            ('LcSoldOld', Status.SOLD, {'sold_at': now - timedelta(days=3650), 'sold_channel': 'off_site'}),
            # Same make as LcSoldFresh: the «similar» block has something to show.
            ('LcSimilar', Status.ACTIVE, {}),
            # 4.6 (e2e/c2c-deals.spec.ts): one listing per mutating deal scenario, each with a buyer dialog
            ('LcDealOk', Status.ACTIVE, {}),
            ('LcDealCancel', Status.ACTIVE, {}),
            ('LcDealRace', Status.ACTIVE, {}),
        )
        made = {}
        for model, status, extra in spec:
            moderated = now if status in (Status.ACTIVE, Status.EXPIRED, Status.SOLD, Status.HIDDEN) else None
            defaults = {
                'seller_type': LocalListing.SellerType.PRIVATE, 'make': 'Lifecycle', 'model': model, 'year': 2019,
                'mileage_km': 80000, 'engine_cc': 2000, 'fuel_type': 'petrol', 'transmission': 'auto',
                'body_type': 'sedan', 'price': Decimal('8000'), 'currency': 'USD', 'region': region, 'city': city,
                'status': status, 'agreed_to_rules': True, 'contact_phone': '+380671112299',
                'moderated_at': moderated,
                'expires_at': now + timedelta(days=30) if status == Status.ACTIVE else None,
                **extra,
            }
            listing, created = LocalListing.objects.get_or_create(
                owner=seller, description=f'{E2E_PREFIX} Lifecycle {model}', defaults=defaults)
            if created:
                data = self._photo_bytes(FIXTURE_PHOTOS[0])
                if data:
                    img = LocalListingImage(listing=listing, is_primary=True)
                    img.image.save(f'e2e-lc-{model}.jpg', ContentFile(data), save=True)
            made[model] = listing
            self._note('local_listings', created)

        # 9.10: two photos, so that the gallery of e2e/listing-page-extras.spec.ts has something to page through.
        data = self._photo_bytes(FIXTURE_PHOTOS[1])
        if data and made['LcSimilar'].images.count() < 2:
            LocalListingImage(listing=made['LcSimilar']).image.save('e2e-lc-second.jpg', ContentFile(data), save=True)

        from messaging.models import Conversation
        for model in ('LcDealOk', 'LcDealCancel', 'LcDealRace'):
            conv, created = Conversation.objects.get_or_create(initiator=buyer, local_listing=made[model])
            conv.participants.add(buyer, seller)
            self._note('conversations', created)

        # A deal on the listing that the test deletes: the deal must survive the soft delete (05-S5).
        deal, created = Deal.objects.get_or_create(
            listing=made['LcDelete'], buyer=buyer,
            defaults={'seller': seller, 'status': Deal.Status.CONFIRMED, 'confirmed_at': now})
        self._note('deals', created)

        # Survey options: the migration seeds five active ones; a disabled one proves it is not offered.
        _, created = SoldWhereOption.objects.get_or_create(
            code='e2e_disabled', defaults={'title': '[E2E] Вимкнений варіант', 'sort_order': 9990, 'is_active': False})
        self._note('sold_where_options', created)

    def _payments(self, buyer, seller):
        """4.9: payment history for e2e/unsubscribe-payments.spec.ts: one row per status for the buyer, one foreign row.

        Rows are plain data (no LiqPay call). The buyer's rows point at the seller's seeded promo listing.
        """
        from local_listings.models import LocalListing
        from payments.models import Payment

        promo = LocalListing.objects.filter(owner=seller, description=f'{E2E_PREFIX} Mazda CX-5 promo (active)').first()
        Status = Payment.Status
        spec = (
            (buyer, 'OK', Status.COMPLETED, '79.00', promo),
            (buyer, 'PENDING', Status.PENDING, '49.00', promo),
            (buyer, 'FAILED', Status.FAILED, '29.00', None),
            (buyer, 'REVERSED', Status.REVERSED, '99.00', promo),
            (seller, 'FOREIGN', Status.COMPLETED, '55.00', promo),  # must never appear in the buyer's history
        )
        for owner, code, status, amount, listing in spec:
            _, created = Payment.objects.get_or_create(
                order_id=f'{E2E_PAYMENT_PREFIX}{code}',
                defaults={
                    'user': owner, 'local_listing': listing, 'amount': Decimal(amount), 'currency': 'UAH',
                    'description': f'{E2E_PREFIX} Просування', 'purpose': Payment.Purpose.LOCAL_LISTING_PROMOTE,
                    'status': status,
                },
            )
            self._note('payments', created)

    def _listings(self, seller):
        from listings.models import Listing
        from vehicles.models import Vehicle

        result = {}
        for channel, vin, price in (
            ('retail', f'{E2E_VIN_PREFIX}RETAIL0000001', '15000'),
            ('wholesale', f'{E2E_VIN_PREFIX}WHOLESALE00001', '11000'),
        ):
            vehicle, v_created = Vehicle.objects.get_or_create(
                vin=vin,
                defaults={
                    'make': 'Toyota', 'model': f'{E2E_PREFIX} RAV4 {channel}', 'year': 2019,
                    'engine_cc': 2000, 'fuel_type': 'petrol', 'mileage_km': 60000,
                    'source_auction': 'copart', 'lot_number': f'E2E-{channel}',
                },
            )
            self._note('vehicles', v_created)
            _, l_created = Listing.objects.get_or_create(
                vehicle=vehicle, seller=seller, channel=channel,
                defaults={'price': Decimal(price), 'currency': 'USD',
                          'repair_description': f'{E2E_PREFIX} тестовый лот'},
            )
            self._note('listings', l_created)
            result[channel] = vehicle
        return result

    def _shipment(self, buyer, vehicle):
        from shipments.models import Shipment

        shipment, created = Shipment.objects.get_or_create(
            container_no=f'{E2E_CONTAINER_PREFIX}0000001',
            defaults={'vessel': f'{E2E_PREFIX} Vessel', 'status': Shipment.Status.IN_OCEAN,
                      'eta': date.today()},
        )
        shipment.vehicles.add(vehicle)
        shipment.watchers.add(buyer)
        self._note('shipments', created)
        # Event with a photo (task 1.10): the private delivery check on a real file.
        from shipments.models import TrackingEvent

        if not TrackingEvent.objects.filter(shipment=shipment).exclude(photo='').exclude(photo=None).exists():
            data = self._photo_bytes(FIXTURE_PHOTOS[0])
            if data:
                event = TrackingEvent(shipment=shipment, status=shipment.status, note=f'{E2E_PREFIX} Фото в порту')
                event.photo.save('e2e-port.jpg', ContentFile(data), save=True)

    def _conversation(self, buyer, seller):
        from local_listings.models import LocalListing
        from messaging.models import Conversation, Message

        listing = LocalListing.objects.filter(
            owner=seller, description__startswith=f'{E2E_PREFIX} Skoda Octavia',
            status=LocalListing.Status.ACTIVE,
        ).first()
        conv, created = Conversation.objects.get_or_create(initiator=buyer, local_listing=listing)
        conv.participants.add(buyer, seller)
        if created:
            Message.objects.create(conversation=conv, sender=buyer, text=f'{E2E_PREFIX} Здравствуйте!')
        self._note('conversations', created)

    def _leads(self, buyer):
        """Requests for the broker cabinet (2.4): a buyer client with UTM tiktok and a request with a harmful
utm_campaign."""
        from unittest import mock

        from leads.models import Lead
        from leads.services import create_lead

        spec = (
            (f'{E2E_PREFIX} Клієнт брокера', buyer,
             {'source': 'tiktok', 'medium': 'cpc', 'campaign': 'spring'}, '@e2e_client'),
            (f'{E2E_PREFIX} Гість XSS', None,
             {'source': 'xss-src', 'campaign': '<script>window.__xss=1</script>'}, ''),
            # broker-crm.spec.ts takes, hands over and releases this one; the other specs do not touch it.
            (f'{E2E_PREFIX} CRM брокера', None, {'source': 'crm'}, ''),
        )
        for name, user, utm, handle in spec:
            created = not Lead.objects.filter(name=name).exists()
            if created:
                data = {'name': name, 'phone': '0671234567', 'source': 'landing',
                        'contact_method': 'telegram' if handle else 'phone', 'contact_handle': handle,
                        'comment': '<img src=x onerror=window.__xss=2>' if 'XSS' in name else '',
                        'vehicle_label': f'{E2E_PREFIX} Toyota RAV4'}
                # Without notifications to the broker: the seed must not send to Telegram.
                with mock.patch('leads.services.transaction.on_commit'):
                    lead = create_lead(user=user, data=data)
                # The harmful value is put directly: clean_attribution would reject it, and the test checks escaping.
                Lead.objects.filter(pk=lead.pk).update(utm=utm)
            self._note('leads', created)
        self._delivered_lead()

    def _delivered_lead(self):
        """A delivered request of the e2e broker with a frozen calculation, for deal-actual.spec.ts (9.52)."""
        from unittest import mock

        from leads.models import Lead, LeadStatus
        from leads.services import change_status, create_lead

        name = f'{E2E_PREFIX} Факт витрат'
        created = not Lead.objects.filter(name=name).exists()
        if created:
            with mock.patch('leads.services.transaction.on_commit'):
                lead = create_lead(user=None, data={
                    'name': name, 'phone': '0671234599', 'source': 'landing', 'contact_method': 'phone'})
            broker = get_user_model().objects.get(email='broker@e2e.test')
            breakdown = {
                'auction_price_usd': '8000.00', 'auction_fee_usd': '500.00', 'us_land_usd': '600.00',
                'ocean_freight_usd': '1300.00', 'eu_to_ua_usd': '300.00', 'ua_delivery_usd': '200.00',
                'broker_services_total_usd': '400.00', 'broker_services_pending': False,
                'total_usd_full': '13300.00',
            }
            change_status(lead, LeadStatus.DELIVERED, by=None, force=True)
            Lead.objects.filter(pk=lead.pk).update(assigned_to=broker, calculation_snapshot={'breakdown': breakdown})
        self._note('leads', created)

    def _ua_delivery_and_broker(self):
        """Demo rows for calculator-ua-delivery.spec.ts (2.7): only e2e, not verified (is_demo)."""
        from datetime import date
        from decimal import Decimal

        from pricing.models import BrokerServiceFee, UaDeliveryRate

        start = date(2000, 1, 1)
        _, created = UaDeliveryRate.objects.get_or_create(
            destination='[E2E] Київ', eu_port='', valid_from=start, defaults={'cost_usd': Decimal('300')})
        self._note('ua_delivery_rate', created)
        _, created = UaDeliveryRate.objects.get_or_create(
            destination='[E2E] Ужгород', eu_port='', valid_from=start, defaults={'quote_on_request': True})
        self._note('ua_delivery_rate', created)
        _, created = BrokerServiceFee.objects.get_or_create(
            title='[E2E] Послуги брокера', valid_from=start, defaults={'amount_usd': Decimal('500')})
        self._note('broker_service_fee', created)

    def _repair_ranges(self):
        """A demo damage type for calculator-repair.spec.ts (9.60): not a real estimate."""
        from datetime import date
        from decimal import Decimal

        from pricing.models import RepairCostRange

        _, created = RepairCostRange.objects.get_or_create(
            damage_type='[E2E] Передня частина', valid_from=date(2000, 1, 1),
            defaults={'min_usd': Decimal('1200'), 'max_usd': Decimal('2500')})
        self._note('repair_cost_range', created)

    def _us_states(self):
        """Two test regions and their states for calculator-us-states.spec.ts (2.20): not real tariffs."""
        from datetime import date
        from decimal import Decimal

        from pricing.models import UsLandRoute, UsStateRegion

        for region, label, state, cost in (('e2e-east', '[E2E] Схід', 'NJ', '400'),
                                           ('e2e-midwest', '[E2E] Середній Захід', 'MN', '900')):
            _, created = UsLandRoute.objects.get_or_create(
                auction_location=region, us_port='houston', valid_from=date(2000, 1, 1),
                defaults={'cost_usd': Decimal(cost), 'auction_location_uk': label})
            self._note('us_land_route', created)
            _, created = UsStateRegion.objects.get_or_create(state=state, defaults={'region': region})
            self._note('us_state_region', created)

    def _content(self):
        """Active records for trust-pages.spec.ts (2.13); the drafts from the migration remain inactive."""
        from content.models import FaqItem, ImportStep

        for order, title in enumerate(('[E2E] Етап перший', '[E2E] Етап другий', '[E2E] Етап третій'), start=1):
            _, created = ImportStep.objects.get_or_create(
                title=title, defaults={'order': order, 'description': f'[E2E] Опис етапу {order}', 'is_active': True})
            self._note('import_step', created)
        for order, (question, on_calc) in enumerate((('[E2E] Питання для сторінки?', False),
                                                      ('[E2E] Питання для калькулятора?', True)), start=1):
            _, created = FaqItem.objects.get_or_create(
                question=question,
                defaults={'order': order, 'answer': f'[E2E] Відповідь {order}', 'is_active': True,
                          'show_on_calculator': on_calc})
            self._note('faq_item', created)

    def _article(self):
        """Published /customs page for seo.spec.ts (13.21)."""
        from content.models import Article, ArticleSlug

        _, created = Article.objects.get_or_create(slug=ArticleSlug.CUSTOMS, defaults={
            'title': f'{E2E_PREFIX} З чого складається сума', 'body': f'{E2E_PREFIX} Пояснення.', 'is_published': True})
        self._note('article', created)

    def _prices(self):
        """Price list row for prelaunch-pages.spec.ts (13.28)."""
        from decimal import Decimal

        from content.models import ServicePrice

        _, created = ServicePrice.objects.get_or_create(service=f'{E2E_PREFIX} Послуга', defaults={
            'price': Decimal('100'), 'currency': 'USD', 'payment_stage': f'{E2E_PREFIX} Етап оплати',
            'refund_condition': f'{E2E_PREFIX} Умова повернення', 'is_active': True})
        self._note('service_price', created)

    def _cases(self):
        """«Plan versus fact» case for prelaunch-pages.spec.ts (13.23)."""
        from decimal import Decimal

        from content.models import ImportCase

        _, created = ImportCase.objects.get_or_create(title=f'{E2E_PREFIX} Авто кейсу', defaults={
            'comment': f'{E2E_PREFIX} Пояснення різниці', 'planned_usd': Decimal('10000'),
            'actual_usd': Decimal('10300'), 'consent_date': timezone.localdate(),
            'consent_reference': f'{E2E_PREFIX} документ', 'is_active': True})
        self._note('import_case', created)

    def _blog(self):
        """A published article and a draft for blog.spec.ts (9.31)."""
        from content.models import BlogPost

        body = (f'{E2E_PREFIX} Перший абзац.\n\n## {E2E_PREFIX} Підзаголовок\n\n- {E2E_PREFIX} пункт\n\n'
                '[Калькулятор](/calculator)\n\n<b>не тег</b>')
        for slug, title, published in (('e2e-article', 'Стаття блогу', True), ('e2e-draft', 'Чернетка блогу', False)):
            _, created = BlogPost.objects.get_or_create(slug=slug, defaults={
                'title': f'{E2E_PREFIX} {title}', 'summary': f'{E2E_PREFIX} Короткий опис', 'body': body,
                'is_published': published})
            self._note('blog_post', created)

    def _landings(self):
        """Model pages for landing.spec.ts (2.16): a published one with a calculation and a draft without a price.

        The calculation is taken from the rates that seed_rates / seed_auction_fees seeded above: no figures
        here.
        """
        from decimal import Decimal

        from django.core.cache import cache

        from landings.models import (
            AdLandingPage,
            LandingFaqItem,
            LandingSelection,
            LandingSettings,
            ModelLandingPage,
        )
        from landings.services import can_publish
        from pricing import cache as pricing_cache
        from pricing.models import AnalogPriceEstimate, CalculatorSettings

        # Tariff signals reset the cache only on_commit, and we are inside transaction.atomic: the catalog, cached
        # earlier (before the delivery to Ukraine and broker fees), would be stale and the calculation would fail.
        cache.delete_many(list(pricing_cache.KEYS.values()))

        inputs = {
            'year_from': 2015, 'year_to': 2020, 'calc_year': 2018, 'auction_price_usd': Decimal('5000'),
            'fuel_type': 'petrol', 'engine_cc': 2000, 'auction': 'copart', 'auction_location': 'general',
            'us_port': 'houston', 'eu_port': 'klaipeda',
        }
        texts = {
            # Enough for the LandingSettings.min_text_chars threshold (10.10): a repeat of a test phrase, not content.
            'intro': f'{E2E_PREFIX} Вступ сторінки моделі. ' + 'Тестовий текст для перевірки порога. ' * 20,
            'included_text': f'{E2E_PREFIX} Аукціонний збір, доставка, розмитнення.',
            'typical_term_text': f'{E2E_PREFIX} 2-3 місяці',
        }
        page, created = ModelLandingPage.objects.get_or_create(
            slug='e2e-toyota-camry',
            defaults={'make': E2E_PREFIX, 'model': 'Toyota Camry', 'sort_order': 9990, **inputs, **texts})
        self._note('landing_page', created)
        if created and can_publish(page):
            page.is_published = True
            page.generation = f'{E2E_PREFIX} XV70'
            page.save()
        # FAQ only for Camry: Accord has no block (check "empty does not render"), an inactive question is not shown.
        for order, (question, answer, active) in enumerate((
            (f'{E2E_PREFIX} Перше питання?', f'{E2E_PREFIX} Перша відповідь.', True),
            (f'{E2E_PREFIX} Друге питання?', f'{E2E_PREFIX} Друга відповідь.', True),
            (f'{E2E_PREFIX} Неактивне питання?', f'{E2E_PREFIX} Неактивна відповідь.', False),
        ), start=1):
            _, faq_created = LandingFaqItem.objects.get_or_create(
                page=page, question=question, defaults={'answer': answer, 'order': order, 'is_active': active})
            self._note('landing_faq', faq_created)
        # A second published landing of the same brand: needed for the "Similar models" block (task 10.9).
        similar, created = ModelLandingPage.objects.get_or_create(
            slug='e2e-honda-accord',
            defaults={'make': E2E_PREFIX, 'model': 'Honda Accord', 'sort_order': 9992, **inputs, **texts})
        self._note('landing_page', created)
        if created and can_publish(similar):
            similar.is_published = True
            similar.save()
        draft, created = ModelLandingPage.objects.get_or_create(
            slug='e2e-draft', defaults={'make': E2E_PREFIX, 'model': 'Чернетка', 'sort_order': 9991})
        self._note('landing_page', created)
        LandingSettings.objects.update_or_create(pk=1, defaults={
            'hub_intro': f'{E2E_PREFIX} Вступ хабу пригону.', 'min_selection_models': 2})
        # 9.30: ad pages for ad-landing.spec.ts: with a price, without one, and a draft.
        for slug, model_page, published in (
                ('e2e-ad', page, True), ('e2e-ad-no-price', None, True), ('e2e-ad-draft', None, False)):
            _, ad_created = AdLandingPage.objects.get_or_create(slug=slug, defaults={
                'title': f'{E2E_PREFIX} Рекламна сторінка', 'subtitle': f'{E2E_PREFIX} Підзаголовок кампанії',
                'benefits': '\n'.join(f'{E2E_PREFIX} Перевага {n}' for n in (1, 2, 3)),
                'model_page': model_page if model_page and model_page.is_published else None,
                'is_published': published})
            self._note('ad_landing_page', ad_created)
        # 13.24: the budget page has both published models; the electric one has none and stays hidden.
        for slug, kind, limit in (('e2e-budget', 'budget', Decimal('1000000')), ('e2e-electric', 'electric', None)):
            _, selection_created = LandingSelection.objects.get_or_create(slug=slug, defaults={
                'kind': kind, 'title': f'{E2E_PREFIX} Підбірка {kind}', 'intro': f'{E2E_PREFIX} Вступ підбірки.',
                'max_total_usd': limit, 'is_published': True})
            self._note('landing_selection', selection_created)
        # The «engine x year» table of /calculator (12.2) is hidden without an example price.
        calculator = CalculatorSettings.load()
        calculator.table_auction_price_usd = Decimal('5000')
        calculator.save()
        # 4.12: the seeded Skoda Octavia has an analog price, the Ford Focus has none.
        AnalogPriceEstimate.objects.get_or_create(make='Skoda', model='Octavia', defaults={
            'year_from': 2016, 'year_to': 2020, 'price_usd': Decimal('4000'),
            'source_note': f'{E2E_PREFIX} test price', 'valid_from': timezone.localdate()})
        cache.delete_many(list(pricing_cache.KEYS.values()))

    def _services(self, master):
        """A checked master for e2e/services.spec.ts (9.63)."""
        from local_listings.models import City, Region
        from services.models import ProProfile, ProService, ProStatus, ServiceCategory

        # The city of the seeded ads, so that their pages link to this master (MastersLinks).
        city = City.objects.filter(region=Region.objects.order_by('id').first()).order_by('id').first()
        profile, created = ProProfile.objects.get_or_create(user=master, defaults={
            'display_name': f'{E2E_PREFIX} Майстер', 'kind': 'private', 'phone': master.verified_phone,
            'city': city, 'region': city.region, 'status': ProStatus.PUBLISHED,
            'is_verified': True, 'verified_at': timezone.now(),
        })
        ProService.objects.get_or_create(
            profile=profile, category=ServiceCategory.objects.get(slug='avtoelektryk'),
            defaults={'price_from': 500},
        )
        self._note('pro_profiles', created)

    def _site_settings(self):
        """Details and documents for legal.spec.ts (singleton pk=1)."""
        from site_settings.models import SiteSettings

        obj = SiteSettings.load()
        for field, value in E2E_SITE_SETTINGS.items():
            setattr(obj, field, value)
        obj.save()
        self._note('site_settings', False)
