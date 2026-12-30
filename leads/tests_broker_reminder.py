"""A lead left unanswered is brought back to the broker once, without client data."""
from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from leads.models import Lead
from leads.tasks import alert_unanswered_leads
from tests.base import CleanCacheTestCase
from tests.factories import make_lead

TG = 'telegram_bot.sender.send_message'
MAIL = 'integrations.email.send_email'
CONFIGURED = 'telegram_bot.provider.telegram_configured'
BROKER = '-100111'
OWNER = '-100999'
MARKERS = dict(name='Маркерне Імя', phone='+380671112233', email='marker@pii.test', comment='маркерний коментар')


@override_settings(TELEGRAM_BROKER_CHAT_ID=BROKER, BROKER_NOTIFY_EMAIL='broker@afy-mail.test',
                   FAILED_TASK_ALERT_CHAT_ID=OWNER, FAILED_TASK_ALERT_EMAIL='', LEAD_UNANSWERED_WARN_HOURS=2,
                   SITE_URL='https://afy.example')
class BrokerReminderTests(CleanCacheTestCase):
    def lead(self, number, hours):
        lead = make_lead(public_id=f'AFY-R-{number:04d}', **MARKERS)
        Lead.objects.filter(pk=lead.pk).update(created_at=timezone.now() - timedelta(hours=hours))
        return lead

    def run_task(self, broker_ok=True):
        """Returns (texts to the broker chat, texts to the owner chat, mail mock)."""
        def send(chat_id, text, **kwargs):
            return mock.Mock(ok=chat_id == OWNER or broker_ok)

        with mock.patch(TG, side_effect=send) as tg, mock.patch(MAIL, return_value={'queued': True}) as mail, \
                mock.patch(CONFIGURED, return_value=True):
            alert_unanswered_leads()
        texts = {chat: [c.args[1] for c in tg.call_args_list if c.args[0] == chat] for chat in (BROKER, OWNER)}
        return texts[BROKER], texts[OWNER], mail

    def test_reminder_goes_with_the_owner_alert_and_has_no_client_data(self):
        lead = self.lead(1, 3)
        broker, owner, mail = self.run_task()
        self.assertEqual((len(broker), len(owner)), (1, 1))
        self.assertIn(f'https://afy.example/broker/leads/{lead.pk}', broker[0])
        self.assertIn('AFY-R-0001', broker[0])
        for value in MARKERS.values():
            self.assertNotIn(value, broker[0])
        mail.assert_not_called()

    def test_a_lead_is_reminded_once_and_a_new_one_alone(self):
        self.lead(1, 3)
        self.run_task()
        self.lead(2, 3)
        broker, _owner, _mail = self.run_task()
        self.assertEqual(len(broker), 1)
        self.assertIn('AFY-R-0002', broker[0])
        self.assertNotIn('AFY-R-0001', broker[0])

    def test_young_lead_is_not_reminded(self):
        self.lead(1, 1)
        self.assertEqual(self.run_task()[0], [])

    def test_mail_when_telegram_refuses(self):
        self.lead(1, 3)
        _broker, _owner, mail = self.run_task(broker_ok=False)
        mail.assert_called_once()
        self.assertEqual(mail.call_args.args[0], 'broker@afy-mail.test')

    def test_undelivered_reminder_is_retried(self):
        self.lead(1, 3)
        with mock.patch(TG, return_value=mock.Mock(ok=False)), \
                mock.patch(MAIL, return_value={'queued': False}), mock.patch(CONFIGURED, return_value=True):
            alert_unanswered_leads()
        self.assertEqual(len(self.run_task()[0]), 1)

    @override_settings(FAILED_TASK_ALERT_CHAT_ID='')
    def test_reminder_does_not_need_the_owner_channel(self):
        self.lead(1, 3)
        self.assertEqual(len(self.run_task()[0]), 1)
