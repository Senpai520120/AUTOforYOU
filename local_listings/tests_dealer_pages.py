"""Dealer pages (9.21): who sees a page, what it shows, the dealer's cabinet, moderation and erasure."""
import shutil
import tempfile
from datetime import timedelta
from unittest import mock, skipUnless

from django.contrib.admin.sites import site
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from deals.models import Deal, Review
from local_listings import dealer_pages
from local_listings.models import DealerContactView, DealerPage, DealerPageStatus, LocalListing
from local_listings.tasks import cleanup_contact_views
from notifications.models import Notification
from services.contact_log import record_contact_view as record_master_view
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_dealer,
    make_local_listing,
    make_moderator,
    make_photo,
    make_pro,
    make_region_city,
    make_staff,
    make_user,
)
from tests.races import overtaken
from users.export import build_user_export
from users.services import anonymize_user

PHONE = '+380671234509'
MINE = '/api/v1/local/my-dealer-page/'
LOGO = f'{MINE}logo/'
SUBMIT = f'{MINE}submit/'
WITHDRAW = f'{MINE}withdraw/'
LIST = '/api/v1/local/dealers/'


def page_url(slug):
    return f'{LIST}{slug}/'


class _Base(CleanCacheTestCase):
    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.mkdtemp()
        cls._override = override_settings(MEDIA_ROOT=cls._media)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        _, cls.city = make_region_city()
        cls.dealer = make_dealer(verified_phone=PHONE, phone_verified_at=timezone.now())

    def make_page(self, user=None, *, status=DealerPageStatus.PUBLISHED, slug='avto-dim', **kw):
        kw.setdefault('name', 'Авто Дім')
        kw.setdefault('city', self.city)
        return DealerPage.objects.create(user=user or self.dealer, status=status, slug=slug, **kw)


class PublicPageTests(_Base):
    def setUp(self):
        super().setUp()
        self.page = self.make_page(address='вул. Шевченка, 1', working_hours='Пн-Пт 9-18', description='Опис')
        self.listing = make_local_listing(self.dealer)

    def test_shows_the_salon_its_ads_and_reputation_without_the_phone(self):
        buyer = make_user(first_name='Олег', last_name='Коваль')
        deal = Deal.objects.create(
            seller=self.dealer, buyer=buyer, listing=self.listing, status=Deal.Status.CONFIRMED)
        Review.objects.create(deal=deal, author=buyer, target=self.dealer, rating=4, text='Добре')
        response = APIClient().get(page_url('avto-dim'))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(
            (data['name'], data['city_name'], data['address'], data['working_hours'], data['has_phone']),
            ('Авто Дім', self.city.name, 'вул. Шевченка, 1', 'Пн-Пт 9-18', True))
        self.assertEqual((data['active_listings_count'], data['deal_count'], data['avg_rating']), (1, 1, 4.0))
        self.assertEqual([r['author_name'] for r in data['reviews']], ['Олег К.'])
        self.assertEqual([row['id'] for row in data['listings']['results']], [self.listing.pk])
        body = response.content.decode()
        self.assertNotIn(PHONE, body)
        self.assertNotIn(self.dealer.email, body)

    def _assert_gone(self):
        client = auth_client(make_user())
        self.assertEqual(APIClient().get(page_url('avto-dim')).status_code, 404)
        self.assertEqual(client.get(f'{page_url("avto-dim")}contact/').status_code, 404)
        self.assertEqual(APIClient().get(LIST).json()['results'], [])
        self.assertIsNone(APIClient().get(f'/api/v1/local/listings/{self.listing.pk}/').json()['dealer_page_slug'])

    def _set_owner(self, **fields):
        type(self.dealer).objects.filter(pk=self.dealer.pk).update(**fields)

    def test_lost_dealer_status(self):
        self._set_owner(is_verified_dealer=False)
        self._assert_gone()

    def test_banned_owner(self):
        self._set_owner(is_banned=True)
        self._assert_gone()

    def test_switched_off_account(self):
        self._set_owner(is_active=False)
        self.assertEqual(APIClient().get(page_url('avto-dim')).status_code, 404)

    def test_deletion_requested(self):
        self._set_owner(deletion_scheduled_at=timezone.now())
        self._assert_gone()

    def test_deleted_account(self):
        self._set_owner(deleted_at=timezone.now())
        self.assertEqual(APIClient().get(page_url('avto-dim')).status_code, 404)

    def test_page_not_published(self):
        for status in (DealerPageStatus.DRAFT, DealerPageStatus.MODERATION, DealerPageStatus.REJECTED,
                       DealerPageStatus.BLOCKED):
            with self.subTest(status=status):
                DealerPage.objects.update(status=status)
                self._assert_gone()

    @override_settings(C2C_ENABLED=False)
    def test_closed_catalogue(self):
        self.assertEqual(APIClient().get(page_url('avto-dim')).status_code, 404)
        self.assertEqual(APIClient().get(LIST).status_code, 404)

    def test_linked_from_the_ad_and_the_seller_page(self):
        ad = APIClient().get(f'/api/v1/local/listings/{self.listing.pk}/').json()
        seller = APIClient().get(f'/api/v1/local/sellers/{self.dealer.pk}/').json()
        self.assertEqual((ad['dealer_page_slug'], seller['dealer_page_slug']), ('avto-dim', 'avto-dim'))

    def test_sitemap_lists_only_pages_with_an_active_ad(self):
        self.make_page(make_dealer(), slug='bez-oholoshen', name='Без оголошень')
        response = APIClient().get(LIST)
        self.assertEqual([row['slug'] for row in response.json()['results']], ['avto-dim'])
        self.assertEqual(sorted(response.json()['results'][0]), ['slug', 'updated_at'])

    def test_query_count_does_not_grow_with_the_ads(self):
        with CaptureQueriesContext(connection) as one:
            APIClient().get(page_url('avto-dim'))
        for _ in range(3):
            make_local_listing(self.dealer)
        with CaptureQueriesContext(connection) as four:
            response = APIClient().get(page_url('avto-dim'))
        self.assertEqual(response.json()['active_listings_count'], 4)
        self.assertEqual(len(four), len(one))

    def test_phone_is_revealed_to_signed_in_users_within_the_contact_limit(self):
        url = f'{page_url("avto-dim")}contact/'
        self.assertEqual(APIClient().get(url).status_code, 401)
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'contact': '1/hour'}):
            client = auth_client(make_user())
            self.assertEqual(client.get(url).json(), {'phone': PHONE})
            self.assertEqual(client.get(url).status_code, 429)

    def test_an_unconfirmed_number_is_never_given(self):
        self._set_owner(verified_phone=None, phone_verified_at=None, phone=PHONE)
        self.assertEqual(auth_client(make_user()).get(f'{page_url("avto-dim")}contact/').json(), {'phone': None})


class CabinetTests(_Base):
    def fill(self, **extra):
        return auth_client(self.dealer).patch(MINE, {'name': 'Авто Дім', 'city': self.city.pk, **extra}, format='json')

    def test_first_save_makes_a_draft_without_an_address(self):
        self.assertEqual(auth_client(self.dealer).get(MINE).status_code, 404)
        response = self.fill()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual((data['status'], data['missing'], data['public_slug']), ('draft', [], None))
        self.assertIsNone(DealerPage.objects.get().slug)

    def test_status_and_slug_are_not_taken_from_the_request(self):
        self.fill(status='published', slug='apply', public_slug='apply')
        page = DealerPage.objects.get()
        self.assertEqual((page.status, page.slug), ('draft', None))

    def test_only_a_verified_dealer(self):
        client = auth_client(make_user(role='dealer'))
        self.assertEqual(client.patch(MINE, {'name': 'x'}, format='json').status_code, 403)
        self.assertFalse(DealerPage.objects.exists())

    def test_contacts_in_public_texts_are_refused(self):
        for field in ('name', 'description', 'address', 'working_hours'):
            with self.subTest(field=field):
                response = auth_client(self.dealer).patch(MINE, {field: 'дзвоніть 067 123 45 67'}, format='json')
                self.assertEqual(response.status_code, 400)

    def test_submit_needs_name_and_city(self):
        auth_client(self.dealer).patch(MINE, {'name': 'Авто Дім'}, format='json')
        self.assertEqual(auth_client(self.dealer).post(SUBMIT).status_code, 400)
        self.assertEqual(DealerPage.objects.get().status, 'draft')

    @override_settings(EMAIL_VERIFICATION_REQUIRED=True)
    def test_submit_needs_a_confirmed_email(self):
        self.make_page(status=DealerPageStatus.DRAFT, slug=None)
        type(self.dealer).objects.filter(pk=self.dealer.pk).update(is_email_verified=False)
        self.dealer.refresh_from_db()
        self.assertEqual(auth_client(self.dealer).post(SUBMIT).status_code, 403)

    def test_submit_tells_the_moderators(self):
        moderator = make_moderator()
        self.fill()
        self.assertEqual(auth_client(self.dealer).post(SUBMIT).json()['status'], 'moderation')
        self.assertEqual(Notification.objects.filter(user=moderator, type='moderation_pending').count(), 1)

    def test_a_change_of_a_published_page_hides_it_until_checked(self):
        self.make_page()
        response = self.fill(description='Новий опис')
        self.assertEqual(response.json()['status'], 'moderation')
        self.assertEqual(APIClient().get(page_url('avto-dim')).status_code, 404)

    def test_saving_the_same_values_changes_nothing(self):
        self.make_page()
        self.assertEqual(self.fill().json()['status'], 'published')

    def test_logo_is_reprocessed_and_replaces_the_old_file(self):
        self.make_page()
        client = auth_client(self.dealer)
        with self.captureOnCommitCallbacks(execute=True):
            response = client.post(LOGO, {'image': make_photo(1, side=2000, name='me.png')}, format='multipart')
        self.assertEqual((response.status_code, response.json()['status']), (201, 'moderation'))
        first = DealerPage.objects.get().logo
        self.assertRegex(first.name, r'^dealers/[0-9a-f]{32}\.jpg$')
        self.assertLessEqual(max(first.width, first.height), 600)
        with self.captureOnCommitCallbacks(execute=True):
            client.post(LOGO, {'image': make_photo(2)}, format='multipart')
        self.assertFalse(default_storage.exists(first.name))

    def test_logo_must_be_a_picture(self):
        upload = ContentFile(b'<svg onload=alert(1)>', name='logo.png')
        response = auth_client(self.dealer).post(LOGO, {'image': upload}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(DealerPage.objects.exists())

    def test_withdraw_takes_the_page_off(self):
        self.make_page()
        self.assertEqual(auth_client(self.dealer).post(WITHDRAW).json()['status'], 'draft')
        self.assertEqual(APIClient().get(page_url('avto-dim')).status_code, 404)

    def test_blocked_page_cannot_be_edited(self):
        self.make_page(status=DealerPageStatus.BLOCKED)
        client = auth_client(self.dealer)
        self.assertEqual(self.fill(name='Інша').status_code, 403)
        self.assertEqual(client.post(SUBMIT).status_code, 403)
        self.assertEqual(client.post(LOGO, {'image': make_photo()}, format='multipart').status_code, 403)
        self.assertEqual(client.post(WITHDRAW).status_code, 403)


class SlugTests(_Base):
    def publish(self, name, user=None):
        page = self.make_page(user or make_dealer(), status=DealerPageStatus.MODERATION, slug=None, name=name)
        dealer_pages.publish(page)
        return page

    def test_transliterated_unique_and_kept_after_renaming(self):
        first = self.publish('Авто Дім', self.dealer)
        self.assertEqual(first.slug, 'avto-dim')
        self.assertEqual(self.publish('Авто Дім').slug, 'avto-dim-2')
        self.assertEqual(self.publish('Авто Дім').slug, 'avto-dim-3')
        first.name = 'Інша назва'
        first.status = DealerPageStatus.MODERATION
        first.save()
        dealer_pages.publish(first)
        self.assertEqual(first.slug, 'avto-dim')

    def test_reserved_and_empty_names(self):
        self.assertEqual(self.publish('Apply').slug, 'apply-2')
        self.assertEqual(self.publish('★★★').slug, 'dealer')

    def test_no_publication_without_the_dealer_status(self):
        page = self.make_page(make_user(), status=DealerPageStatus.MODERATION, slug=None)
        with self.assertRaisesMessage(dealer_pages.TransitionError, 'перевіреним дилером'):
            dealer_pages.publish(page)


class AdminModerationTests(_Base):
    def setUp(self):
        super().setUp()
        self.page = self.make_page(status=DealerPageStatus.MODERATION, slug=None)
        self.client.force_login(make_moderator())
        self.changelist = reverse('admin:local_listings_dealerpage_changelist')

    def act(self, action, **data):
        return self.client.post(self.changelist, {'action': action, '_selected_action': [self.page.pk], **data})

    def open_card(self):
        url = reverse('admin:local_listings_dealerpage_change', args=[self.page.pk])
        self.assertEqual(self.client.get(url).status_code, 200)

    def status(self):
        return DealerPage.objects.get(pk=self.page.pk).status

    def test_approval_needs_the_opened_and_current_version(self):
        self.act('publish_dealer_pages')
        self.assertEqual(self.status(), 'moderation')
        self.open_card()
        auth_client(self.dealer).patch(MINE, {'description': 'Підмінений опис'}, format='json')
        self.act('publish_dealer_pages')
        self.assertEqual(self.status(), 'moderation')
        self.open_card()
        self.act('publish_dealer_pages')
        self.assertEqual(self.status(), 'published')

    def test_reject_with_a_reason_tells_the_dealer(self):
        self.act('reject_dealer_pages', apply='1', reason='Невірна назва')
        page = DealerPage.objects.get()
        self.assertEqual((page.status, page.moderation_comment), ('rejected', 'Невірна назва'))
        self.assertEqual(Notification.objects.get(user=self.dealer).text, 'Невірна назва')

    def test_block_and_unblock(self):
        self.act('block_dealer_pages', apply='1', reason='Порушення')
        self.assertEqual(self.status(), 'blocked')
        self.act('unblock_dealer_pages')
        self.assertEqual(self.status(), 'draft')

    def test_staff_without_the_right_sees_nothing(self):
        self.client.force_login(make_user(is_staff=True))
        self.assertEqual(self.client.get(self.changelist).status_code, 403)

    def test_registered_without_adding(self):
        self.assertFalse(site._registry[DealerPage].has_add_permission(None))


class AccountDataTests(_Base):
    def setUp(self):
        super().setUp()
        self.page = self.make_page(description='Опис салону', address='вул. Шевченка, 1')
        self.page.logo = make_photo()
        self.page.save()

    def test_export_contains_the_page(self):
        data = build_user_export(self.dealer)['dealer_page']
        self.assertEqual(
            (data['name'], data['description'], data['address'], data['logo']),
            ('Авто Дім', 'Опис салону', 'вул. Шевченка, 1', self.page.logo.url))
        self.assertIsNone(build_user_export(make_user())['dealer_page'])

    def test_anonymisation_erases_page_and_logo(self):
        name = self.page.logo.name
        with self.captureOnCommitCallbacks(execute=True):
            anonymize_user(self.dealer)
        self.assertFalse(DealerPage.objects.exists())
        self.assertFalse(default_storage.exists(name))

    def test_listing_status_is_untouched_by_the_page(self):
        listing = make_local_listing(self.dealer)
        dealer_pages.block(self.page, 'причина')
        self.assertEqual(LocalListing.objects.get(pk=listing.pk).status, LocalListing.Status.ACTIVE)


class PhoneJournalTests(_Base):
    def setUp(self):
        super().setUp()
        self.page = self.make_page()
        self.viewer = make_user()
        self.url = f'{page_url("avto-dim")}contact/'

    def test_reveal_is_journalled_once_an_hour(self):
        client = auth_client(self.viewer)
        client.get(self.url)
        client.get(self.url)
        self.assertEqual(
            list(DealerContactView.objects.values_list('user', 'page')), [(self.viewer.pk, self.page.pk)])

    @override_settings(CONTACT_VIEW_ALERT_THRESHOLD=2)
    def test_many_salons_warn_the_moderators(self):
        moderator = make_moderator()
        self.make_page(make_dealer(), slug='druhyi', name='Другий')
        client = auth_client(self.viewer)
        client.get(self.url)
        self.assertFalse(Notification.objects.filter(user=moderator).exists())
        client.get(f'{page_url("druhyi")}contact/')
        notice = Notification.objects.get(user=moderator)
        self.assertIn(f'/admin/local_listings/dealercontactview/?user__id__exact={self.viewer.pk}', notice.link)
        self.client.force_login(moderator)
        self.assertEqual(self.client.get(notice.link).status_code, 200)

    @override_settings(CONTACT_VIEW_ALERT_THRESHOLD=2)
    def test_salon_phones_count_for_the_masters_phones_too(self):
        moderator = make_moderator()
        auth_client(self.viewer).get(self.url)
        profile = make_pro()
        record_master_view(profile, self.viewer)
        self.assertEqual(Notification.objects.filter(user=moderator).count(), 1)

    @override_settings(CONTACT_VIEW_RETENTION_DAYS=30)
    def test_old_rows_are_removed(self):
        for age in (31, 29):
            DealerContactView.objects.create(
                user=self.viewer, page=self.page, created_at=timezone.now() - timedelta(days=age))
        cleanup_contact_views()
        self.assertEqual(DealerContactView.objects.count(), 1)

    def test_journal_is_for_moderators_only(self):
        self.client.force_login(make_staff())
        url = reverse('admin:local_listings_dealercontactview_changelist')
        self.assertEqual(self.client.get(url).status_code, 403)


class GoneDealerTests(_Base):
    def setUp(self):
        super().setUp()
        self.client_of_dealer = APIClient()
        self.client_of_dealer.force_authenticate(self.dealer)  # authenticated before the change

    def save_after(self, **fields):
        type(self.dealer).objects.filter(pk=self.dealer.pk).update(**fields)
        return self.client_of_dealer.patch(MINE, {'name': 'Авто Дім'}, format='json')

    def test_nothing_is_stored_for_an_account_that_is_gone(self):
        for fields in ({'deleted_at': timezone.now()}, {'deleted_at': None, 'is_banned': True},
                       {'is_banned': False, 'is_active': False}):
            with self.subTest(fields=fields):
                self.assertEqual(self.save_after(**fields).status_code, 401)
                self.assertFalse(DealerPage.objects.exists())

    def test_lost_dealer_status(self):
        self.assertEqual(self.save_after(is_verified_dealer=False).status_code, 403)
        self.assertFalse(DealerPage.objects.exists())


class ModeratorNoticeTests(_Base):
    def setUp(self):
        super().setUp()
        self.moderator = make_moderator()
        self.page = self.make_page(status=DealerPageStatus.DRAFT, slug=None)
        self.client_of_dealer = auth_client(self.dealer)

    def notices(self):
        return Notification.objects.filter(user=self.moderator, type='moderation_pending').count()

    def test_a_loop_of_submit_and_withdraw_is_one_notice(self):
        for _ in range(3):
            self.assertEqual(self.client_of_dealer.post(SUBMIT).status_code, 200)
            self.assertEqual(self.client_of_dealer.post(WITHDRAW).status_code, 200)
        self.assertEqual(self.notices(), 1)

    def test_after_the_answer_the_next_submission_is_news(self):
        self.client_of_dealer.post(SUBMIT)
        dealer_pages.reject(DealerPage.objects.get(), 'Невірна назва')
        self.client_of_dealer.post(SUBMIT)
        self.assertEqual(self.notices(), 2)


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
class DealerPageRaceTests(TransactionTestCase):
    def setUp(self):
        _, city = make_region_city()
        self.dealer = make_dealer()
        self.page = DealerPage.objects.create(
            user=self.dealer, name='Авто Дім', city=city, status=DealerPageStatus.MODERATION)

    def test_save_that_waited_for_the_erasure_leaves_no_page(self):
        client = APIClient()
        client.force_authenticate(type(self.dealer).objects.get(pk=self.dealer.pk))
        _, response = overtaken(
            'users.services.default_account_types', lambda: anonymize_user(self.dealer),
            lambda: client.patch(MINE, {'name': 'Знову'}, format='json'))
        self.assertEqual(response.status_code, 401)
        self.assertFalse(DealerPage.objects.exists())

    def test_moderator_decision_and_erasure_do_not_deadlock(self):
        self.client.force_login(make_staff(superuser=True))  # group rights are flushed between these tests
        url = reverse('admin:local_listings_dealerpage_changelist')
        data = {'action': 'block_dealer_pages', '_selected_action': [self.page.pk], 'apply': '1', 'reason': 'x'}
        response, erased = overtaken(
            'local_listings.dealer_pages.notify', lambda: self.client.post(url, data),
            lambda: anonymize_user(self.dealer))
        self.assertEqual((response.status_code, erased), (302, True))
        self.assertFalse(DealerPage.objects.exists())
