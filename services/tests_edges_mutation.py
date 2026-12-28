"""Masters: exact edges of terms, daily limits and counts, answers to parallel requests. Found untested by the mutation run."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.db import IntegrityError
from django.http import Http404
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework import serializers

from notifications.models import Notification
from reports.models import Report
from services import booking, contact_log, feed, feed_serializers, feed_views, filters, master, notify, views, workflow
from services import serializers as pro_serializers
from services.models import (
    Booking,
    BookingSlot,
    BookingStatus,
    FeedStatus,
    OfferStatus,
    OpenRequest,
    RequestOffer,
    RequestStatus,
    ServiceCategory,
    ServiceRequest,
    VisitType,
)
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_offer,
    make_open_request,
    make_photo,
    make_pro,
    make_region_city,
    make_user,
)
from tests.test_uploads import use_temp_media


class _Frozen(CleanCacheTestCase):
    """The clock stands still, so a term can be met to the microsecond."""

    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        self.enterContext(patch('django.utils.timezone.now', return_value=self.now))

    def refused(self, text, act, *args):
        with self.assertRaisesMessage(workflow.TransitionError, text):
            act(*args)


class BookingEdgeTests(_Frozen):
    def setUp(self):
        super().setUp()
        self.pro, self.client_user = make_pro(), make_user()
        self.enterContext(patch('services.booking.may_book', return_value=True))

    def slot(self, start=timedelta(hours=2), **kw):
        return BookingSlot.objects.create(master=self.pro, starts_at=self.now + start, ends_at=self.now + start + timedelta(hours=1), **kw)

    def booked(self, slot, status, client=None):
        return Booking.objects.create(slot=slot, client=client or self.client_user, status=status)

    def test_when_a_slot_may_begin(self):
        tick = timedelta(microseconds=1)
        self.refused(booking.PAST_TEXT, booking.create_slot, self.pro, self.now, 60)
        self.refused(booking.TOO_FAR_TEXT, booking.create_slot, self.pro, self.now + booking.BOOKING_HORIZON + tick, 60)
        for start in (self.now + tick, self.now + booking.BOOKING_HORIZON):
            self.assertEqual(booking.create_slot(self.pro, start, 60).ends_at, start + timedelta(hours=1))

    def test_number_of_slots(self):
        self.slot()
        for limit, good in ((2, True), (2, False), (1, False)):
            with self.subTest(limit=limit), patch('services.booking.MAX_UPCOMING_SLOTS', limit):
                start = self.now + timedelta(days=1 + limit)
                if good:
                    booking.create_slot(self.pro, start, 60)
                else:
                    self.refused(booking.TOO_MANY_SLOTS_TEXT, booking.create_slot, self.pro, start + timedelta(days=5), 60)

    def test_a_busy_slot_is_deleted_only_when_it_is_over(self):
        for end, busy in ((-1, False), (0, False), (1, True)):
            slot = self.slot(timedelta(seconds=end) - timedelta(hours=1))
            self.booked(slot, BookingStatus.CONFIRMED)
            with self.subTest(end=end):
                if busy:
                    self.refused(booking.BUSY_SLOT_TEXT, booking.delete_slot, slot.pk)
                else:
                    booking.delete_slot(slot.pk)
                self.assertIs(BookingSlot.objects.filter(pk=slot.pk).exists(), busy)

    def test_too_late_to_book_or_to_answer(self):
        slot = self.slot(timedelta(0))
        self.refused(booking.PAST_TEXT, booking.book, self.client_user, slot.pk)
        waiting = self.booked(slot, BookingStatus.PROPOSED)
        self.refused(booking.PAST_TEXT, booking._move, waiting, (BookingStatus.PROPOSED,), BookingStatus.CONFIRMED)
        waiting.delete()
        self.assertEqual(booking.book(self.client_user, self.slot(timedelta(seconds=1)).pk).status, BookingStatus.PROPOSED)

    def test_cancelled_times(self):
        for times, good in ((1, True), (2, False), (3, False)):
            slot = self.slot(timedelta(days=times))
            for _ in range(times):
                self.booked(slot, BookingStatus.CANCELLED)
            with self.subTest(times=times), override_settings(SERVICE_BOOKING_DAILY_LIMIT=99):
                if good:
                    booking.book(self.client_user, slot.pk).delete()
                else:
                    self.refused(booking.CANCELLED_TWICE_TEXT, booking.book, self.client_user, slot.pk)

    def test_daily_limit(self):
        for number in range(2):
            self.booked(self.slot(timedelta(days=number + 1)), BookingStatus.CANCELLED)
        target = self.slot(timedelta(days=9))
        for limit in (1, 2):
            with self.subTest(limit=limit), override_settings(SERVICE_BOOKING_DAILY_LIMIT=limit):
                self.refused(booking.DAILY_LIMIT_TEXT, booking.book, self.client_user, target.pk)
        with override_settings(SERVICE_BOOKING_DAILY_LIMIT=3):
            booking.book(self.client_user, target.pk)


class FeedEdgeTests(_Frozen):
    def test_number_of_open_requests(self):
        author, (_, city) = make_user(), make_region_city()
        data = {'category': ServiceCategory.objects.first(), 'city': city, 'description': 'x', 'visit': 'any', 'lifetime_days': 2}
        with patch('services.feed.check_new_open_request'), override_settings(SERVICE_FEED_REQUESTS_PER_DAY=0), \
                patch('services.feed.MAX_OPEN_REQUESTS', 2):
            for _ in range(2):
                self.assertEqual(feed.create_open_request(author, dict(data)).expires_at, self.now + timedelta(days=2))
            self.refused(feed.TOO_MANY_OPEN_TEXT, feed.create_open_request, author, dict(data))
            with patch('services.feed.MAX_OPEN_REQUESTS', 1):
                self.refused(feed.TOO_MANY_OPEN_TEXT, feed.create_open_request, author, dict(data))
        with patch('services.feed.check_new_open_request'), patch('services.feed.MAX_OPEN_REQUESTS', 99):
            for limit in (1, 2):
                with self.subTest(limit=limit), override_settings(SERVICE_FEED_REQUESTS_PER_DAY=limit):
                    self.refused(feed.DAILY_LIMIT_TEXT.format(limit=limit), feed.create_open_request, author, dict(data))
            with override_settings(SERVICE_FEED_REQUESTS_PER_DAY=3):
                feed.create_open_request(author, dict(data))

    def test_a_request_lives_until_its_term(self):
        for shift, live in ((0, False), (1, True)):
            row = OpenRequest(status=FeedStatus.OPEN, expires_at=self.now + timedelta(seconds=shift))
            with self.subTest(shift=shift):
                if live:
                    feed._ensure_live(row)
                else:
                    self.refused(feed.CLOSED_TEXT, feed._ensure_live, row)

    def test_every_due_request_ends(self):
        rows = [make_open_request(expires_at=self.now + timedelta(seconds=shift)) for shift in (-5, 0, 1)]
        feed.expire_due()
        self.assertEqual([OpenRequest.objects.get(pk=row.pk).status for row in rows], [FeedStatus.EXPIRED, FeedStatus.EXPIRED, FeedStatus.OPEN])

    def test_extended_while_the_list_was_read(self):
        rows = [make_open_request(expires_at=self.now) for _ in range(2)]
        real = feed._locked_with_parties

        def extended(pk):
            if pk == rows[0].pk:
                OpenRequest.objects.filter(pk=pk).update(expires_at=self.now + timedelta(days=1))
            return real(pk)
        with patch('services.feed._locked_with_parties', side_effect=extended):
            feed.expire_due()
        self.assertEqual([OpenRequest.objects.get(pk=row.pk).status for row in rows], [FeedStatus.OPEN, FeedStatus.EXPIRED])

    def test_one_answered_meanwhile_does_not_stop_the_news_of_the_others(self):
        rows = [make_open_request(offers_notified_at=self.now - timedelta(days=9)) for _ in range(2)]
        for row in rows:
            offer = make_offer(row)
            RequestOffer.objects.filter(pk=offer.pk).update(created_at=self.now - timedelta(hours=5))
        with patch('services.feed.notify.new_offers_received') as told:
            feed.announce_new_offers()
        self.assertEqual(told.call_count, 2)

    def test_photos_and_withdrawn_offers(self):
        row, pro = make_open_request(), make_pro()
        with patch('services.feed.MAX_REQUEST_PHOTOS', 1):
            feed.add_photo(row.pk, 'a.jpg', 'b.jpg')
            self.refused(feed.TOO_MANY_PHOTOS_TEXT, feed.add_photo, row.pk, 'a.jpg', 'b.jpg')
            with patch('services.feed.MAX_REQUEST_PHOTOS', 0):
                self.refused(feed.TOO_MANY_PHOTOS_TEXT, feed.add_photo, row.pk, 'a.jpg', 'b.jpg')
        for _ in range(feed.MAX_WITHDRAWN_OFFERS + 1):
            make_offer(row, pro, status=OfferStatus.WITHDRAWN)
            if row.offers.count() >= feed.MAX_WITHDRAWN_OFFERS:
                self.refused(feed.TOO_MANY_WITHDRAWN_TEXT, feed.create_offer, pro, row, {'price_uah': 1, 'price_type': 'from', 'text': 'x'})

    def test_where_a_master_works(self):
        region, city = make_region_city()
        far = type(city).objects.create(region=region, name='Інше', slug='far')
        here, home, there = (make_open_request(city=c, visit=v) for c, v in (
            (city, VisitType.ANY), (far, VisitType.TO_CLIENT), (far, VisitType.ANY)))
        for on_site, with_region, seen in ((True, True, {here, home}), (False, True, {here}), (True, False, {here})):
            pro = SimpleNamespace(city_id=city.pk, works_on_site=on_site, region_id=region.pk if with_region else None)
            with self.subTest(on_site=on_site, with_region=with_region):
                self.assertEqual(set(feed.in_city(OpenRequest.objects.all(), pro)), seen)
        self.assertNotIn(there, feed.in_city(OpenRequest.objects.all(), pro))

    def test_hidden_once(self):
        moderator, row = make_user(), make_open_request()
        with patch('services.feed.notify.open_request_hidden') as told:
            self.assertEqual([feed.hide(row.pk, moderator, 'x') for _ in range(2)], [True, False])
        told.assert_called_once()

    def test_flags_of_the_request(self):
        extend, hidden = (next(c for c in vars(feed_serializers).values() if hasattr(c, name))
                          for name in ('get_can_extend', 'get_is_hidden'))
        for status, extended, hidden_at, can in (
            (FeedStatus.OPEN, None, None, True), (FeedStatus.EXPIRED, None, None, False),
            (FeedStatus.OPEN, self.now, None, False), (FeedStatus.OPEN, None, self.now, False),
        ):
            row = OpenRequest(status=status, extended_at=extended, hidden_at=hidden_at)
            with self.subTest(status=status, extended=extended, hidden_at=hidden_at):
                self.assertIs(extend.get_can_extend(None, row), can)
                self.assertIs(hidden.get_is_hidden(None, row), hidden_at is not None)


class NoticeTests(_Frozen):
    def test_daily_limits_of_a_master(self):
        author, pro = make_user(), make_pro()
        rows = [make_open_request(author) for _ in range(4)]
        others = [make_open_request() for _ in range(3)]
        masters = type(pro).objects.filter(pk=pro.pk)

        def told(limit, earlier):
            Notification.objects.all().delete()
            for row in earlier:
                Notification.objects.create(user=pro.user, type=Notification.Type.OPEN_REQUEST_NEW, title='x', link=notify._request_link(row.pk))
            with patch('services.notify.notify') as send, override_settings(SERVICE_FEED_MASTER_DAILY_NOTICES=limit):
                notify.open_request_published(rows[0], masters)
            return send.called
        for limit, earlier, expected in (
            (1, [], True), (0, [], False), (2, others[:1], True), (2, others[:2], False), (2, others, False),
            (9, rows[1:2], True), (9, rows[1:3], False), (9, rows[1:4], False),
        ):
            with self.subTest(limit=limit, earlier=len(earlier)):
                self.assertIs(told(limit, earlier), expected)

    @override_settings(CONTACT_VIEW_ALERT_THRESHOLD=2)
    def test_too_many_phones(self):
        user = make_user()
        with patch('services.contact_log.alert_contact_anomaly') as alert:
            for number, warned in ((1, False), (2, True), (3, True)):
                alert.reset_mock()
                contact_log.record_contact_view(make_pro(), user)
                with self.subTest(number=number):
                    self.assertIs(alert.called, warned)
            alert.reset_mock()
            with override_settings(CONTACT_VIEW_ALERT_THRESHOLD=0):
                contact_log.record_contact_view(make_pro(), user)
            alert.assert_not_called()


class ReviewTermTests(SimpleTestCase):
    def test_from_which_moment_a_failed_job_may_be_reviewed(self):
        from services.models import REVIEW_WITHOUT_DATE_AFTER
        now, day = timezone.now(), timezone.localdate()
        with patch('django.utils.timezone.now', return_value=now):
            for accepted, desired, can in (
                (now - REVIEW_WITHOUT_DATE_AFTER, None, True), (now - REVIEW_WITHOUT_DATE_AFTER + timedelta(seconds=1), None, False),
                (now, day, True), (now, day - timedelta(days=1), True), (now, day + timedelta(days=1), False), (None, day, False),
            ):
                with self.subTest(accepted=accepted, desired=desired):
                    row = ServiceRequest(status=RequestStatus.DECLINED, accepted_at=accepted, desired_date=desired)
                    self.assertIs(row.can_be_reviewed, can)

    def test_day_of_the_job(self):
        field = next(c for c in vars(pro_serializers).values() if hasattr(c, 'validate_desired_date'))
        day = timezone.localdate()
        for value, good in ((None, True), (day, True), (day + timedelta(days=1), True), (day - timedelta(days=1), False)):
            with self.subTest(value=value):
                if good:
                    self.assertEqual(field.validate_desired_date(None, value), value)
                else:
                    self.assertRaises(serializers.ValidationError, field.validate_desired_date, None, value)


class RefusalTests(SimpleTestCase):
    def test_the_words_of_the_refusal_reach_the_person(self):
        from services import booking_views
        refuse = MagicMock(side_effect=workflow.TransitionError('так не можна'))
        for run in (booking_views._run, feed_views._run, master._run):
            with self.subTest(run=run.__module__), self.assertRaises(Exception) as caught:
                run(refuse)
            self.assertIn('так не можна', str(getattr(caught.exception, 'detail', caught.exception)))
        with self.assertRaises(Http404):
            booking_views._run(MagicMock(side_effect=BookingSlot.DoesNotExist))

    def test_numbers_of_the_address(self):
        self.assertEqual([filters._int(v) for v in ('9' * 8, '9' * 9, '9' * 10, '9' * 11)], [99999999, 999999999, None, None])
        self.assertEqual([filters._money(v) for v in ('99999999.99', '100000000', '100000001')], [filters.Decimal('99999999.99'), None, None])


class ProApiTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.pro = make_pro()

    def setUp(self):
        super().setUp()
        use_temp_media(self)
        self.enterContext(override_settings(SERVICES_ENABLED=True, SERVICES_FEED_ENABLED=True))
        self.api = auth_client(self.pro.user)

    def test_number_of_photos_and_works(self):
        for limit, name, act in (
            (1, 'MAX_PHOTOS', lambda: self.api.post('/api/v1/services/me/profile/photos/', {'image': make_photo()})),
            (1, 'MAX_WORK_CARDS', lambda: self.api.post('/api/v1/services/me/profile/works/', {
                'text': 'Полірування', 'before': make_photo(seed=1), 'after': make_photo(seed=2)})),
        ):
            with patch(f'services.views.{name}', limit):
                codes = [act().status_code for _ in range(2)]
            with patch(f'services.views.{name}', limit - 1):
                codes.append(act().status_code)
            with self.subTest(name=name):
                self.assertEqual(codes, [201, 400, 400])

    def test_only_a_new_caption_goes_to_moderation(self):
        photo = self.pro.photos.create(image='a.jpg', thumbnail='b.jpg', caption='b')
        for caption, moderated in (('b', False), ('a', True), ('c', True)):
            with self.subTest(caption=caption), patch('services.views.workflow.after_owner_edit') as edit:
                self.assertEqual(self.api.patch(f'/api/v1/services/me/profile/photos/{photo.pk}/', {'caption': caption}, format='json').status_code, 200)
                self.assertIs(edit.called, moderated)

    def test_the_first_reply_only_is_news(self):
        from services.models import ProReview
        row = ServiceRequest.objects.create(author=make_user(), master=self.pro, category=ServiceCategory.objects.first(), status=RequestStatus.DONE,
                                            consent_at=timezone.now())
        review = ProReview.objects.create(request=row, quality=5, politeness=5, punctuality=5)
        with patch('services.views.notify.review_replied') as told:
            for _ in range(2):
                self.assertEqual(self.api.post(f'/api/v1/services/reviews/{review.pk}/reply/', {'reply': 'Дякую'}, format='json').status_code, 200)
        told.assert_called_once()

    def test_a_service_named_twice(self):
        field = next(c for c in vars(pro_serializers).values() if hasattr(c, 'validate_services'))
        first, second = ServiceCategory.objects.all()[:2]
        self.assertEqual(len(field.validate_services(None, [{'category': first}, {'category': second}])), 2)
        with self.assertRaises(serializers.ValidationError):
            field.validate_services(None, [{'category': first}, {'category': first}])

    def test_a_request_to_oneself(self):
        field = next(c for c in vars(pro_serializers).values() if hasattr(c, 'validate_master'))
        for pk, good in ((self.pro.user_id, False), (self.pro.user_id - 1, True), (self.pro.user_id + 1, True)):
            context = SimpleNamespace(context={'request': SimpleNamespace(user=SimpleNamespace(pk=pk))})
            with self.subTest(pk=pk):
                if good:
                    self.assertEqual(field.validate_master(context, self.pro.pk), self.pro)
                else:
                    self.assertRaises(serializers.ValidationError, field.validate_master, context, self.pro.pk)

    def test_two_complaints_at_once(self):
        row = make_open_request()
        with patch.object(Report.objects, 'create', side_effect=IntegrityError):
            answer = self.api.post(f'/api/v1/services/feed/{row.pk}/report/', {'reason': Report.Reason.choices[0][0]}, format='json')
        self.assertEqual(answer.status_code, 400)

    def test_phone_of_the_profile_follows_the_account(self):
        for stored, confirmed, changed in (('1', '1', False), ('1', '2', True), ('2', '1', True)):
            profile = SimpleNamespace(phone=stored, save=MagicMock())
            with self.subTest(stored=stored, confirmed=confirmed), patch('services.workflow.contact_phone', return_value=confirmed):
                self.assertIs(workflow.sync_phone(profile), changed)
                self.assertEqual(profile.phone, confirmed)

    def test_saves_of_a_hidden_profile(self):
        self.assertEqual(views._save_state(0, False), {'saved': False, 'saves_count': 0})
