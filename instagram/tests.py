"""Instagram autoposting (task 5.6). Meta is replaced by `FakeGraph`: no test touches the network."""
import io
import shutil
import tempfile
from datetime import timedelta
from unittest.mock import patch

import httpx
from django.contrib.auth.models import Group, Permission
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from audit.models import AuditLog
from instagram import content, service
from instagram.models import InstagramPost, InstagramSettings
from instagram.models import InstagramPostStatus as S
from instagram.provider import InstagramProvider, get_instagram_provider
from instagram.views import PhotoThrottle
from integrations.models import IntegrationHealth
from local_listings.models import LocalListing, LocalListingImage
from tests.base import CleanCacheTestCase
from tests.factories import make_local_listing, make_staff, make_user

TOKEN = 'EAAGsecretTokenValue123456'
SITE = 'https://afy.example.test'


class FakeGraph:
    """Replaces `httpx.request`: records calls, answers like Graph; `fail[kind]` overrides one answer."""

    def __init__(self):
        self.calls, self.fail, self.state, self.media = [], {}, 'FINISHED', []

    def __call__(self, method, url, **kwargs):
        path = url.split('/v27.0/', 1)[1]
        if method == 'POST':
            kind = 'publish' if path.endswith('media_publish') else 'container'
        elif method == 'DELETE':
            kind = 'delete'
        else:
            kind = 'recent' if path.endswith('/media') else 'status'
        self.calls.append((kind, method, url, kwargs))
        outcome = self.fail.get(kind)
        if isinstance(outcome, Exception):
            raise outcome
        if outcome is not None:
            return httpx.Response(outcome[0], json=outcome[1])
        answers = {
            'container': {'id': f'c{len(self.calls)}'}, 'publish': {'id': f'm{len(self.calls)}'},
            'delete': {'success': True}, 'status': {'status_code': self.state}, 'recent': {'data': self.media},
        }
        return httpx.Response(200, json=answers[kind])

    def kinds(self):
        return [call[0] for call in self.calls]


def graph_error(code, subcode=0, status=400, **extra):
    return status, {'error': {'code': code, 'error_subcode': subcode, 'message': 'refused', **extra}}


def image_bytes(size=(800, 600), mode='RGB', color='red', fmt='JPEG', **save):
    buffer = io.BytesIO()
    Image.new(mode, size, color).save(buffer, format=fmt, **save)
    return buffer.getvalue()


@override_settings(INSTAGRAM_ACCESS_TOKEN=TOKEN, IG_USER_ID='17840000000', SITE_URL=SITE)
class InstagramTestCase(CleanCacheTestCase):
    @classmethod
    def setUpClass(cls):
        media = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, media, ignore_errors=True)
        cls.enterClassContext(override_settings(MEDIA_ROOT=media))
        super().setUpClass()

    def setUp(self):
        super().setUp()
        self.graph = FakeGraph()
        patcher = patch('instagram.provider.httpx.request', self.graph)
        patcher.start()
        self.addCleanup(patcher.stop)
        InstagramSettings.objects.create(enabled=True, consent_from=timezone.now() - timedelta(days=1))
        self.owner = make_user()

    def ad(self, photo=True, **kwargs):
        listing = make_local_listing(self.owner, **kwargs)
        if photo:
            LocalListingImage.objects.create(
                listing=listing, image=ContentFile(image_bytes(), name='a.jpg'), is_primary=True)
        return listing

    def step(self, post):
        InstagramPost.objects.filter(pk=post.pk).update(next_step_at=None)
        result = service.process(post.pk)
        post.refresh_from_db()
        return result

    def posted(self, **kwargs):
        post = service.request_publish(self.ad(**kwargs))
        self.step(post)
        self.step(post)
        self.assertEqual(post.status, S.POSTED)
        return post

    def age(self, post, **delta):
        past = timezone.now() - timedelta(**delta)
        InstagramPost.objects.filter(pk=post.pk).update(updated_at=past)


class OffByDefaultTests(InstagramTestCase):
    def assertNothingHappens(self, listing):
        self.assertIsNone(service.request_publish(listing))
        service.reconcile()
        self.assertEqual(self.graph.calls, [])
        self.assertEqual(InstagramPost.objects.count(), 0)

    @override_settings(INSTAGRAM_ACCESS_TOKEN='', IG_USER_ID='')
    def test_nothing_without_keys(self):
        self.assertNothingHappens(self.ad())

    @override_settings(INSTAGRAM_MODE='off')
    def test_nothing_in_off_mode(self):
        self.assertNothingHappens(self.ad())

    def test_nothing_while_the_admin_switch_is_off(self):
        InstagramSettings.objects.update(enabled=False)
        self.assertNothingHappens(self.ad())

    def test_the_switch_is_off_in_a_fresh_database(self):
        InstagramSettings.objects.all().delete()
        self.assertFalse(InstagramSettings.load().enabled)

    def test_nothing_without_consent_date(self):
        InstagramSettings.objects.update(consent_from=None)
        self.assertNothingHappens(self.ad())

    def test_ad_created_before_the_consent_date_is_not_posted(self):
        listing = self.ad()
        InstagramSettings.objects.update(consent_from=timezone.now())
        self.assertNothingHappens(listing)
        self.assertEqual(service.request_publish(listing, manual=True).reason, 'before_consent')

    @override_settings(C2C_ENABLED=False)
    def test_nothing_while_the_section_is_closed(self):
        self.assertNothingHappens(self.ad())

    @override_settings(SITE_URL='http://afy.example.test')
    def test_nothing_without_https_site_url(self):
        self.assertNothingHappens(self.ad())

    @override_settings(SITE_URL='https://localhost')
    def test_status_says_localhost_is_not_configured(self):
        self.assertFalse(InstagramProvider().status().configured)

    @override_settings(INSTAGRAM_MODE='demo', INSTAGRAM_ACCESS_TOKEN='', IG_USER_ID='')
    def test_demo_mode_sends_nothing(self):
        post = self.posted()
        service.request_removal(post, service.REASON_ADMIN)
        self.step(post)
        self.assertEqual(post.status, S.DELETED)
        self.assertEqual(self.graph.calls, [])


class PublishTests(InstagramTestCase):
    def test_container_then_publish(self):
        post = self.posted()
        self.assertEqual(self.graph.kinds(), ['container', 'status', 'publish'])
        self.assertEqual(post.media_id, 'm3')
        self.assertEqual(post.container_id, 'c1')

    def test_caption_has_only_public_fields(self):
        listing = self.ad(description='Телефонуйте Івану', vin='1HGCM82633A004352', contact_phone='+380501112233')
        listing.refresh_from_db()
        self.assertEqual(content.caption(listing), (
            'Toyota Camry 2020\nПробіг: 50 000 км\nЦіна: 500 000 UAH\nМісто: Тестове місто\n\n'
            f'{SITE}/local/{listing.pk}'))

    def test_token_only_in_the_authorization_header(self):
        self.posted()
        _, _, url, kwargs = self.graph.calls[0]
        self.assertEqual(kwargs['headers'], {'Authorization': f'Bearer {TOKEN}'})
        self.assertNotIn(TOKEN, url)
        self.assertNotIn(TOKEN, str(kwargs['data']))
        self.assertEqual(url, 'https://graph.facebook.com/v27.0/17840000000/media')

    def test_container_gets_a_signed_photo_link(self):
        post = service.request_publish(self.ad())
        self.step(post)
        image_url = self.graph.calls[0][3]['data']['image_url']
        token = image_url.removeprefix(f'{SITE}/api/v1/instagram/photo/').removesuffix('.jpg')
        self.assertEqual(content.post_id_from_token(token), post.pk)

    def test_ad_without_photo_is_skipped_and_queued_once_it_has_one(self):
        listing = self.ad(photo=False)
        post = service.request_publish(listing)
        self.assertEqual((post.status, post.reason), (S.SKIPPED, 'no_photo'))
        LocalListingImage.objects.create(listing=listing, image=ContentFile(image_bytes(), name='a.jpg'))
        self.assertEqual(service.request_publish(listing).pk, post.pk)
        post.refresh_from_db()
        self.assertEqual(post.status, S.QUEUED)

    def test_contacts_and_identifiers_in_make_or_model_block_the_post(self):
        for text in ('Camry +380501234567', 'Camry 1HGCM82633A004352', 'Camry AA 1234 BB'):
            with self.subTest(text=text):
                post = service.request_publish(self.ad(model=text))
                self.assertEqual((post.status, post.reason), (S.SKIPPED, 'contact_in_text'))

    def test_antispam_flag_blocks_the_post(self):
        post = service.request_publish(self.ad(has_contact_in_text=True))
        self.assertEqual(post.reason, 'contact_in_text')

    def test_banned_owner(self):
        listing = self.ad()
        self.owner.is_banned = True
        self.owner.save()
        self.assertEqual(service.request_publish(listing).reason, 'owner_banned')

    def test_every_not_active_status_is_refused(self):
        for status in LocalListing.Status.values:
            if status == 'active':
                continue
            with self.subTest(status=status):
                post = service.request_publish(self.ad(status=status))
                self.assertEqual((post.status, post.reason), (S.SKIPPED, 'not_active'))

    def test_expired_but_still_active_is_refused(self):
        listing = self.ad(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(service.request_publish(listing).reason, 'not_active')

    def test_hidden_while_the_container_is_processed_is_never_published(self):
        listing = self.ad()
        post = service.request_publish(listing)
        self.step(post)
        LocalListing.objects.filter(pk=listing.pk).update(status='hidden')
        self.step(post)
        self.assertEqual(post.status, S.SKIPPED)
        self.assertEqual(self.graph.kinds(), ['container'])

    def test_hidden_between_container_check_and_publish(self):
        listing = self.ad()
        post = service.request_publish(listing)
        self.step(post)

        def hide_then_finished(method, url, **kwargs):
            LocalListing.objects.filter(pk=listing.pk).update(status='hidden')
            return self.graph(method, url, **kwargs)

        with patch('instagram.provider.httpx.request', hide_then_finished):
            self.step(post)
        self.assertEqual(post.status, S.SKIPPED)
        self.assertEqual(self.graph.kinds(), ['container', 'status'])

    def test_hidden_while_publish_is_in_flight_is_removed(self):
        listing = self.ad()
        post = service.request_publish(listing)
        self.step(post)

        def hide_on_publish(method, url, **kwargs):
            if url.endswith('media_publish'):
                LocalListing.objects.filter(pk=listing.pk).update(status='sold')
            return self.graph(method, url, **kwargs)

        with patch('instagram.provider.httpx.request', hide_on_publish):
            self.step(post)
        self.assertEqual(post.status, S.DELETING)

    def test_container_in_progress_gives_up_after_five_checks(self):
        self.graph.state = 'IN_PROGRESS'
        post = service.request_publish(self.ad())
        for _ in range(6):
            self.step(post)
        self.assertEqual((post.status, post.reason), (S.FAILED, 'container_timeout'))
        self.assertEqual(self.graph.kinds().count('status'), 5)

    def test_step_is_not_run_before_its_time(self):
        post = service.request_publish(self.ad())
        self.step(post)
        self.assertEqual(service.process(post.pk), 'noop')
        self.assertEqual(self.graph.kinds(), ['container'])

    def test_a_claimed_post_is_not_taken_by_a_second_worker(self):
        post = service.request_publish(self.ad())
        InstagramPost.objects.filter(pk=post.pk).update(status=S.PROCESSING)
        self.assertEqual(service.publish_step(post.pk), 'noop')
        self.assertEqual(self.graph.calls, [])

    def test_one_live_post_per_ad(self):
        listing = self.ad()
        first = service.request_publish(listing)
        self.assertEqual(service.request_publish(listing).pk, first.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            InstagramPost.objects.create(local_listing=listing)

    @override_settings(INSTAGRAM_DAILY_LIMIT=1)
    def test_daily_limit(self):
        self.posted()
        second = service.request_publish(self.ad())
        self.step(second)
        self.assertEqual((second.status, second.reason), (S.QUEUED, 'daily_limit'))
        self.assertEqual(self.graph.kinds().count('publish'), 1)

    def test_network_failure_on_container_is_retried_then_given_up(self):
        self.graph.fail['container'] = httpx.ConnectTimeout('boom')
        post = service.request_publish(self.ad())
        self.step(post)
        self.assertEqual((post.status, post.attempts), (S.QUEUED, 1))
        for _ in range(4):
            self.step(post)
        self.assertEqual((post.status, post.reason), (S.FAILED, 'network'))
        service.reconcile()
        self.assertEqual(InstagramPost.objects.count(), 1)

    def test_refusal_on_publish_is_a_failure_not_unknown(self):
        self.graph.fail['publish'] = graph_error(100, 1)
        post = service.request_publish(self.ad())
        self.step(post)
        self.step(post)
        self.assertEqual((post.status, post.reason), (S.FAILED, 'api:100/1'))

    def test_account_wide_refusals_pause_instead_of_failing(self):
        for failure in (graph_error(10), graph_error(200), graph_error(4), graph_error(17, is_transient=True)):
            with self.subTest(failure=failure):
                InstagramSettings.objects.update(paused_until=None)
                self.graph.fail['container'] = failure
                post = service.request_publish(self.ad())
                self.step(post)
                self.assertEqual((post.status, post.reason), (S.QUEUED, 'paused'))

    def test_demo_container_is_replaced_in_real_mode_and_the_flag_follows_publication(self):
        with override_settings(INSTAGRAM_MODE='demo'):
            post = service.request_publish(self.ad())
            self.step(post)
        self.step(post)
        self.assertEqual(self.graph.kinds(), ['container'])
        self.step(post)
        self.assertEqual((post.status, post.is_demo), (S.POSTED, False))

    def test_real_container_is_not_published_by_the_demo_provider(self):
        post = service.request_publish(self.ad())
        self.step(post)
        with override_settings(INSTAGRAM_MODE='demo'):
            self.step(post)
            self.assertEqual((post.status, post.container_id), (S.QUEUED, 'demo-container'))
            self.step(post)
        self.assertEqual((post.status, post.is_demo), (S.POSTED, True))

    def test_account_limit_pauses_all_attempts(self):
        self.graph.fail['publish'] = graph_error(9, 2207042)
        post = service.request_publish(self.ad())
        self.step(post)
        self.step(post)
        self.assertEqual((post.status, post.reason), (S.QUEUED, 'paused'))
        self.assertIsNone(post.publish_started_at)
        self.step(post)
        self.assertEqual(self.graph.kinds(), ['container', 'status', 'publish'])

    def test_rejected_token_stops_until_it_is_replaced(self):
        self.graph.fail['container'] = graph_error(190)
        post = service.request_publish(self.ad())
        self.step(post)
        self.step(post)
        self.assertEqual((post.status, post.reason), (S.QUEUED, 'token_rejected'))
        self.assertEqual(self.graph.kinds(), ['container'])
        self.assertFalse(InstagramProvider().status().configured)
        self.graph.fail = {}
        with override_settings(INSTAGRAM_ACCESS_TOKEN='EAAGreplacedToken654321'):
            self.step(post)
            self.assertTrue(InstagramProvider().status().configured)
        self.assertEqual(self.graph.kinds(), ['container', 'container'])

    def test_token_is_not_stored_or_logged(self):
        self.graph.fail['container'] = (400, {'error': {'code': 190, 'message': f'bad token {TOKEN}'}})
        post = service.request_publish(self.ad())
        with self.assertLogs(level='DEBUG') as logs:
            self.step(post)
        health = IntegrationHealth.objects.get(provider_key='instagram')
        cfg = InstagramSettings.load()
        stored = f'{post.reason} {health.last_error} {cfg.rejected_token_hash} {logs.output}'
        self.assertNotIn(TOKEN, stored)
        self.assertEqual(health.last_error, 'ApiError: instagram api error 190/0')


class UnknownOutcomeTests(InstagramTestCase):
    def unknown(self, failure=None):
        self.graph.fail['publish'] = failure or httpx.ReadTimeout('boom')
        post = service.request_publish(self.ad())
        self.step(post)
        self.step(post)
        self.assertEqual(post.status, S.UNKNOWN)
        return post

    def resolve(self, post, state, **since_publish):
        if since_publish:
            InstagramPost.objects.filter(pk=post.pk).update(publish_started_at=timezone.now() - timedelta(**since_publish))
        self.graph.state = state
        self.age(post, minutes=6)
        service.reconcile()
        post.refresh_from_db()

    def assertPublishedOnce(self):
        self.assertEqual(self.graph.kinds().count('publish'), 1)
        self.assertEqual(InstagramPost.objects.count(), 1)

    def test_timeout_is_not_retried(self):
        post = self.unknown()
        self.step(post)
        service.reconcile()
        self.assertPublishedOnce()

    def test_server_error_and_transient_error_are_unknown(self):
        for failure in ((500, {}), graph_error(2), graph_error(100, is_transient=True)):
            with self.subTest(failure=failure):
                self.unknown(failure)

    def test_found_by_the_exact_ad_address(self):
        post = self.unknown()
        url = f'{SITE}/local/{post.local_listing_id}'
        self.graph.media = [{'id': 'other', 'caption': f'x\n\n{url}0'}, {'id': 'mine', 'caption': f'x\n\n{url}'}]
        self.resolve(post, 'PUBLISHED')
        self.assertEqual((post.status, post.media_id), (S.POSTED, 'mine'))
        self.assertPublishedOnce()

    def test_published_but_not_found_goes_to_a_person(self):
        post = self.unknown()
        self.resolve(post, 'PUBLISHED')
        self.assertEqual((post.status, post.reason), (S.MANUAL_DELETE, 'check_by_hand'))
        service.reconcile()
        self.assertPublishedOnce()

    def test_finished_container_waits_before_it_counts_as_missed(self):
        post = self.unknown()
        self.resolve(post, 'FINISHED')
        self.assertEqual(post.status, S.UNKNOWN)

    def test_finished_container_with_the_post_found(self):
        post = self.unknown()
        self.graph.media = [{'id': '55', 'caption': f'x {SITE}/local/{post.local_listing_id}'}]
        self.resolve(post, 'FINISHED')
        self.assertEqual((post.status, post.media_id), (S.POSTED, '55'))

    def test_a_demo_provider_leaves_a_real_unknown_row_alone(self):
        post = self.unknown()
        with override_settings(INSTAGRAM_MODE='demo'):
            self.resolve(post, 'FINISHED', hours=25)
        self.assertEqual(post.status, S.UNKNOWN)

    def test_a_real_provider_leaves_a_demo_unknown_row_alone(self):
        post = self.unknown()
        InstagramPost.objects.update(is_demo=True)
        self.resolve(post, 'PUBLISHED')
        self.assertEqual(post.status, S.UNKNOWN)
        self.assertNotIn('recent', self.graph.kinds())

    def test_rejected_token_is_not_used_to_poll(self):
        post = self.unknown()
        cfg = InstagramSettings.load()
        cfg.rejected_token_hash = InstagramProvider().token_hash()
        cfg.save()
        calls = len(self.graph.calls)
        self.resolve(post, 'PUBLISHED')
        self.assertEqual((post.status, len(self.graph.calls)), (S.UNKNOWN, calls))

    def test_after_a_day_it_goes_to_a_person(self):
        post = self.unknown()
        self.graph.fail['status'] = httpx.ReadTimeout('boom')
        self.resolve(post, 'FINISHED', hours=25)
        self.assertEqual((post.status, post.reason), (S.MANUAL_DELETE, 'check_by_hand'))

    def test_not_published_is_a_missed_post(self):
        post = self.unknown()
        self.resolve(post, 'FINISHED', hours=2)
        self.assertEqual((post.status, post.reason), (S.FAILED, 'publish_not_confirmed'))
        service.reconcile()
        self.assertPublishedOnce()

    def test_stale_publishing_becomes_unknown_not_published_again(self):
        post = service.request_publish(self.ad())
        self.step(post)
        InstagramPost.objects.filter(pk=post.pk).update(status=S.PUBLISHING, publish_started_at=timezone.now())
        self.age(post, minutes=20)
        service.reconcile()
        post.refresh_from_db()
        self.assertEqual(post.status, S.UNKNOWN)
        self.assertEqual(self.graph.kinds(), ['container'])

    def test_stale_processing_is_queued_again(self):
        post = service.request_publish(self.ad())
        InstagramPost.objects.filter(pk=post.pk).update(status=S.PROCESSING)
        self.age(post, minutes=20)
        service.reconcile()
        post.refresh_from_db()
        self.assertEqual(post.status, S.QUEUED)


class RemovalTests(InstagramTestCase):
    def test_every_not_active_status_removes_the_post_after_a_bulk_update(self):
        for status in LocalListing.Status.values:
            if status == 'active':
                continue
            with self.subTest(status=status):
                post = self.posted()
                LocalListing.objects.filter(pk=post.local_listing_id).update(status=status)
                service.reconcile()
                self.step(post)
                self.assertEqual((post.status, post.reason), (S.DELETED, 'not_active'))
                self.assertEqual(self.graph.calls[-1][1:3],
                                 ('DELETE', f'https://graph.facebook.com/v27.0/{post.media_id}'))

    def test_deleted_ad(self):
        post = self.posted()
        with patch('instagram.tasks.remove_orphan.delay', side_effect=service.remove_orphan) as task, \
                self.captureOnCommitCallbacks(execute=True):
            LocalListing.objects.get(pk=post.local_listing_id).delete()
        task.assert_called_once_with(post.pk)
        self.step(post)
        self.assertEqual((post.status, post.reason), (S.DELETED, 'object_deleted'))

    def test_switching_publishing_off_does_not_stop_removal(self):
        post = self.posted()
        InstagramSettings.objects.update(enabled=False, consent_from=None)
        LocalListing.objects.filter(pk=post.local_listing_id).update(status='sold')
        service.reconcile()
        self.step(post)
        self.assertEqual(post.status, S.DELETED)

    def test_without_keys_it_needs_a_person_and_is_deleted_once_keys_return(self):
        post = self.posted()
        LocalListing.objects.filter(pk=post.local_listing_id).update(status='sold')
        with override_settings(INSTAGRAM_ACCESS_TOKEN=''):
            service.reconcile()
            self.step(post)
            self.assertEqual((post.status, post.reason), (S.MANUAL_DELETE, 'not_configured'))
        service.reconcile()
        self.step(post)
        self.assertEqual(post.status, S.DELETED)

    def test_failed_deletion_is_repeated_five_times_and_stays_visible(self):
        post = self.posted()
        self.graph.fail['delete'] = graph_error(10)
        service.request_removal(post, 'not_active')
        for _ in range(6):
            self.step(post)
        self.assertEqual((post.status, post.reason), (S.MANUAL_DELETE, 'delete_failed'))
        self.assertEqual(self.graph.kinds().count('delete'), 5)

    def test_demo_mode_does_not_pretend_to_delete_a_real_post(self):
        post = self.posted()
        with override_settings(INSTAGRAM_MODE='demo'):
            service.request_removal(post, 'not_active')
            self.step(post)
        self.assertEqual((post.status, post.reason), (S.MANUAL_DELETE, 'not_configured'))

    def test_not_found_or_no_access_is_not_taken_for_deleted(self):
        post = self.posted()
        self.graph.fail['delete'] = graph_error(100, 33)
        service.request_removal(post, 'not_active')
        self.step(post)
        self.assertEqual((post.status, post.reason), (S.MANUAL_DELETE, 'not_found_or_no_access'))

    def test_deletion_needs_a_success_confirmation(self):
        post = self.posted()
        self.graph.fail['delete'] = (200, {'success': False})
        service.request_removal(post, 'not_active')
        self.step(post)
        self.assertEqual((post.status, post.attempts), (S.DELETING, 1))

    def test_new_main_photo_replaces_the_post(self):
        post = self.posted()
        LocalListingImage.objects.filter(listing_id=post.local_listing_id).update(is_primary=False)
        LocalListingImage.objects.create(
            listing_id=post.local_listing_id, image=ContentFile(image_bytes(), name='b.jpg'), is_primary=True)
        service.reconcile()
        post.refresh_from_db()
        self.assertEqual((post.status, post.reason), (S.DELETING, 'ad_changed'))

    def test_admin_removal_is_never_reposted(self):
        post = self.posted()
        service.request_removal(post, service.REASON_ADMIN, hold=True)
        self.step(post)
        InstagramPost.objects.update(publish_started_at=timezone.now() - timedelta(days=2))
        service.reconcile()
        self.assertIsNone(service.request_publish(post.local_listing))
        self.assertEqual(InstagramPost.objects.count(), 1)

    def test_manual_republish_lifts_an_old_hold_for_later_reposts(self):
        post = self.posted()
        service.request_removal(post, service.REASON_ADMIN, hold=True)
        self.step(post)
        InstagramPost.objects.update(publish_started_at=timezone.now() - timedelta(days=2))
        second = service.request_publish(post.local_listing, manual=True)
        InstagramPost.objects.filter(pk=second.pk).update(status=S.DELETED)
        service.reconcile()
        self.assertEqual(InstagramPost.objects.count(), 3)

    def test_price_change_removes_at_once_and_reposts_after_the_cooldown(self):
        post = self.posted()
        LocalListing.objects.filter(pk=post.local_listing_id).update(price=450000)
        service.reconcile()
        self.step(post)
        self.assertEqual((post.status, post.reason), (S.DELETED, 'ad_changed'))
        service.reconcile()
        self.assertEqual(InstagramPost.objects.count(), 1)
        InstagramPost.objects.update(publish_started_at=timezone.now() - timedelta(hours=25))
        service.reconcile()
        self.assertEqual(InstagramPost.objects.get(status=S.QUEUED).local_listing_id, post.local_listing_id)

    def test_price_change_while_waiting_rebuilds_the_container(self):
        post = service.request_publish(self.ad())
        self.step(post)
        LocalListing.objects.filter(pk=post.local_listing_id).update(price=450000)
        self.step(post)
        self.step(post)
        self.assertIn('450 000', post.caption)
        self.assertEqual(self.graph.kinds(), ['container', 'container'])


class SignalTests(InstagramTestCase):
    def test_approval_publishes_after_commit(self):
        listing = self.ad(status='pending')
        listing.status = 'active'
        with self.captureOnCommitCallbacks(execute=True):
            listing.save()
        self.assertEqual(InstagramPost.objects.get().local_listing_id, listing.pk)

    def test_rolled_back_save_queues_nothing(self):
        listing = self.ad(status='pending')
        with patch('instagram.tasks.sync_listing.delay') as task, self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(RuntimeError), transaction.atomic():
                listing.status = 'active'
                listing.save()
                raise RuntimeError
        task.assert_not_called()

    def test_broken_instagram_does_not_break_the_save(self):
        listing = self.ad(status='pending')
        listing.status = 'active'
        with patch('instagram.signals.InstagramSettings.objects.filter', side_effect=ValueError), \
                self.assertLogs('instagram.signals', 'ERROR'):
            listing.save()
        listing.refresh_from_db()
        self.assertEqual(listing.status, 'active')

    def test_reconcile_queues_ads_approved_by_bulk_update(self):
        listing = self.ad(status='pending')
        LocalListing.objects.filter(pk=listing.pk).update(status='active')
        service.reconcile()
        self.assertEqual(InstagramPost.objects.get().local_listing_id, listing.pk)


@patch('instagram.service.NEW_ADS_PER_RUN', 1)
class ReconcileBatchTests(InstagramTestCase):
    """Ads that may not be posted again must not fill the batch and starve the ones that may."""

    def assertQueuedBehind(self, **blocked):
        older = self.ad()
        InstagramPost.objects.create(local_listing=older, **blocked)
        newer = self.ad()
        InstagramPost.objects.create(local_listing=newer, status=S.SKIPPED, reason='no_photo')
        service.reconcile()
        self.assertEqual(InstagramPost.objects.get(status=S.QUEUED).local_listing_id, newer.pk)

    def test_failed(self):
        self.assertQueuedBehind(status=S.FAILED)

    def test_removed_by_admin(self):
        self.assertQueuedBehind(status=S.DELETED, held=True)

    def test_in_cooldown(self):
        self.assertQueuedBehind(status=S.DELETED, publish_started_at=timezone.now())


class PhotoEndpointTests(InstagramTestCase):
    def setUp(self):
        super().setUp()
        self.post = service.request_publish(self.ad())

    def url(self, token=None):
        return reverse('instagram-photo', args=[token or content.photo_token(self.post.pk)])

    def test_serves_a_jpeg_to_an_anonymous_client_asking_for_images(self):
        response = self.client.get(self.url(), HTTP_ACCEPT='image/*')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertEqual(Image.open(io.BytesIO(response.content)).format, 'JPEG')

    def test_forged_link(self):
        self.assertEqual(self.client.get(self.url(content.photo_token(self.post.pk)[:-2] + 'xx')).status_code, 404)

    def test_expired_link(self):
        url = self.url()
        with override_settings(INSTAGRAM_PHOTO_URL_TTL=-1):
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_hidden_ad(self):
        LocalListing.objects.filter(pk=self.post.local_listing_id).update(status='hidden')
        self.assertEqual(self.client.get(self.url()).status_code, 404)

    def test_cancelled_post(self):
        InstagramPost.objects.update(status=S.SKIPPED)
        self.assertEqual(self.client.get(self.url()).status_code, 404)

    def test_banned_owner(self):
        self.owner.is_banned = True
        self.owner.save()
        self.assertEqual(self.client.get(self.url()).status_code, 404)

    def test_deleted_ad(self):
        LocalListing.objects.get(pk=self.post.local_listing_id).delete()
        self.assertEqual(self.client.get(self.url()).status_code, 404)

    @override_settings(C2C_ENABLED=False)
    def test_section_closed(self):
        self.assertEqual(self.client.get(self.url()).status_code, 404)

    @patch.dict(PhotoThrottle.THROTTLE_RATES, {'instagram_photo': '1/min'})
    def test_throttled(self):
        self.client.get(self.url())
        self.assertEqual(self.client.get(self.url()).status_code, 429)


class PhotoLimitsTests(TestCase):
    def render(self, **kwargs):
        return Image.open(io.BytesIO(content.instagram_jpeg(io.BytesIO(image_bytes(**kwargs)))))

    def test_sizes(self):
        cases = {
            (600, 1200): (960, 1200),  # tall: margins up to 4:5
            (3000, 1000): (1440, 754),  # wide: margins up to 1.91:1, width capped
            (100, 100): (320, 320),  # small: enlarged to the minimum width
            (1920, 1440): (1440, 1080),
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                self.assertEqual(self.render(size=source).size, expected)

    def test_transparent_png_gets_white_background(self):
        image = self.render(mode='RGBA', color=(0, 0, 0, 0), fmt='PNG')
        self.assertEqual((image.format, image.mode, image.getpixel((5, 5))), ('JPEG', 'RGB', (255, 255, 255)))

    def test_margins_do_not_crop(self):
        image = self.render(size=(600, 1200))
        self.assertEqual(image.getpixel((2, 600)), (255, 255, 255))
        self.assertGreater(image.getpixel((480, 2))[0], 200)
        self.assertLess(image.getpixel((480, 2))[1], 60)

    def test_exif_is_dropped(self):
        exif = Image.Exif()
        exif[0x010F] = 'SecretCamera'
        self.assertEqual(dict(self.render(exif=exif.tobytes()).getexif()), {})


class AdminTests(InstagramTestCase):
    def act(self, user, action, post):
        self.client.force_login(user)
        return self.client.post(reverse('admin:instagram_instagrampost_changelist'),
                                {'action': action, '_selected_action': [post.pk]})

    def viewer(self):
        user = make_staff()
        user.user_permissions.add(Permission.objects.get(codename='view_instagrampost'))
        return user

    def publisher(self):
        user = make_staff()
        user.groups.add(Group.objects.get(name='Адміністратори'))
        return user

    def audit(self):
        return list(AuditLog.objects.values_list('action', 'target_repr', 'reason'))

    def manual(self):
        post = self.posted()
        InstagramPost.objects.filter(pk=post.pk).update(status=S.MANUAL_DELETE)
        return post

    def test_removal_needs_the_publish_permission(self):
        post = self.posted()
        self.act(self.viewer(), 'remove_from_instagram', post)
        post.refresh_from_db()
        self.assertEqual(post.status, S.POSTED)

    def test_publishing_needs_the_publish_permission(self):
        post = self.posted()
        InstagramPost.objects.update(status=S.DELETED, publish_started_at=None)
        self.act(self.viewer(), 'publish_again', post)
        self.assertEqual(InstagramPost.objects.count(), 1)

    def test_marking_needs_the_publish_permission(self):
        post = self.manual()
        self.act(self.viewer(), 'mark_deleted_by_hand', post)
        post.refresh_from_db()
        self.assertEqual(post.status, S.MANUAL_DELETE)

    def test_admins_group_can_remove_and_it_is_audited(self):
        post = self.posted()
        self.act(self.publisher(), 'remove_from_instagram', post)
        post.refresh_from_db()
        self.assertEqual((post.status, post.held), (S.DELETING, True))
        self.assertEqual(self.audit(), [('instagram.remove', f'instagrampost#{post.pk}', 'removed_by_admin')])

    def test_publish_is_audited(self):
        post = self.posted()
        InstagramPost.objects.update(status=S.DELETED, publish_started_at=None)
        self.act(self.publisher(), 'publish_again', post)
        new = InstagramPost.objects.get(status=S.QUEUED)
        self.assertEqual(self.audit(), [('instagram.publish', f'instagrampost#{new.pk}', '')])

    def test_mark_deleted_is_audited(self):
        post = self.manual()
        self.act(self.publisher(), 'mark_deleted_by_hand', post)
        post.refresh_from_db()
        self.assertEqual(post.status, S.DELETED)
        self.assertEqual(self.audit(), [('instagram.resolve', f'instagrampost#{post.pk}', 'deleted by hand')])

    def enter(self, user, post, media_id):
        self.client.force_login(user)
        return self.client.post(reverse('admin:instagram_instagrampost_change', args=[post.pk]),
                                {'media_id': media_id})

    def unknown(self):
        post = self.posted()
        InstagramPost.objects.update(status=S.UNKNOWN, media_id='')
        return post

    def test_media_id_entered_by_hand_publishes_an_unknown_row(self):
        post = self.unknown()
        self.enter(self.publisher(), post, '987')
        post.refresh_from_db()
        self.assertEqual((post.status, post.media_id), (S.POSTED, '987'))
        self.assertEqual(self.audit(), [('instagram.resolve', f'instagrampost#{post.pk}', 'media id entered')])

    def test_media_id_for_manual_removal_allows_deleting_it(self):
        post = self.manual()
        self.enter(self.publisher(), post, '987')
        post.refresh_from_db()
        self.assertEqual((post.status, post.media_id), (S.MANUAL_DELETE, '987'))

    def test_media_id_must_be_digits(self):
        post = self.unknown()
        for value in ('17/../me', '١٢٣', ''):
            with self.subTest(value=value):
                self.assertEqual(self.enter(self.publisher(), post, value).status_code, 200)
                post.refresh_from_db()
                self.assertEqual(post.media_id, '')

    def test_media_id_needs_the_publish_permission(self):
        post = self.unknown()
        self.assertEqual(self.enter(self.viewer(), post, '987').status_code, 403)

    def test_media_id_of_a_posted_row_is_not_editable(self):
        post = self.posted()
        self.assertEqual(self.enter(self.publisher(), post, '987').status_code, 403)


class ConfigurationTests(InstagramTestCase):
    def test_reconcile_is_scheduled(self):
        from django.conf import settings

        self.assertEqual(settings.CELERY_BEAT_SCHEDULE['instagram-reconcile']['task'], 'instagram.tasks.reconcile')

    def test_registered_in_integration_statuses(self):
        from integrations.registry import get_statuses

        status = next(s for s in get_statuses() if s.key == 'instagram')
        self.assertTrue(status.configured)

    def test_provider_is_none_without_keys(self):
        with override_settings(IG_USER_ID=''):
            self.assertIsNone(get_instagram_provider())

    def test_migrations_are_complete(self):
        call_command('makemigrations', 'instagram', check=True, dry_run=True, stdout=io.StringIO())
