"""9.40: a decision on a dealer application reaches the site and Telegram, not only e-mail."""
from unittest import mock

from django.core import mail
from django.test import TestCase

from notifications.models import Notification, NotificationPreference
from tests.factories import make_staff, make_user

from .models import DealerApplication
from .services import approve_application, reject_application


class DealerDecisionNoticeTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.staff = make_staff()
        self.application = DealerApplication.objects.create(
            user=self.user, company_name='ТОВ', full_name='Марія', contact_phone='+380671234567',
        )

    def _decide(self, decision, *args):
        with mock.patch('integrations.tasks.send_notification.delay') as telegram:
            with self.captureOnCommitCallbacks(execute=True):
                decision(self.application, self.staff, *args)
        return telegram

    def test_approval_is_announced_on_site_and_in_telegram(self):
        telegram = self._decide(approve_application)
        notice = Notification.objects.get(user=self.user)
        self.assertEqual(notice.type, Notification.Type.DEALER_DECISION)
        self.assertEqual(notice.title, 'Заявку дилера схвалено')
        self.assertEqual(notice.link, '/me/dealer-page')
        telegram.assert_called_once_with(self.user.pk, f'{notice.title}\n{notice.text}')

    def test_rejection_is_announced_with_the_reason_and_the_way_back(self):
        telegram = self._decide(reject_application, 'Немає виписки з ЄДР')
        notice = Notification.objects.get(user=self.user)
        self.assertEqual(notice.title, 'Заявку дилера відхилено')
        self.assertEqual(notice.link, '/dealers/apply')
        self.assertIn('Причина: Немає виписки з ЄДР', notice.text)
        self.assertIn('Причина: Немає виписки з ЄДР', mail.outbox[0].body)
        telegram.assert_called_once_with(self.user.pk, f'{notice.title}\n{notice.text}')

    def test_a_decision_cannot_be_switched_off(self):
        NotificationPreference.objects.create(user=self.user, muted=['my_ads:site', 'my_ads:telegram'])
        telegram = self._decide(approve_application)
        self.assertEqual(Notification.objects.filter(user=self.user).count(), 1)
        telegram.assert_called_once()
