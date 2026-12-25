"""Lot scheduler (11.4): demo and uploaded files, no network."""
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings

from integrations.lot_collect import sync_source
from integrations.lot_sources import SourceUnavailable
from integrations.models import LotSource, LotSyncRun
from integrations.tasks import schedule_lot_sync
from listings.models import Listing
from tests.base import CleanCacheTestCase
from tests.factories import make_admin_role, make_listing, make_vehicle


def demo_source(**kw):
    defaults = {'code': 'demo', 'title': 'Демо', 'adapter': 'demo', 'enabled': True, 'daily_limit': 3,
                'seller': make_admin_role()}
    defaults.update(kw)
    return LotSource.objects.create(**defaults)


class CollectTests(CleanCacheTestCase):

    def test_daily_limit_holds_across_runs(self):
        source = demo_source()
        sync_source(source.pk, 'collect')
        sync_source(source.pk, 'collect')
        lots = Listing.objects.all()
        self.assertEqual(len(lots), 3)
        self.assertTrue(all(lot.is_demo and lot.lot_source_id == source.pk and lot.external_id for lot in lots))
        self.assertEqual([run.created for run in LotSyncRun.objects.order_by('pk')], [3, 0])

    def test_vin_already_in_catalogue_is_left_alone(self):
        source = demo_source(daily_limit=1)
        manual = make_listing(make_vehicle(vin='DEMAUT00000000001'), source.seller)
        sync_source(source.pk, 'collect')
        manual.refresh_from_db()
        self.assertIsNone(manual.lot_source_id)
        self.assertEqual(Listing.objects.get(lot_source=source).external_id, 'DEMO-2')

    def test_vehicle_without_a_listing_is_not_touched(self):
        source = demo_source(daily_limit=1)
        shipped = make_vehicle(vin='DEMAUT00000000001', make='Skoda')
        sync_source(source.pk, 'collect')
        shipped.refresh_from_db()
        self.assertEqual(shipped.make, 'Skoda')
        self.assertFalse(shipped.listings.exists())
        self.assertTrue(Listing.objects.get().owns_vehicle)

    def test_no_seller_creates_nothing_and_says_why(self):
        sync_source(demo_source(seller=None).pk, 'collect')
        self.assertFalse(Listing.objects.exists())
        self.assertIn('продавця', LotSyncRun.objects.get().message)

    def test_disabled_seller_creates_nothing(self):
        source = demo_source()
        type(source.seller).objects.filter(pk=source.seller_id).update(is_active=False)
        sync_source(source.pk, 'collect')
        self.assertFalse(Listing.objects.exists())

    def test_off_section_mode_or_source_does_nothing(self):
        source = demo_source()
        for override in ({'LOTS_ENABLED': False}, {'LOTS_MODE': 'off'}):
            with self.subTest(override), override_settings(**override):
                schedule_lot_sync('collect')
        LotSource.objects.update(enabled=False)
        schedule_lot_sync('collect')
        self.assertIsNone(sync_source(source.pk, 'collect'))
        self.assertFalse(Listing.objects.exists() or LotSyncRun.objects.exists())

    def test_broken_source_is_logged_alerted_once_and_does_not_stop_others(self):
        LotSource.objects.create(code='a-broken', title='CSV', adapter='csv', enabled=True,
                                 seller=make_admin_role())
        demo_source()
        with patch('integrations.lot_collect._send_failed_task_alert') as alert:
            schedule_lot_sync('collect')
        self.assertEqual(Listing.objects.count(), 3)
        self.assertEqual(alert.call_count, 1)
        self.assertGreaterEqual(LotSyncRun.objects.filter(source__code='a-broken', errors=1).count(), 1)

    def test_failure_propagates_for_the_task_journal(self):
        source = LotSource.objects.create(code='csv', title='CSV', adapter='csv', enabled=True,
                                          seller=make_admin_role())
        with patch('integrations.lot_collect._send_failed_task_alert'), self.assertRaises(SourceUnavailable):
            sync_source(source.pk, 'collect')


HEADER = 'external_id,vin,make,model,year,fuel_type,engine_cc,mileage_km,price,state'


def csv_row(n, price=900, state=''):
    return f'A{n},1HGBH41JXMN10918{n},Honda,Civic,2021,petrol,2000,100,{price},{state}'


class CheckTests(CleanCacheTestCase):

    def setUp(self):
        super().setUp()
        self.source = LotSource.objects.create(
            code='csv', title='CSV', adapter='csv', enabled=True, seller=make_admin_role(),
            csv_data=self._file(csv_row(1), csv_row(2), csv_row(3)),
        )
        sync_source(self.source.pk, 'collect')

    def _file(self, *rows):
        return '\n'.join((HEADER, *rows))

    def _check(self, data):
        LotSource.objects.filter(pk=self.source.pk).update(csv_data=data)
        with patch('integrations.lot_collect._send_failed_task_alert') as alert:
            try:
                run = sync_source(self.source.pk, 'check')
            except SourceUnavailable:
                run = None
        return run, alert

    def _states(self):
        return dict(Listing.objects.values_list('external_id', 'availability'))

    def test_missing_and_sold_lots_change_and_price_follows(self):
        run, _ = self._check(self._file(csv_row(1, price=800), csv_row(2, state='sold')))
        self.assertEqual(self._states(), {'A1': 'active', 'A2': 'sold', 'A3': 'removed'})
        self.assertEqual((run.sold, run.removed), (1, 1))
        self.assertEqual(Listing.objects.get(external_id='A1').price, 800)

    def test_empty_broken_or_foreign_answer_changes_nothing_and_alerts(self):
        for data in ('', HEADER, 'a,b\n1,2', self._file(csv_row(7))):
            with self.subTest(data=data):
                cache.clear()
                run, alert = self._check(data)
                self.assertIsNone(run)
                self.assertEqual(set(self._states().values()), {'active'})
                alert.assert_called_once()

    def test_file_without_most_of_the_lots_removes_nothing(self):
        run, alert = self._check(self._file(csv_row(1)))
        self.assertIsNone(run)
        self.assertEqual(set(self._states().values()), {'active'})
        self.assertIn('зникло 2 з 3', alert.call_args.args[0])

    def test_lots_marked_sold_are_not_taken_for_a_broken_file(self):
        self._check(self._file(*(csv_row(n, state='sold') for n in (1, 2, 3))))
        self.assertEqual(set(self._states().values()), {'sold'})

    def test_alert_that_reached_nobody_is_sent_again(self):
        with patch('integrations.lot_collect._send_failed_task_alert', side_effect=[False, True]) as alert:
            LotSource.objects.filter(pk=self.source.pk).update(csv_data='')
            for _ in range(3):
                with self.assertRaises(SourceUnavailable):
                    sync_source(self.source.pk, 'check')
        self.assertEqual(alert.call_count, 2)

    def test_cut_file_removes_nothing(self):
        run, _ = self._check(self._file(csv_row(1), 'A2,1HG'))
        self.assertEqual(set(self._states().values()), {'active'})
        self.assertIn('неповний', run.message)


class BeatScheduleTests(TestCase):

    def test_scheduled_names_are_registered_tasks(self):
        from django.conf import settings

        from core.celery import app
        app.loader.import_default_modules()
        for name in ('collect-lots-daily', 'check-lots-daily'):
            self.assertIn(settings.CELERY_BEAT_SCHEDULE[name]['task'], app.tasks)
