"""Tests of the management commands e2e_seed / e2e_cleanup (task 0.4)."""
import os
import shutil
import tempfile
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from listings.models import Listing
from local_listings.models import City, LocalListing, Region
from messaging.models import Conversation
from payments.models import Payment
from shipments.models import Shipment
from tests.base import CleanCacheTestCase
from tests.factories import make_open_request

User = get_user_model()

# A value for tests only; the command code has no default password.
ENV_OK = {'E2E_SEED_ALLOWED': 'true', 'E2E_PASSWORD': 'unit-test-pass-1'}


def _run(name, env):
    out = StringIO()
    with mock.patch.dict(os.environ, env):
        call_command(name, stdout=out, stderr=StringIO())
    return out.getvalue()


def _counts():
    return {
        'users': User.objects.count(),
        'local': LocalListing.objects.count(),
        'listings': Listing.objects.count(),
        'shipments': Shipment.objects.count(),
        'conversations': Conversation.objects.count(),
        'payments': Payment.objects.count(),
    }


class E2ESeedTests(CleanCacheTestCase):  # reads tariffs via the cache (CLAUDE.md, test rules)
    def setUp(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)

    def test_without_flag_raises_and_creates_nothing(self):
        env = {'E2E_PASSWORD': 'x-pass'}
        with mock.patch.dict(os.environ, env):
            os.environ.pop('E2E_SEED_ALLOWED', None)
            with self.assertRaises(CommandError):
                call_command('e2e_seed', stdout=StringIO())
        self.assertEqual(User.objects.count(), 0)

    def test_flag_false_raises(self):
        with mock.patch.dict(os.environ, {'E2E_SEED_ALLOWED': 'false', 'E2E_PASSWORD': 'x'}):
            with self.assertRaises(CommandError):
                call_command('e2e_seed', stdout=StringIO())
            with self.assertRaises(CommandError):
                call_command('e2e_cleanup', stdout=StringIO())

    def test_without_password_raises(self):
        with mock.patch.dict(os.environ, {'E2E_SEED_ALLOWED': 'true'}):
            os.environ.pop('E2E_PASSWORD', None)
            with self.assertRaises(CommandError):
                call_command('e2e_seed', stdout=StringIO())
        with mock.patch.dict(os.environ, {'E2E_SEED_ALLOWED': 'true', 'E2E_PASSWORD': ''}):
            with self.assertRaises(CommandError):
                call_command('e2e_seed', stdout=StringIO())
        self.assertEqual(User.objects.count(), 0)

    def test_seed_is_idempotent_and_correct(self):
        _run('e2e_seed', ENV_OK)
        first = _counts()
        _run('e2e_seed', ENV_OK)
        self.assertEqual(first, _counts())

        # 4.3b: + lifecycle@e2e.test; 4.8: + moderator@e2e.test; 9.71: + six writer-*@e2e.test
        self.assertEqual(first['users'], 14)
        self.assertEqual(first['local'], 20)  # 4.1: +Mazda promo; 4.6: +3 LcDeal*; 4.3b: +12 "[E2E] Lifecycle …"; was 4 # 8.6: +dealer; 10.24: +UAH listing
        self.assertEqual(first['listings'], 2)
        self.assertEqual(first['shipments'], 1)
        self.assertEqual(first['conversations'], 4)  # 4.6: + 3 dialogs buyer-lifecycle
        # 4.9: history of the buyer has one row per status; the seller's row must stay foreign
        self.assertEqual(first['payments'], 5)
        buyer_rows = Payment.objects.filter(user__email='buyer@e2e.test')
        self.assertEqual(
            set(buyer_rows.values_list('status', flat=True)), {'completed', 'pending', 'failed', 'reversed'},
        )
        self.assertEqual(Payment.objects.get(order_id='E2E-PAY-FOREIGN').user.email, 'seller@e2e.test')
        for user in User.objects.all():
            self.assertTrue(user.email.endswith('@e2e.test'))
            self.assertTrue(user.check_password(ENV_OK['E2E_PASSWORD']))
            self.assertTrue(user.is_email_verified)
        self.assertTrue(User.objects.get(email='dealer@e2e.test').is_verified_dealer)
        # 8.6: an active listing of a verified dealer — for the badge «Перевірений дилер» in e2e
        self.assertEqual(LocalListing.objects.get(owner__email='dealer@e2e.test').seller_type, 'dealer')
        self.assertTrue(User.objects.get(email='staff@e2e.test').is_staff)
        self.assertTrue(User.objects.get(email='moderator@e2e.test').has_perm('local_listings.moderate_locallisting'))
        self.assertFalse(User.objects.get(email='staff@e2e.test').has_perm('local_listings.moderate_locallisting'))
        self.assertEqual(
            set(LocalListing.objects.values_list('status', flat=True)),
            {'active', 'pending', 'hidden', 'expired', 'blocked', 'sold'},  # 4.3b lifecycle seeds
        )
        for ll in LocalListing.objects.all():
            self.assertTrue(ll.description.startswith('[E2E]'))
            # 9.10: the gallery spec pages through the two photos of LcSimilar
            self.assertEqual(ll.images.count(), 2 if ll.model == 'LcSimilar' else 1)
        self.assertEqual(
            set(Listing.objects.values_list('channel', flat=True)), {'retail', 'wholesale'},
        )
        buyer = User.objects.get(email='buyer@e2e.test')
        self.assertEqual(Shipment.objects.get().watchers.get(), buyer)
        # Model pages (2.16): the one for which the calculation is computed is published; the draft remains a draft.
        from landings.models import AdLandingPage, ModelLandingPage
        self.assertTrue(ModelLandingPage.objects.get(slug='e2e-toyota-camry').is_published)
        self.assertTrue(ModelLandingPage.objects.get(slug='e2e-honda-accord').is_published)
        self.assertFalse(ModelLandingPage.objects.get(slug='e2e-draft').is_published)
        self.assertEqual(
            {p.slug: (p.is_published, p.model_page is not None) for p in AdLandingPage.objects.all()},
            {'e2e-ad': (True, True), 'e2e-ad-no-price': (True, False), 'e2e-ad-draft': (False, False)})
        from content.models import BlogPost
        self.assertEqual(
            dict(BlogPost.objects.values_list('slug', 'is_published')), {'e2e-article': True, 'e2e-draft': False})

    def test_sso_user_only_with_oidc_enabled(self):
        # SSO-1: ad_alice - an exception to @e2e.test (email as in AD), without password.
        _run('e2e_seed', ENV_OK)
        self.assertFalse(User.objects.filter(email='ad_alice@corp.example.test').exists())
        with override_settings(OIDC_ENABLED=True):
            _run('e2e_seed', ENV_OK)
        user = User.objects.get(email='ad_alice@corp.example.test')
        self.assertEqual(user.role, 'buyer')
        self.assertFalse(user.has_usable_password())

    def test_cleanup_removes_complaints_about_e2e_dialogs(self):
        from messaging.models import Conversation
        from reports.models import Report

        _run('e2e_seed', ENV_OK)
        conversation = Conversation.objects.filter(initiator__email='buyer@e2e.test').first()
        seller = User.objects.get(email='seller@e2e.test')
        Report.objects.create(
            reporter=conversation.initiator, reported_user=seller, conversation=conversation, reason='spam')
        _run('e2e_cleanup', ENV_OK)
        self.assertEqual((Report.objects.count(), Conversation.objects.count()), (0, 0))

    def test_cleanup_removes_requests_of_the_feed(self):
        from services.models import OpenRequest

        _run('e2e_seed', ENV_OK)
        make_open_request(User.objects.get(email='buyer@e2e.test'))
        _run('e2e_cleanup', ENV_OK)
        self.assertEqual(OpenRequest.objects.count(), 0)

    def test_cleanup_removes_only_e2e(self):
        real = User.objects.create_user(email='real@example.com', password='p')
        region = Region.objects.create(name='R', slug='r')
        city = City.objects.create(region=region, name='C', slug='c')
        real_listing = LocalListing.objects.create(
            owner=real, make='Audi', model='A4', year=2015, mileage_km=1, fuel_type='petrol',
            transmission='auto', body_type='sedan', price=1, region=region, city=city,
            description='обычное объявление',
        )
        _run('e2e_seed', ENV_OK)
        self.assertEqual(User.objects.count(), 15)  # 14 seeded and the real one

        out = _run('e2e_cleanup', ENV_OK)
        self.assertIn('удалено', out)
        self.assertEqual(list(User.objects.values_list('email', flat=True)), ['real@example.com'])
        self.assertTrue(LocalListing.objects.filter(pk=real_listing.pk).exists())
        self.assertEqual(LocalListing.objects.count(), 1)
        self.assertEqual(Listing.objects.count(), 0)
        self.assertEqual(Shipment.objects.count(), 0)
        self.assertEqual(Conversation.objects.count(), 0)
        self.assertEqual(Payment.objects.count(), 0)
        from landings.models import AdLandingPage, ModelLandingPage
        self.assertEqual((AdLandingPage.objects.count(), ModelLandingPage.objects.count()), (0, 0))
        from content.models import BlogPost
        self.assertFalse(BlogPost.objects.exists())
        # reference data remains
        self.assertTrue(Region.objects.filter(pk=region.pk).exists())
