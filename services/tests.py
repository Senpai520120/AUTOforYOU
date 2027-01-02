import shutil
import tempfile
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from local_listings.models import ContactView
from messaging.models import ContactBlock
from notifications.models import Notification
from reports.models import Report
from services import workflow
from services.models import (
    MAX_PHOTOS,
    REVIEW_AFTER_ACCEPTANCE,
    ProContactView,
    ProPhoto,
    ProProfile,
    ServiceCategory,
    ServiceRequest,
)
from services.tasks import cleanup_pro_contact_views
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_local_listing, make_pro, make_staff, make_user

API = '/api/v1/services/'
PHONE = '+380501234567'


def image_file(name='work.jpg'):
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new('RGB', (40, 30), 'red').save(buffer, 'JPEG')
    return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/jpeg')


def category(slug='avtoelektryk'):
    return ServiceCategory.objects.get(slug=slug)


def request_payload(profile, **extra):
    return {
        'master': profile.pk, 'category': category().pk, 'description': 'Не заводиться',
        'contact_phone': '067 111 22 33', 'agreed_to_share': True, **extra,
    }


class MediaTestCase(CleanCacheTestCase):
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


class PublicCatalogueTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.pro = make_pro(display_name='Опублікований', price_from='500', works_on_site=True)
        cls.other = make_pro(display_name='Маляр', category='malyarni-roboty', price_from='900')
        cls.hidden = [
            make_pro(display_name=f'hidden-{s}', status=s)
            for s in ('draft', 'moderation', 'rejected', 'blocked')
        ]
        cls.banned = make_pro(make_user(is_active=False), display_name='banned')
        cls.leaving = make_pro(make_user(deletion_scheduled_at=timezone.now()), display_name='leaving')

    def _names(self, query=''):
        response = APIClient().get(f'{API}pros/{query}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return [row['display_name'] for row in response.data['results']]

    def test_only_published_profiles_of_live_accounts(self):
        self.assertEqual(sorted(self._names()), ['Маляр', 'Опублікований'])

    def test_no_public_answer_contains_the_phone(self):
        for url in ('pros/', f'pros/{self.pro.pk}/', 'categories/', 'cities/'):
            response = APIClient().get(API + url)
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertNotIn(PHONE, response.content.decode())
            self.assertNotIn('"phone"', response.content.decode())

    def test_hidden_profile_is_404(self):
        for profile in (*self.hidden, self.banned, self.leaving):
            with self.subTest(profile.display_name):
                response = APIClient().get(f'{API}pros/{profile.pk}/')
                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_filters(self):
        self.assertEqual(self._names('?category=malyarni-roboty'), ['Маляр'])
        self.assertEqual(self._names('?max_price=600'), ['Опублікований'])
        self.assertEqual(self._names('?on_site=1'), ['Опублікований'])
        self.assertEqual(self._names('?verified=1'), [])
        self.assertEqual(self._names(f'?city={self.pro.city_id + 1000}'), [])
        self.assertEqual(self._names('?sort=price'), ['Опублікований', 'Маляр'])
        self.assertEqual(len(self._names('?max_price=abc&city=x&min_rating=nan')), 2)

    def test_price_filter_looks_at_the_chosen_category_only(self):
        self.pro.services.create(category=category('malyarni-roboty'), price_from='5000')
        self.assertEqual(self._names('?category=malyarni-roboty&max_price=1000'), ['Маляр'])

    def test_rating_filter_and_order(self):
        ProProfile.objects.filter(pk=self.other.pk).update(rating_avg='4.50', rating_count=2)
        self.assertEqual(self._names('?min_rating=4'), ['Маляр'])
        self.assertEqual(self._names(), ['Маляр', 'Опублікований'])

    def test_categories_count_only_public_masters(self):
        rows = APIClient().get(f'{API}categories/').data
        counts = {row['slug']: row['pros_count'] for row in rows}
        self.assertEqual((counts['avtoelektryk'], counts['malyarni-roboty'], counts['hbo']), (1, 1, 0))
        for slug in ('zvariuvalni-roboty', 'avtomekhanik', 'deteilinh'):
            self.assertIn(slug, counts)

    def test_catalog_cities(self):
        rows = APIClient().get(f'{API}cities/').data
        self.assertEqual([row['id'] for row in rows], [self.pro.city_id])
        self.assertEqual(sorted(rows[0]['categories']), ['avtoelektryk', 'malyarni-roboty'])

    @override_settings(C2C_ENABLED=False)
    def test_city_search_of_the_wizard_does_not_depend_on_the_c2c_flag(self):
        response = APIClient().get(f'{API}places/', {'q': self.pro.city.name})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(self.pro.city_id, [row['id'] for row in response.data])

    @override_settings(C2C_ENABLED=False)
    def test_regions_do_not_depend_on_the_c2c_flag(self):
        self.assertEqual(APIClient().get(f'{API}regions/').status_code, status.HTTP_200_OK)

    @override_settings(SERVICES_ENABLED=False)
    def test_flag_off_is_404(self):
        for url in ('pros/', 'categories/', f'pros/{self.pro.pk}/'):
            self.assertEqual(APIClient().get(API + url).status_code, status.HTTP_404_NOT_FOUND)

    def test_contact_needs_sign_in(self):
        response = APIClient().get(f'{API}pros/{self.pro.pk}/contact/')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_contact_for_signed_in_user(self):
        response = auth_client(make_user()).get(f'{API}pros/{self.pro.pk}/contact/')
        self.assertEqual(response.data, {'phone': PHONE})

    def test_contact_of_hidden_profile_is_404(self):
        response = auth_client(make_user()).get(f'{API}pros/{self.hidden[0].pk}/contact/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_contact_is_limited(self):
        from unittest import mock

        from rest_framework.throttling import ScopedRateThrottle

        client = auth_client(make_user())
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'contact': '1/hour'}):
            client.get(f'{API}pros/{self.pro.pk}/contact/')
            response = client.get(f'{API}pros/{self.pro.pk}/contact/')
        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)


class MyProfileTests(MediaTestCase):
    URL = f'{API}me/profile/'

    def setUp(self):
        super().setUp()
        self.user = make_user()
        self.client = auth_client(self.user)

    def _patch(self, data, expected=status.HTTP_200_OK):
        response = self.client.patch(self.URL, data, format='json')
        self.assertEqual(response.status_code, expected, getattr(response, 'data', None))
        return response.data

    def test_anonymous_is_401(self):
        for response in (APIClient().get(self.URL), APIClient().patch(self.URL, {}, format='json'),
                         APIClient().post(f'{self.URL}submit/'), APIClient().post(f'{self.URL}photos/')):
            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_no_profile_yet_is_404(self):
        self.assertEqual(self.client.get(self.URL).status_code, status.HTTP_404_NOT_FOUND)

    def test_account_reports_the_master_profile_after_the_first_save(self):
        def has_profile():
            return self.client.get('/api/v1/auth/profile/').data['has_master_profile']

        self.assertFalse(has_profile())
        self._patch({'display_name': 'Петро'})
        self.user.refresh_from_db()
        self.assertTrue(has_profile())

    def test_service_without_a_category_is_400(self):
        # A PATCH is partial; the required fields of a nested offer must not become optional with it.
        for offer in ({}, {'price_from': '10'}):
            with self.subTest(offer=offer):
                errors = self._patch({'services': [offer]}, status.HTTP_400_BAD_REQUEST)
                self.assertIn('category', errors['services'][0])

    def test_steps_are_saved_and_missing_shrinks(self):
        data = self._patch({'display_name': 'Петро'})
        self.assertEqual(data['missing'], ['services', 'city', 'kind'])
        pro = make_pro()
        data = self._patch({
            'kind': 'sto', 'phone': '050 123 45 67', 'city': pro.city_id,
            'services': [{'category': category().pk, 'price_from': '350.50'}],
        })
        self.assertEqual(data['missing'], [])
        self.assertEqual((data['status'], data['phone'], data['region']), ('draft', PHONE, pro.region_id))
        self.assertEqual(data['services'][0]['price_from'], '350.50')

    def test_master_cannot_write_moderation_state(self):
        data = self._patch({
            'status': 'published', 'is_verified': True, 'rating_avg': '5.00', 'rating_count': 9,
            'moderation_comment': 'x',
        })
        profile = ProProfile.objects.get(user=self.user)
        self.assertEqual(
            (profile.status, profile.is_verified, profile.rating_avg, profile.rating_count, data['status']),
            ('draft', False, None, 0, 'draft'))

    def test_contacts_are_refused_in_public_texts(self):
        for field in ('display_name', 'description', 'address', 'schedule'):
            with self.subTest(field):
                self._patch({field: f'Дзвоніть {PHONE}'}, expected=status.HTTP_400_BAD_REQUEST)

    def test_duplicate_category_is_refused(self):
        offer = {'category': category().pk}
        self._patch({'services': [offer, offer]}, expected=status.HTTP_400_BAD_REQUEST)

    def test_submit_requires_fields(self):
        self._patch({'display_name': 'Петро'})
        response = self.client.post(f'{self.URL}submit/')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(ProProfile.objects.get(user=self.user).status, 'draft')

    def test_submit_complete_profile(self):
        make_pro(self.user, status='draft')
        response = self.client.post(f'{self.URL}submit/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'moderation')

    def test_editing_published_text_returns_to_moderation(self):
        make_pro(self.user)
        self.assertEqual(self._patch({'description': 'Новий опис'})['status'], 'moderation')

    def test_editing_prices_and_on_site_stays_published(self):
        make_pro(self.user)
        data = self._patch({'works_on_site': True, 'services': [{'category': category().pk, 'price_from': '1'}]})
        self.assertEqual(data['status'], 'published')

    def test_removing_a_required_field_hides_the_profile(self):
        make_pro(self.user)
        self.assertEqual(self._patch({'services': []})['status'], 'draft')

    def test_new_identity_loses_the_verified_mark(self):
        profile = make_pro(self.user)
        workflow.verify_profile(profile, make_staff())
        self.assertFalse(self._patch({'phone': '0991112233'})['is_verified'])

    def test_description_keeps_the_verified_mark(self):
        profile = make_pro(self.user)
        workflow.verify_profile(profile, make_staff())
        self.assertTrue(self._patch({'description': 'Досвід 10 років'})['is_verified'])

    def test_blocked_master_cannot_edit_or_submit(self):
        make_pro(self.user, status='blocked')
        self._patch({'display_name': 'x'}, expected=status.HTTP_403_FORBIDDEN)
        response = self.client.post(f'{self.URL}submit/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_photo_upload_caption_and_delete(self):
        make_pro(self.user)
        response = self.client.post(
            f'{self.URL}photos/', {'image': image_file(), 'caption': 'Бампер'}, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        photo = ProPhoto.objects.get()
        self.assertRegex(photo.image.name, r'^services/[0-9a-f]{32}\.jpg$')
        self.assertEqual(ProProfile.objects.get(user=self.user).status, 'moderation')
        url = f'{self.URL}photos/{photo.pk}/'
        self.assertEqual(self.client.patch(url, {'caption': 'Крило'}).data['caption'], 'Крило')
        storage, name = photo.image.storage, photo.image.name
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.delete(url).status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(storage.exists(name))

    def test_not_an_image_is_refused(self):
        make_pro(self.user)
        fake = SimpleUploadedFile('x.jpg', b'<?php', content_type='image/jpeg')
        response = self.client.post(f'{self.URL}photos/', {'image': fake}, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(ProPhoto.objects.count(), 0)

    def test_photo_limit(self):
        profile = make_pro(self.user)
        ProPhoto.objects.bulk_create(
            ProPhoto(profile=profile, image='services/a.jpg', thumbnail='services/a.jpg')
            for _ in range(MAX_PHOTOS))
        response = self.client.post(f'{self.URL}photos/', {'image': image_file()}, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_foreign_photo_is_404(self):
        foreign = ProPhoto.objects.create(profile=make_pro(), image=image_file(), thumbnail=image_file())
        make_pro(self.user)
        url = f'{self.URL}photos/{foreign.pk}/'
        self.assertEqual(self.client.delete(url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.patch(url, {'caption': 'x'}).status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(ProPhoto.objects.filter(pk=foreign.pk).exists())


@override_settings(PHONE_VERIFICATION_REQUIRED=True)
class ConfirmedPhoneTests(CleanCacheTestCase):
    CONFIRMED = '+380671112233'

    def setUp(self):
        super().setUp()
        self.master = make_user(verified_phone=self.CONFIRMED, phone_verified_at=timezone.now())
        self.client = auth_client(self.master)

    def _reveal(self, profile):
        response = auth_client(make_user()).get(f'{API}pros/{profile.pk}/contact/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response.data['phone']

    def test_only_the_confirmed_number_is_revealed(self):
        self.assertEqual(self._reveal(make_pro(self.master, phone=PHONE)), self.CONFIRMED)
        self.assertIsNone(self._reveal(make_pro(phone=PHONE)))

    def test_typed_number_is_ignored(self):
        make_pro(self.master, phone=self.CONFIRMED)
        data = self.client.patch(f'{API}me/profile/', {'phone': PHONE}, format='json').data
        self.assertEqual((data['phone'], data['phone_locked'], data['status']), (self.CONFIRMED, True, 'published'))
        self.assertEqual(ProProfile.objects.get(user=self.master).phone, self.CONFIRMED)

    def test_profile_without_a_number_is_submitted_and_the_typed_one_is_dropped(self):
        user = make_user()
        make_pro(user, status='draft', phone=PHONE)
        response = auth_client(user).post(f'{API}me/profile/submit/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        profile = ProProfile.objects.get(user=user)
        self.assertEqual((profile.status, profile.phone), ('moderation', ''))

    def test_unconfirmed_number_is_in_no_public_answer(self):
        # a number left in the row (typed earlier, or the confirmation removed since)
        profile = make_pro(phone=PHONE)
        for url in ('pros/', f'pros/{profile.pk}/'):
            response = APIClient().get(API + url)
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertNotIn(PHONE, response.content.decode())
        self.assertFalse(APIClient().get(f'{API}pros/{profile.pk}/').data['has_phone'])
        self.assertIsNone(self._reveal(profile))
        self.assertEqual(auth_client(profile.user).get(f'{API}me/profile/').data['phone'], '')

    def test_card_says_that_there_is_a_number_without_showing_it(self):
        profile = make_pro(self.master, phone=self.CONFIRMED)
        response = APIClient().get(f'{API}pros/{profile.pk}/')
        self.assertTrue(response.data['has_phone'])
        self.assertNotIn(self.CONFIRMED, response.content.decode())

    def test_master_without_a_number_takes_requests(self):
        profile = make_pro(phone='')
        response = auth_client(make_user()).post(f'{API}requests/', request_payload(profile), format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        incoming = auth_client(profile.user).get(f'{API}requests/incoming/').data['results']
        self.assertEqual([row['id'] for row in incoming], [response.data['id']])

    def test_submit_with_another_confirmed_number_voids_the_verified_mark(self):
        make_pro(self.master, status='draft', phone=PHONE, is_verified=True)
        response = self.client.post(f'{API}me/profile/submit/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        profile = ProProfile.objects.get(user=self.master)
        self.assertEqual((profile.phone, profile.is_verified, profile.status), (self.CONFIRMED, False, 'moderation'))


class ContactLogTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.visitor = make_user()
        self.client = auth_client(self.visitor)
        self.moderator = make_staff()
        self.moderator.groups.add(Group.objects.get(name='Модератори'))

    def _reveal(self, profile):
        response = self.client.get(f'{API}pros/{profile.pk}/contact/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def _alerts(self):
        return Notification.objects.filter(user=self.moderator, link__contains='procontactview').count()

    def test_reveal_is_logged_once_an_hour(self):
        profile = make_pro()
        self._reveal(profile)
        self._reveal(profile)
        self.assertEqual(list(ProContactView.objects.values_list('user', 'profile')), [(self.visitor.pk, profile.pk)])

    @override_settings(CONTACT_VIEW_ALERT_THRESHOLD=2)
    def test_moderators_are_warned_once_at_the_threshold(self):
        self._reveal(make_pro())
        self.assertEqual(self._alerts(), 0)
        self._reveal(make_pro())
        self._reveal(make_pro())
        self.assertEqual(self._alerts(), 1)

    @override_settings(CONTACT_VIEW_ALERT_THRESHOLD=2)
    def test_sellers_phones_count_towards_the_threshold(self):
        ContactView.objects.create(user=self.visitor, listing=make_local_listing(make_user()))
        self._reveal(make_pro())
        self.assertEqual(self._alerts(), 1)

    @override_settings(CONTACT_VIEW_RETENTION_DAYS=30)
    def test_old_rows_are_deleted(self):
        profile, now = make_pro(), timezone.now()
        old = ProContactView.objects.create(user=self.visitor, profile=profile, created_at=now - timedelta(days=31))
        fresh = ProContactView.objects.create(user=self.visitor, profile=profile, created_at=now - timedelta(days=29))
        self.assertEqual(cleanup_pro_contact_views(), {'deleted': 1})
        self.assertEqual(list(ProContactView.objects.all()), [fresh])
        self.assertFalse(ProContactView.objects.filter(pk=old.pk).exists())


class RequestTests(CleanCacheTestCase):
    URL = f'{API}requests/'

    def setUp(self):
        super().setUp()
        self.master = make_user()
        self.profile = make_pro(self.master)
        self.author = make_user(first_name='Олег')
        self.client = auth_client(self.author)

    def _create(self, client=None, expected=status.HTTP_201_CREATED, **extra):
        response = (client or self.client).post(
            self.URL, request_payload(self.profile, **extra), format='json')
        self.assertEqual(response.status_code, expected, getattr(response, 'data', None))
        return response.data

    def _status(self, client, pk, value):
        return client.post(f'{self.URL}{pk}/status/', {'status': value}, format='json')

    def test_anonymous_is_401(self):
        self._create(client=APIClient(), expected=status.HTTP_401_UNAUTHORIZED)
        for url in (self.URL, f'{self.URL}incoming/'):
            self.assertEqual(APIClient().get(url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_create_normalises_phone_and_records_consent(self):
        data = self._create()
        row = ServiceRequest.objects.get(pk=data['id'])
        self.assertEqual((row.contact_phone, row.status, row.author), ('+380671112233', 'new', self.author))
        self.assertIsNotNone(row.consent_at)

    def test_validation(self):
        bad = (
            {'agreed_to_share': False},
            {'contact_phone': '123'},
            {'category': category('hbo').pk},
            {'desired_date': str(timezone.localdate() - timedelta(days=1))},
        )
        for extra in bad:
            with self.subTest(extra):
                self._create(expected=status.HTTP_400_BAD_REQUEST, **extra)
        self.assertEqual(ServiceRequest.objects.count(), 0)

    def test_not_to_yourself(self):
        self._create(client=auth_client(self.master), expected=status.HTTP_400_BAD_REQUEST)

    def test_not_to_hidden_profile(self):
        ProProfile.objects.filter(pk=self.profile.pk).update(status='moderation')
        self._create(expected=status.HTTP_400_BAD_REQUEST)

    def test_one_open_request_per_master_and_category(self):
        self._create()
        self._create(expected=status.HTTP_400_BAD_REQUEST)

    @override_settings(EMAIL_VERIFICATION_REQUIRED=True)
    def test_unverified_email_is_403(self):
        self._create(client=auth_client(make_user(verified=False)), expected=status.HTTP_403_FORBIDDEN)

    @override_settings(CAPTCHA_PROVIDER='honeypot', CAPTCHA_MIN_FILL_SECONDS=0)
    def test_captcha_is_required(self):
        data = self._create(expected=status.HTTP_400_BAD_REQUEST, website='spam')
        self.assertEqual(data['code'], 'captcha_failed')

    def test_rate_limit(self):
        from unittest import mock

        from rest_framework.throttling import ScopedRateThrottle

        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'service_request': '1/hour'}):
            self._create()
            self._create(expected=status.HTTP_429_TOO_MANY_REQUESTS)

    def test_lists_show_only_own_rows(self):
        pk = self._create()['id']
        self.assertEqual([r['id'] for r in self.client.get(self.URL).data['results']], [pk])
        self.assertEqual(self.client.get(f'{self.URL}incoming/').data['results'], [])
        incoming = auth_client(self.master).get(f'{self.URL}incoming/').data['results']
        self.assertEqual((incoming[0]['client_name'], incoming[0]['contact_phone']), ('Олег', '+380671112233'))
        stranger = auth_client(make_user())
        self.assertEqual(stranger.get(self.URL).data['results'], [])
        self.assertEqual(stranger.get(f'{self.URL}incoming/').data['results'], [])

    def test_only_the_master_changes_status(self):
        pk = self._create()['id']
        self.assertEqual(self._status(self.client, pk, 'accepted').status_code, status.HTTP_403_FORBIDDEN)
        stranger = auth_client(make_user())
        self.assertEqual(self._status(stranger, pk, 'accepted').status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self._status(APIClient(), pk, 'accepted').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(ServiceRequest.objects.get(pk=pk).status, 'new')

    def test_master_transitions(self):
        pk = self._create()['id']
        master = auth_client(self.master)
        self.assertEqual(self._status(master, pk, 'done').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._status(master, pk, 'cancelled').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._status(master, pk, 'accepted').status_code, status.HTTP_200_OK)
        self.assertEqual(self._status(master, pk, 'done').status_code, status.HTTP_200_OK)
        self.assertEqual(self._status(master, pk, 'declined').status_code, status.HTTP_400_BAD_REQUEST)

    def test_declined_request_hides_the_phone(self):
        pk = self._create()['id']
        response = self._status(auth_client(self.master), pk, 'declined')
        self.assertEqual(response.data['contact_phone'], '')

    def test_cancel_is_for_the_author_only(self):
        pk = self._create()['id']
        url = f'{self.URL}{pk}/cancel/'
        self.assertEqual(auth_client(self.master).post(url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(auth_client(make_user()).post(url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post(url).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.post(url).status_code, status.HTTP_400_BAD_REQUEST)


class AccountDataTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.master = make_user(first_name='Марія')
        self.profile = make_pro(self.master, description='Мій опис')
        self.author = make_user()
        self.request = ServiceRequest.objects.create(
            author=self.author, master=self.profile, category=category(), contact_phone='+380671112233',
            description='секрет клієнта', consent_at=timezone.now())

    def test_export_has_own_side_only(self):
        from services.account import export_services_data

        own = export_services_data(self.master)
        self.assertEqual(own['pro_profile']['phone'], PHONE)
        self.assertNotIn('contact_phone', own['service_requests_received'][0])
        theirs = export_services_data(self.author)
        self.assertIsNone(theirs['pro_profile'])
        self.assertEqual(theirs['service_requests'][0]['contact_phone'], '+380671112233')

    def test_anonymised_master_leaves_no_personal_data(self):
        from users.services import anonymize_user

        anonymize_user(self.master)
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.phone, self.profile.description, self.profile.status), ('', '', 'draft'))
        self.assertNotEqual(self.profile.display_name, 'Іван Майстер')
        self.request.refresh_from_db()
        self.assertEqual((self.request.status, self.request.contact_phone), ('declined', ''))

    def test_blocked_master_no_longer_reads_client_phones(self):
        url = '/api/v1/services/requests/incoming/'
        results = auth_client(self.master).get(url).json()['results']
        self.assertEqual([r['contact_phone'] for r in results], [self.request.contact_phone])
        self.assertTrue(self.request.contact_phone)
        ProProfile.objects.filter(pk=self.profile.pk).update(status='blocked')
        results = auth_client(self.master).get(url).json()['results']
        self.assertEqual([r['contact_phone'] for r in results], [''])

    def test_moderators_may_read_reviews(self):
        from django.contrib.auth.models import Group

        for name in ('Модератори', 'Адміністратори'):
            self.assertTrue(Group.objects.get(name=name).permissions.filter(codename='view_proreview').exists())

    def test_anonymised_client_leaves_no_personal_data(self):
        from users.services import anonymize_user

        anonymize_user(self.author)
        self.request.refresh_from_db()
        self.assertEqual(
            (self.request.contact_phone, self.request.description, self.request.status), ('', '', 'cancelled'))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.phone, PHONE)


class AdminModerationTests(CleanCacheTestCase):
    URL = reverse('admin:services_proprofile_changelist')

    def setUp(self):
        super().setUp()
        self.profile = make_pro(status='moderation')
        self.moderator = make_staff()
        self.moderator.groups.add(Group.objects.get(name='Модератори'))
        self.client.force_login(self.moderator)

    def _open(self):
        response = self.client.get(reverse('admin:services_proprofile_change', args=[self.profile.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def _act(self, action, **extra):
        return self.client.post(self.URL, {'action': action, '_selected_action': [self.profile.pk], **extra})

    def test_unseen_profile_cannot_be_published_or_verified(self):
        self._act('publish')
        self._act('mark_verified')
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.status, self.profile.is_verified), ('moderation', False))

    def test_edit_after_the_review_blocks_publication_until_reopened(self):
        self._open()
        response = auth_client(self.profile.user).patch(
            f'{API}me/profile/', {'description': 'Підмінений текст'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self._act('publish')
        self._act('mark_verified')
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.status, self.profile.is_verified), ('moderation', False))
        self._open()
        self._act('publish')
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, 'published')

    @override_settings(PHONE_VERIFICATION_REQUIRED=True)
    def test_master_without_a_confirmed_phone_is_published_without_it(self):
        self._open()
        self._act('publish')
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, 'published')
        response = auth_client(make_user()).get(f'{API}pros/{self.profile.pk}/contact/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data['phone'])

    def test_group_can_publish_and_verify(self):
        self._open()
        self._act('publish')
        self._act('mark_verified')
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.status, self.profile.is_verified, self.profile.verified_by),
                         ('published', True, self.moderator))
        self.assertIsNotNone(self.profile.verified_at)

    def test_reject_needs_a_reason(self):
        self._act('reject', apply='1', reason='  ')
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, 'moderation')
        self._act('reject', apply='1', reason='Немає фото')
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.status, self.profile.moderation_comment), ('rejected', 'Немає фото'))

    def test_block_drops_the_verified_mark(self):
        self._act('mark_verified')
        self._act('block', apply='1', reason='Шахрайство')
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.status, self.profile.is_verified), ('blocked', False))

    def test_view_only_staff_cannot_moderate(self):
        from django.contrib.auth.models import Permission

        viewer = make_staff()
        viewer.user_permissions.add(Permission.objects.get(codename='view_proprofile'))
        self.client.force_login(viewer)
        self._act('publish')
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.status, 'moderation')


class ReviewTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.master = make_user()
        self.profile = make_pro(self.master)
        self.author = make_user(first_name='Олег')
        self.client = auth_client(self.author)
        self.request = self._request()

    def _request(self, author=None, state='done'):
        return ServiceRequest.objects.create(
            author=author or self.author, master=self.profile, category=category(), status=state,
            consent_at=timezone.now())

    def _review(self, client=None, service_request=None, expected=status.HTTP_201_CREATED, **extra):
        data = {'quality': 5, 'politeness': 4, 'punctuality': 4, 'text': 'Зробив добре', **extra}
        url = f'{API}requests/{(service_request or self.request).pk}/review/'
        response = (client or self.client).post(url, data, format='json')
        self.assertEqual(response.status_code, expected, getattr(response, 'data', None))
        return response.data

    def _reviews(self):
        return APIClient().get(f'{API}pros/{self.profile.pk}/reviews/').data['results']

    def test_only_the_author_reviews(self):
        self._review(client=APIClient(), expected=status.HTTP_401_UNAUTHORIZED)
        self._review(client=auth_client(self.master), expected=status.HTTP_403_FORBIDDEN)
        self._review(client=auth_client(make_user()), expected=status.HTTP_404_NOT_FOUND)
        self.assertEqual(self._reviews(), [])

    def test_only_after_done(self):
        for state in ('new', 'accepted', 'declined', 'cancelled'):
            with self.subTest(state):
                ServiceRequest.objects.filter(pk=self.request.pk).update(status=state)
                self._review(expected=status.HTTP_400_BAD_REQUEST)

    def _block(self, blocker, blocked):
        ServiceRequest.objects.filter(pk=self.request.pk).update(status='accepted', accepted_at=timezone.now())
        ContactBlock.objects.create(blocker=blocker, blocked=blocked)
        self.request.refresh_from_db()

    def test_client_who_blocks_the_master_keeps_the_review(self):
        self._block(self.author, self.master)
        self.assertEqual((self.request.status, self.request.client_outcome), ('cancelled', 'not_done'))
        self.assertIsNotNone(self.request.client_outcome_at)
        # The one-day term of «not done» applies.
        self._review(expected=status.HTTP_400_BAD_REQUEST)
        ServiceRequest.objects.filter(pk=self.request.pk).update(accepted_at=timezone.now() - REVIEW_AFTER_ACCEPTANCE)
        self._review()

    def test_master_who_blocks_the_client_reports_no_outcome_for_him(self):
        self._block(self.master, self.author)
        self.assertEqual((self.request.status, self.request.client_outcome), ('declined', ''))

    def test_accepting_waits_for_a_block_on_either_account(self):
        ServiceRequest.objects.filter(pk=self.request.pk).update(status='new')

        def block_commits_meanwhile(*user_ids):
            self.assertEqual(set(user_ids), {self.master.pk, self.author.pk})
            ContactBlock.objects.create(blocker=self.author, blocked=self.master)

        with mock.patch.object(workflow, 'lock_users', side_effect=block_commits_meanwhile), \
                self.assertRaises(workflow.TransitionError):
            workflow.change_request_status(self.request.pk, 'accepted', workflow.MASTER_TRANSITIONS)
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, 'new')

    def test_one_review_per_request(self):
        self._review()
        self._review(expected=status.HTTP_400_BAD_REQUEST)

    def test_bad_score_and_contacts_are_refused(self):
        for extra in ({'quality': 0}, {'punctuality': 6}, {'text': f'Дзвоніть {PHONE}'}):
            with self.subTest(extra):
                self._review(expected=status.HTTP_400_BAD_REQUEST, **extra)

    def test_rating_is_recalculated(self):
        self._review()
        other = make_user()
        self._review(client=auth_client(other), service_request=self._request(other), quality=1, politeness=1, punctuality=1)
        self.profile.refresh_from_db()
        self.assertEqual((str(self.profile.rating_avg), self.profile.rating_count), ('2.67', 2))
        review = self.request.review
        review.is_published = False
        review.save()
        self.profile.refresh_from_db()
        self.assertEqual((str(self.profile.rating_avg), self.profile.rating_count), ('1.00', 1))
        self.assertEqual(len(self._reviews()), 1)
        self.profile.requests.exclude(pk=self.request.pk).get().review.delete()
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.rating_avg, self.profile.rating_count), (None, 0))

    def test_public_review_shows_display_name_only(self):
        self._review()
        row = self._reviews()[0]
        self.assertEqual((row['author_name'], row['score']), ('Олег', '4.33'))
        self.assertNotIn(self.author.email, str(row))

    def test_reviews_of_hidden_profile_are_404(self):
        ProProfile.objects.filter(pk=self.profile.pk).update(status='blocked')
        response = APIClient().get(f'{API}pros/{self.profile.pk}/reviews/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_only_the_master_replies(self):
        pk = self._review()['id']
        url = f'{API}reviews/{pk}/reply/'
        data = {'reply': 'Дякую'}
        self.assertEqual(APIClient().post(url, data).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.post(url, data).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(auth_client(make_user()).post(url, data).status_code, status.HTTP_404_NOT_FOUND)
        master = auth_client(self.master)
        self.assertEqual(master.post(url, {'reply': PHONE}).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(master.post(url, data).data['reply'], 'Дякую')

    def test_report_of_a_review(self):
        pk = self._review()['id']
        url = f'{API}reviews/{pk}/report/'
        data = {'reason': 'fraud'}
        self.assertEqual(APIClient().post(url, data).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.post(url, data).status_code, status.HTTP_400_BAD_REQUEST)
        other = auth_client(make_user())
        self.assertEqual(other.post(url, data).status_code, status.HTTP_201_CREATED)
        self.assertEqual(other.post(url, data).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Report.objects.get().pro_review_id, pk)

    def test_moderator_hides_a_reported_review(self):
        pk = self._review()['id']
        report = Report.objects.create(reporter=make_user(), pro_review_id=pk, reason='fraud')
        moderator = make_staff()
        moderator.groups.add(Group.objects.get(name='Модератори'))
        self.client.force_login(moderator)
        self.client.post(
            reverse('admin:reports_report_changelist'),
            {'action': 'hide_pro_review', '_selected_action': [report.pk]})
        report.refresh_from_db()
        self.assertEqual((report.status, self._reviews()), ('reviewed', []))


class NotificationTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.master = make_user()
        self.profile = make_pro(self.master)
        self.author = make_user()

    def _types(self, user):
        return list(Notification.objects.filter(user=user).order_by('pk').values_list('type', flat=True))

    def test_request_life_cycle(self):
        client, master = auth_client(self.author), auth_client(self.master)
        pk = client.post(f'{API}requests/', request_payload(self.profile), format='json').data['id']
        self.assertEqual(self._types(self.master), ['service_request_new'])
        master.post(f'{API}requests/{pk}/status/', {'status': 'accepted'})
        master.post(f'{API}requests/{pk}/status/', {'status': 'done'})
        self.assertEqual(self._types(self.author), ['service_request_status', 'service_review_ask'])
        client.post(f'{API}requests/{pk}/review/', {'quality': 5, 'politeness': 5, 'punctuality': 5})
        self.assertEqual(self._types(self.master), ['service_request_new', 'service_review_new'])
        self.assertNotIn('+380', str(list(Notification.objects.values_list('title', 'text'))))

    def test_moderation_round(self):
        moderator = make_staff()
        moderator.groups.add(Group.objects.get(name='Модератори'))
        ProProfile.objects.filter(pk=self.profile.pk).update(status='draft')
        self.profile.refresh_from_db()
        workflow.submit_profile(self.profile)
        self.assertEqual(self._types(moderator), ['service_moderation'])
        workflow.reject_profile(self.profile, 'Немає фото')
        note = Notification.objects.get(user=self.master)
        self.assertEqual((note.type, note.text), ('service_profile_status', 'Немає фото'))
