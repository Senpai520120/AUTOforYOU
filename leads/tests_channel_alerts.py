"""A broken lead channel reaches the owner even when the other one saved the lead, or nothing was tried."""
from unittest import mock

from django.test import override_settings

from leads.models import LeadNotificationSettings
from leads.tasks import notify_broker_new_lead
from tests.base import CleanCacheTestCase
from tests.factories import make_lead

TG = 'telegram_bot.sender.send_message'
MAIL = 'integrations.email.send_email'
CONFIGURED = 'telegram_bot.provider.telegram_configured'
OWNER_CHAT = '-100999'
BROKER_CHAT = '-100111'


@override_settings(FAILED_TASK_ALERT_CHAT_ID=OWNER_CHAT, FAILED_TASK_ALERT_EMAIL='',
                   TELEGRAM_BROKER_CHAT_ID=BROKER_CHAT, BROKER_NOTIFY_EMAIL='broker@afy-mail.test')
class ChannelAlertTests(CleanCacheTestCase):
    def deliver(self, *, broker_ok, mail_queued=True, configured=True, **lead):
        """Runs one delivery; returns the texts the owner got."""
        def send(chat_id, text, **kwargs):
            ok = chat_id == OWNER_CHAT or broker_ok
            return mock.Mock(ok=ok, reason='' if ok else 'chat_not_found')

        mail = {'configured': configured, 'queued': configured and mail_queued}
        with mock.patch(TG, side_effect=send) as tg, mock.patch(MAIL, return_value=mail), \
                mock.patch(CONFIGURED, return_value=configured):
            notify_broker_new_lead(make_lead(**lead).pk)
        return [c.args[1] for c in tg.call_args_list if c.args[0] == OWNER_CHAT]

    def test_telegram_failed_while_mail_went_out(self):
        texts = self.deliver(broker_ok=False)
        self.assertEqual(len(texts), 1)
        self.assertIn('брокер отримав лише лист', texts[0])

    def test_telegram_alert_is_not_repeated_for_the_next_lead(self):
        self.deliver(broker_ok=False)
        self.assertEqual(self.deliver(broker_ok=False, public_id='AFY-X-0002'), [])

    def test_delivered_lead_is_silent(self):
        self.assertEqual(self.deliver(broker_ok=True), [])

    def test_both_channels_skipped(self):
        LeadNotificationSettings.objects.update_or_create(pk=1, defaults={'telegram_enabled': False})
        with mock.patch(CONFIGURED, return_value=True), mock.patch(TG, return_value=mock.Mock(ok=True)) as tg, \
                mock.patch(MAIL, return_value={'configured': False, 'queued': False}):
            notify_broker_new_lead(make_lead().pk)
        tg.assert_called_once()
        self.assertEqual(tg.call_args.args[0], OWNER_CHAT)
        self.assertIn('не надіслано нікуди', tg.call_args.args[1])
