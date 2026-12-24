"""9.66: the account of an import request is told when its status changes."""
from django.test import TestCase

from leads.models import LeadStatus
from leads.services import change_status, take_lead
from notifications.models import Notification
from tests.factories import make_broker, make_lead, make_user


class ClientLeadNoticeTests(TestCase):
    def setUp(self):
        self.broker = make_broker()
        self.client_user = make_user()
        self.lead = make_lead(user=self.client_user, public_id='AFY-2026-9001', name='Ім’я Клієнта')

    def notices(self):
        return list(Notification.objects.filter(type='lead_status'))

    def move(self, status, **kwargs):
        with self.captureOnCommitCallbacks(execute=True):
            change_status(self.lead, status, by=self.broker, **kwargs)

    def test_a_change_is_told_once_with_the_number_and_the_link_and_without_personal_data(self):
        with self.captureOnCommitCallbacks(execute=True):
            take_lead(self.lead, self.broker)
        [notice] = self.notices()
        self.assertEqual(
            (notice.user, notice.title, notice.link),
            (self.client_user, 'Заявка AFY-2026-9001: У роботі', '/me/leads'),
        )
        for secret in (self.lead.name, self.lead.phone, self.client_user.email, self.broker.email):
            self.assertNotIn(secret, notice.title + notice.text)

    def test_nothing_is_written_before_the_commit(self):
        with self.captureOnCommitCallbacks(execute=False):
            change_status(self.lead, LeadStatus.IN_PROGRESS, by=self.broker)
        self.assertEqual(self.notices(), [])

    def test_taking_a_lead_that_is_already_in_work_says_nothing(self):
        self.move(LeadStatus.IN_PROGRESS)
        with self.captureOnCommitCallbacks(execute=True):
            take_lead(self.lead, self.broker)
        self.assertEqual(len(self.notices()), 1)

    def test_a_guest_lead_has_nobody_to_tell(self):
        self.lead = make_lead(public_id='AFY-2026-9002')
        self.move(LeadStatus.IN_PROGRESS)
        self.assertEqual(self.notices(), [])

    def test_spam_is_never_written_about(self):
        self.move(LeadStatus.SPAM)
        self.assertEqual(self.notices(), [])

    def test_unmarking_spam_into_a_refusal_changes_nothing_for_the_client(self):
        self.move(LeadStatus.SPAM)
        self.move(LeadStatus.REJECTED, force=True)
        self.assertEqual(self.notices(), [])
