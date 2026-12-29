"""
    Task 9.12: the admin aggregate «Де продали?» counts sold ads by the seller's answer, without personal
    data.
"""

from datetime import datetime, timedelta

from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from tests.factories import make_local_listing, make_staff, make_user

from .models import LocalListing, SoldChannel, SoldWhereOption
from .reports import sold_where_counts

S = LocalListing.Status
URL = reverse('admin:local_listings_soldwhereoption_report')


def moment(day, hour=12, minute=0):
    return timezone.make_aware(datetime(2026, 5, day, hour, minute))


def sold(day, where=None, channel=SoldChannel.OFF_SITE, status=S.SOLD, hour=12, minute=0, **kw):
    return make_local_listing(
        make_user(), status=status, sold_at=moment(day, hour, minute), sold_where=where, sold_channel=channel, **kw)


class SoldWhereCountsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.first = SoldWhereOption.objects.create(code='t-first', title='Перший', sort_order=202)
        cls.second = SoldWhereOption.objects.create(code='t-second', title='Другий', sort_order=201)

    def _counts(self, start=10, end=20):
        rows = sold_where_counts(moment(start).date(), moment(end).date())
        return [(row['channel'], row['answer'], row['count']) for row in rows]

    def test_counts_by_channel_and_answer(self):
        sold(12, self.second)
        sold(13, self.first)
        sold(14, self.first)
        sold(15)
        sold(16, channel=SoldChannel.ON_SITE)
        self.assertEqual(self._counts(), [
            ('Поза сайтом', 'Без відповіді', 1),
            ('Поза сайтом', 'Другий', 1),
            ('Поза сайтом', 'Перший', 2),
            ('На сайті', 'Без відповіді', 1),
        ])

    def test_both_ends_of_the_period_count_in_local_time(self):
        sold(10, hour=0, minute=30)
        sold(20, hour=23, minute=30)
        sold(9, hour=23, minute=30)
        sold(21, hour=0, minute=30)
        self.assertEqual(self._counts(), [('Поза сайтом', 'Без відповіді', 2)])

    def test_sale_stays_counted_after_the_ad_is_deleted(self):
        sold(12, status=S.DELETED)
        self.assertEqual(self._counts(), [('Поза сайтом', 'Без відповіді', 1)])

    def test_unsold_ad_is_not_counted(self):
        make_local_listing(make_user())
        self.assertEqual(self._counts(), [])

    def test_one_query(self):
        sold(12, self.first)
        sold(13, self.second)
        with self.assertNumQueries(1):
            sold_where_counts(moment(10).date(), moment(20).date())


class SoldWhereReportPageTests(TestCase):
    def setUp(self):
        self.admin = make_staff(superuser=True)
        self.option = SoldWhereOption.objects.create(code='t-page', title='Варіант звіту', sort_order=200)

    def _get(self, **params):
        self.client.force_login(self.admin)
        return self.client.get(URL, params)

    def test_shows_the_counts_and_no_personal_data(self):
        listing = sold(12, self.option, contact_phone='+380671112233', vin='WVWZZZ1JZXW000001')
        response = self._get(start='2026-05-01', end='2026-05-31')
        self.assertEqual(response.context['total'], 1)
        self.assertContains(response, 'Варіант звіту')
        for secret in (listing.owner.email, listing.contact_phone, listing.vin):
            self.assertNotContains(response, secret)

    def test_default_period_is_the_last_30_days(self):
        make_local_listing(make_user(), status=S.SOLD, sold_at=timezone.now())
        make_local_listing(make_user(), status=S.SOLD, sold_at=timezone.now() - timedelta(days=31))
        self.assertEqual(self._get().context['total'], 1)

    def test_reversed_period_shows_the_error(self):
        self.assertContains(self._get(start='2026-05-31', end='2026-05-01'), 'Початок періоду пізніше за кінець.')

    def test_changelist_links_to_the_report(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('admin:local_listings_soldwhereoption_changelist'))
        self.assertContains(response, URL)

    def test_guest_is_sent_to_the_admin_login(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 302)

    def test_staff_without_the_permission_gets_403(self):
        self.client.force_login(make_staff())
        self.assertEqual(self.client.get(URL).status_code, 403)

    def test_staff_with_the_view_permission_sees_the_report(self):
        user = make_staff()
        user.user_permissions.add(Permission.objects.get(codename='view_soldwhereoption'))
        self.client.force_login(user)
        self.assertEqual(self.client.get(URL).status_code, 200)
