"""Contact form (9.37): public sending, anti-spam, consent, admin-only reading, owner's alert, retention."""
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from site_settings.models import SiteSettings
from task_ledger.models import FailedTask
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_staff, make_user
from users.models import ConsentRecord
from users.services import anonymize_user

from .models import ContactMessage
from .tasks import ALERT_CACHE_KEY, announce_waiting, notify_owner_new_message, purge_old_messages

URL = '/api/v1/feedback/'
EXPORT_URL = '/api/v1/auth/me/export/'
ALERT = 'feedback.tasks._send_failed_task_alert'


def payload(**changes):
    data = {'name': 'Марія', 'reply_to': 'maria@example.com', 'topic': 'import',
            'text': 'Скільки коштує пригін?', 'consent': True}
    data.update(changes)
    return data


def make_message(**kw):
    defaults = dict(reply_to='a@example.com', topic='other', text='Текст', consent_at=timezone.now())
    defaults.update(kw)
    return ContactMessage.objects.create(**defaults)


@override_settings(CAPTCHA_PROVIDER='off', SITE_URL='https://site.test')
class SendMessageTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'feedback': '1000/hour'})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = APIClient()

    def send(self, client=None, **changes):
        with mock.patch(ALERT, return_value=True) as alert, self.captureOnCommitCallbacks(execute=True):
            response = (client or self.client).post(URL, payload(**changes), format='json')
        return response, alert

    def test_guest_message_is_stored_as_new(self):
        site = SiteSettings.load()
        site.legal_docs_version = '2026-01'
        site.save()
        response, _ = self.send()
        self.assertEqual(response.status_code, 204)
        message = ContactMessage.objects.get()
        self.assertEqual(
            (message.user, message.name, message.reply_to, message.topic, message.text, message.status,
             message.consent_doc_version),
            (None, 'Марія', 'maria@example.com', 'import', 'Скільки коштує пригін?', 'new', '2026-01'))
        self.assertIsNotNone(message.consent_at)
        self.assertEqual(ConsentRecord.objects.count(), 0)

    def test_signed_in_sender_is_linked_and_consent_is_journaled(self):
        user = make_user()
        response, _ = self.send(auth_client(user))
        self.assertEqual(response.status_code, 204)
        self.assertEqual(ContactMessage.objects.get().user, user)
        self.assertEqual(
            list(ConsentRecord.objects.values_list('user', 'document', 'method')),
            [(user.pk, 'privacy', 'contact_form')])

    def test_name_is_optional(self):
        response, _ = self.send(name='')
        self.assertEqual(response.status_code, 204)
        self.assertEqual(ContactMessage.objects.get().name, '')

    def test_phone_is_accepted_and_normalized(self):
        response, _ = self.send(reply_to='050 123 45 67')
        self.assertEqual(response.status_code, 204)
        self.assertEqual(ContactMessage.objects.get().reply_to, '+380501234567')

    def test_invalid_fields_are_rejected(self):
        cases = [
            ('consent', False), ('reply_to', 'maria@'), ('reply_to', 'call me'), ('reply_to', ''),
            ('topic', 'unknown'), ('text', ''), ('text', 'x' * 2001), ('text', 'a\x07b'), ('name', 'a\nb'),
        ]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                response, _ = self.send(**{field: value})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(list(response.json()), [field])
        self.assertEqual(ContactMessage.objects.count(), 0)

    def test_non_object_body_is_400(self):
        response = self.client.post(URL, ['x'], format='json')
        self.assertEqual(response.status_code, 400)

    def test_filled_honeypot_looks_sent_but_stores_nothing(self):
        response, alert = self.send(website='http://spam.example')
        self.assertEqual(response.status_code, 204)
        self.assertEqual(ContactMessage.objects.count(), 0)
        alert.assert_not_called()

    @override_settings(CAPTCHA_PROVIDER='honeypot')
    def test_without_captcha_token_is_rejected(self):
        response, _ = self.send()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['code'], 'captcha_failed')
        self.assertEqual(ContactMessage.objects.count(), 0)

    def test_captcha_without_cache_is_503(self):
        with mock.patch('feedback.views.require_captcha', side_effect=ConnectionError), \
                mock.patch('feedback.views._alert_once'):
            response, _ = self.send()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(ContactMessage.objects.count(), 0)

    def test_throttled_after_the_limit(self):
        with mock.patch.dict(SimpleRateThrottle.THROTTLE_RATES, {'feedback': '1/hour'}):
            self.send()
            response, _ = self.send()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(ContactMessage.objects.count(), 1)

    def test_owner_is_told_without_the_senders_data(self):
        _, alert = self.send()
        pk = ContactMessage.objects.get().pk
        alert.assert_called_once_with(
            f'📩 AUTOforYOU: нове звернення №{pk}, тема «Пригін авто».\n'
            f'Відкрити: https://site.test/admin/feedback/contactmessage/{pk}/change/',
            'AUTOforYOU: нове звернення з сайту', sync=True)

    def test_broker_outage_does_not_fail_the_request(self):
        with mock.patch('feedback.tasks.notify_owner_new_message.delay', side_effect=ConnectionError), \
                self.assertLogs('django.test', 'ERROR'), self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(URL, payload(), format='json')
        self.assertEqual(response.status_code, 204)

    def test_messages_cannot_be_read_through_the_api(self):
        make_message()
        response = auth_client(make_staff(superuser=True)).get(URL)
        self.assertEqual(response.status_code, 405)


@override_settings(SITE_URL='https://site.test', FAILED_TASK_ALERT_EMAIL='owner@example.com',
                   FAILED_TASK_ALERT_CHAT_ID='')
class AlertRateLimitTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch(ALERT, return_value=True)
        self.alert = patcher.start()
        self.addCleanup(patcher.stop)

    def arrive(self, **kw):
        message = make_message(**kw)
        notify_owner_new_message.apply(throw=False)
        return message

    def waiting(self):
        return ContactMessage.objects.filter(announced_at__isnull=True).count()

    def interval_passes(self):
        cache.delete(ALERT_CACHE_KEY)

    def test_messages_inside_the_interval_are_counted_in_the_next_notification(self):
        self.arrive()
        self.arrive(text='Секретний текст', reply_to='secret@example.com')
        last = self.arrive(topic='import')
        self.assertEqual((self.alert.call_count, self.waiting()), (1, 2))
        self.interval_passes()
        announce_waiting()
        self.assertEqual(
            self.alert.call_args.args[0],
            f'📩 AUTOforYOU: нових звернень: 2, останнє №{last.pk}, тема «Пригін авто».\n'
            'Відкрити: https://site.test/admin/feedback/contactmessage/?status__exact=new')
        self.assertEqual(self.waiting(), 0)

    def test_periodic_run_is_silent_without_waiting_messages(self):
        self.arrive()
        self.interval_passes()
        announce_waiting()
        self.assertEqual(self.alert.call_count, 1)

    def test_answered_message_is_not_announced(self):
        make_message(status='answered')
        announce_waiting()
        self.alert.assert_not_called()

    @override_settings(FEEDBACK_ALERT_INTERVAL_MINUTES=7)
    def test_interval_comes_from_the_setting(self):
        with mock.patch('feedback.tasks.cache.add', return_value=True) as add:
            self.arrive()
        add.assert_called_once_with(ALERT_CACHE_KEY, 1, timeout=420)

    def test_cache_outage_still_notifies(self):
        with mock.patch('feedback.tasks.cache.add', side_effect=ConnectionError):
            self.arrive()
            self.arrive()
        self.assertEqual((self.alert.call_count, self.waiting()), (2, 0))

    def test_failed_delivery_waits_for_the_interval_without_retries(self):
        self.alert.return_value = False
        self.arrive()
        announce_waiting()
        self.assertEqual((self.alert.call_count, self.waiting(), FailedTask.objects.count()), (1, 1, 0))

    def test_undelivered_message_is_sent_by_the_periodic_run_after_the_interval(self):
        self.alert.return_value = False
        self.arrive()
        self.alert.return_value = True
        self.interval_passes()
        announce_waiting()
        self.assertEqual((self.alert.call_count, self.waiting()), (2, 0))

    def test_task_queued_by_the_older_code_runs(self):
        message = make_message()
        notify_owner_new_message.apply(args=[message.pk], throw=True)
        self.assertEqual(self.waiting(), 0)

    def test_periodic_task_is_scheduled(self):
        entry = settings.CELERY_BEAT_SCHEDULE['announce-feedback']
        self.assertEqual(entry['task'], announce_waiting.name)


@override_settings(SITE_URL='https://site.test', FAILED_TASK_ALERT_EMAIL='owner@example.com',
                   FAILED_TASK_ALERT_CHAT_ID='', EMAIL_MODE='real', DEFAULT_FROM_EMAIL='site@autoforyou.test',
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class AlertEmailDeliveryTests(CleanCacheTestCase):
    """Email is the only channel: a message is announced only when the letter has left."""

    def announce(self) -> ContactMessage:
        message = make_message()
        announce_waiting()
        message.refresh_from_db()
        return message

    def test_delivered_letter_marks_the_message(self):
        self.assertIsNotNone(self.announce().announced_at)
        self.assertEqual([letter.to for letter in mail.outbox], [['owner@example.com']])

    def test_failed_letter_leaves_the_message_waiting(self):
        with mock.patch('integrations.email.EmailMessage.send', side_effect=OSError('smtp down')), \
                mock.patch('integrations.tasks.send_email_task.delay') as queue:
            message = self.announce()
        self.assertIsNone(message.announced_at)
        queue.assert_not_called()


class AdminAccessTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.message = make_message(text='Секретний текст')
        self.list_url = reverse('admin:feedback_contactmessage_changelist')
        self.change_url = reverse('admin:feedback_contactmessage_change', args=[self.message.pk])

    def get(self, user=None):
        if user:
            self.client.force_login(user)
        return self.client.get(self.change_url)

    def grant(self, user, *codenames):
        user.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='feedback', codename__in=codenames))

    def test_guest_is_sent_to_the_admin_login(self):
        response = self.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url.split('?')[0], reverse('admin:login'))

    def test_ordinary_user_is_sent_to_the_admin_login(self):
        response = self.get(make_user())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url.split('?')[0], reverse('admin:login'))

    def test_staff_without_permission_is_403(self):
        staff = make_staff()
        self.assertEqual(self.get(staff).status_code, 403)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)

    def test_staff_with_permission_reads_and_changes_only_the_status(self):
        staff = make_staff()
        self.grant(staff, 'view_contactmessage', 'change_contactmessage')
        self.assertContains(self.get(staff), 'Секретний текст')
        response = self.client.post(self.change_url, {'status': 'answered', 'text': 'підміна'})
        self.assertEqual(response.status_code, 302)
        self.message.refresh_from_db()
        self.assertEqual((self.message.status, self.message.text), ('answered', 'Секретний текст'))

    def test_nobody_adds_messages_by_hand(self):
        self.client.force_login(make_staff(superuser=True))
        response = self.client.get(reverse('admin:feedback_contactmessage_add'))
        self.assertEqual(response.status_code, 403)

    def test_name_in_the_admin_log_holds_no_personal_data(self):
        self.assertEqual(str(self.message), f'Звернення №{self.message.pk}')


class PersonalDataTests(CleanCacheTestCase):
    def test_export_holds_only_own_messages(self):
        user = make_user()
        make_message(user=user, text='Моє')
        make_message(user=make_user(), text='Чуже')
        make_message(text='Гостьове')
        data = auth_client(user).get(EXPORT_URL).json()
        self.assertEqual([row['text'] for row in data['contact_messages']], ['Моє'])

    def test_account_removal_deletes_own_messages_only(self):
        user = make_user()
        make_message(user=user)
        guest = make_message()
        anonymize_user(user)
        self.assertEqual(list(ContactMessage.objects.all()), [guest])


class RetentionTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.old = make_message()
        self.fresh = make_message()
        ContactMessage.objects.filter(pk=self.old.pk).update(created_at=timezone.now() - timedelta(days=31))

    @override_settings(FEEDBACK_RETENTION_DAYS=30)
    def test_messages_older_than_the_period_are_deleted(self):
        self.assertEqual(purge_old_messages(), 1)
        self.assertEqual(list(ContactMessage.objects.all()), [self.fresh])

    @override_settings(FEEDBACK_RETENTION_DAYS=0)
    def test_zero_keeps_everything(self):
        self.assertEqual(purge_old_messages(), 0)
        self.assertEqual(ContactMessage.objects.count(), 2)
