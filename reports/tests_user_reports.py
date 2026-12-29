"""9.26: complaints about a person, the moderator's decisions and the reading of a reported dialog."""
from unittest import mock

from django.contrib.auth.models import Permission
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from audit.models import AuditAction, AuditLog
from local_listings.moderation_notify import DEFERRED, REPORT, USER_REPORT, notify_moderators
from messaging.models import Conversation
from messaging.services import get_or_create_conversation
from notifications.models import Notification
from services.models import ProReview, ServiceRequest
from tests.base import CleanCacheTestCase
from tests.factories import (
    auth_client,
    make_listing,
    make_local_listing,
    make_moderator,
    make_photo,
    make_pro,
    make_staff,
    make_user,
    make_vehicle,
)
from users.export import build_user_export
from users.services import anonymize_user, assign_role

from .models import Report
from .services import close_listing_reports, close_report

URL = '/api/v1/reports/users/'
CHANGELIST = '/admin/reports/report/'
SEND = 'integrations.tasks.send_notification.delay'


def dialogue_url(report):
    return reverse('admin:reports_report_dialogue', args=[report.pk])


class Setup(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.buyer = make_user('buyer-rep@test.com', first_name='Богдан')
        self.seller = make_user('seller-rep@test.com')
        self.listing = make_local_listing(self.seller)
        self.conv, _, _ = get_or_create_conversation(self.seller.__class__.objects.get(pk=self.buyer.pk), 'local',
                                                     self.listing.pk, 'Секретний текст діалогу')
        self.client_ = auth_client(self.buyer)

    def complain(self, client=None, **data):
        data.setdefault('reason', 'fraud')
        if 'user' not in data:
            data.setdefault('conversation', self.conv.pk)
        with mock.patch(SEND), self.captureOnCommitCallbacks(execute=True):
            return (client or self.client_).post(URL, data, format='json')

    def types(self, user):
        return list(Notification.objects.filter(user=user).order_by('pk').values_list('type', flat=True))


class UserReportApiTests(Setup):
    def test_guest_gets_401(self):
        self.assertEqual(APIClient().post(URL, {}, format='json').status_code, 401)

    @override_settings(EMAIL_VERIFICATION_REQUIRED=True)
    def test_unverified_email_gets_403(self):
        response = self.complain(auth_client(make_user(verified=False)))
        self.assertEqual(response.status_code, 403)

    def test_dialog_complaint_names_the_other_side(self):
        self.assertEqual(self.complain().status_code, 201)
        report = Report.objects.get()
        self.assertEqual((report.reporter, report.reported_user, report.conversation),
                         (self.buyer, self.seller, self.conv))

    def test_the_seller_complains_about_the_buyer(self):
        self.assertEqual(self.complain(auth_client(self.seller)).status_code, 201)
        self.assertEqual(Report.objects.get().reported_user, self.buyer)

    def test_stranger_gets_404_for_the_dialog(self):
        response = self.complain(auth_client(make_user()))
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Report.objects.exists())

    def test_company_channel_cannot_be_reported(self):
        listing = make_listing(make_vehicle(), make_user())
        conv = Conversation.objects.create(initiator=self.buyer, imported_listing=listing)
        conv.participants.set([self.buyer, self.seller])
        self.assertEqual(self.complain(conversation=conv.pk).status_code, 400)

    def test_seller_page_complaint(self):
        self.assertEqual(self.complain(user=self.seller.pk).status_code, 201)
        self.assertIsNone(Report.objects.get().conversation)

    def test_account_without_a_public_page_is_404(self):
        self.assertEqual(self.complain(user=make_user().pk).status_code, 404)
        with override_settings(C2C_PUBLIC_POSTING_ENABLED=False):
            self.assertEqual(self.complain(user=self.seller.pk).status_code, 404)

    def test_not_about_oneself(self):
        response = self.complain(user=self.buyer.pk)
        self.assertEqual(response.status_code, 400)
        self.assertIn('Не можна поскаржитися на себе.', str(response.data))

    def test_exactly_one_target(self):
        self.assertEqual(self.complain(user=self.seller.pk, conversation=self.conv.pk).status_code, 400)
        self.assertEqual(self.client_.post(URL, {'reason': 'spam'}, format='json').status_code, 400)

    def test_reasons(self):
        self.assertEqual(self.complain(reason='duplicate').status_code, 400)
        self.assertEqual(self.complain(reason='other').status_code, 400)
        self.assertEqual(self.complain(reason='other', comment='Вимагає передоплату').status_code, 201)
        Report.objects.all().delete()
        self.assertEqual(self.complain(reason='insult').status_code, 201)

    def test_insults_are_not_a_reason_against_an_ad(self):
        response = auth_client(make_user()).post(
            '/api/v1/reports/', {'listing': self.listing.pk, 'reason': 'insult'}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_every_order_of_repeats_gets_the_same_answer(self):
        dialog, page = {}, {'user': self.seller.pk}
        for places in ((dialog, dialog), (page, page), (dialog, page, page), (page, dialog, dialog)):
            with self.subTest(places):
                Report.objects.all().delete()
                cache.clear()  # the limit of complaints
                for target in places:
                    response = self.complain(reason='spam', comment='те саме', **target)
                    self.assertEqual(response.status_code, 201)
                    self.assertEqual(response.data, {'reason': 'spam', 'comment': 'те саме'})
                self.assertEqual(Report.objects.count(), 1)

    def test_a_complaint_from_another_place_is_merged_without_telling(self):
        self.complain(user=self.seller.pk, comment='перший')
        response = self.complain(reason='spam', comment='другий')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data, {'reason': 'spam', 'comment': 'другий'})
        report = Report.objects.get()
        self.assertEqual((report.conversation, report.from_seller_page), (self.conv, True))
        self.assertIn('перший', report.comment)
        self.assertIn('другий', report.comment)
        [row] = self.client_.get(reverse('report-mine')).data['results']
        self.assertEqual(row['target']['url'], f'/sellers/{self.seller.pk}')

    def test_a_seller_page_complaint_after_a_dialog_one_adds_no_link(self):
        self.complain()
        response = self.complain(user=self.seller.pk, reason='spam', comment='зі сторінки')
        self.assertEqual(response.status_code, 201)
        self.complain(user=self.seller.pk, reason='spam', comment='зі сторінки')
        report = Report.objects.get()
        self.assertEqual(report.comment.count('зі сторінки'), 1)
        self.assertFalse(report.from_seller_page)
        [row] = self.client_.get(reverse('report-mine')).data['results']
        self.assertEqual(row['target']['url'], '')

    def test_a_dialog_is_added_to_the_open_complaint_as_evidence(self):
        self.complain(user=self.seller.pk)
        self.assertEqual(self.complain().status_code, 201)
        self.assertEqual(Report.objects.get().conversation, self.conv)

    def test_own_limit(self):
        other = make_user()
        make_local_listing(other)
        rates = {**SimpleRateThrottle.THROTTLE_RATES, 'user_reports': '1/hour'}
        with mock.patch.object(SimpleRateThrottle, 'THROTTLE_RATES', rates):
            self.assertEqual(self.complain().status_code, 201)
            refused = self.complain(user=other.pk)
            ad = self.client_.post(
                '/api/v1/reports/', {'listing': self.listing.pk, 'reason': 'spam'}, format='json')
        self.assertEqual(refused.status_code, 429)
        self.assertEqual(refused.data['detail'], 'Забагато скарг, спробуйте пізніше.')
        self.assertEqual(ad.status_code, 201)

    def test_moderators_learn_of_it_and_the_reported_person_does_not(self):
        moderator = make_moderator()
        Notification.objects.all().delete()
        self.complain(reason='other', comment='МАРКЕР-СКАРГИ')
        self.assertEqual(self.types(moderator), ['user_report_new'])
        self.assertEqual(self.types(self.seller), [])
        self.assertNotIn('МАРКЕР-СКАРГИ', str(build_user_export(self.seller)))
        self.assertIn('МАРКЕР-СКАРГИ', str(build_user_export(self.buyer)))

    def test_export_and_account_deletion_keep_the_complaint(self):
        self.complain()
        [filed] = build_user_export(self.buyer)['reports_filed']
        self.assertEqual(filed['conversation_id'], self.conv.pk)
        anonymize_user(self.seller)
        anonymize_user(self.buyer)
        self.assertEqual(Report.objects.get().conversation, self.conv)


class ModeratorTests(Setup):
    def setUp(self):
        super().setUp()
        self.moderator = make_moderator()
        self.other_reporter = make_user()
        make_local_listing(self.other_reporter)
        self.complain()
        self.report = Report.objects.get()
        self.complain(auth_client(self.other_reporter), user=self.seller.pk, reason='spam')
        self.second = Report.objects.exclude(pk=self.report.pk).get()
        Notification.objects.all().delete()

    def act(self, action, reports, user=None, **extra):
        self.client.force_login(user or self.moderator)
        with mock.patch(SEND), self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                CHANGELIST, {'action': action, '_selected_action': [r.pk for r in reports], **extra})

    def statuses(self):
        return list(Report.objects.order_by('pk').values_list('status', 'decision'))

    def test_moderator_reads_the_dialog_and_every_opening_is_logged(self):
        self.client.force_login(self.moderator)
        response = self.client.get(dialogue_url(self.report))
        self.assertContains(response, 'Секретний текст діалогу')
        self.client.get(dialogue_url(self.report))
        rows = AuditLog.objects.filter(action=AuditAction.REPORT_DIALOGUE_VIEW)
        self.assertEqual(rows.count(), 2)
        self.assertEqual((rows[0].actor, rows[0].target_id, rows[0].after['conversation']),
                         (self.moderator, str(self.report.pk), self.conv.pk))

    def test_only_that_dialog_is_shown(self):
        get_or_create_conversation(self.other_reporter, 'local', self.listing.pk, 'Чужа розмова')
        self.client.force_login(self.moderator)
        self.assertNotContains(self.client.get(dialogue_url(self.report)), 'Чужа розмова')

    def test_photos_are_shown_inline(self):
        from messaging.models import MessageImage
        MessageImage.objects.create(
            message=self.conv.messages.get(), image=make_photo(), thumbnail=make_photo(seed=2))
        self.client.force_login(self.moderator)
        self.assertContains(self.client.get(dialogue_url(self.report)), 'data:image/jpeg;base64,')

    def test_guest_user_and_staff_without_the_right_are_refused(self):
        url = dialogue_url(self.report)
        self.assertEqual(self.client.get(url).status_code, 302)  # the admin login page
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(url).status_code, 302)
        staff = make_staff()
        self.client.force_login(staff)
        self.assertEqual(self.client.get(url).status_code, 403)
        staff.user_permissions.add(Permission.objects.get(codename='view_report'))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.REPORT_DIALOGUE_VIEW).exists())

    def test_no_dialog_without_an_open_complaint_that_names_one(self):
        self.client.force_login(self.moderator)
        self.assertEqual(self.client.get(dialogue_url(self.second)).status_code, 404)
        Report.objects.filter(pk=self.report.pk).update(status=Report.Status.DISMISSED)
        self.assertEqual(self.client.get(dialogue_url(self.report)).status_code, 404)

    def outcome(self):
        notice = Notification.objects.get(user=self.buyer, type='report_reviewed')
        return notice.text, notice.link

    def test_the_reporter_is_told_that_nothing_was_found(self):
        self.act('dismiss_report', [self.report])
        self.assertEqual(self.outcome(), ('Порушень не знайшли. Якщо не згодні, напишіть нам.', '/contacts'))

    def test_the_reporter_is_told_of_measures_without_what_they_were(self):
        self.act('warn_reported_user', [self.report], apply='1', reason='Грубе спілкування')
        self.assertEqual(self.outcome(), ('Ми вжили заходів. Якщо порушення триває, напишіть нам.', '/contacts'))
        warning = Notification.objects.get(user=self.seller, type='account_warning')
        self.assertEqual(warning.link, '/rules')
        self.assertIn('Причина: Грубе спілкування. Перегляньте правила', warning.text)

    def test_rejection_closes_only_the_selected_one(self):
        self.act('dismiss_report', [self.report])
        self.assertEqual(self.statuses(), [('dismissed', 'rejected'), ('new', '')])
        self.assertEqual(self.types(self.buyer), ['report_reviewed'])
        self.assertEqual(self.types(self.seller), [])

    def test_warning_closes_all_and_tells_both_sides_without_names(self):
        mail.outbox.clear()
        self.act('warn_reported_user', [self.report], apply='1', reason='Грубе спілкування')
        self.assertEqual(self.statuses(), [('reviewed', 'warning')] * 2)
        self.assertEqual(self.types(self.seller), ['account_warning'])
        self.assertEqual(self.types(self.buyer), ['report_reviewed'])
        self.assertEqual(self.types(self.other_reporter), ['report_reviewed'])
        notice = Notification.objects.get(user=self.seller)
        self.assertIn('Грубе спілкування', notice.text)
        [letter] = [m for m in mail.outbox if self.seller.email in m.to]
        for secret in (self.buyer.email, 'Богдан', self.other_reporter.email):
            self.assertNotIn(secret, notice.title + notice.text + letter.body)
        row = AuditLog.objects.get(action=AuditAction.USER_WARN)
        self.assertEqual((row.actor, row.target_id, row.reason),
                         (self.moderator, str(self.seller.pk), 'Грубе спілкування'))
        self.seller.refresh_from_db()
        self.assertFalse(self.seller.is_banned)

    def test_warning_needs_a_reason_and_the_right(self):
        self.act('warn_reported_user', [self.report], apply='1', reason='')
        viewer = make_staff()
        viewer.user_permissions.add(*Permission.objects.filter(codename__in=['view_report', 'change_report']))
        self.act('warn_reported_user', [self.report], user=viewer, apply='1', reason='Причина')
        self.assertEqual(self.statuses(), [('new', '')] * 2)
        self.assertEqual(self.types(self.seller), [])

    def test_block_uses_the_account_block_and_closes_all(self):
        self.act('ban_reported_user', [self.report], apply='1', reason='Шахрайство')
        self.assertEqual(self.statuses(), [('reviewed', 'blocked')] * 2)
        self.seller.refresh_from_db()
        self.assertEqual(self.seller.blocks.get().reason, 'Шахрайство')
        self.assertEqual(self.types(self.other_reporter), ['report_reviewed'])
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.USER_BLOCK).exists())

    @override_settings(USER_REPORT_ATTENTION_THRESHOLD=2)
    def test_many_complaints_only_mark_the_person(self):
        self.client.force_login(self.moderator)
        self.assertContains(self.client.get(CHANGELIST), 'Скаржаться різні люди: 2')
        with override_settings(USER_REPORT_ATTENTION_THRESHOLD=3):
            self.assertNotContains(self.client.get(CHANGELIST), 'Скаржаться різні люди')
        self.seller.refresh_from_db()
        self.assertTrue(self.seller.is_active)
        self.assertFalse(self.seller.is_banned)

    def test_queue_has_no_query_per_row(self):
        self.client.force_login(self.moderator)

        def queries():
            with CaptureQueriesContext(connection) as ctx:
                self.client.get(CHANGELIST)
            return len(ctx)

        before = queries()
        for _ in range(3):
            Report.objects.create(reporter=make_user(), reported_user=make_user(), conversation=self.conv,
                                  reason='spam')
        self.assertEqual(queries(), before)

class DialogueEvidenceTests(Setup):
    """A dialog attached to a complaint: what of it a moderator reads, and what of the complaint is kept."""

    def setUp(self):
        super().setUp()
        self.moderator = make_moderator()

    def page(self, query=''):
        self.client.force_login(self.moderator)
        response = self.client.get(dialogue_url(Report.objects.get()) + query)
        self.assertEqual(response.status_code, 200)
        return response

    def say(self, text):
        return self.conv.messages.create(sender=self.seller, text=text)

    def test_messages_written_after_the_complaint_are_not_shown(self):
        self.complain()
        self.say('ПІЗНІШЕ')
        response = self.page()
        self.assertContains(response, 'Секретний текст діалогу')
        self.assertContains(response, 'Пізніші не видно')
        self.assertNotContains(response, 'ПІЗНІШЕ')

    def test_the_moment_is_that_of_attaching_the_dialog_to_an_open_complaint(self):
        self.complain(user=self.seller.pk, reason='spam')
        self.say('ДО ДОДАВАННЯ')
        self.complain()
        self.say('ПІЗНІШЕ')
        response = self.page()
        self.assertContains(response, 'ДО ДОДАВАННЯ')
        self.assertNotContains(response, 'ПІЗНІШЕ')

    def test_adding_the_dialog_keeps_the_new_reason_and_comment(self):
        self.complain(user=self.seller.pk, reason='spam', comment='Перше')
        self.complain(reason='insult', comment='Друге')
        report = Report.objects.get()
        self.assertEqual((report.reason, report.comment), ('spam', 'Перше\n---\nОбрази: Друге'))

    @override_settings(REPORT_COMMENT_MAX_LENGTH=30)
    def test_a_long_first_comment_gives_way_to_the_new_one(self):
        self.complain(user=self.seller.pk, reason='spam', comment='а' * 30)
        self.complain(reason='insult', comment='Друге')
        comment = Report.objects.get().comment
        self.assertEqual(len(comment), 30)
        self.assertTrue(comment.endswith('\n---\nОбрази: Друге'), comment)

    def test_thirty_messages_a_page(self):
        for i in range(30):
            self.say(f'Повідомлення {i}')
        self.complain()
        self.assertNotContains(self.page(), 'Секретний текст діалогу')
        self.assertContains(self.page('?p=2'), 'Секретний текст діалогу')

    def test_a_photo_that_cannot_be_read_is_said_to_be_unavailable(self):
        from messaging.models import MessageImage
        MessageImage.objects.create(
            message=self.conv.messages.get(), image=make_photo(), thumbnail=make_photo(seed=2))
        self.complain()
        with mock.patch('django.db.models.fields.files.FieldFile.open', side_effect=RuntimeError('storage')):
            with self.assertLogs('reports.admin', 'WARNING'):
                self.assertContains(self.page(), 'Фото недоступне')
        MessageImage.objects.update(thumbnail='message_photos/thumbs/gone.jpg')
        with self.assertLogs('reports.admin', 'WARNING'):
            self.assertContains(self.page(), 'Фото недоступне')
        MessageImage.objects.update(thumbnail='')
        with self.assertLogs('reports.admin', 'WARNING'):
            self.assertContains(self.page(), 'Фото недоступне')


class InterestedModeratorTests(Setup):
    """A moderator with a side in a complaint neither sees nor decides it."""

    def setUp(self):
        super().setUp()
        self.complain(reason='other', comment='Коментар до скарги')
        self.report = Report.objects.get()

    def make_moderator_of(self, user):
        assign_role(user, 'moderator')
        user.refresh_from_db()
        return user

    def ad_report(self, owner, reporter=None):
        return Report.objects.create(
            reporter=reporter or make_user(), listing=make_local_listing(owner), reason='fraud')

    def act(self, user, action, report, **extra):
        self.client.force_login(user)
        with mock.patch(SEND), self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                CHANGELIST, {'action': action, '_selected_action': [report.pk], **extra}, follow=True)

    def assert_hidden_from(self, user, report):
        self.client.force_login(user)
        listed = self.client.get(CHANGELIST)
        self.assertEqual(listed.status_code, 200)
        self.assertNotIn(report, listed.context['cl'].result_list)
        self.assertEqual(self.client.get(reverse('admin:reports_report_change', args=[report.pk])).status_code, 302)
        if report.conversation_id:
            self.assertEqual(self.client.get(dialogue_url(report)).status_code, 404)
        self.act(user, 'dismiss_report', report)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.NEW)

    def test_the_reported_person(self):
        self.assert_hidden_from(self.make_moderator_of(self.seller), self.report)

    def test_the_complainant(self):
        self.assert_hidden_from(self.make_moderator_of(self.buyer), self.report)

    def test_the_owner_of_the_reported_ad(self):
        moderator = make_moderator()
        self.assert_hidden_from(moderator, self.ad_report(moderator))

    def test_a_superuser_sees_but_does_not_decide_a_complaint_against_themselves(self):
        boss = make_staff(superuser=True)
        for report in (
            Report.objects.create(reporter=make_user(), reported_user=boss, reason='spam'), self.ad_report(boss),
        ):
            self.client.force_login(boss)
            self.assertIn(report, self.client.get(CHANGELIST).context['cl'].result_list)
            for action in ('dismiss_report', 'warn_reported_user', 'ban_reported_user', 'hide_listing'):
                response = self.act(boss, action, report, apply='1', reason='Причина')
                self.assertContains(response, 'вирішує інший модератор')
                report.refresh_from_db()
                self.assertEqual(report.status, Report.Status.NEW, action)
            change = reverse('admin:reports_report_change', args=[report.pk])
            self.assertEqual(self.client.post(change, {}).status_code, 403)
            self.assertEqual(
                self.client.get(reverse('admin:reports_report_delete', args=[report.pk])).status_code, 403)
            self.act(boss, 'delete_selected', report, post='yes')
            self.assertTrue(Report.objects.filter(pk=report.pk).exists())

    def test_in_a_mixed_selection_only_the_others_are_decided_or_deleted(self):
        boss = make_staff(superuser=True)
        against = Report.objects.create(reporter=make_user(), reported_user=boss, reason='spam')

        def both(action, **extra):
            self.client.force_login(boss)
            with mock.patch(SEND), self.captureOnCommitCallbacks(execute=True):
                return self.client.post(
                    CHANGELIST, {'action': action, '_selected_action': [against.pk, self.report.pk], **extra})

        both('dismiss_report')
        against.refresh_from_db()
        self.report.refresh_from_db()
        self.assertEqual((against.status, self.report.status), ('new', 'dismissed'))
        both('delete_selected', post='yes')  # Django refuses the whole set when one of it may not be deleted
        self.assertEqual(Report.objects.count(), 2)

    def test_a_superuser_may_answer_their_own_complaint(self):
        boss = make_staff(superuser=True)
        mine = Report.objects.create(reporter=boss, reported_user=self.seller, reason='spam')
        self.act(boss, 'warn_reported_user', self.report, apply='1', reason='Причина')
        mine.refresh_from_db()
        self.assertEqual(mine.status, Report.Status.REVIEWED)

    def test_one_decision_leaves_the_moderators_own_complaint_to_another(self):
        moderator = make_moderator()
        mine = Report.objects.create(reporter=moderator, reported_user=self.seller, reason='spam')
        for action in ('warn_reported_user', 'ban_reported_user'):
            Report.objects.filter(pk=self.report.pk).update(status=Report.Status.NEW)
            self.act(moderator, action, self.report, apply='1', reason='Причина')
            mine.refresh_from_db()
            self.assertEqual(mine.status, Report.Status.NEW, action)

    def test_approving_an_ad_does_not_answer_complaints_of_an_interested_moderator(self):
        boss, moderator = make_staff(superuser=True), make_moderator()
        against_boss = self.ad_report(boss)
        by_moderator = self.ad_report(self.seller, reporter=moderator)
        other = Report.objects.create(reporter=make_user(), listing=by_moderator.listing, reason='spam')
        with mock.patch(SEND):
            close_listing_reports(against_boss.listing, boss)
            close_listing_reports(by_moderator.listing, moderator)
        for report, status in ((against_boss, 'new'), (by_moderator, 'new'), (other, 'reviewed')):
            report.refresh_from_db()
            self.assertEqual(report.status, status)

    def test_nobody_with_a_side_is_told(self):
        owner, reporter, bystander = make_moderator(), make_moderator(), make_moderator()
        Notification.objects.all().delete()
        report = self.ad_report(owner, reporter=reporter)
        for kind, obj in ((REPORT, report), (DEFERRED, report.listing), (USER_REPORT, Report.objects.create(
                reporter=reporter, reported_user=owner, reason='spam'))):
            with mock.patch(SEND) as send, self.captureOnCommitCallbacks(execute=True):
                notify_moderators(kind, obj)
            self.assertEqual({c.args[0] for c in send.call_args_list}, {bystander.pk}, kind)
        self.assertEqual(self.types(owner) + self.types(reporter), [])

    def test_a_reported_review_author_is_not_told(self):
        author = make_staff(superuser=True)
        master = make_pro()
        review = ProReview.objects.create(
            request=ServiceRequest.objects.create(
                author=author, master=master, category=master.services.get().category,
                contact_phone='+380671112233', consent_at=timezone.now(), status='done'),
            quality=5, politeness=5, punctuality=5, text='Добре')
        bystander = make_staff(superuser=True)
        Notification.objects.all().delete()
        response = auth_client(make_user()).post(
            f'/api/v1/services/reviews/{review.pk}/report/', {'reason': 'spam'}, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.types(bystander), ['service_moderation'])
        self.assertEqual(self.types(author), [])
        report = Report.objects.get(pro_review=review)
        self.client.force_login(author)
        self.assertIn(report, self.client.get(CHANGELIST).context['cl'].result_list)
        self.act(author, 'hide_pro_review', report)
        report.refresh_from_db()
        self.assertEqual(report.status, Report.Status.NEW)

    def test_a_decided_complaint_is_not_overwritten_and_nobody_is_told_twice(self):
        moderator = make_moderator()
        self.act(moderator, 'warn_reported_user', self.report, apply='1', reason='Причина')
        Notification.objects.all().delete()
        self.act(moderator, 'dismiss_report', self.report)
        self.report.refresh_from_db()
        self.assertEqual((self.report.status, self.report.decision), ('reviewed', 'warning'))
        self.assertEqual(self.types(self.buyer), [])
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.REPORT_DISMISS).exists())

    def test_a_stale_copy_cannot_decide_again(self):
        stale = Report.objects.get()
        Report.objects.update(status=Report.Status.DISMISSED)
        self.assertFalse(close_report(stale, make_moderator(), Report.Status.REVIEWED))
        self.assertEqual(Report.objects.get().status, Report.Status.DISMISSED)

    def test_blocking_from_a_complaint_about_a_review_blocks_its_author(self):
        master, author = make_pro(), make_user()
        review = ProReview.objects.create(
            request=ServiceRequest.objects.create(
                author=author, master=master, category=master.services.get().category,
                contact_phone='+380671112233', consent_at=timezone.now(), status='done'),
            quality=1, politeness=1, punctuality=1, text='Погано')
        report = Report.objects.create(reporter=master.user, pro_review=review, reason='insult')
        self.act(make_moderator(), 'ban_reported_user', report, apply='1', reason='Образи')
        author.refresh_from_db()
        master.user.refresh_from_db()
        report.refresh_from_db()
        self.assertEqual((author.is_banned, master.user.is_banned), (True, False))
        self.assertEqual((report.status, report.decision), ('reviewed', 'blocked'))

    def test_a_dismissed_complaint_does_not_hide_the_review(self):
        master = make_pro()
        review = ProReview.objects.create(
            request=ServiceRequest.objects.create(
                author=make_user(), master=master, category=master.services.get().category,
                contact_phone='+380671112233', consent_at=timezone.now(), status='done'),
            quality=5, politeness=5, punctuality=5, text='Добре')
        report = Report.objects.create(
            reporter=make_user(), pro_review=review, reason='spam', status=Report.Status.DISMISSED)
        self.act(make_staff(superuser=True), 'hide_pro_review', report)
        review.refresh_from_db()
        self.assertTrue(review.is_published)


class ReportStorageTests(Setup):
    def test_a_row_written_without_the_new_column_is_accepted(self):
        with connection.cursor() as cursor:
            cursor.execute(
                'INSERT INTO reports_report (reporter_id, listing_id, reason, comment, status, created_at) '
                "VALUES (%s, %s, 'spam', '', 'new', %s)", [self.buyer.pk, self.listing.pk, timezone.now()])
        self.assertEqual(Report.objects.get().decision, '')

    def test_the_loser_of_a_race_is_added_to_the_open_complaint(self):
        self.complain()
        seen = [Report.objects.none(), Report.objects.all()]  # nothing yet, then the row of the winner
        with mock.patch.object(Report.objects, 'select_for_update', side_effect=seen):
            response = self.complain(user=self.seller.pk, reason='spam', comment='другий')
        self.assertEqual(response.status_code, 201)
        self.assertIn('другий', Report.objects.get().comment)

    def test_another_integrity_error_is_not_called_a_duplicate(self):
        broken = IntegrityError('NOT NULL constraint failed')
        with mock.patch.object(Report.objects, 'create', side_effect=broken):
            with self.assertRaises(IntegrityError):
                self.complain()
        with mock.patch('rest_framework.serializers.ModelSerializer.create', side_effect=broken):
            with self.assertRaises(IntegrityError):
                self.client_.post('/api/v1/reports/', {'listing': self.listing.pk, 'reason': 'spam'}, format='json')
