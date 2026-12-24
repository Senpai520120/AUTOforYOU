"""Booking a master's free time (9.74)."""
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from messaging.models import ContactBlock
from notifications.models import Notification
from services import booking
from services.account import anonymize_services_data, export_services_data
from services.models import Booking, BookingSlot, BookingStatus, ProContactView, ProProfile, ProStatus, ServiceCategory
from services.tasks import maintain_open_requests
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_open_request, make_pro, make_staff, make_user
from users.services import block_user, schedule_account_deletion


def make_slot(master, *, days=1, hours=0):
    start = timezone.now() + timedelta(days=days, hours=hours)
    return BookingSlot.objects.create(master=master, starts_at=start, ends_at=start + timedelta(hours=1))


def opened_phone(client, master):
    ProContactView.objects.create(user=client, profile=master)
    return client


class BookingTestCase(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.master = make_pro()
        self.client_user = opened_phone(make_user(first_name='Олена', phone='+380671112233'), self.master)

    def post(self, user, name, *args, data=None):
        return auth_client(user).post(reverse(name, args=args), data or {}, format='json')

    def get(self, user, name, *args):
        return auth_client(user).get(reverse(name, args=args))

    def book(self, slot, user=None):
        return self.post(user or self.client_user, 'service-booking-book', slot.pk)

    def open_slot(self, starts_at, **data):
        return self.post(self.master.user, 'service-booking-slots', data={'starts_at': starts_at, **data})

    def notices(self, user):
        return list(Notification.objects.filter(user=user).values_list('type', flat=True))


class SlotTests(BookingTestCase):
    def test_time_without_offset_is_kyiv_time(self):
        day = timezone.localdate() + timedelta(days=3)
        response = self.open_slot(f'{day}T14:00', duration_minutes=30)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        slot = BookingSlot.objects.get()
        self.assertEqual(timezone.localtime(slot.starts_at).strftime('%H:%M %Z')[:5], '14:00')
        self.assertIn(timezone.localtime(slot.starts_at).strftime('%z')[:3], ('+02', '+03'))
        self.assertEqual(slot.ends_at - slot.starts_at, timedelta(minutes=30))

    def test_past_far_and_overlapping_times_are_refused(self):
        start = timezone.now() + timedelta(days=2)
        self.assertEqual(self.open_slot(start.isoformat()).status_code, status.HTTP_201_CREATED)
        for when, text in (
            (timezone.now() - timedelta(minutes=1), booking.PAST_TEXT),
            (timezone.now() + timedelta(days=61), booking.TOO_FAR_TEXT),
            (start + timedelta(minutes=59), booking.OVERLAP_TEXT),
            (start - timedelta(minutes=59), booking.OVERLAP_TEXT),
        ):
            response = self.open_slot(when.isoformat())
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, text)
            self.assertEqual(response.data['detail'], text)
        # Back to back is not an overlap.
        self.assertEqual(self.open_slot((start + timedelta(hours=1)).isoformat()).status_code, 201)

    def test_limit_of_upcoming_slots(self):
        with patch.object(booking, 'MAX_UPCOMING_SLOTS', 1):
            make_slot(self.master)
            response = self.open_slot((timezone.now() + timedelta(days=5)).isoformat())
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_only_a_published_master_opens_time(self):
        start = (timezone.now() + timedelta(days=1)).isoformat()
        for user in (make_user(), make_pro(make_user(), status=ProStatus.DRAFT).user):
            response = self.post(user, 'service-booking-slots', data={'starts_at': start})
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_slot_with_a_live_booking_is_not_deleted(self):
        slot = make_slot(self.master)
        self.book(slot)
        url = reverse('service-booking-slot', args=[slot.pk])
        stranger = auth_client(make_pro(make_user()).user)
        self.assertEqual(stranger.delete(url).status_code, status.HTTP_404_NOT_FOUND)
        response = auth_client(self.master.user).delete(url)
        self.assertEqual(response.data['detail'], booking.BUSY_SLOT_TEXT)
        self.post(self.master.user, 'service-booking-decline', Booking.objects.get().pk)
        self.assertEqual(auth_client(self.master.user).delete(url).status_code, status.HTTP_204_NO_CONTENT)

    def test_master_sees_the_name_and_never_the_phone(self):
        self.book(make_slot(self.master))
        response = self.get(self.master.user, 'service-booking-slots')
        self.assertEqual(response.data[0]['booking']['client_name'], 'Олена')
        self.assertNotIn('671112233', str(response.data))


class EligibilityTests(BookingTestCase):
    def setUp(self):
        super().setUp()
        self.slot = make_slot(self.master)

    def assertEligible(self, user, expected=status.HTTP_200_OK):
        response = self.get(user, 'service-booking-master-slots', self.master.pk)
        self.assertEqual(response.status_code, expected)

    def test_without_the_phone_or_a_choice_the_calendar_is_closed(self):
        stranger = make_user()
        self.assertEligible(stranger, status.HTTP_403_FORBIDDEN)
        # The same answer for a slot of a master he has no right to and for a slot that does not exist.
        self.assertEqual(self.book(self.slot, stranger).status_code, status.HTTP_404_NOT_FOUND)
        missing = self.post(stranger, 'service-booking-book', self.slot.pk + 1000)
        self.assertEqual(missing.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEligible(self.master.user, status.HTTP_403_FORBIDDEN)

    def test_client_who_chose_the_master_in_the_feed(self):
        client = make_user()
        service_request = self.master.requests.create(
            author=client, category=ServiceCategory.objects.get(slug='avtoelektryk'), consent_at=timezone.now(),
            status='accepted')
        make_open_request(client, status='chosen', service_request=service_request)
        self.assertEligible(client)
        service_request.status = 'cancelled'
        service_request.save()
        self.assertEligible(client, status.HTTP_403_FORBIDDEN)

    def test_personal_block_closes_the_calendar(self):
        ContactBlock.objects.create(blocker=self.master.user, blocked=self.client_user)
        self.assertEligible(self.client_user, status.HTTP_403_FORBIDDEN)

    def test_taken_and_past_slots_are_not_offered(self):
        taken = make_slot(self.master, days=2)
        other = opened_phone(make_user(), self.master)
        self.book(taken, other)
        make_slot(self.master, days=-1)
        response = self.get(self.client_user, 'service-booking-master-slots', self.master.pk)
        self.assertEqual([row['id'] for row in response.data], [self.slot.pk])


class FlowTests(BookingTestCase):
    def setUp(self):
        super().setUp()
        self.slot = make_slot(self.master)

    def booked(self):
        response = self.book(self.slot)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return response.data['id']

    def test_propose_confirm_cancel_notify_both_sides(self):
        pk = self.booked()
        self.assertEqual(self.notices(self.master.user), ['booking_proposed'])
        self.assertEqual(self.post(self.master.user, 'service-booking-confirm', pk).data['status'], 'confirmed')
        self.assertEqual(self.notices(self.client_user), ['booking_confirmed'])
        self.assertEqual(self.post(self.client_user, 'service-booking-cancel', pk).data['status'], 'cancelled')
        self.assertIn('booking_cancelled', self.notices(self.master.user))
        # The time is free again.
        self.assertEqual(self.book(self.slot).status_code, status.HTTP_201_CREATED)

    def test_declined_time_is_not_proposed_again_by_the_same_client(self):
        self.post(self.master.user, 'service-booking-decline', self.booked())
        self.assertEqual(self.notices(self.client_user), ['booking_declined'])
        self.assertEqual(self.book(self.slot).data['detail'], booking.DECLINED_BEFORE_TEXT)
        other = opened_phone(make_user(), self.master)
        self.assertEqual(self.book(self.slot, other).status_code, status.HTTP_201_CREATED)

    def test_no_double_booking(self):
        self.booked()
        other = opened_phone(make_user(), self.master)
        self.assertEqual(self.book(self.slot, other).data['detail'], booking.TAKEN_TEXT)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Booking.objects.create(slot=self.slot, client=other, status=BookingStatus.CONFIRMED)

    def test_one_live_booking_per_master(self):
        self.booked()
        response = self.book(make_slot(self.master, days=2))
        self.assertEqual(response.data['detail'], booking.ONE_PER_MASTER_TEXT)

    def test_past_time_and_finished_states_are_refused(self):
        pk = self.booked()
        self.post(self.master.user, 'service-booking-confirm', pk)
        response = self.post(self.master.user, 'service-booking-confirm', pk)
        self.assertEqual(response.data['detail'], booking.WRONG_STATE_TEXT)
        BookingSlot.objects.update(starts_at=timezone.now() - timedelta(hours=2), ends_at=timezone.now())
        response = self.post(self.client_user, 'service-booking-cancel', pk)
        self.assertEqual(response.data['detail'], booking.PAST_TEXT)
        self.assertEqual(self.book(BookingSlot.objects.get()).data['detail'], booking.PAST_TEXT)

    def test_confirm_is_refused_after_a_block(self):
        pk = self.booked()
        ContactBlock.objects.create(blocker=self.client_user, blocked=self.master.user)
        response = self.post(self.master.user, 'service-booking-confirm', pk)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_foreign_is_404_and_anonymous_is_401(self):
        pk = self.booked()
        stranger = make_pro(make_user()).user
        for name in ('service-booking-confirm', 'service-booking-decline', 'service-booking-cancel'):
            self.assertEqual(self.post(stranger, name, pk).status_code, status.HTTP_404_NOT_FOUND, name)
            self.assertEqual(APIClient().post(reverse(name, args=[pk])).status_code, 401, name)
        # Each side has only its own buttons.
        self.assertEqual(self.post(self.client_user, 'service-booking-confirm', pk).status_code, 404)
        self.assertEqual(self.post(self.master.user, 'service-booking-cancel', pk).status_code, 404)
        self.assertEqual(APIClient().get(reverse('service-booking-mine')).status_code, 401)
        self.assertEqual(self.get(stranger, 'service-booking-mine').data['results'], [])

    def test_proposals_are_throttled(self):
        with patch.dict('rest_framework.throttling.ScopedRateThrottle.THROTTLE_RATES', {'service_booking': '1/hour'}):
            self.booked()
            self.assertEqual(self.book(self.slot).status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    @override_settings(SERVICE_BOOKING_ENABLED=False)
    def test_flag_off(self):
        self.assertEqual(self.book(self.slot).status_code, status.HTTP_404_NOT_FOUND)


class BookingDataTests(BookingTestCase):
    def setUp(self):
        super().setUp()
        self.slot = make_slot(self.master)
        self.book(self.slot)

    def test_export(self):
        mine = export_services_data(self.client_user)['service_bookings']
        self.assertEqual([(row['master'], row['status']) for row in mine], [(self.master.display_name, 'proposed')])
        self.assertEqual(len(export_services_data(self.master.user)['booking_slots']), 1)

    def test_leaving_client_frees_the_time_and_the_master_is_told(self):
        anonymize_services_data(self.client_user)
        self.assertFalse(Booking.objects.exists())
        self.assertIn('booking_cancelled', self.notices(self.master.user))
        self.assertTrue(BookingSlot.objects.exists())

    def test_leaving_master_takes_his_calendar_and_the_client_is_told(self):
        anonymize_services_data(self.master.user)
        self.assertFalse(BookingSlot.objects.exists())
        self.assertEqual(self.notices(self.client_user), ['booking_declined'])

    def test_old_slots_are_deleted_after_the_retention_period(self):
        recent, old = make_slot(self.master, days=-89), make_slot(self.master, days=-91)
        maintain_open_requests()
        left = set(BookingSlot.objects.values_list('pk', flat=True))
        self.assertEqual(left, {self.slot.pk, recent.pk})
        self.assertNotIn(old.pk, left)


class LimitTests(BookingTestCase):
    def cancel(self, slot):
        booking_id = self.book(slot).data['id']
        self.post(self.client_user, 'service-booking-cancel', booking_id)

    @override_settings(SERVICE_BOOKING_DAILY_LIMIT=2)
    def test_proposals_to_one_master_are_limited_per_day(self):
        for days in (1, 2):
            self.cancel(make_slot(self.master, days=days))
        slot = make_slot(self.master, days=3)
        self.assertEqual(self.book(slot).data['detail'], booking.DAILY_LIMIT_TEXT)
        other = make_pro(make_user())
        opened_phone(self.client_user, other)
        self.assertEqual(self.book(make_slot(other)).status_code, status.HTTP_201_CREATED)
        Booking.objects.update(created_at=timezone.now() - timedelta(days=1, minutes=1))
        self.assertEqual(self.book(slot).status_code, status.HTTP_201_CREATED)

    def test_time_cancelled_twice_is_not_proposed_again(self):
        slot = make_slot(self.master)
        self.cancel(slot)
        self.cancel(slot)
        self.assertEqual(self.book(slot).data['detail'], booking.CANCELLED_TWICE_TEXT)
        self.assertEqual(self.book(slot, opened_phone(make_user(), self.master)).status_code, 201)


class LeavingSideTests(BookingTestCase):
    """A ban, a request to delete the account and a personal block end future bookings of either side."""

    def setUp(self):
        super().setUp()
        self.slot = make_slot(self.master)
        self.booking_id = self.book(self.slot).data['id']
        Notification.objects.all().delete()

    def assertEnded(self, status_, told):
        self.assertEqual(Booking.objects.get().status, status_)
        other = {self.client_user: self.master.user, self.master.user: self.client_user}
        kind = 'booking_cancelled' if told == self.master.user else 'booking_declined'
        self.assertIn(kind, self.notices(told))
        self.assertNotIn(kind, self.notices(other[told]))

    def test_banned_client(self):
        block_user(self.client_user, make_staff(), 'обман')
        self.assertEnded(BookingStatus.CANCELLED, self.master.user)

    def test_banned_master(self):
        block_user(self.master.user, make_staff(), 'обман')
        self.assertEnded(BookingStatus.DECLINED, self.client_user)
        self.assertEqual(self.book(self.slot, opened_phone(make_user(), self.master)).status_code, 404)

    def test_client_asks_to_delete_the_account(self):
        schedule_account_deletion(self.client_user)
        self.assertEnded(BookingStatus.CANCELLED, self.master.user)

    def test_master_asks_to_delete_the_account(self):
        schedule_account_deletion(self.master.user)
        self.assertEnded(BookingStatus.DECLINED, self.client_user)

    def test_block_by_the_client(self):
        ContactBlock.objects.create(blocker=self.client_user, blocked=self.master.user)
        self.assertEnded(BookingStatus.CANCELLED, self.master.user)

    def test_block_by_the_master(self):
        ContactBlock.objects.create(blocker=self.master.user, blocked=self.client_user)
        self.assertEnded(BookingStatus.DECLINED, self.client_user)

    def test_bookings_with_other_people_stay(self):
        ContactBlock.objects.create(blocker=self.client_user, blocked=make_user())
        ContactBlock.objects.create(blocker=make_user(), blocked=self.master.user)
        ContactBlock.objects.create(blocker=self.master.user, blocked=make_user())
        self.assertEqual(Booking.objects.get().status, BookingStatus.PROPOSED)

    def test_past_bookings_stay(self):
        BookingSlot.objects.update(starts_at=timezone.now() - timedelta(hours=2))
        schedule_account_deletion(self.client_user)
        self.assertEqual(Booking.objects.get().status, BookingStatus.PROPOSED)

    def test_confirm_is_refused_when_the_client_is_gone(self):
        for gone in ({'is_active': False}, {'deletion_scheduled_at': timezone.now()}, {'deleted_at': timezone.now()}):
            with transaction.atomic():
                get_user_model().objects.filter(pk=self.client_user.pk).update(**gone)
                response = self.post(self.master.user, 'service-booking-confirm', self.booking_id)
                self.assertEqual(response.data['detail'], booking.CLIENT_GONE_TEXT, gone)
                transaction.set_rollback(True)


class MeanwhileTests(BookingTestCase):
    """What can happen between the checks of the view and the locks."""

    def setUp(self):
        super().setUp()
        self.slot = make_slot(self.master)

    def book_while(self, change):
        real = booking.lock_users

        def lock_users(*ids):
            change()
            return real(*ids)

        with patch.object(booking, 'lock_users', lock_users):
            return self.book(self.slot)

    def test_deleted_slot_is_404(self):
        response = self.book_while(lambda: BookingSlot.objects.filter(pk=self.slot.pk).delete())
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_unpublished_master_is_404(self):
        response = self.book_while(
            lambda: ProProfile.objects.filter(pk=self.master.pk).update(status=ProStatus.DRAFT))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(Booking.objects.exists())

    def test_leaving_client_books_nothing(self):
        response = self.book_while(lambda: get_user_model().objects.filter(pk=self.client_user.pk).update(
            deletion_scheduled_at=timezone.now()))
        self.assertEqual(response.data['detail'], booking.CLIENT_GONE_TEXT)
        self.assertFalse(Booking.objects.exists())

    def test_unpublished_master_has_no_bookable_time(self):
        ProProfile.objects.filter(pk=self.master.pk).update(status=ProStatus.DRAFT)
        self.assertEqual(self.book(self.slot).status_code, status.HTTP_404_NOT_FOUND)


class ClockChangeTests(BookingTestCase):
    def test_slot_lasts_as_long_as_asked_when_the_clock_changes(self):
        kyiv = ZoneInfo('Europe/Kyiv')
        # Summer time starts at 03:00 on 28 March 2027 and ends at 04:00 on 31 October 2027.
        for start in (datetime(2027, 3, 28, 2, 30, tzinfo=kyiv), datetime(2027, 10, 31, 2, 30, tzinfo=kyiv)):
            with patch.object(booking.timezone, 'now', return_value=start - timedelta(days=1)):
                slot = booking.create_slot(self.master, start, 120)
            slot.refresh_from_db()
            self.assertEqual(slot.ends_at - slot.starts_at, timedelta(hours=2), start)
