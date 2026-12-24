"""9.19: partner dealers, dealer packages and the one limit of active ads."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import Throttled
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from audit.models import AuditAction, AuditLog
from local_listings.dealer_limits import (
    DealerGrantError,
    _notify_once,
    active_listing_limit,
    end_plans,
    grant_plan,
    send_plan_notices,
    set_partner,
)
from local_listings.models import DealerPlan, DealerSubscription, LocalListing, LocalListingImage
from local_listings.services import active_limit_error
from local_listings.submission import check_photo_rate
from local_listings.throttles import ListingCreateDailyThrottle
from notifications.models import Notification
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_dealer,
    make_local_listing,
    make_photo,
    make_staff,
    make_subscription,
    make_user,
)
from tests.test_uploads import use_temp_media
from users.models import DealerApplication
from users.services import anonymize_user, approve_application

LIMIT_URL = '/api/v1/local/my-dealer-limit/'
SUBMIT_URL = '/api/v1/local/drafts/submit/'
CONFIG_URL = '/api/v1/local/config/'
USERS_ADMIN_URL = '/admin/users/customuser/'


def rates(**values):
    return mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, values)


@override_settings(LOCAL_LISTING_MAX_ACTIVE=2)
class LimitTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.dealer = make_dealer()

    def fill(self, count, owner=None):
        for _ in range(count):
            make_local_listing(owner or self.dealer)

    def test_an_ordinary_dealer_has_the_setting(self):
        self.assertEqual(active_listing_limit(self.dealer), 2)
        self.fill(2)
        self.assertIn('(2)', active_limit_error(self.dealer))

    def test_a_partner_has_no_limit(self):
        self.dealer.is_partner_dealer = True
        self.fill(3)
        self.assertEqual(active_listing_limit(self.dealer), 0)
        self.assertEqual(active_limit_error(self.dealer), '')

    def test_the_mark_and_the_package_are_suspended_without_verification(self):
        self.dealer.is_partner_dealer = True
        make_subscription(self.dealer)
        self.dealer.is_verified_dealer = False
        self.assertEqual(active_listing_limit(self.dealer), 2)

    def test_the_mark_is_suspended_by_a_ban(self):
        self.dealer.is_partner_dealer = True
        self.assertIs(self.dealer.is_partner, True)
        self.dealer.is_banned = True
        self.assertIs(self.dealer.is_partner, False)

    def test_a_live_package_gives_its_limit(self):
        make_subscription(self.dealer, max_active_listings=3)
        self.fill(2)
        self.assertEqual(active_limit_error(self.dealer), '')
        self.fill(1)
        self.assertIn('(3)', active_limit_error(self.dealer))

    def test_an_ended_or_future_package_does_not_count(self):
        make_subscription(self.dealer, max_active_listings=9, days_left=-1)
        make_subscription(self.dealer, max_active_listings=9, days_left=60,
                          starts_at=timezone.now() + timedelta(days=30))
        self.assertEqual(active_listing_limit(self.dealer), 2)

    def test_the_form_config_tells_the_callers_own_limit(self):
        make_subscription(self.dealer, max_active_listings=200)
        self.assertEqual(auth_client(self.dealer).get(CONFIG_URL).json()['max_active_listings'], 200)
        self.assertEqual(APIClient().get(CONFIG_URL).json()['max_active_listings'], 2)


@override_settings(LOCAL_LISTING_MAX_ACTIVE=3)
class GrantTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_staff(superuser=True)
        self.dealer = make_dealer()
        self.plan = DealerPlan.objects.get()

    def test_the_seeded_plan(self):
        self.assertEqual(
            (self.plan.name, self.plan.price_uah, self.plan.duration_days, self.plan.max_active_listings),
            ('Пакет дилера', Decimal('1000.00'), 30, 200))

    def test_terms_are_frozen_and_an_extension_follows_the_current_period(self):
        first = grant_plan(self.dealer, self.plan, self.admin)
        self.plan.price_uah, self.plan.max_active_listings = Decimal('1500.00'), 300
        self.plan.save()
        second = grant_plan(self.dealer, self.plan, self.admin)
        first.refresh_from_db()
        self.assertEqual((first.price_uah, first.max_active_listings), (Decimal('1000.00'), 200))
        self.assertEqual(second.starts_at, first.ends_at)
        self.assertEqual(second.ends_at, first.ends_at + timedelta(days=30))
        self.assertEqual(AuditLog.objects.filter(action=AuditAction.DEALER_PLAN_GRANT).count(), 2)

    def test_only_a_verified_dealer_gets_a_mark_or_a_package(self):
        user = make_user()
        with self.assertRaises(DealerGrantError):
            set_partner(user, True, self.admin)
        with self.assertRaises(DealerGrantError):
            grant_plan(user, self.plan, self.admin)
        self.assertFalse(DealerSubscription.objects.exists())

    def test_the_mark_is_audited_and_its_removal_told(self):
        self.assertTrue(set_partner(self.dealer, True, self.admin))
        self.assertFalse(set_partner(self.dealer, True, self.admin))
        self.assertTrue(set_partner(self.dealer, False, self.admin))
        self.assertEqual(
            list(AuditLog.objects.order_by('pk').values_list('action', flat=True)),
            [AuditAction.USER_PARTNER_ASSIGN, AuditAction.USER_PARTNER_REVOKE])
        self.assertEqual(Notification.objects.get().type, 'dealer_plan_ended')

    def test_the_end_of_a_package_closes_every_period_once(self):
        old = make_subscription(self.dealer, days_left=-1)
        for _ in range(2):
            grant_plan(self.dealer, self.plan, self.admin)
        ad = make_local_listing(self.dealer)
        self.assertIs(end_plans(self.dealer, self.admin, 'refund'), True)
        self.assertIs(end_plans(self.dealer, self.admin, 'refund'), False)
        self.assertEqual(active_listing_limit(self.dealer), 3)
        self.assertFalse(DealerSubscription.objects.filter(ends_at__gt=timezone.now()).exists())
        self.assertEqual(DealerSubscription.objects.get(pk=old.pk).ends_at, old.ends_at)
        ad.refresh_from_db()
        self.assertEqual(ad.status, LocalListing.Status.ACTIVE)
        entry = AuditLog.objects.get(action=AuditAction.DEALER_PLAN_END)
        self.assertEqual((entry.actor, entry.reason, len(entry.before['periods'])), (self.admin, 'refund', 2))
        self.assertEqual(send_plan_notices(), {'ending': 0, 'ended': 0})  # the dealer is told once, below
        notice = Notification.objects.get(user=self.dealer)
        self.assertEqual((notice.type, notice.title), ('dealer_plan_ended', 'Пакет дилера завершено'))

    def test_a_package_after_the_ended_one_starts_now(self):
        grant_plan(self.dealer, self.plan, self.admin)
        end_plans(self.dealer, self.admin, 'refund')
        self.assertLessEqual(grant_plan(self.dealer, self.plan, self.admin).starts_at, timezone.now())
        self.assertEqual(active_listing_limit(self.dealer), 200)

    def approve(self):
        approve_application(DealerApplication.objects.create(
            user=self.dealer, company_name='A', full_name='B', contact_phone='+380671234567'), self.admin)
        self.dealer.refresh_from_db()

    def test_a_new_verification_does_not_bring_back_the_old_terms(self):
        self.dealer.is_partner_dealer, self.dealer.is_verified_dealer = True, False
        self.dealer.save()
        make_subscription(self.dealer)
        self.approve()
        self.assertIs(self.dealer.is_verified_dealer, True)
        self.assertIs(self.dealer.is_partner_dealer, False)
        self.assertEqual(active_listing_limit(self.dealer), 3)
        self.assertEqual(
            list(AuditLog.objects.order_by('pk').values_list('action', flat=True)),
            [AuditAction.DEALER_PLAN_END, AuditAction.USER_PARTNER_REVOKE])

    def test_a_second_approval_of_a_verified_dealer_keeps_them(self):
        self.dealer.is_partner_dealer = True
        self.dealer.save()
        subscription = make_subscription(self.dealer)
        self.approve()
        self.assertIs(self.dealer.is_partner, True)
        self.assertEqual(DealerSubscription.objects.get().ends_at, subscription.ends_at)

    def test_anonymisation_clears_the_mark_and_the_package(self):
        self.dealer.is_partner_dealer = True
        self.dealer.save()
        make_subscription(self.dealer)
        self.assertIs(anonymize_user(self.dealer), True)
        self.dealer.refresh_from_db()
        self.assertIs(self.dealer.is_partner_dealer, False)
        self.assertFalse(DealerSubscription.objects.filter(ends_at__gt=timezone.now()).exists())

    def test_two_plans_of_one_kind_cannot_overlap(self):
        twin = DealerPlan(name='Пакет', price_uah=Decimal('900.00'), max_active_listings=200)
        with self.assertRaisesMessage(ValidationError, 'перетинається'):
            twin.full_clean()


class AdminActionTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.dealer = make_dealer()
        self.plan = DealerPlan.objects.get()

    def act(self, admin, action, **data):
        self.client.force_login(admin)
        return self.client.post(
            USERS_ADMIN_URL, {'action': action, '_selected_action': [self.dealer.pk], **data}, follow=True)

    def test_the_admin_marks_a_partner_and_grants_a_package(self):
        admin = make_staff(superuser=True)
        self.act(admin, 'assign_partner')
        self.act(admin, f'grant_dealer_plan_{self.plan.pk}')
        self.dealer.refresh_from_db()
        self.assertTrue(self.dealer.is_partner_dealer)
        self.assertEqual(DealerSubscription.objects.get().granted_by, admin)
        self.act(admin, 'revoke_partner')
        self.dealer.refresh_from_db()
        self.assertFalse(self.dealer.is_partner_dealer)

    def test_the_message_of_a_grant_has_the_new_end_date(self):
        admin = make_staff(superuser=True)
        for _ in range(2):  # the second one prolongs
            response = self.act(admin, f'grant_dealer_plan_{self.plan.pk}')
            ends_at = DealerSubscription.objects.first().ends_at
            self.assertContains(response, f'№{self.dealer.pk} - до {timezone.localtime(ends_at):%d.%m.%Y}')

    def test_the_admin_ends_a_package_with_a_reason(self):
        admin = make_staff(superuser=True)
        make_subscription(self.dealer)
        self.assertContains(self.act(admin, 'end_dealer_plans'), 'Завершення пакета дилера')
        self.assertContains(self.act(admin, 'end_dealer_plans', apply='1', reason=''), 'Причину завершення пакета')
        self.assertEqual(active_listing_limit(self.dealer), 200)
        self.assertContains(
            self.act(admin, 'end_dealer_plans', apply='1', reason='refund'), 'Завершено пакетів: 1.')
        self.assertFalse(DealerSubscription.objects.filter(ends_at__gt=timezone.now()).exists())

    def test_staff_without_the_admin_role_cannot(self):
        from django.contrib.auth.models import Permission
        staff = make_staff()
        staff.user_permissions.set(Permission.objects.filter(codename__in=['view_customuser', 'change_customuser']))
        self.act(staff, 'assign_partner')
        self.act(staff, f'grant_dealer_plan_{self.plan.pk}')
        self.dealer.refresh_from_db()
        self.assertFalse(self.dealer.is_partner_dealer)
        self.assertFalse(DealerSubscription.objects.exists())
        subscription = make_subscription(self.dealer)
        self.act(staff, 'end_dealer_plans', apply='1', reason='refund')
        self.assertEqual(DealerSubscription.objects.get().ends_at, subscription.ends_at)


class NoticeTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.dealer = make_dealer()

    def types(self):
        return list(Notification.objects.filter(user=self.dealer).order_by('pk').values_list('type', flat=True))

    def test_three_days_before_and_at_the_end_once_each(self):
        subscription = make_subscription(self.dealer, days_left=2)
        self.assertEqual(send_plan_notices(), {'ending': 1, 'ended': 0})
        self.assertEqual(send_plan_notices(), {'ending': 0, 'ended': 0})
        DealerSubscription.objects.filter(pk=subscription.pk).update(ends_at=timezone.now() - timedelta(hours=1))
        self.assertEqual(send_plan_notices(), {'ending': 0, 'ended': 1})
        self.assertEqual(send_plan_notices(), {'ending': 0, 'ended': 0})
        self.assertEqual(self.types(), ['dealer_plan_ending', 'dealer_plan_ended'])

    def test_a_second_worker_with_the_same_row_sends_nothing(self):
        subscription = make_subscription(self.dealer, days_left=2)
        self.assertTrue(_notify_once(subscription, 'ending_notified', 'dealer_plan_ending'))
        self.assertFalse(_notify_once(subscription, 'ending_notified', 'dealer_plan_ending'))

    def test_nothing_while_it_is_not_close(self):
        make_subscription(self.dealer, days_left=4)
        self.assertEqual(send_plan_notices(), {'ending': 0, 'ended': 0})

    def test_nothing_when_a_later_period_is_granted(self):
        make_subscription(self.dealer, days_left=2)
        make_subscription(self.dealer, days_left=32)
        self.assertEqual(send_plan_notices(), {'ending': 0, 'ended': 0})

    def test_nothing_for_a_partner(self):
        self.dealer.is_partner_dealer = True
        self.dealer.save()
        make_subscription(self.dealer, days_left=-1)
        self.assertEqual(send_plan_notices(), {'ending': 0, 'ended': 0})

    def test_the_task_is_scheduled(self):
        from django.conf import settings

        from local_listings.tasks import notify_dealer_plan_ends
        self.assertEqual(settings.CELERY_BEAT_SCHEDULE['dealer-plan-notices-daily']['task'],
                         notify_dealer_plan_ends.name)


@override_settings(LOCAL_LISTING_MAX_ACTIVE=2)
class CabinetTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.dealer = make_dealer()
        self.client = auth_client(self.dealer)

    def test_access(self):
        self.assertEqual(APIClient().get(LIMIT_URL).status_code, 401)
        self.assertEqual(auth_client(make_user()).get(LIMIT_URL).status_code, 403)

    def test_an_ordinary_dealer_sees_the_count_and_the_package_on_sale(self):
        make_local_listing(self.dealer)
        make_local_listing(self.dealer, LocalListing.Status.DRAFT)
        make_local_listing(make_dealer())
        self.assertEqual(self.client.get(LIMIT_URL).json(), {
            'active': 1, 'limit': 2, 'is_partner': False, 'package': None,
            'plans': [{'name': 'Пакет дилера', 'price_uah': '1000.00', 'duration_days': 30,
                       'max_active_listings': 200}],
        })

    def test_a_package_shows_the_date_of_the_last_granted_period(self):
        make_subscription(self.dealer, days_left=10)
        later = make_subscription(self.dealer, days_left=40, starts_at=timezone.now() + timedelta(days=10))
        body = self.client.get(LIMIT_URL).json()
        self.assertEqual(body['limit'], 200)
        self.assertEqual(body['package']['name'], 'Пакет дилера')
        self.assertEqual(body['package']['ends_at'][:10], timezone.localtime(later.ends_at).strftime('%Y-%m-%d'))

    def test_a_partner_has_no_limit_and_no_offer(self):
        self.dealer.is_partner_dealer = True
        self.dealer.save()
        body = self.client.get(LIMIT_URL).json()
        self.assertEqual((body['limit'], body['is_partner'], body['plans']), (None, True, []))

    def test_a_switched_off_plan_is_not_offered(self):
        DealerPlan.objects.update(active=False)
        self.assertEqual(self.client.get(LIMIT_URL).json()['plans'], [])


class BadgeTests(CleanCacheTestCase):
    def test_the_mark_is_shown_on_ads_while_the_dealer_is_verified(self):
        dealer = make_dealer(is_partner_dealer=True)
        listing = make_local_listing(dealer)
        url = f'/api/v1/local/listings/{listing.pk}/'
        self.assertIs(APIClient().get(url).json()['seller_is_partner'], True)
        self.assertIs(APIClient().get('/api/v1/local/listings/').json()['results'][0]['seller_is_partner'], True)
        dealer.is_verified_dealer = False
        dealer.save()
        self.assertIs(APIClient().get(url).json()['seller_is_partner'], False)


@override_settings(LOCAL_LISTING_MIN_PHOTOS=1, LOCAL_LISTING_MAX_ACTIVE=2)
class SubmitReadyTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        use_temp_media(self)
        self.dealer = make_dealer()
        self.client = auth_client(self.dealer)

    def draft(self, owner=None, photo=True, **kw):
        kw.setdefault('legal_confirmed', True)
        listing = make_local_listing(owner or self.dealer, LocalListing.Status.DRAFT, **kw)
        if photo:
            LocalListingImage.objects.create(listing=listing, image=make_photo())
        return listing

    def submit(self, **data):
        response = self.client.post(SUBMIT_URL, data, format='json')
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_access(self):
        self.assertEqual(APIClient().post(SUBMIT_URL).status_code, 401)
        self.assertEqual(auth_client(make_user()).post(SUBMIT_URL).status_code, 403)

    def test_only_own_drafts_with_photos_are_taken_and_the_limit_applies_per_row(self):
        drafts = [self.draft() for _ in range(3)]
        bare = self.draft(photo=False)
        stranger = self.draft(owner=make_dealer())
        body = self.submit()
        self.assertEqual([r['listing_id'] for r in body['rows']], [d.pk for d in drafts])
        self.assertEqual([r['status'] for r in body['rows']], ['ok', 'ok', 'error'])
        self.assertIn('ліміт активних', body['rows'][2]['message'])
        for other in (bare, stranger):
            other.refresh_from_db()
            self.assertEqual(other.status, LocalListing.Status.DRAFT)

    @override_settings(LOCAL_LISTING_SUBMIT_BATCH=2, LOCAL_LISTING_MAX_ACTIVE=0)
    def test_one_batch_at_a_time(self):
        drafts = [self.draft() for _ in range(3)]
        first = self.submit()
        self.assertEqual((len(first['rows']), first['next_after'], first['remaining']), (2, drafts[1].pk, 1))
        second = self.submit(after=first['next_after'])
        self.assertEqual([r['listing_id'] for r in second['rows']], [drafts[2].pk])
        self.assertEqual(second['remaining'], 0)

    def test_the_submission_rate_stops_the_batch_of_an_ordinary_dealer(self):
        drafts = [self.draft() for _ in range(3)]
        with rates(listing_create='1/hour'):
            body = self.submit()
        self.assertEqual([r['status'] for r in body['rows']], ['ok', 'error'])
        self.assertEqual((body['next_after'], body['remaining']), (drafts[0].pk, 2))

    def test_a_partner_has_no_submission_rate_and_no_limit(self):
        self.dealer.is_partner_dealer = True
        self.dealer.save()
        for _ in range(3):
            self.draft()
        with rates(listing_create='1/hour', listing_create_daily='1/day', listing_create_dealer='1/day'):
            body = self.submit()
        self.assertEqual([r['status'] for r in body['rows']], ['ok'] * 3)

    def test_a_package_holder_has_the_dealer_rate_instead(self):
        make_subscription(self.dealer)
        for _ in range(3):
            self.draft()
        with rates(listing_create='1/hour', listing_create_daily='1/day', listing_create_dealer='2/day'):
            body = self.submit()
        self.assertEqual([r['status'] for r in body['rows']], ['ok', 'ok', 'error'])
        self.assertIn('Забагато', body['rows'][2]['message'])

    def test_the_daily_throttle_is_the_one_with_a_dealer_rate(self):
        self.assertEqual(ListingCreateDailyThrottle.dealer_scope, 'listing_create_dealer')

    def test_photo_uploads_have_the_dealer_rate(self):
        self.dealer.is_partner_dealer = True
        self.dealer.save()
        listing = self.draft(photo=False)
        url = f'/api/v1/local/listings/{listing.pk}/images/'
        with rates(uploads='1/hour', uploads_dealer='2/hour'):
            for expected in (201, 201, 429):
                response = self.client.post(url, {'images': make_photo()}, format='multipart')
                self.assertEqual(response.status_code, expected)

    def test_photo_rotation_has_the_dealer_rate(self):
        make_subscription(self.dealer)
        listing = self.draft()
        url = f'/api/v1/local/listings/{listing.pk}/images/{listing.images.get().pk}/rotate/'
        with rates(uploads='1/hour', uploads_dealer='2/hour'):
            for expected in (200, 200, 429):
                self.assertEqual(self.client.post(url).status_code, expected)

    def test_photos_through_the_bot_have_the_dealer_rate(self):
        other = make_dealer()
        make_subscription(self.dealer)
        with rates(uploads='1/hour', uploads_dealer='2/hour'):
            for user, allowed in ((self.dealer, 2), (other, 1)):
                for _ in range(allowed):
                    check_photo_rate(user)
                with self.assertRaises(Throttled):
                    check_photo_rate(user)

    @override_settings(LOCAL_LISTING_MAX_DRAFTS=1)
    def test_a_partner_has_no_limit_of_drafts(self):
        from local_listings.csv_import import _draft_limit_error
        self.draft()
        self.assertIn('чернеток (1)', _draft_limit_error(self.dealer))
        self.dealer.is_partner_dealer = True
        self.assertEqual(_draft_limit_error(self.dealer), '')
