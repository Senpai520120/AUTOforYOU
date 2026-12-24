"""9.74: two clients cannot take one slot, and two slots of one master cannot overlap."""
from datetime import timedelta
from unittest import skipUnless

from django.core.cache import cache
from django.db import connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from services import booking
from services.models import Booking, BookingSlot, ProContactView, ServiceCategory
from services.workflow import TransitionError
from tests.factories import make_pro, make_user
from tests.races import overtaken


def _before_commit():
    """Called inside the first transaction, after its write: the moment the other request arrives."""


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
class BookingRaceTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        # It comes from a data migration, and the flush of another transactional test may have removed it.
        ServiceCategory.objects.get_or_create(slug='avtoelektryk', defaults={'name': 'Автоелектрик'})
        self.master = make_pro(make_user('master@test.com'))
        self.start = timezone.now() + timedelta(days=1)

    def race(self, first, second):
        def held_open():
            with transaction.atomic():
                first()
                _before_commit()

        with self.assertRaises(TransitionError):
            overtaken(f'{__name__}._before_commit', held_open, second)

    def test_two_clients_one_slot(self):
        slot = BookingSlot.objects.create(
            master=self.master, starts_at=self.start, ends_at=self.start + timedelta(hours=1))
        clients = [make_user(), make_user()]
        for client in clients:
            ProContactView.objects.create(user=client, profile=self.master)
        self.race(*[lambda client=client: booking.book(client, slot.pk) for client in clients])
        self.assertEqual(Booking.objects.count(), 1)

    def test_two_overlapping_slots(self):
        self.race(*[
            lambda shift=shift: booking.create_slot(self.master, self.start + timedelta(minutes=shift), 60)
            for shift in (0, 30)
        ])
        self.assertEqual(BookingSlot.objects.count(), 1)
