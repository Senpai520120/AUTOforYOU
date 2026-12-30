"""9.22: ads of a verified dealer kept in step with a CSV file at the dealer's address. DNS and HTTP are replaced."""
import csv
import io
import json
import logging
from datetime import timedelta
from unittest import mock, skipUnless

import httpx
from celery.exceptions import SoftTimeLimitExceeded
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from audit.models import AuditLog
from core.safe_download import make_client
from local_listings import dealer_feed
from local_listings.models import (
    DealerFeed,
    DealerFeedItem,
    DealerFeedRun,
    DealerFeedRunStatus,
    LocalListing,
    LocalListingImage,
    StatusTrigger,
)
from local_listings.status import change_status, change_status_bulk
from local_listings.submission import submit_ready_drafts
from local_listings.tasks import run_dealer_feed, start_due_dealer_feeds
from notifications.models import Notification
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    catalog_ids,
    make_admin_role,
    make_dealer,
    make_local_listing,
    make_moderator,
    make_photo,
    make_region_city,
    make_user,
)
from tests.races import overtaken
from tests.test_uploads import use_temp_media
from users.export import build_user_export
from users.services import anonymize_user

FEED_URL = '/api/v1/local/my-feed/'
RUN_URL = '/api/v1/local/my-feed/run/'
ADDRESS = 'https://files.dealer.test/s3cret/cars.csv?token=t0psecret'
CONFIRMED = {'owns_file': True, 'agreed_to_rules': True, 'legal_confirmed': True}
S = LocalListing.Status
Run = DealerFeedRunStatus


def car(external_id, **kw):
    row = {
        'external_id': external_id, 'make': 'Toyota', 'model': 'Camry', 'year': '2019', 'mileage_km': '85000',
        'fuel_type': 'petrol', 'transmission': 'auto', 'body_type': 'sedan', 'drive_type': 'front', 'color': 'black',
        'customs_cleared': 'так', 'accident': 'ні', 'price': '15500', 'currency': 'USD',
        'region': 'Тестова область', 'city': 'Тестове місто', 'description': 'Гарний стан',
    }
    row.update(kw)
    return row


def table(*rows) -> bytes:
    header = list(dict.fromkeys(name for row in rows for name in row))
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=';')
    writer.writerow(header)
    writer.writerows([row.get(name, '') for name in header] for row in rows)
    return buffer.getvalue().encode()


class Server:
    """The dealer's site: what it answers now and what it was asked."""

    def __init__(self):
        self.body, self.status, self.headers, self.requests = b'', 200, {}, []
        self.error = None

    def client(self):
        client = make_client()
        client._transport = httpx.MockTransport(self.handle)
        return client

    def handle(self, request):
        self.requests.append(request)
        if self.error:
            raise self.error
        etag = self.headers.get('etag')
        if etag and request.headers.get('if-none-match') == etag:
            return httpx.Response(304)
        return httpx.Response(self.status, headers=self.headers, content=self.body)


def give_photo(listing):
    LocalListingImage.objects.create(listing=listing, image=make_photo(listing.pk), is_primary=True)


class _Base(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        make_region_city()
        catalog_ids()
        cls.dealer = make_dealer()

    def setUp(self):
        super().setUp()
        use_temp_media(self)
        self.client = auth_client(self.dealer)
        self.server = Server()
        self.resolve = self.patched('core.safe_download._resolve', return_value=['93.184.216.34'])
        self.patched('local_listings.dealer_feed.make_client', side_effect=self.server.client)

    def patched(self, target, **kw):
        patcher = mock.patch(target, **kw)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def add_feed(self, submit_new=False, user=None):
        return dealer_feed.save_feed(user or self.dealer, ADDRESS, submit_new)

    def run_feed(self, *rows, body=None, trigger='daily') -> DealerFeedRun:
        if rows or body is not None:
            self.server.body = table(*rows) if rows else body
        return dealer_feed.run_feed(self.dealer.dealer_feed.pk, trigger)

    def ad(self, external_id):
        return LocalListing.objects.get(external_id=external_id, owner=self.dealer)

    def publish(self, *external_ids):
        now = timezone.now()
        for external_id in external_ids:
            LocalListing.objects.filter(external_id=external_id).update(
                status=S.ACTIVE, moderated_at=now, expires_at=now + timedelta(days=30))

    def notices(self):
        return list(Notification.objects.filter(user=self.dealer, type='dealer_feed').order_by('pk')
                    .values_list('title', flat=True))


class CabinetTests(_Base):
    def put(self, client=None, **kw):
        return (client or self.client).put(FEED_URL, {'url': ADDRESS, **CONFIRMED, **kw}, format='json')

    def test_anonymous_gets_401(self):
        client = APIClient()
        self.assertEqual(client.get(FEED_URL).status_code, 401)
        self.assertEqual(self.put(client).status_code, 401)
        self.assertEqual(client.delete(FEED_URL).status_code, 401)
        self.assertEqual(client.post(RUN_URL).status_code, 401)

    def test_a_user_who_is_not_a_verified_dealer_gets_403(self):
        client = auth_client(make_user(role='dealer'))
        self.assertEqual(client.get(FEED_URL).status_code, 403)
        self.assertEqual(self.put(client).status_code, 403)
        self.assertEqual(client.post(RUN_URL).status_code, 403)
        self.assertFalse(DealerFeed.objects.exists())

    @override_settings(DEALER_FEED_ENABLED=False)
    def test_switched_off_module_answers_404(self):
        self.assertEqual(self.client.get(FEED_URL).status_code, 404)
        self.assertEqual(self.put().status_code, 404)
        self.assertEqual(self.client.post(RUN_URL).status_code, 404)

    def test_seeding_mode_closes_changes_but_not_the_removal(self):
        self.add_feed()
        with override_settings(C2C_PUBLIC_POSTING_ENABLED=False):
            self.assertEqual(self.put().status_code, 403)
            self.assertEqual(self.client.delete(FEED_URL).status_code, 204)

    def test_saved_feed_is_shown_to_its_owner_only(self):
        response = self.put(submit_new=True)
        self.assertEqual(response.status_code, 200)
        feed = response.json()['feed']
        self.assertEqual((feed['url'], feed['submit_new'], feed['running']), (ADDRESS, True, False))
        self.assertIsNotNone(feed['confirmed_at'])
        other = auth_client(make_dealer()).get(FEED_URL)
        self.assertEqual(other.json(), {'feed': None, 'runs': []})

    def test_every_confirmation_is_needed(self):
        for name in CONFIRMED:
            with self.subTest(name=name):
                response = self.put(**{name: False})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(list(response.json()), [name])
        self.assertFalse(DealerFeed.objects.exists())

    def test_addresses_that_are_refused(self):
        for url, text in (
            ('http://files.dealer.test/cars.csv', dealer_feed.ADDRESS_FORMAT),
            ('file:///etc/passwd', dealer_feed.ADDRESS_FORMAT),
            ('cars.csv', dealer_feed.ADDRESS_FORMAT),
            ('https://ex]ample.com/cars.csv', dealer_feed.ADDRESS_FORMAT),
            ('https://user:pass@files.dealer.test/cars.csv', dealer_feed.ADDRESS_LOGIN),
            ('https://files.dealer.test:8443/cars.csv', dealer_feed.ADDRESS_PORT),
        ):
            with self.subTest(url=url):
                response = self.put(url=url)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {'url': [text]})
        self.assertFalse(DealerFeed.objects.exists())

    def test_new_address_clears_the_pause_and_the_memory_of_the_file(self):
        feed = self.add_feed()
        DealerFeed.objects.filter(pk=feed.pk).update(paused=True, failures=3, etag='"1"', content_hash='a')
        self.assertEqual(self.put(url='https://files.dealer.test/new.csv').status_code, 200)
        feed.refresh_from_db()
        self.assertEqual((feed.paused, feed.failures, feed.etag, feed.content_hash), (False, 0, '', ''))
        self.assertEqual(DealerFeed.objects.count(), 1)

    def test_removed_feed_leaves_its_ads(self):
        self.add_feed()
        self.run_feed(car('1'))
        self.assertEqual(self.client.delete(FEED_URL).status_code, 204)
        self.assertFalse(DealerFeed.objects.exists())
        self.assertEqual(self.ad('1').status, S.DRAFT)
        self.assertEqual(self.client.delete(FEED_URL).status_code, 404)

    def test_feed_switched_off_by_an_administrator_cannot_be_removed_and_added_again(self):
        dealer_feed.switch_feed(self.add_feed(), True, make_admin_role())
        response = self.client.delete(FEED_URL)
        self.assertEqual(response.status_code, 409)
        self.assertIn('вимкнув адміністратор', response.json()['detail'])
        self.assertEqual(self.put().status_code, 200)
        self.assertTrue(DealerFeed.objects.get().switched_off)

    def test_run_now(self):
        self.add_feed()
        self.server.body = table(car('1'))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(RUN_URL).status_code, 202)
        run = self.client.get(FEED_URL).json()['runs'][0]
        self.assertEqual((run['trigger'], run['status'], run['created']), ('manual', 'done', 1))

    def test_run_now_refusals(self):
        def refusal():
            response = self.client.post(RUN_URL)
            self.assertEqual(response.status_code, 400)
            return response.json()['detail']

        self.assertEqual(refusal(), 'Спочатку додайте адресу файлу.')
        feed = self.add_feed()
        DealerFeed.objects.filter(pk=feed.pk).update(running_since=timezone.now())
        self.assertEqual(refusal(), 'Оновлення вже триває.')
        DealerFeed.objects.filter(pk=feed.pk).update(switched_off=True)
        self.assertIn('вимкнув адміністратор', refusal())

    def test_run_now_has_its_own_rate(self):
        self.add_feed()
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'listing_feed_run': '1/hour'}):
            self.assertEqual(self.client.post(RUN_URL).status_code, 202)
            self.assertEqual(self.client.post(RUN_URL).status_code, 429)


class SecretAddressTests(_Base):
    def test_address_is_in_no_log_audit_run_or_notice(self):
        with self.assertLogs(level='DEBUG') as logs:
            logging.getLogger(__name__).debug('assertLogs needs at least one record')
            self.client.put(FEED_URL, {'url': ADDRESS, **CONFIRMED}, format='json')
            self.server.status = 500
            for _ in range(3):
                self.run_feed(body=b'internal secret answer')
            self.server.error = httpx.ConnectError(f'cannot connect to {ADDRESS}')
            self.run_feed(trigger='manual')
            self.client.delete(FEED_URL)
        audit = list(AuditLog.objects.filter(action='dealer.feed_change').order_by('pk').values_list('before', 'after'))
        self.assertEqual(audit[0][1]['address'], 'https://files.dealer.test/…')
        self.assertEqual(len(audit), 2)
        texts = [str(audit), str(logs.output), str(list(Notification.objects.values_list('title', 'text')))]
        for text in texts:
            self.assertNotIn('s3cret', text)
            self.assertNotIn('t0psecret', text)

    def test_errors_of_the_run_repeat_neither_the_address_nor_the_answer(self):
        self.add_feed()
        self.server.status = 500
        self.assertEqual(self.run_feed(body=b'top secret').error, 'Сервер з файлом відповів кодом 500.')
        self.server.status = 200
        run = self.run_feed(body=b'<html>root:x:0:0</html>')
        self.assertEqual(run.status, Run.REFUSED)
        self.assertNotIn('root', run.error)
        self.server.error = httpx.ConnectError(f'cannot connect to {ADDRESS}')
        self.assertEqual(self.run_feed().error, dealer_feed.UNREACHABLE)

    def test_internal_host_is_not_asked_and_looks_like_a_dead_one(self):
        self.add_feed()
        self.resolve.return_value = ['10.0.0.5']
        internal = self.run_feed(car('1')).error
        self.resolve.side_effect = OSError('no such host')
        self.assertEqual(self.run_feed().error, internal)
        self.assertEqual(self.server.requests, [])

    def test_redirect_to_another_port_or_scheme_is_refused(self):
        self.add_feed()
        self.server.status = 302
        for location in ('http://files.dealer.test/cars.csv', 'https://files.dealer.test:8443/cars.csv'):
            with self.subTest(location=location):
                self.server.requests.clear()
                self.server.headers = {'location': location}
                self.assertEqual(self.run_feed().status, Run.FAILED)
                self.assertEqual(len(self.server.requests), 1)

    @override_settings(DEALER_FEED_MAX_SIZE_MB=0)
    def test_file_over_the_size_limit_is_refused(self):
        self.add_feed()
        self.assertEqual(self.run_feed(car('1')).error, 'Файл завеликий: не більше 0 МБ.')
        self.assertFalse(LocalListing.objects.exists())

    @override_settings(DEALER_FEED_MAX_ROWS=1)
    def test_file_over_the_row_limit_is_refused(self):
        self.add_feed()
        run = self.run_feed(car('1'), car('2'))
        self.assertEqual((run.status, run.error), (Run.REFUSED, 'Забагато рядків: не більше 1 за один раз.'))


class NewRowsTests(_Base):
    def test_new_rows_become_drafts(self):
        self.add_feed()
        run = self.run_feed(car('1'), car('2', year='1800'))
        self.assertEqual((run.status, run.total, run.created, run.problems), (Run.DONE, 2, 1, 1))
        ad = self.ad('1')
        self.assertEqual((ad.status, ad.seller_type, ad.legal_confirmed, ad.agreed_to_rules),
                         (S.DRAFT, 'dealer', True, True))
        problem = run.row_errors[0]
        self.assertEqual((problem['row'], problem['status'], problem['errors'][0]['column']), (3, 'error', 'year'))

    def test_rows_without_a_number_or_with_a_repeated_one_are_refused(self):
        self.add_feed()
        run = self.run_feed(car('1'), car('1', year='2020'), car('', year='2021'))
        self.assertEqual(run.created, 1)
        self.assertEqual([p['errors'][0]['message'] for p in run.row_errors],
                         [dealer_feed.REPEATED_ID, dealer_feed.NO_ID])

    def test_file_without_the_number_column_is_refused(self):
        self.add_feed()
        row = car('1')
        del row['external_id']
        run = self.run_feed(row)
        self.assertEqual((run.status, run.error), (Run.REFUSED, dealer_feed.NO_ID_COLUMN))
        self.assertFalse(LocalListing.objects.exists())

    def test_ad_made_by_hand_is_never_touched(self):
        own = make_local_listing(self.dealer, external_id='1', price='999')
        self.add_feed()
        run = self.run_feed(car('1'))
        self.assertEqual((run.created, run.row_errors[0]['status']), (0, 'duplicate'))
        self.run_feed(car('2'))  # the row «1» is gone
        own.refresh_from_db()
        self.assertEqual((own.status, own.price), (S.ACTIVE, 999))

    @override_settings(LOCAL_LISTING_MAX_ACTIVE=1)
    def test_limit_of_the_dealer_holds_and_the_row_is_tried_again(self):
        blocking = make_local_listing(self.dealer)
        self.add_feed()
        run = self.run_feed(car('1'))
        self.assertEqual((run.created, run.problems), (0, 1))
        LocalListing.objects.filter(pk=blocking.pk).update(status=S.SOLD)
        self.assertEqual(self.run_feed().created, 1)

    @override_settings(ANTISPAM_MODE='hard')
    def test_contacts_in_the_text_are_refused(self):
        self.add_feed()
        run = self.run_feed(car('1', description='Дзвоніть 0671234567'))
        self.assertEqual((run.created, run.row_errors[0]['errors'][0]['column']), (0, 'description'))


class SubmissionTests(_Base):
    def test_draft_waits_for_photos_and_is_submitted_by_the_next_run(self):
        self.add_feed(submit_new=True)
        run = self.run_feed(car('1'))
        self.assertEqual((run.submitted, run.waiting_photos, self.ad('1').status), (0, 1, S.DRAFT))
        give_photo(self.ad('1'))
        run = self.run_feed()
        self.assertEqual((run.status, run.submitted, run.waiting_photos), (Run.DONE, 1, 0))
        self.assertEqual(self.ad('1').status, S.PENDING)
        self.assertEqual(self.run_feed().status, Run.UNCHANGED)

    def test_drafts_stay_when_the_dealer_has_chosen_drafts(self):
        self.add_feed()
        self.run_feed(car('1'))
        give_photo(self.ad('1'))
        self.assertEqual(self.run_feed(car('1', price='15000')).submitted, 0)
        self.assertEqual(self.ad('1').status, S.DRAFT)

    def test_choice_changed_while_the_run_goes_on_is_respected(self):
        self.add_feed(submit_new=True)
        self.run_feed(car('1'))
        give_photo(self.ad('1'))
        answer = self.server.handle

        def change_choice(request):
            self.add_feed(submit_new=False)
            return answer(request)

        with mock.patch.object(self.server, 'handle', side_effect=change_choice):
            run = self.run_feed()
        self.assertEqual((run.status, run.submitted), (Run.DONE, 0))
        self.assertEqual(self.ad('1').status, S.DRAFT)
        self.add_feed(submit_new=True)
        with mock.patch.object(self.server, 'handle', side_effect=change_choice):
            self.run_feed()
        self.assertEqual(DealerFeed.objects.get().content_hash, '')  # the new choice needs the file read again

    def test_submission_rate_stops_the_rest_but_not_the_changes(self):
        self.add_feed(submit_new=True)
        rows = [car(str(n)) for n in range(1, 4)]
        self.run_feed(*rows)
        for ad in LocalListing.objects.all():
            give_photo(ad)
        with mock.patch('local_listings.throttles.ListingCreateThrottle.get_rate', return_value='1/hour'):
            run = self.run_feed(rows[0], rows[1], car('3', price='14000'))
        self.assertEqual((run.submitted, run.problems, run.updated), (1, 1, 1))
        self.assertEqual(LocalListing.objects.filter(status=S.PENDING).count(), 1)


class ChangedRowsTests(_Base):
    def setUp(self):
        super().setUp()
        self.add_feed()
        self.run_feed(car('1'), car('2'))
        self.publish('1', '2')

    def test_changed_text_goes_to_moderation_and_a_mileage_does_not(self):
        run = self.run_feed(car('1', description='Новий опис'), car('2', mileage_km='90000'))
        self.assertEqual(run.updated, 2)
        first, second = self.ad('1'), self.ad('2')
        self.assertEqual((first.status, first.description), (S.PENDING, 'Новий опис'))
        self.assertEqual((second.status, second.mileage_km), (S.ACTIVE, 90000))

    def test_only_fields_changed_in_the_file_overwrite_the_dealers_own(self):
        LocalListing.objects.filter(external_id='1').update(mileage_km=111, description='Своє')
        self.run_feed(car('1', description='З файлу'), car('2'))
        ad = self.ad('1')
        self.assertEqual((ad.description, ad.mileage_km), ('З файлу', 111))

    def test_price_and_currency_change_together(self):
        LocalListing.objects.filter(external_id='1').update(currency='UAH')
        self.run_feed(car('1', price='14000'), car('2'))
        ad = self.ad('1')
        self.assertEqual((ad.price, ad.currency), (14000, 'USD'))

    def test_emptied_cell_clears_the_field_and_a_dropped_column_does_not(self):
        self.run_feed(car('1', description=''), car('2'))
        self.assertEqual(self.ad('1').description, '')
        rows = [car('1'), car('2')]
        for row in rows:
            del row['description']
        self.assertEqual(self.run_feed(*rows).updated, 0)
        self.assertEqual(self.ad('2').description, 'Гарний стан')

    def test_wrong_row_changes_nothing_and_does_not_hide_the_ad(self):
        run = self.run_feed(car('1', fuel_type='дрова', mileage_km='1'), car('2', color=''))
        self.assertEqual((run.updated, run.hidden, run.problems), (0, 0, 2))
        ad = self.ad('1')
        self.assertEqual((ad.status, ad.mileage_km), (S.ACTIVE, 85000))
        self.assertEqual(run.row_errors[1]['errors'], [{'column': 'color', 'message': dealer_feed.EMPTY_REQUIRED}])

    def test_impossible_year_is_refused(self):
        run = self.run_feed(car('1', year='1800'))
        self.assertEqual((run.updated, run.problems), (0, 1))
        self.assertEqual(run.row_errors[0]['errors'][0]['column'], 'year')
        self.assertEqual(self.ad('1').year, 2019)

    def test_ad_hidden_by_the_dealer_is_not_brought_back(self):
        LocalListing.objects.filter(external_id='1').update(status=S.HIDDEN)
        run = self.run_feed(car('1', price='14000'), car('2'))
        self.assertEqual(run.row_errors[0]['errors'][0]['message'], dealer_feed.HIDDEN_BY_OWNER)
        self.assertEqual((self.ad('1').status, self.ad('1').price), (S.HIDDEN, 15500))
        self.publish('1')  # shown again: the held change arrives though the file is the same
        self.assertEqual(self.run_feed().updated, 1)
        self.assertEqual(self.ad('1').price, 14000)

    def test_sold_deleted_and_blocked_ads_are_left_alone(self):
        for status in (S.SOLD, S.DELETED, S.BLOCKED):
            with self.subTest(status=status):
                LocalListing.objects.filter(external_id='1').update(status=status)
                run = self.run_feed(car('1', price=str(14000 + len(status))), car('2'))
                self.assertEqual((run.created, run.updated), (0, 0))
                self.assertEqual((self.ad('1').status, self.ad('1').price), (status, 15500))

    def test_same_file_is_not_read_twice(self):
        self.assertEqual(self.run_feed().status, Run.UNCHANGED)
        self.server.headers = {'etag': '"v1"'}
        self.assertEqual(self.run_feed().status, Run.UNCHANGED)  # by the hash, the tag is remembered
        self.assertEqual(self.run_feed().status, Run.UNCHANGED)
        self.assertEqual(self.server.requests[-1].headers['if-none-match'], '"v1"')

    def test_dealer_without_the_status_is_stopped_in_the_middle(self):
        real = dealer_feed.save_own_edit

        def edit_and_lose_the_status(*args):
            real(*args)
            type(self.dealer).objects.filter(pk=self.dealer.pk).update(is_verified_dealer=False)

        with mock.patch.object(dealer_feed, 'save_own_edit', side_effect=edit_and_lose_the_status):
            run = self.run_feed(car('1', price='14000'), car('2', price='14000'))
        self.assertEqual((run.status, run.error), (Run.FAILED, dealer_feed.STOPPED))
        self.assertEqual((self.ad('1').price, self.ad('2').price), (14000, 15500))


class GoneRowsTests(_Base):
    def setUp(self):
        super().setUp()
        self.add_feed()
        self.rows = [car(str(n)) for n in range(1, 5)]
        self.run_feed(*self.rows)
        self.publish('1', '2', '3', '4')

    def statuses(self):
        return [self.ad(str(n)).status for n in range(1, 5)]

    def test_gone_ads_are_hidden_and_come_back_with_their_rows(self):
        run = self.run_feed(*self.rows[2:])  # exactly half
        self.assertEqual((run.status, run.hidden), (Run.DONE, 2))
        self.assertEqual(self.statuses(), [S.HIDDEN, S.HIDDEN, S.ACTIVE, S.ACTIVE])
        self.assertEqual(self.run_feed(*self.rows).updated, 2)
        self.assertEqual(self.statuses(), [S.ACTIVE] * 4)

    def test_draft_gone_from_the_file_is_not_sent_with_the_ready_ones(self):
        LocalListing.objects.filter(external_id='1').update(status=S.DRAFT)
        give_photo(self.ad('1'))
        own = make_local_listing(self.dealer, status=S.DRAFT, agreed_to_rules=True, legal_confirmed=True)
        give_photo(own)
        self.run_feed(*self.rows[1:])
        self.assertEqual([row['listing_id'] for row in submit_ready_drafts(self.dealer)['rows']], [own.pk])
        self.run_feed(*self.rows)
        self.assertEqual([row['listing_id'] for row in submit_ready_drafts(self.dealer)['rows']][:1],
                         [self.ad('1').pk])

    def test_ad_hidden_by_the_dealer_does_not_come_back_with_its_row(self):
        LocalListing.objects.filter(external_id='1').update(status=S.HIDDEN)
        self.run_feed(*self.rows[1:])
        self.run_feed(*self.rows)
        self.assertEqual(self.ad('1').status, S.HIDDEN)

    def test_ad_moved_by_a_moderator_after_the_feed_hid_it_does_not_come_back(self):
        self.run_feed(*self.rows[2:])
        moderator = make_moderator()
        change_status(self.ad('1'), S.BLOCKED, StatusTrigger.BLOCK, actor=moderator)
        change_status(self.ad('1'), S.HIDDEN, StatusTrigger.UNBLOCK, actor=moderator)
        second = LocalListing.objects.filter(pk=self.ad('2').pk)
        change_status_bulk(second, S.BLOCKED, StatusTrigger.BLOCK, actor=moderator)
        change_status_bulk(second, S.HIDDEN, StatusTrigger.UNBLOCK, actor=moderator)
        self.run_feed(*self.rows)
        self.assertEqual(self.statuses(), [S.HIDDEN, S.HIDDEN, S.ACTIVE, S.ACTIVE])

    def test_ad_blocked_while_its_row_left_is_hidden_after_the_unblock(self):
        LocalListing.objects.filter(external_id='1').update(status=S.BLOCKED)
        self.run_feed(*self.rows[1:])
        self.assertEqual(self.ad('1').status, S.BLOCKED)
        LocalListing.objects.filter(external_id='1').update(status=S.ACTIVE)
        self.assertEqual(self.run_feed().hidden, 1)  # the file is the same
        self.assertEqual(self.ad('1').status, S.HIDDEN)

    def test_ad_shown_again_by_hand_is_not_hidden_twice(self):
        self.run_feed(*self.rows[1:])
        self.publish('1')
        self.run_feed(*self.rows[1:3], car('4', price='1000'))
        self.assertEqual(self.ad('1').status, S.ACTIVE)

    def test_file_that_lost_more_than_half_is_not_applied(self):
        run = self.run_feed(car('4', price='1000'))
        self.assertEqual(run.status, Run.REFUSED)
        self.assertIn('(3 з 4)', run.error)
        self.assertEqual(self.statuses(), [S.ACTIVE] * 4)
        self.assertEqual(self.ad('4').price, 15500)
        self.assertEqual(self.notices(), ['Файл з оголошеннями не застосовано'])

    def test_empty_and_broken_files_hide_nothing_and_are_told_once(self):
        for body in (b'', b'<html></html>'):
            self.assertEqual(self.run_feed(body=body).status, Run.REFUSED)
        self.assertEqual(self.statuses(), [S.ACTIVE] * 4)
        self.assertEqual(len(self.notices()), 1)

    def test_hidden_ads_give_their_places_to_new_ones(self):
        with override_settings(LOCAL_LISTING_MAX_ACTIVE=4):
            run = self.run_feed(*self.rows[1:], car('5'))
        self.assertEqual((run.hidden, run.created), (1, 1))


class FailureTests(_Base):
    def setUp(self):
        super().setUp()
        self.feed = self.add_feed()

    def test_feed_is_paused_after_three_failures_with_one_notice(self):
        self.server.status = 500
        for _ in range(3):
            self.run_feed()
        self.feed.refresh_from_db()
        self.assertEqual((self.feed.paused, self.feed.failures), (True, 3))
        self.assertIsNone(self.run_feed())  # the daily run of a paused feed
        self.run_feed(trigger='manual')
        self.assertEqual(self.notices(), ['Оновлення з вашого файлу призупинено'])

    def test_successful_manual_run_resumes_the_feed(self):
        DealerFeed.objects.filter(pk=self.feed.pk).update(paused=True, failures=3)
        self.assertEqual(self.run_feed(car('1'), trigger='manual').status, Run.DONE)
        self.feed.refresh_from_db()
        self.assertEqual((self.feed.paused, self.feed.failures, self.feed.running_since), (False, 0, None))

    def test_unexpected_error_frees_the_feed_and_is_raised(self):
        with mock.patch.object(dealer_feed, 'import_row', side_effect=RuntimeError('bug')):
            with self.assertRaisesMessage(RuntimeError, 'bug'):
                self.run_feed(car('1'))
        self.feed.refresh_from_db()
        self.assertIsNone(self.feed.running_since)
        self.assertEqual(self.feed.runs.get().error, dealer_feed.INTERNAL)

    def test_time_limit_in_the_middle_does_not_mark_the_file_as_applied(self):
        with mock.patch.object(dealer_feed, 'import_row', side_effect=SoftTimeLimitExceeded):
            self.assertEqual(self.run_feed(car('1')).error, dealer_feed.TOOK_TOO_LONG)
        self.assertEqual(self.run_feed().created, 1)

    def test_file_put_back_after_an_interrupted_update_is_applied_again(self):
        self.run_feed(car('1'), car('2'))
        real = dealer_feed.save_own_edit
        with mock.patch.object(dealer_feed, 'save_own_edit', side_effect=[mock.DEFAULT, SoftTimeLimitExceeded],
                               wraps=real):
            self.run_feed(car('1', price='14000'), car('2', price='14000'))
        self.assertEqual(self.ad('1').price, 14000)
        run = self.run_feed(car('1'), car('2'))
        self.assertEqual((run.status, run.updated), (Run.DONE, 1))
        self.assertEqual(self.ad('1').price, 15500)

    def test_failure_of_the_previous_address_is_not_counted_against_the_new_one(self):
        def change_address(*args, **kwargs):
            dealer_feed.save_feed(self.dealer, 'https://files.dealer.test/new.csv', False)
            return httpx.Response(500)

        with mock.patch.object(self.server, 'handle', side_effect=change_address):
            self.assertEqual(self.run_feed().status, Run.FAILED)
        self.feed.refresh_from_db()
        self.assertEqual((self.feed.failures, self.feed.running_since), (0, None))

    def test_run_of_a_killed_process_is_taken_over(self):
        old = timezone.now() - timedelta(hours=1)
        DealerFeed.objects.filter(pk=self.feed.pk).update(running_since=old)
        dead = DealerFeedRun.objects.create(feed=self.feed, trigger='daily', started_at=old)
        self.assertEqual(self.run_feed(car('1')).status, Run.DONE)
        dead.refresh_from_db()
        self.assertEqual(dead.status, Run.FAILED)

    def test_feed_that_is_running_is_not_started_again(self):
        DealerFeed.objects.filter(pk=self.feed.pk).update(running_since=timezone.now())
        self.assertIsNone(self.run_feed(car('1'), trigger='manual'))
        self.assertEqual(self.server.requests, [])

    def test_only_the_last_runs_are_kept(self):
        with mock.patch.object(dealer_feed, 'RUNS_KEPT', 2):
            for _ in range(4):
                self.run_feed(car('1'))
        self.assertEqual(self.feed.runs.count(), 2)

    def test_feed_removed_while_it_runs(self):
        def remove(*args, **kwargs):
            DealerFeed.objects.filter(pk=self.feed.pk).delete()
            return httpx.Response(200, content=table(car('1')))

        with mock.patch.object(self.server, 'handle', side_effect=remove):
            with self.assertRaises(DealerFeedRun.DoesNotExist):
                self.run_feed()
        self.assertFalse(LocalListing.objects.exists())


class ScheduleTests(_Base):
    def setUp(self):
        super().setUp()
        self.feed = self.add_feed()
        self.server.body = table(car('1'))

    def runs(self):
        with self.captureOnCommitCallbacks(execute=True):
            start_due_dealer_feeds.delay()
        return self.feed.runs.count()

    def test_a_feed_runs_once_a_day(self):
        self.assertEqual(self.runs(), 1)
        self.assertEqual(self.runs(), 1)
        self.feed.refresh_from_db()
        self.assertGreater(self.feed.next_run_at, timezone.now() + timedelta(hours=23))
        DealerFeed.objects.update(next_run_at=timezone.now())
        self.assertEqual(self.runs(), 2)

    def test_who_is_not_served(self):
        now = timezone.now()
        for field, value, back in (
            ('is_verified_dealer', False, True), ('is_banned', True, False), ('deletion_scheduled_at', now, None),
        ):
            with self.subTest(field=field):
                users = type(self.dealer).objects.filter(pk=self.dealer.pk)
                users.update(**{field: value})
                self.assertEqual(self.runs(), 0)
                self.assertIsNone(dealer_feed.run_feed(self.feed.pk, 'manual'))
                users.update(**{field: back})
        for field in ('paused', 'switched_off'):
            with self.subTest(field=field):
                DealerFeed.objects.update(**{field: True})
                self.assertEqual(self.runs(), 0)
                DealerFeed.objects.update(**{field: False})
        for flag in ('DEALER_FEED_ENABLED', 'C2C_ENABLED', 'C2C_PUBLIC_POSTING_ENABLED'):
            with self.subTest(flag=flag), override_settings(**{flag: False}):
                self.assertEqual(self.runs(), 0)
                run_dealer_feed.delay(self.feed.pk)
                self.assertEqual(self.feed.runs.count(), 0)
        self.assertEqual(self.runs(), 1)

    def test_one_tick_takes_a_limited_number_of_feeds(self):
        self.add_feed(user=make_dealer())
        with mock.patch.object(dealer_feed, 'FEEDS_PER_TICK', 1):
            self.assertEqual(dealer_feed.due_feeds(), [self.feed.pk])
            self.assertEqual(len(dealer_feed.due_feeds()), 1)
            self.assertEqual(dealer_feed.due_feeds(), [])


class AccountTests(_Base):
    def test_export_contains_the_feed_and_its_runs(self):
        self.add_feed()
        self.run_feed(car('1'))
        data = json.loads(json.dumps(build_user_export(self.dealer), default=str))
        self.assertEqual(data['dealer_feed'][0]['url'], ADDRESS)
        self.assertEqual(data['dealer_feed_runs'][0]['created'], 1)

    def test_anonymisation_deletes_the_feed(self):
        self.add_feed()
        self.run_feed(car('1'))
        DealerFeed.objects.update(switched_off=True)
        anonymize_user(self.dealer)
        self.assertFalse(DealerFeed.objects.exists())
        self.assertFalse(DealerFeedRun.objects.exists())
        self.assertFalse(DealerFeedItem.objects.exists())


class AdminTests(_Base):
    LIST = 'admin:local_listings_dealerfeed_changelist'

    def setUp(self):
        super().setUp()
        self.feed = self.add_feed()
        self.admin = APIClient()
        self.admin.force_login(make_admin_role())

    def switch(self, action):
        self.admin.post(reverse(self.LIST), {'action': action, '_selected_action': [self.feed.pk]})
        self.feed.refresh_from_db()
        return self.feed.switched_off

    def test_admin_switches_the_feed_off_and_on_with_a_record(self):
        self.assertTrue(self.switch('switch_off'))
        self.assertIsNone(self.run_feed(car('1'), trigger='manual'))
        self.assertFalse(self.switch('switch_on'))
        records = AuditLog.objects.filter(action='dealer.feed_change', actor=self.admin_user())
        self.assertEqual([r.after['switched_off'] for r in records.order_by('pk')], [True, False])

    def admin_user(self):
        return type(self.dealer).objects.get(role='admin')

    def test_list_masks_the_address_and_the_card_is_read_only(self):
        self.run_feed(car('1'))
        page = self.admin.get(reverse(self.LIST))
        self.assertContains(page, 'https://files.dealer.test/…')
        self.assertNotContains(page, 's3cret')
        card = reverse('admin:local_listings_dealerfeed_change', args=[self.feed.pk])
        self.assertContains(self.admin.get(card), 's3cret')
        self.assertEqual(self.admin.post(card, {'url': 'https://x.test'}).status_code, 403)

    def test_moderator_does_not_see_feeds(self):
        client = APIClient()
        client.force_login(make_moderator())
        self.assertEqual(client.get(reverse(self.LIST)).status_code, 403)


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
class FeedRaceTests(TransactionTestCase):
    """«Оновити зараз» at the moment the daily run starts: one of them does the work."""

    def test_two_runs_at_once(self):
        make_region_city()
        catalog_ids()
        feed = dealer_feed.save_feed(make_dealer(), ADDRESS, False)
        server = Server()
        server.body = table(car('1'))
        with mock.patch('core.safe_download._resolve', return_value=['93.184.216.34']), \
                mock.patch('local_listings.dealer_feed.make_client', side_effect=server.client):
            first, second = overtaken(
                'local_listings.dealer_feed._close_dead_runs',
                lambda: dealer_feed.run_feed(feed.pk, 'daily'), lambda: dealer_feed.run_feed(feed.pk, 'manual'))
        self.assertEqual((first.status, second), (Run.DONE, None))
        self.assertEqual(len(server.requests), 1)
        self.assertEqual(LocalListing.objects.count(), 1)
