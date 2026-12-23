"""9.4: ready rejection reasons."""
from django.test import TestCase
from django.urls import reverse

from local_listings.models import LocalListing, RejectionTemplate
from tests.factories import make_admin_role, make_local_listing, make_moderator, make_staff, make_user

_QUEUE = 'admin:local_listings_pendinglocallistingproxy_changelist'
_TEMPLATES = 'admin:local_listings_rejectiontemplate_changelist'


class RejectWithTemplateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.moderator = make_moderator()
        cls.template = RejectionTemplate.objects.create(title='Фото', text='Додайте чіткі фото.')
        cls.disabled = RejectionTemplate.objects.create(title='Старий', text='Вимкнений текст.', is_active=False)

    def setUp(self):
        self.listing = make_local_listing(make_user(), status=LocalListing.Status.PENDING)
        self.client.force_login(self.moderator)

    def _post(self, **data):
        return self.client.post(reverse(_QUEUE), {
            'action': 'reject_with_reason', '_selected_action': [self.listing.pk], **data})

    def _reason(self):
        self.listing.refresh_from_db()
        return self.listing.rejection_reason

    def test_form_offers_only_active_templates(self):
        response = self._post()
        self.assertContains(response, f'<option value="{self.template.pk}">Фото</option>', count=1)
        self.assertNotContains(response, 'Старий')

    def test_inserting_keeps_typed_text_and_does_not_reject(self):
        response = self._post(insert_template='1', template=self.template.pk, reason='Уточнення.')
        self.assertEqual(response.context['reason'], 'Уточнення.\nДодайте чіткі фото.')
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, LocalListing.Status.PENDING)

    def test_disabled_template_cannot_be_inserted(self):
        response = self._post(insert_template='1', template=self.disabled.pk)
        self.assertEqual(response.context['reason'], '')

    def test_edited_text_is_stored_and_survives_a_template_edit(self):
        self._post(confirm='yes', template=self.template.pk, reason='Додайте фото салону.')
        RejectionTemplate.objects.filter(pk=self.template.pk).update(text='Інше.')
        self.assertEqual(self._reason(), 'Додайте фото салону.')

    def test_template_is_copied_not_referenced(self):
        self._post(confirm='yes', reason=self.template.text)
        self.template.delete()
        self.assertEqual(self._reason(), 'Додайте чіткі фото.')


class TemplateAdminAccessTests(TestCase):
    def _get(self, user):
        self.client.force_login(user)
        return self.client.get(reverse(_TEMPLATES)).status_code

    def test_admin_role_edits_templates(self):
        self.assertEqual(self._get(make_admin_role()), 200)

    def test_moderator_does_not_edit_templates(self):
        self.assertEqual(self._get(make_moderator()), 403)

    def test_staff_does_not_edit_templates(self):
        self.assertEqual(self._get(make_staff()), 403)

    def test_seeded_templates(self):
        self.assertEqual(RejectionTemplate.objects.count(), 5)
