"""Autoposting to Instagram: numbers of attempts and terms, lost and refused requests, who is posted. Found untested by the mutation run."""
from datetime import timedelta
from unittest.mock import patch

import httpx
from django.db import DatabaseError, IntegrityError
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from instagram import content, service, signals
from instagram.models import InstagramPost, InstagramSettings
from instagram.models import InstagramPostStatus as S
from instagram.provider import ApiError, InstagramProvider, NetworkError, RealInstagramProvider
from instagram.tests import InstagramTestCase, graph_error, image_bytes


class _Frozen(InstagramTestCase):
    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        self.enterContext(patch('django.utils.timezone.now', return_value=self.now))

    def ad(self, **kw):
        ad = super().ad(**kw)
        return type(ad).objects.get(pk=ad.pk)

    def row(self, status, **kw):
        ad = kw.pop('ad', None) or self.ad()
        kw.setdefault('fingerprint', content.fingerprint(ad))
        return InstagramPost.objects.create(local_listing=ad, status=status, **kw)

    def after(self, post):
        post.refresh_from_db()
        return post


class AttemptTests(_Frozen):
    def test_each_failure_waits_twice_as_long(self):
        for attempts, status, minutes in ((0, S.QUEUED, 2), (1, S.QUEUED, 4), (3, S.QUEUED, 16), (4, S.FAILED, None), (5, S.FAILED, None)):
            post = self.row(S.PROCESSING, attempts=attempts)
            with self.subTest(attempts=attempts), patch('instagram.service._schedule') as again:
                self.assertEqual(service._retry(post, 'x'), status)
                self.assertEqual(self.after(post).status, status)
                self.assertEqual(post.next_step_at, minutes and self.now + timedelta(minutes=minutes))
                self.assertIs(again.called, minutes is not None)

    def test_each_failed_deletion_too(self):
        self.graph.fail['delete'] = httpx.ConnectError('x')
        for attempts, status, minutes in ((0, S.DELETING, 2), (3, S.DELETING, 16), (4, S.MANUAL_DELETE, None), (5, S.MANUAL_DELETE, None)):
            post = self.row(S.DELETING, attempts=attempts, media_id=f'm{attempts}')
            with self.subTest(attempts=attempts):
                self.assertEqual(service.delete_step(post.pk), status)
                self.assertEqual(self.after(post).next_step_at, minutes and self.now + timedelta(minutes=minutes))
                self.assertEqual(post.attempts, attempts + 1)

    def test_a_deletion_is_not_started_twice(self):
        post = self.row(S.DELETING, media_id='m')
        with patch('instagram.provider.RealInstagramProvider.delete_media', side_effect=lambda _: self.assertEqual(service.delete_step(post.pk), 'noop')):
            self.assertEqual(service.delete_step(post.pk), S.DELETED)

    def test_the_photo_is_waited_for_five_times(self):
        self.graph.state = 'IN_PROGRESS'
        for polls, status in ((0, S.QUEUED), (service.MAX_POLLS - 2, S.QUEUED), (service.MAX_POLLS - 1, S.FAILED), (service.MAX_POLLS, S.FAILED)):
            post = self.row(S.QUEUED, container_id='c', polls=polls)
            with self.subTest(polls=polls):
                self.assertEqual(service.publish_step(post.pk), status)
                self.assertEqual(self.after(post).polls, polls + (status == S.QUEUED))

    def test_a_changed_ad_begins_anew(self):
        for mark in ('0', 'zzz'):
            post = self.row(S.QUEUED, container_id='c', polls=3, fingerprint=mark)
            with self.subTest(mark=mark):
                self.assertEqual(service.publish_step(post.pk), S.QUEUED)
                self.assertEqual((self.after(post).container_id, post.polls, post.next_step_at), ('', 0, self.now))
        self.assertEqual(self.graph.kinds(), [])

    def test_changed_while_the_photo_was_checked(self):
        for mark in ('0', 'zzz'):
            post = self.row(S.PROCESSING, container_id='c', polls=3, fingerprint=mark)
            with self.subTest(mark=mark):
                self.assertEqual(service._publish(RealInstagramProvider(), post), S.QUEUED)
                self.assertEqual((self.after(post).container_id, post.polls), ('', 0))
        self.assertEqual(self.graph.kinds(), [])

    def test_other_answers_about_the_photo(self):
        for state, status, container, polls in (('EXPIRED', S.QUEUED, '', 0), ('PUBLISHED', S.UNKNOWN, 'c', 2), ('ERROR', S.FAILED, 'c', 2)):
            post = self.row(S.QUEUED, container_id='c', polls=2)
            self.graph.state = state
            with self.subTest(state=state):
                self.assertEqual(service.publish_step(post.pk), status)
                self.assertEqual((self.after(post).status, post.container_id, post.polls), (status, container, polls))

    def test_the_photo_is_lost_on_their_side(self):
        self.graph.fail['status'] = graph_error(*service.NO_CONTAINER)
        post = self.row(S.QUEUED, container_id='c', polls=2)
        self.assertEqual(service.publish_step(post.pk), S.QUEUED)
        self.assertEqual((self.after(post).container_id, post.polls, post.attempts), ('', 0, 1))


class LostAnswerTests(_Frozen):
    def unknown(self, **ago):
        return self.row(S.UNKNOWN, container_id='c', publish_started_at=self.now - timedelta(**ago))

    def test_how_long_the_outcome_is_looked_for(self):
        for ago, state, status in (
            ({'hours': 24}, 'IN_PROGRESS', S.UNKNOWN), ({'hours': 24, 'seconds': 1}, 'IN_PROGRESS', S.MANUAL_DELETE),
            ({'hours': 1}, 'FINISHED', S.UNKNOWN), ({'hours': 1, 'seconds': 1}, 'FINISHED', S.FAILED),
            ({'hours': 2}, 'PUBLISHED', S.MANUAL_DELETE), ({'hours': 2}, 'IN_PROGRESS', S.UNKNOWN),
        ):
            post, self.graph.state = self.unknown(**ago), state
            with self.subTest(ago=ago, state=state):
                self.assertEqual(service.resolve_unknown(post.pk), status)
                self.assertEqual(self.after(post).status, status)

    def test_no_connection_or_a_refusal_decides_nothing(self):
        for answer in (httpx.ConnectError('x'), graph_error(100)):
            post, self.graph.fail = self.unknown(hours=2), {'status': answer}
            with self.subTest(answer=answer):
                self.assertEqual(service.resolve_unknown(post.pk), S.UNKNOWN)

    def test_a_post_of_a_deleted_ad_is_found_by_its_text(self):
        post = self.unknown(minutes=10)
        url = content.listing_url(post.local_listing_id)
        InstagramPost.objects.filter(pk=post.pk).update(local_listing=None, caption=f'Авто\nМісто: Київ\n\n{url}')
        self.row(S.POSTED, media_id='old')
        self.graph.media = [{'id': 'old', 'caption': url}, {'id': 'other', 'caption': f'{url}2'}, {'id': 'found', 'caption': f'x\n{url}'}]
        self.assertEqual(service.resolve_unknown(post.pk), S.POSTED)
        self.assertEqual(self.after(post).media_id, 'found')


class QueueTests(_Frozen):
    def test_two_at_once(self):
        ad = self.ad()
        with patch.object(InstagramPost.objects, 'create', side_effect=IntegrityError):
            self.assertIsNone(service.request_publish(ad))

    def test_only_a_queued_post_is_sent(self):
        for photo, sent in ((True, True), (False, False)):
            with self.subTest(photo=photo), patch('instagram.service._schedule') as schedule:
                post = service.request_publish(self.ad(photo=photo), manual=True)
                self.assertEqual((post.status, schedule.called), (S.QUEUED if sent else S.SKIPPED, sent))

    @override_settings(INSTAGRAM_REPOST_COOLDOWN_HOURS=10)
    def test_too_early_to_post_again(self):
        ad = self.ad()
        self.row(S.DELETED, ad=ad, publish_started_at=self.now - timedelta(hours=1))
        self.assertIsNone(service.request_publish(ad))
        self.assertEqual(service.request_publish(ad, manual=True).reason, service.REASON_COOLDOWN)

    def test_limit_of_the_day_and_the_pause(self):
        for hours in (1, 2):
            self.row(S.POSTED, publish_started_at=self.now - timedelta(hours=hours))
        self.row(S.POSTED, publish_started_at=self.now - timedelta(hours=24))
        for limit, reached in ((1, True), (2, True), (3, False)):
            with self.subTest(limit=limit), override_settings(INSTAGRAM_DAILY_LIMIT=limit):
                self.assertIs(service._limit_reached(), reached)
        for shift, paused in ((0, ''), (1, service.REASON_PAUSED)):
            InstagramSettings.objects.update(paused_until=self.now + timedelta(seconds=shift))
            with self.subTest(shift=shift):
                self.assertEqual(service._global_blocker(self.ad()), paused)

    def test_what_a_removal_does(self):
        for status, moved, scheduled in ((S.QUEUED, S.SKIPPED, False), (S.POSTED, S.DELETING, True), (S.MANUAL_DELETE, S.DELETING, True), (S.UNKNOWN, S.UNKNOWN, False)):
            post = self.row(status)
            with self.subTest(status=status), patch('instagram.service._schedule') as schedule:
                service.request_removal(post, 'x', hold=True)
                self.assertEqual((self.after(post).status, post.held, schedule.called), (moved, True, scheduled))

    def test_a_held_post_is_removed_only_when_it_is_there(self):
        for status, reason in ((S.POSTED, service.REASON_ADMIN), (S.QUEUED, None)):
            post = self.row(status, held=True)
            with self.subTest(status=status), patch('instagram.service.request_removal') as remove:
                service.check_post(post)
                self.assertEqual(remove.call_args and remove.call_args.args[1], reason)

    def test_moved_on_meanwhile(self):
        with patch('instagram.service._schedule') as schedule:
            service._wait(self.row(S.SKIPPED).pk, timedelta(0))
            schedule.assert_not_called()


class RepairTests(_Frozen):
    def test_a_worker_that_died(self):
        for minutes, processing, publishing in ((14, S.PROCESSING, S.PUBLISHING), (16, S.QUEUED, S.UNKNOWN)):
            posts = [self.row(S.PROCESSING), self.row(S.PUBLISHING)]
            InstagramPost.objects.filter(pk__in=[post.pk for post in posts]).update(updated_at=self.now - timedelta(minutes=minutes))
            service._release_stale()
            with self.subTest(minutes=minutes):
                self.assertEqual([self.after(post).status for post in posts], [processing, publishing])

    def recovered(self, **kw):
        post = self.row(S.MANUAL_DELETE, reason=service.REASON_TOKEN_REJECTED, media_id='m', **kw)
        service._recover_manual()
        return self.after(post).status, post.reason

    def test_the_token_works_again(self):
        self.assertEqual(self.recovered(), (S.POSTED, ''))
        self.assertEqual(self.recovered(held=True), (S.DELETING, service.REASON_ADMIN))
        for mark in ('0', 'zzz'):
            self.assertEqual(self.recovered(fingerprint=mark), (S.DELETING, service.REASON_NOT_ACTIVE))

    def test_the_token_does_not_work_yet(self):
        InstagramSettings.objects.update(rejected_token_hash=InstagramProvider().token_hash())
        self.assertEqual(self.recovered()[0], S.MANUAL_DELETE)
        InstagramSettings.objects.update(rejected_token_hash='')
        with override_settings(INSTAGRAM_ACCESS_TOKEN=''):
            self.assertEqual(self.recovered()[0], S.MANUAL_DELETE)

    def test_candidates(self):
        ad = self.ad()
        self.assertEqual(list(service._new_candidates()), [ad])
        for change in ({'enabled': False}, {'enabled': True, 'consent_from': None}):
            InstagramSettings.objects.update(**change)
            with self.subTest(change=change):
                self.assertEqual(list(service._new_candidates()), [])
        InstagramSettings.objects.update(consent_from=self.now - timedelta(days=1))
        with patch('instagram.service.c2c_enabled', return_value=False):
            self.assertEqual(list(service._new_candidates()), [])
        for old, new, wanted in ((S.FAILED, S.SKIPPED, True), (S.SKIPPED, S.FAILED, False)):
            InstagramPost.objects.all().delete()
            for status in (old, new):
                self.row(status, ad=ad)
            with self.subTest(old=old, new=new):
                self.assertEqual(ad in service._new_candidates(), wanted)

    def test_everything_due_is_continued(self):
        posts = [self.row(S.QUEUED), self.row(S.DELETING), self.row(S.QUEUED, next_step_at=self.now + timedelta(minutes=1))]
        with patch('instagram.service._schedule') as schedule:
            service.reconcile()
        self.assertEqual({call.args[0] for call in schedule.call_args_list}, {posts[0].pk, posts[1].pk})


class SignalTests(_Frozen):
    def saved(self, ad, **kw):
        with patch('instagram.tasks.sync_listing.delay') as task, self.captureOnCommitCallbacks(execute=True):
            signals.on_local_listing_saved(type(ad), ad, **kw)
        return task.called

    def test_when_an_ad_is_looked_at(self):
        ad = self.ad()
        tracked = next(iter(signals._TRACKED))
        for kw, looked in (({}, True), ({'raw': True}, False), ({'update_fields': [tracked]}, True), ({'update_fields': ['views_count']}, False),
                           ({'raw': True, 'update_fields': [tracked]}, False)):
            with self.subTest(kw=kw):
                self.assertIs(self.saved(ad, **kw), looked)

    def test_which_ads(self):
        ad = self.ad()
        for status, enabled, posted, looked in (('active', True, False, True), ('active', False, False, False), ('hidden', True, False, False),
                                                ('hidden', False, True, True), ('active', False, True, True)):
            InstagramSettings.objects.update(enabled=enabled)
            InstagramPost.objects.all().delete()
            if posted:
                self.row(S.POSTED, ad=ad)
            ad.status = status
            with self.subTest(status=status, enabled=enabled, posted=posted):
                self.assertIs(self.saved(ad), looked)

    def test_a_broken_table_does_not_stop_the_deletion_of_an_ad(self):
        with patch('instagram.signals.InstagramPost.objects.filter', side_effect=DatabaseError), self.assertLogs('instagram', 'ERROR'):
            signals.on_local_listing_deleted(None, self.ad())


class AnswerTests(SimpleTestCase):
    @override_settings(INSTAGRAM_ACCESS_TOKEN='x', IG_USER_ID='1')
    def test_what_an_answer_means(self):
        def ask(status, body):
            kind = {'text': body} if isinstance(body, str) else {'json': body}
            with patch('instagram.provider.httpx.request', return_value=httpx.Response(status, **kind)), \
                    patch('instagram.provider.record_error'), patch('instagram.provider.record_success'):
                return RealInstagramProvider()._request('GET', 'x')
        self.assertEqual(ask(200, {'id': '1'}), {'id': '1'})
        self.assertEqual(ask(399, {'id': '1'}), {'id': '1'})
        for status, body, error in ((200, 'not json', NetworkError), (200, [], NetworkError), (500, {}, NetworkError), (501, {}, NetworkError),
                                    (499, {}, ApiError), (400, {}, ApiError), (401, {}, ApiError), (200, {'error': 'x'}, ApiError)):
            with self.subTest(status=status, body=body), self.assertRaises(error) as refused:
                ask(status, body)
            if error is ApiError:
                self.assertEqual((refused.exception.code, refused.exception.subcode), (0, 0))

    def test_size_of_the_photo(self):
        import io

        from PIL import Image
        for size, expected in (((800, 600), (800, 600)), ((400, 2000), None), ((3000, 500), None)):
            picture = Image.open(io.BytesIO(content.instagram_jpeg(io.BytesIO(image_bytes(size, color='red')))))
            with self.subTest(size=size):
                if expected:
                    self.assertEqual(picture.size, expected)
                self.assertTrue(content.MIN_RATIO <= picture.width / picture.height <= content.MAX_RATIO)
                middle = picture.convert('RGB').getpixel((picture.width // 2, picture.height // 2))
                self.assertGreater(middle[0] - middle[1], 200)
                corner = picture.convert('RGB').getpixel((0, 0))
                self.assertEqual(min(corner) > 240, expected is None)
