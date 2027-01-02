"""Feed of clients' requests to masters (9.70)."""
import json
from datetime import timedelta
from itertools import count
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from audit.models import AuditLog
from local_listings.models import City
from messaging.models import ContactBlock
from notifications.models import Notification, NotificationPreference
from services import feed
from services.account import anonymize_services_data, export_services_data
from services.models import OpenRequest, ProProfile, RequestOffer, ServiceCategory, ServiceRequest
from services.notify import open_request_published
from services.tasks import maintain_open_requests, notify_masters_of_open_request
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_offer,
    make_open_request,
    make_pro,
    make_region_city,
    make_staff,
    make_user,
)

API = '/api/v1/services/'
PHONE = '+380671112233'
CHOICE = {'contact_phone': '067 111 22 33', 'agreed_to_share': True}
ANSWER = {'price_uah': '900', 'price_type': 'from', 'text': 'Зможу сьогодні після обіду'}


def new_request(**extra):
    return {
        'category': ServiceCategory.objects.get(slug='avtoelektryk').pk, 'city': make_region_city()[1].pk,
        'description': 'Не заводиться вранці', 'visit': 'any', **extra,
    }


_phones = count(1)


def verified_client():
    return make_user(verified_phone=f'+38093{next(_phones):07d}', phone_verified_at=timezone.now())


def types_of(user):
    return list(Notification.objects.filter(user=user).values_list('type', flat=True))


class FeedTestCase(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.client_user = make_user(first_name='Секретний', last_name='Клієнт', phone=PHONE)
        cls.master = make_pro(display_name='Перший')
        cls.other_master = make_pro(display_name='Другий')

    def post(self, user, path, data=None):
        with self.captureOnCommitCallbacks(execute=True):
            return auth_client(user).post(API + path, data or {}, format='json')

    def get(self, user, path):
        return auth_client(user).get(API + path)

    def feed_ids(self, profile, query=''):
        response = self.get(profile.user, f'feed/{query}')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return [row['id'] for row in response.data['results']]


class CreateTests(FeedTestCase):
    def test_request_is_created_with_the_chosen_lifetime(self):
        response = self.post(self.client_user, 'open-requests/', new_request(lifetime_days=2, budget_uah='1500'))
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        created = OpenRequest.objects.get(pk=response.data['id'])
        self.assertAlmostEqual(
            (created.expires_at - created.created_at).total_seconds(), timedelta(days=2).total_seconds(), delta=60)

    def test_default_lifetime_is_three_days_and_longer_is_refused(self):
        response = self.post(self.client_user, 'open-requests/', new_request())
        self.assertEqual(response.data['lifetime_days'], 3)
        response = self.post(self.client_user, 'open-requests/', new_request(lifetime_days=4))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_contacts_in_public_texts_are_refused(self):
        for field, value in (
            ('description', 'Дзвоніть 067 111 22 33'), ('description', 'пишіть me@mail.com'),
            ('car_model', 'www.example.com'), ('car_make', '+380671112233'),
        ):
            response = self.post(self.client_user, 'open-requests/', new_request(**{field: value}))
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, value)
            self.assertIn('контактні дані', str(response.data[field]))
        self.assertFalse(OpenRequest.objects.exists())

    @override_settings(NEW_ACCOUNT_ADS_PER_DAY=0)  # an older account: only the limit of open requests applies
    def test_fourth_open_request_is_refused_and_a_closed_one_frees_the_place(self):
        rows = [make_open_request(self.client_user) for _ in range(3)]
        response = self.post(self.client_user, 'open-requests/', new_request())
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['detail'], feed.TOO_MANY_OPEN_TEXT)
        self.post(self.client_user, f'open-requests/{rows[0].pk}/close/')
        response = self.post(self.client_user, 'open-requests/', new_request())
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    @override_settings(EMAIL_VERIFICATION_REQUIRED=True)
    def test_unverified_email_cannot_publish(self):
        response = self.post(make_user(verified=False), 'open-requests/', new_request())
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_new_account_has_a_daily_limit(self):
        newcomer = make_user()
        for _ in range(3):
            make_open_request(newcomer, status='closed')
        response = self.post(newcomer, 'open-requests/', new_request())
        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(response.data['code'], 'new_account_limit')


class AccessTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.request = make_open_request(self.client_user)
        self.offer = make_offer(self.request, self.master)
        base = f'open-requests/{self.request.pk}/'
        self.client_calls = [
            ('get', base, None), ('get', f'{base}offers/', None), ('post', f'{base}extend/', {'days': 1}),
            ('post', f'{base}close/', None), ('post', f'{base}offers/{self.offer.pk}/choose/', CHOICE),
        ]
        self.other_calls = [
            ('post', f'offers/{self.offer.pk}/withdraw/', None), ('get', 'open-requests/', None),
            ('post', 'open-requests/', None), ('get', 'offers/', None), ('get', 'feed/', None),
            ('get', 'feed/settings/', None), ('patch', 'feed/settings/', None), ('get', 'feed/unseen/', None),
            ('post', f'feed/{self.request.pk}/offers/', ANSWER),
        ]

    def test_anonymous_is_401(self):
        for method, path, data in self.client_calls + self.other_calls:
            response = getattr(APIClient(), method)(API + path, data, format='json')
            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED, path)

    def test_foreign_objects_are_404(self):
        stranger = auth_client(make_pro(display_name='Чужий').user)
        calls = self.client_calls + [('post', f'offers/{self.offer.pk}/withdraw/', None)]
        for method, path, data in calls:
            response = getattr(stranger, method)(API + path, data, format='json')
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND, path)
        self.request.refresh_from_db()
        self.offer.refresh_from_db()
        self.assertEqual((self.request.status, self.offer.status), ('open', 'active'))

    def test_offer_of_another_request_cannot_be_chosen(self):
        other = make_open_request(make_user())
        response = self.post(
            self.client_user, f'open-requests/{self.request.pk}/offers/{make_offer(other).pk}/choose/', CHOICE)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_feed_is_404_without_a_published_profile(self):
        for user in (make_user(), make_pro(status='moderation').user):
            for path in ('feed/', 'feed/settings/', 'feed/unseen/'):
                self.assertEqual(self.get(user, path).status_code, status.HTTP_404_NOT_FOUND)
            response = self.post(user, f'feed/{self.request.pk}/offers/', ANSWER)
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_flag_off_closes_every_endpoint(self):
        calls = self.client_calls + self.other_calls + [('post', 'requests/1/outcome/', None)]
        for flags in ({'SERVICE_FEED_ENABLED': False}, {'SERVICES_ENABLED': False}):
            with override_settings(**flags):
                for method, path, data in calls:
                    response = getattr(auth_client(self.client_user), method)(API + path, data, format='json')
                    self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND, path)
                config = APIClient().get('/api/v1/site-settings/')
                self.assertFalse(config.data['service_feed_enabled'])
        self.assertTrue(APIClient().get('/api/v1/site-settings/').data['service_feed_enabled'])


class UnseenCounterTests(FeedTestCase):
    def unseen(self, profile=None):
        response = self.get((profile or self.master).user, 'feed/unseen/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response.data['count']

    def test_opening_the_feed_resets_the_counter(self):
        make_open_request(self.client_user)
        self.assertEqual(self.unseen(), 1)
        self.feed_ids(self.master)
        self.assertEqual(self.unseen(), 0)
        self.assertEqual(self.unseen(self.other_master), 1)
        make_open_request(self.client_user)
        self.assertEqual(self.unseen(), 1)

    def test_counts_only_what_the_master_may_still_answer(self):
        answered = make_open_request(self.client_user)
        make_offer(answered, self.master)
        make_open_request(self.client_user, expires_at=timezone.now() - timedelta(minutes=1))
        make_open_request(self.client_user, category='malyarni-roboty')
        make_open_request(self.client_user, city=City.objects.create(region_id=self.master.region_id, slug='far-city', name='Інше місто'))
        make_open_request(self.master.user)
        self.assertEqual(self.unseen(), 0)

    def test_notice_switch_does_not_silence_the_counter(self):
        ProProfile.objects.filter(pk=self.master.pk).update(notify_open_requests=False)
        make_open_request(self.client_user)
        self.assertEqual(self.unseen(), 1)


class FeedListTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        region, _ = make_region_city()
        self.town, _ = City.objects.get_or_create(region=region, slug='town', defaults={'name': 'Сусіднє'})

    def test_payload_names_nobody(self):
        row = make_open_request(self.client_user)
        make_offer(row, self.other_master, price_uah='7777', text='Моя ціна таємна')
        response = self.get(self.master.user, 'feed/')
        body = json.dumps(response.data, ensure_ascii=False, default=str)
        for secret in (PHONE, 'Секретний', self.client_user.email, '7777', 'Моя ціна таємна', 'Другий'):
            self.assertNotIn(secret, body)
        item = response.data['results'][0]
        self.assertEqual(item['offers_count'], 1)
        self.assertIsNone(item['my_offer'])
        self.assertFalse({'author', 'phone', 'contact_phone', 'address', 'name'} & set(item))

    def test_only_live_requests_of_own_speciality(self):
        shown = make_open_request(make_user())
        make_open_request(make_user(), category='malyarni-roboty')
        make_open_request(make_user(), status='closed')
        make_open_request(make_user(), expires_at=timezone.now() - timedelta(minutes=1))
        make_open_request(make_user(), hidden_at=timezone.now())
        make_open_request(make_user(is_active=False))
        make_open_request(self.master.user)
        self.assertEqual(self.feed_ids(self.master), [shown.pk])

    def test_blocked_people_do_not_meet(self):
        first, second = make_user(), make_user()
        rows = [make_open_request(first), make_open_request(second)]
        ContactBlock.objects.create(blocker=first, blocked=self.master.user)
        ContactBlock.objects.create(blocker=self.master.user, blocked=second)
        self.assertEqual(self.feed_ids(self.master), [])
        for row in rows:
            response = self.post(self.master.user, f'feed/{row.pk}/offers/', ANSWER)
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_city_of_the_profile_by_default_and_any_city_on_demand(self):
        home = make_open_request(make_user())
        away = make_open_request(make_user(), city=self.town, visit='to_client')
        away_any = make_open_request(make_user(), city=self.town)
        self.assertEqual(self.feed_ids(self.master), [home.pk])
        self.assertEqual(sorted(self.feed_ids(self.master, f'?city={self.town.pk}')), [away_any.pk])
        ProProfile.objects.filter(pk=self.master.pk).update(works_on_site=True)
        self.assertEqual(sorted(self.feed_ids(self.master)), sorted([home.pk, away.pk]))

    def test_a_call_to_the_client_is_for_travelling_masters_only(self):
        call = make_open_request(make_user(), visit='to_client')
        self.assertEqual(self.feed_ids(self.master), [])
        response = self.post(self.master.user, f'feed/{call.pk}/offers/', ANSWER)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_queries_do_not_grow_with_the_feed(self):
        for _ in range(2):
            make_offer(make_open_request(make_user()), self.master)
        client = auth_client(self.master.user)
        with self.assertNumQueries(7):  # one of them stores when the feed was opened
            client.get(f'{API}feed/')
        for _ in range(5):
            make_offer(make_open_request(make_user()), self.master)
        with self.assertNumQueries(7):  # one of them stores when the feed was opened
            response = client.get(f'{API}feed/')
        self.assertEqual(response.data['count'], 7)


class OfferTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.request = make_open_request(self.client_user)
        self.path = f'feed/{self.request.pk}/offers/'

    def test_offer_is_stored_and_the_client_is_told_once(self):
        response = self.post(self.master.user, self.path, ANSWER)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.post(self.master.user, f'offers/{response.data["id"]}/withdraw/')
        response = self.post(self.master.user, self.path, ANSWER)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(types_of(self.client_user), ['open_request_offer'])

    def test_third_answer_after_two_withdrawals_is_refused(self):
        for _ in range(2):
            response = self.post(self.master.user, self.path, ANSWER)
            self.post(self.master.user, f'offers/{response.data["id"]}/withdraw/')
        response = self.post(self.master.user, self.path, ANSWER)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('двічі', str(response.data))

    def test_one_live_offer_per_master(self):
        make_offer(self.request, self.master)
        response = self.post(self.master.user, self.path, ANSWER)
        self.assertEqual(response.data['detail'], feed.ALREADY_OFFERED_TEXT)

    def test_any_number_of_masters_may_answer(self):
        for _ in range(30):
            make_offer(self.request)
        response = self.post(self.master.user, self.path, ANSWER)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_contacts_in_the_text_are_refused(self):
        response = self.post(self.master.user, self.path, {**ANSWER, 'text': 'Телефон 067 111 22 33'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(RequestOffer.objects.exists())

    def test_the_client_sees_cards_and_prices_but_no_phone(self):
        make_offer(self.request, self.master, price_uah='900')
        response = self.get(self.client_user, f'open-requests/{self.request.pk}/offers/')
        self.assertEqual(response.data['results'][0]['price_uah'], '900.00')
        self.assertEqual(response.data['results'][0]['master']['display_name'], 'Перший')
        self.assertNotIn(self.master.phone, json.dumps(response.data, default=str))
        ContactBlock.objects.create(blocker=self.client_user, blocked=self.master.user)
        response = self.get(self.client_user, f'open-requests/{self.request.pk}/offers/')
        self.assertEqual(response.data['results'], [])

    def test_my_offers_hide_the_text_of_a_hidden_request(self):
        make_offer(self.request, self.master)
        response = self.get(self.master.user, 'offers/')
        self.assertEqual(response.data['results'][0]['request']['description'], self.request.description)
        OpenRequest.objects.update(hidden_at=timezone.now())
        response = self.get(self.master.user, 'offers/')
        self.assertEqual(response.data['results'][0]['request']['description'], '')


class ChooseTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.request = make_open_request(self.client_user, car_make='Audi')
        self.offer = make_offer(self.request, self.master)
        self.loser = make_offer(self.request, self.other_master)
        self.path = f'open-requests/{self.request.pk}/offers/{self.offer.pk}/choose/'

    def test_choice_creates_an_accepted_request_to_that_master_only(self):
        response = self.post(self.client_user, self.path, CHOICE)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        created = ServiceRequest.objects.get()
        self.assertEqual(
            (created.pk, created.master, created.status, created.contact_phone, created.car_make),
            (response.data['service_request'], self.master, 'accepted', PHONE, 'Audi'))
        self.offer.refresh_from_db()
        self.loser.refresh_from_db()
        self.assertEqual((self.offer.status, self.loser.status), ('chosen', 'not_chosen'))
        self.assertEqual(types_of(self.master.user), ['open_request_chosen'])
        self.assertEqual(types_of(self.other_master.user), ['open_request_ended'])
        incoming = self.get(self.master.user, 'requests/incoming/').data['results']
        self.assertEqual(incoming[0]['contact_phone'], PHONE)
        self.assertEqual(self.get(self.other_master.user, 'requests/incoming/').data['results'], [])

    def test_second_tap_returns_the_same_request(self):
        first = self.post(self.client_user, self.path, CHOICE)
        second = self.post(self.client_user, self.path, CHOICE)
        self.assertEqual(second.data, first.data)
        self.assertEqual(ServiceRequest.objects.count(), 1)

    def test_another_offer_cannot_be_chosen_afterwards(self):
        self.post(self.client_user, self.path, CHOICE)
        response = self.post(
            self.client_user, f'open-requests/{self.request.pk}/offers/{self.loser.pk}/choose/', CHOICE)
        self.assertEqual(response.data['detail'], feed.CLOSED_TEXT)
        self.assertEqual(ServiceRequest.objects.count(), 1)

    def test_consent_is_required(self):
        response = self.post(self.client_user, self.path, {**CHOICE, 'agreed_to_share': False})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(ServiceRequest.objects.exists())

    def test_blocked_or_unpublished_master_cannot_be_chosen(self):
        block = ContactBlock.objects.create(blocker=self.master.user, blocked=self.client_user)
        self.assertEqual(self.post(self.client_user, self.path, CHOICE).status_code, status.HTTP_400_BAD_REQUEST)
        block.delete()
        ProProfile.objects.filter(pk=self.master.pk).update(status='blocked')
        response = self.post(self.client_user, self.path, CHOICE)
        self.assertEqual(response.data['detail'], feed.OFFER_GONE_TEXT)
        self.assertFalse(ServiceRequest.objects.exists())

    def test_an_open_request_to_the_master_is_reused(self):
        existing = ServiceRequest.objects.create(
            author=self.client_user, master=self.master, category=self.request.category,
            consent_at=timezone.now() - timedelta(days=1), contact_phone='+380500000000')
        response = self.post(self.client_user, self.path, CHOICE)
        self.assertEqual(response.data['service_request'], existing.pk)
        existing.refresh_from_db()
        self.assertEqual((existing.status, existing.contact_phone), ('accepted', PHONE))


class LifetimeTests(FeedTestCase):
    def run_upkeep(self):
        with self.captureOnCommitCallbacks(execute=True):
            maintain_open_requests()

    def test_expired_request_closes_itself_once(self):
        row = make_open_request(self.client_user, expires_at=timezone.now() - timedelta(minutes=1))
        offer = make_offer(row, self.master)
        self.run_upkeep()
        self.run_upkeep()
        row.refresh_from_db()
        offer.refresh_from_db()
        self.assertEqual((row.status, offer.status), ('expired', 'not_chosen'))
        self.assertEqual(types_of(self.master.user), ['open_request_ended'])
        self.assertEqual(types_of(self.client_user), [])

    def test_warning_comes_once_and_only_close_to_the_end(self):
        row = make_open_request(self.client_user, expires_at=timezone.now() + timedelta(hours=10))
        self.run_upkeep()
        self.assertEqual(types_of(self.client_user), [])
        OpenRequest.objects.filter(pk=row.pk).update(expires_at=timezone.now() + timedelta(hours=2))
        self.run_upkeep()
        self.run_upkeep()
        self.assertEqual(types_of(self.client_user), ['open_request_closing'])

    def test_extension_is_allowed_once_and_warns_again(self):
        row = make_open_request(
            self.client_user, expires_at=timezone.now() + timedelta(hours=2), warned_at=timezone.now())
        path = f'open-requests/{row.pk}/extend/'
        response = self.post(self.client_user, path, {'days': 2})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data['can_extend'])
        updated = OpenRequest.objects.get(pk=row.pk)
        self.assertEqual(updated.expires_at, row.expires_at + timedelta(days=2))
        self.assertIsNone(updated.warned_at)
        response = self.post(self.client_user, path, {'days': 1})
        self.assertEqual(response.data['detail'], feed.EXTENDED_TEXT)

    def test_an_expired_request_cannot_be_extended_or_answered(self):
        row = make_open_request(self.client_user, expires_at=timezone.now() - timedelta(minutes=1))
        response = self.post(self.client_user, f'open-requests/{row.pk}/extend/', {'days': 1})
        self.assertEqual(response.data['detail'], feed.CLOSED_TEXT)
        response = self.post(self.master.user, f'feed/{row.pk}/offers/', ANSWER)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_nobody_answered_is_told_once_with_the_catalogue_link(self):
        old = make_open_request(self.client_user)
        answered = make_open_request(make_user())
        make_offer(answered, self.master)
        OpenRequest.objects.update(created_at=timezone.now() - timedelta(hours=25))
        self.run_upkeep()
        self.run_upkeep()
        notice = Notification.objects.get(type='open_request_no_offers')
        self.assertEqual(
            (notice.user, notice.link), (self.client_user, f'/services/avtoelektryk?city={old.city_id}'))

    def test_a_one_day_request_without_offers_is_told_when_it_ends(self):
        make_open_request(self.client_user, expires_at=timezone.now() - timedelta(minutes=1))
        self.run_upkeep()
        self.assertEqual(types_of(self.client_user), ['open_request_no_offers'])

    def test_texts_are_erased_after_the_retention_period(self):
        old = make_open_request(self.client_user, status='closed', closed_at=timezone.now() - timedelta(days=91),
                                car_make='Audi')
        recent = make_open_request(self.client_user, status='closed', closed_at=timezone.now() - timedelta(days=89))
        offer = make_offer(old, self.master, status='not_chosen')
        maintain_open_requests()
        old.refresh_from_db()
        recent.refresh_from_db()
        offer.refresh_from_db()
        self.assertEqual((old.description, old.car_make, offer.text), ('', '', ''))
        self.assertNotEqual(recent.description, '')


class MasterNoticeTests(FeedTestCase):
    def publish(self, **extra):
        response = self.post(self.client_user, 'open-requests/', new_request(**extra))
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return response.data['id']

    def test_masters_of_the_city_and_speciality_are_told_without_the_text(self):
        painter = make_pro(category='malyarni-roboty')
        muted = make_pro(notify_open_requests=False)
        blocked = make_pro()
        ContactBlock.objects.create(blocker=blocked.user, blocked=self.client_user)
        request_id = self.publish()
        notice = Notification.objects.get(user=self.master.user)
        self.assertEqual(notice.type, 'open_request_new')
        self.assertNotIn('заводиться', notice.title + notice.text)
        for profile in (painter, muted, blocked):
            self.assertEqual(types_of(profile.user), [])
        notify_masters_of_open_request(request_id)  # a repeated delivery of the task
        self.assertEqual(Notification.objects.filter(user=self.master.user).count(), 1)

    @override_settings(SERVICE_FEED_MASTER_DAILY_NOTICES=1)
    def test_a_master_gets_no_more_than_the_daily_limit(self):
        self.publish()
        self.publish()
        self.assertEqual(Notification.objects.filter(user=self.master.user).count(), 1)

    def told_over_telegram(self):
        with patch('integrations.tasks.send_notification.delay') as send:
            self.publish()
        return send.call_count

    def mute_site_notices(self):
        NotificationPreference.objects.create(user=self.master.user, muted=['requests:site'])

    @override_settings(SERVICE_FEED_MASTER_DAILY_NOTICES=1)
    def test_the_daily_limit_holds_with_the_site_notices_off(self):
        ProProfile.objects.filter(pk=self.other_master.pk).update(notify_open_requests=False)
        self.mute_site_notices()
        self.assertEqual(self.told_over_telegram(), 1)
        self.assertEqual(self.told_over_telegram(), 0)
        with patch('services.notify.timezone.now', return_value=timezone.now() + timedelta(days=1, minutes=1)), \
                patch('integrations.tasks.send_notification.delay') as send, \
                self.captureOnCommitCallbacks(execute=True):
            open_request_published(make_open_request(self.client_user), ProProfile.objects.filter(pk=self.master.pk))
        self.assertEqual(send.call_count, 1)

    def test_one_client_is_limited_with_the_site_notices_off(self):
        ProProfile.objects.filter(pk=self.other_master.pk).update(notify_open_requests=False)
        self.mute_site_notices()
        self.assertEqual([self.told_over_telegram() for _ in range(3)], [1, 1, 0])

    def test_master_switches_the_notices_off(self):
        response = auth_client(self.master.user).patch(
            f'{API}feed/settings/', {'notify_open_requests': False}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.publish()
        self.assertEqual(types_of(self.master.user), [])


def confirm_phone(user):
    """Jobs of a master count only with a confirmed phone."""
    user.verified_phone, user.phone_verified_at = f'+38093{next(_phones):07d}', timezone.now()
    user.save(update_fields=['verified_phone', 'phone_verified_at'])


class OutcomeHelpers:
    def setUp(self):
        super().setUp()
        confirm_phone(self.master.user)

    def job(self, author=None, status_='done', master=None):
        return ServiceRequest.objects.create(
            author=author or verified_client(), master=master or self.master, status=status_,
            category=ServiceCategory.objects.get(slug='avtoelektryk'), consent_at=timezone.now())

    def report(self, job, outcome='completed', user=None):
        return self.post(user or job.author, f'requests/{job.pk}/outcome/', {'outcome': outcome})

    def card(self):
        data = APIClient().get(f'{API}pros/{self.master.pk}/').json()
        return data['jobs_done_count'], data['last_job_done_on']


class OutcomeTests(OutcomeHelpers, FeedTestCase):
    def test_only_the_clients_confirmation_counts(self):
        job = self.job()
        self.assertEqual(self.card(), (0, None))
        self.assertEqual(self.report(job).status_code, status.HTTP_200_OK)
        self.assertEqual(self.card(), (1, timezone.localdate().isoformat()))

    def test_one_client_counts_once_in_thirty_days(self):
        author = verified_client()
        first, second = self.job(author), self.job(author)
        self.report(first)
        self.report(second)
        self.assertEqual(self.card()[0], 1)
        ServiceRequest.objects.filter(pk=first.pk).update(client_outcome_at=timezone.now() - timedelta(days=31))
        self.report(self.job(author))
        self.assertEqual(self.card()[0], 2)
        self.report(self.job(verified_client()))
        self.assertEqual(self.card()[0], 3)

    def test_nothing_counts_while_the_master_has_no_confirmed_phone(self):
        self.master.user.phone_verified_at = None
        self.master.user.save(update_fields=['phone_verified_at'])
        self.report(self.job())
        self.assertEqual(self.card(), (0, None))

    def test_a_client_without_a_verified_phone_does_not_count(self):
        self.report(self.job(make_user()))
        self.assertEqual(self.card(), (0, None))

    def test_failures_are_stored_for_both_sides_but_not_public(self):
        job = self.job(status_='accepted')
        response = self.report(job, 'not_done')
        self.assertEqual(response.data['client_outcome'], 'not_done')
        self.assertEqual(response.data['status'], 'cancelled')
        incoming = self.get(self.master.user, 'requests/incoming/').data['results']
        self.assertEqual(incoming[0]['client_outcome'], 'not_done')
        self.assertEqual(self.card(), (0, None))
        self.assertNotIn('not_done', str(APIClient().get(f'{API}pros/{self.master.pk}/').data))

    def test_the_word_is_final_and_completion_needs_a_finished_job(self):
        job = self.job(status_='accepted')
        self.assertEqual(self.report(job).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.report(self.job(status_='new'), 'no_agreement').status_code,
                         status.HTTP_400_BAD_REQUEST)
        done = self.job()
        self.report(done, 'no_agreement')
        self.assertEqual(self.report(done).status_code, status.HTTP_400_BAD_REQUEST)

    def test_only_the_author_reports(self):
        job = self.job()
        self.assertEqual(
            APIClient().post(f'{API}requests/{job.pk}/outcome/', {}).status_code, status.HTTP_401_UNAUTHORIZED)
        for user in (self.master.user, make_user()):
            self.assertEqual(self.report(job, user=user).status_code, status.HTTP_404_NOT_FOUND)


class AccountDataTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.request = make_open_request(self.client_user, car_make='Audi')
        self.offer = make_offer(self.request, self.master)

    def test_export_holds_own_requests_and_offers(self):
        own = export_services_data(self.client_user)
        self.assertEqual(own['open_requests'][0]['description'], self.request.description)
        self.assertEqual(own['open_request_offers'], [])
        theirs = export_services_data(self.master.user)
        self.assertEqual(theirs['open_request_offers'][0]['text'], self.offer.text)
        self.assertEqual(theirs['open_requests'], [])

    def test_leaving_client_loses_the_text_and_the_request_closes(self):
        anonymize_services_data(self.client_user)
        self.request.refresh_from_db()
        self.offer.refresh_from_db()
        self.assertEqual(
            (self.request.status, self.request.description, self.request.car_make, self.offer.status),
            ('closed', '', '', 'not_chosen'))

    def test_leaving_master_withdraws_offers_and_their_text(self):
        anonymize_services_data(self.master.user)
        self.offer.refresh_from_db()
        self.assertEqual((self.offer.status, self.offer.text), ('withdrawn', ''))


class AdminTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.staff = make_staff()
        self.staff.groups.add(Group.objects.get(name='Модератори'))
        self.client.force_login(self.staff)
        self.url = reverse('admin:services_openrequest_changelist')
        self.silent = make_open_request(self.client_user)
        self.answered = make_open_request(make_user())
        make_offer(self.answered, self.master)
        OpenRequest.objects.update(created_at=timezone.now() - timedelta(hours=25))

    def test_filter_shows_requests_without_answers_for_a_day(self):
        response = self.client.get(self.url, {'unanswered': 'day'})
        self.assertEqual([row.pk for row in response.context['cl'].result_list], [self.silent.pk])

    def test_hiding_removes_from_the_feed_and_is_logged(self):
        self.client.post(self.url, {
            'action': 'hide_open_requests', '_selected_action': [self.silent.pk], 'apply': '1', 'reason': 'спам'})
        self.silent.refresh_from_db()
        self.assertEqual((self.silent.hidden_by, self.silent.hidden_reason), (self.staff, 'спам'))
        self.assertEqual(self.feed_ids(self.master), [self.answered.pk])
        self.assertEqual(AuditLog.objects.get().action, 'open_request.hide')

    def test_staff_without_the_permission_sees_nothing(self):
        self.client.force_login(make_staff())
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class PublicTextTests(FeedTestCase):
    @override_settings(ANTISPAM_MODE='off')
    def test_contacts_are_refused_whatever_the_antispam_mode(self):
        response = self.post(self.client_user, 'open-requests/', new_request(description='067 111 22 33'))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        row = make_open_request(self.client_user)
        response = self.post(self.master.user, f'feed/{row.pk}/offers/', {**ANSWER, 'text': '067 111 22 33'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_a_phone_split_between_fields_is_refused(self):
        response = self.post(self.client_user, 'open-requests/', new_request(
            car_make='067', car_model='111', description='22 33 телефонуйте'))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('контактні дані', str(response.data['non_field_errors']))


class FlagOffUpkeepTests(FeedTestCase):
    @override_settings(SERVICE_FEED_ENABLED=False)
    def test_old_requests_are_closed_silently_and_erased(self):
        row = make_open_request(self.client_user, expires_at=timezone.now() - timedelta(days=91))
        offer = make_offer(row, self.master)
        with self.captureOnCommitCallbacks(execute=True):
            maintain_open_requests()
        row.refresh_from_db()
        offer.refresh_from_db()
        self.assertEqual((row.status, row.closed_at, row.description, offer.status, offer.text),
                         ('expired', row.expires_at, '', 'not_chosen', ''))
        self.assertEqual(Notification.objects.count(), 0)


class LimitTests(FeedTestCase):
    @override_settings(NEW_ACCOUNT_ADS_PER_DAY=0, SERVICE_FEED_REQUESTS_PER_DAY=2)
    def test_every_account_has_a_daily_limit_of_publications(self):
        for _ in range(2):
            make_open_request(self.client_user, status='closed')
        response = self.post(self.client_user, 'open-requests/', new_request())
        self.assertEqual(response.data['detail'], feed.DAILY_LIMIT_TEXT.format(limit=2))
        OpenRequest.objects.update(created_at=timezone.now() - timedelta(hours=25))
        response = self.post(self.client_user, 'open-requests/', new_request())
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    @override_settings(NEW_ACCOUNT_ADS_PER_DAY=0)
    def test_a_master_hears_from_one_client_twice_a_day_at_most(self):
        for _ in range(3):
            self.post(self.client_user, 'open-requests/', new_request())
        self.assertEqual(Notification.objects.filter(user=self.master.user).count(), 2)
        self.post(make_user(), 'open-requests/', new_request())
        self.assertEqual(Notification.objects.filter(user=self.master.user).count(), 3)

    def test_the_notice_leads_to_the_feed_page(self):
        request_id = self.post(self.client_user, 'open-requests/', new_request()).data['id']
        self.assertEqual(Notification.objects.get(user=self.master.user).link,
                         f'/me/master-requests/feed?request={request_id}')


class InvisibleOfferTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.request = make_open_request(self.client_user)
        offers = [make_offer(self.request) for _ in range(5)]
        ProProfile.objects.filter(pk=offers[0].master_id).update(status='blocked')
        ContactBlock.objects.create(blocker=self.client_user, blocked=offers[1].master.user)
        ContactBlock.objects.create(blocker=offers[2].master.user, blocked=self.client_user)

    def test_only_offers_the_client_sees_are_counted(self):
        response = self.get(self.client_user, f'open-requests/{self.request.pk}/')
        self.assertEqual(response.data['offers_count'], 2)
        response = self.get(self.client_user, f'open-requests/{self.request.pk}/offers/')
        self.assertEqual(len(response.data['results']), 2)


class ChooseGuardTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.request = make_open_request(self.client_user)
        self.offer = make_offer(self.request, self.master)
        make_offer(self.request, self.other_master)
        self.path = f'open-requests/{self.request.pk}/offers/{self.offer.pk}/choose/'

    def test_a_master_who_dropped_the_service_cannot_be_chosen(self):
        self.master.services.all().delete()
        response = self.post(self.client_user, self.path, CHOICE)
        self.assertEqual(response.data['detail'], feed.OFFER_GONE_TEXT)

    def test_every_party_is_locked_before_the_request(self):
        parties = {self.client_user.pk, self.master.user_id, self.other_master.user_id}
        for operation in (
            lambda: feed.close(self.request.pk),
            lambda: feed.choose_offer(self.client_user, self.request.pk, self.offer.pk, PHONE),
            feed.expire_due,
        ):
            OpenRequest.objects.update(status='open', expires_at=timezone.now() + timedelta(days=1))
            RequestOffer.objects.update(status='active')
            if operation is feed.expire_due:
                OpenRequest.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
            calls = []
            locked = feed._locked
            with patch.object(feed, 'lock_users', lambda *ids: calls.append(set(ids))), \
                    patch.object(feed, '_locked', lambda pk: calls.append('request') or locked(pk)):
                operation()
            self.assertEqual(calls, [parties, 'request'])


class FeedCopyRetentionTests(FeedTestCase):
    def copy(self, status_, days, **kw):
        row = ServiceRequest.objects.create(
            author=make_user(), master=self.master, category=ServiceCategory.objects.get(slug='avtoelektryk'),
            consent_at=timezone.now(), status=status_, description='текст', car_make='Audi', **kw)
        ServiceRequest.objects.filter(pk=row.pk).update(updated_at=timezone.now() - timedelta(days=days))
        return row

    def test_only_old_closed_copies_of_the_feed_are_erased(self):
        old = self.copy('done', 91, from_feed=True)
        kept = [self.copy('done', 89, from_feed=True), self.copy('accepted', 91, from_feed=True),
                self.copy('done', 91)]
        maintain_open_requests()
        old.refresh_from_db()
        self.assertEqual((old.description, old.car_make), ('', ''))
        for row in kept:
            row.refresh_from_db()
            self.assertEqual(row.description, 'текст')

    def test_a_choice_marks_the_copy(self):
        row = make_open_request(self.client_user)
        offer = make_offer(row, self.master)
        self.post(self.client_user, f'open-requests/{row.pk}/offers/{offer.pk}/choose/', CHOICE)
        self.assertTrue(ServiceRequest.objects.get().from_feed)


class CounterAbuseTests(OutcomeHelpers, FeedTestCase):
    def test_the_same_phone_on_another_account_does_not_count(self):
        first = verified_client()
        phone = first.verified_phone
        self.report(self.job(first))
        first.verified_phone, first.phone_verified_at = None, None
        first.save()
        second = make_user(verified_phone=phone, phone_verified_at=timezone.now())
        self.report(self.job(second))
        self.assertEqual(self.card()[0], 1)

    def test_the_masters_own_phone_never_counts(self):
        own = make_user(verified_phone=self.master.phone, phone_verified_at=timezone.now())
        self.report(self.job(own))
        self.assertEqual(self.card(), (0, None))

    def test_the_date_moves_only_with_a_counted_job(self):
        author = verified_client()
        first = self.job(author)
        self.report(first)
        earlier = timezone.now() - timedelta(days=5)
        ServiceRequest.objects.filter(pk=first.pk).update(client_outcome_at=earlier)
        ProProfile.objects.filter(pk=self.master.pk).update(last_job_done_at=earlier)
        self.report(self.job(author))
        self.assertEqual(self.card(), (1, timezone.localdate(earlier).isoformat()))

    def test_the_phone_is_kept_as_an_hmac_and_only_for_the_period(self):
        author = verified_client()
        job = self.job(author)
        self.report(job)
        job.refresh_from_db()
        self.assertRegex(job.client_phone_hmac, '^[0-9a-f]{64}$')
        maintain_open_requests()
        job.refresh_from_db()
        self.assertNotEqual(job.client_phone_hmac, '')
        ServiceRequest.objects.update(client_outcome_at=timezone.now() - timedelta(days=31))
        maintain_open_requests()
        job.refresh_from_db()
        self.assertEqual((job.client_phone_hmac, job.job_counted), ('', True))


class ModerationTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        self.staff = make_staff()
        self.staff.groups.add(Group.objects.get(name='Модератори'))
        self.client.force_login(self.staff)

    def act(self, model, action, pk):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse(f'admin:services_{model}_changelist'), {
                'action': action, '_selected_action': [pk], 'apply': '1', 'reason': 'обман'})

    def test_offer_texts_are_read_without_the_price(self):
        row = make_open_request(self.client_user)
        make_offer(row, self.master, price_uah='7777', text='Текст відгуку')
        response = self.client.get(reverse('admin:services_openrequest_change', args=[row.pk]))
        self.assertContains(response, 'Текст відгуку')
        self.assertNotContains(response, '7777')

    def test_hiding_tells_the_client_quietly_and_can_be_undone(self):
        row = make_open_request(self.client_user)
        with patch('integrations.tasks.send_notification.delay') as telegram:
            self.act('openrequest', 'hide_open_requests', row.pk)
        telegram.assert_not_called()
        self.assertEqual(types_of(self.client_user), ['open_request_hidden'])
        self.act('openrequest', 'unhide_open_requests', row.pk)
        row.refresh_from_db()
        self.assertEqual((row.hidden_at, row.hidden_by, row.hidden_reason), (None, None, ''))
        self.assertEqual(self.feed_ids(self.master), [row.pk])
        self.assertEqual(AuditLog.objects.filter(action='open_request.unhide').count(), 1)

    def test_a_false_confirmation_is_cancelled_and_cannot_be_repeated_at_once(self):
        confirm_phone(self.master.user)
        author = verified_client()
        category = ServiceCategory.objects.get(slug='avtoelektryk')
        jobs = [ServiceRequest.objects.create(
            author=author, master=self.master, category=category, status='done', consent_at=timezone.now())
            for _ in range(2)]
        self.post(author, f'requests/{jobs[0].pk}/outcome/', {'outcome': 'completed'})
        self.act('servicerequest', 'void_confirmations', jobs[0].pk)
        self.master.refresh_from_db()
        self.assertEqual((self.master.jobs_done_count, self.master.last_job_done_at), (0, None))
        entry = AuditLog.objects.get(action='service_request.void_confirmation')
        self.assertEqual((entry.actor, entry.reason), (self.staff, 'обман'))
        self.post(author, f'requests/{jobs[1].pk}/outcome/', {'outcome': 'completed'})
        self.master.refresh_from_db()
        self.assertEqual(self.master.jobs_done_count, 0)


class AnonymizeOfferTextTests(FeedTestCase):
    def test_answers_to_a_leaving_client_lose_their_text(self):
        offer = make_offer(make_open_request(self.client_user), self.master)
        anonymize_services_data(self.client_user)
        offer.refresh_from_db()
        self.assertEqual(offer.text, '')
