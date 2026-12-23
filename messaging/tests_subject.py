"""The dialog list and the dialog page name the same ad."""
from django.test import TestCase

from messaging.models import Conversation
from tests.factories import auth_client, make_listing, make_local_listing, make_user, make_vehicle


class ConversationSubjectTests(TestCase):
    def assertSubject(self, expected_title, expected_url, **ad):
        buyer = make_user()
        conversation = Conversation.objects.create(initiator=buyer, **ad)
        conversation.participants.add(buyer)
        client = auth_client(buyer)
        listed = client.get('/api/v1/messages/conversations/').data['results'][0]
        detail = client.get(f'/api/v1/messages/conversations/{conversation.pk}/').data
        for data in (listed, detail):
            self.assertEqual((data['subject_title'], data['subject_url']), (expected_title, expected_url))

    def test_private_ad(self):
        ad = make_local_listing(make_user())
        self.assertSubject('Toyota Camry 2020', f'/local/{ad.pk}', local_listing=ad)

    def test_imported_ad(self):
        ad = make_listing(make_vehicle(), make_user())
        self.assertSubject('Toyota Camry 2020', f'/listings/{ad.pk}', imported_listing=ad)

    def test_ad_is_gone(self):
        self.assertSubject('Діалог', '/')
