"""The admin home page: grouped menu, «Потребує уваги» cards and that nothing changes who sees what."""
from unittest import mock

from django.contrib import admin
from django.db import DatabaseError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from core.admin_site import FALLBACK_SLUG, GROUPS, AutoforyouAdminSite, group_apps
from feedback.models import ContactMessage
from task_ledger.models import FailedTask
from tests.factories import make_moderator, make_staff

INDEX = reverse('admin:index')
NEW_MESSAGES = 'Нові звернення з контактної форми'
FAILED_TASKS = 'Невдалі завдання без повтору'


def model_labels(app_list) -> list[str]:
    return [model['model']._meta.label for app in app_list for model in app['models']]


def request_of(user):
    request = RequestFactory().get(INDEX)
    request.user = user
    return request


class AdminHomeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_staff(superuser=True)
        ContactMessage.objects.create(name='Олена', reply_to='a@client.test', text='Питання', consent_at=timezone.now())

    def _home(self, user=None):
        self.client.force_login(user or self.owner)
        return self.client.get(INDEX)

    def _counts(self, response) -> dict:
        return {item['label']: item['count'] for item in response.context['waiting_items']}

    def test_superuser_gets_the_branded_page_with_groups_and_cards(self):
        response = self._home()
        self.assertEqual(response.status_code, 200)
        for text in ('AUTOforYOU: керування', 'core/admin.css', 'На сайт', 'Потребує уваги', 'Заявки та звернення',
                     'Тарифи калькулятора', '<summary>Технічне</summary>', reverse('owner_dashboard')):
            with self.subTest(text):
                self.assertContains(response, text)

    def test_card_counts_the_new_message_and_is_highlighted(self):
        response = self._home()
        self.assertEqual(self._counts(response)[NEW_MESSAGES], 1)
        self.assertContains(response, 'afy-card-alert', count=1)

    def test_moderator_sees_only_what_the_rights_allow(self):
        moderator = make_moderator()
        response = self._home(moderator)
        self.assertNotIn(FAILED_TASKS, self._counts(response))
        shown = model_labels(response.context['app_list'])
        allowed = [
            model._meta.label for model, model_admin in admin.site._registry.items()
            if any(model_admin.get_model_perms(request_of(moderator)).values())
        ]
        self.assertCountEqual(shown, allowed)
        self.assertNotContains(response, 'Тарифи калькулятора')

    def test_staff_without_rights_sees_no_cards_and_no_sections(self):
        response = self._home(make_staff())
        self.assertEqual(response.context['app_list'], [])
        self.assertNotContains(response, 'Потребує уваги')

    def test_anonymous_is_redirected_to_the_login(self):
        self.assertEqual(self.client.get(INDEX).status_code, 302)

    def test_failing_counter_is_logged_and_shown_as_a_dash(self):
        broken = mock.Mock(**{'aggregate.side_effect': DatabaseError('boom')})
        with (mock.patch.object(FailedTask.objects, 'filter', return_value=broken),
              self.assertLogs('metrics.dashboard', 'ERROR')):
            response = self._home()
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self._counts(response)[FAILED_TASKS])
        self.assertEqual(self._counts(response)[NEW_MESSAGES], 1)
        self.assertContains(response, '<span class="afy-card-number">—</span>', html=True)

    def test_sidebar_of_a_list_uses_the_same_groups(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse('admin:feedback_contactmessage_changelist'))
        self.assertEqual(response.context['available_apps'], self._home().context['app_list'])

    def test_page_of_one_app_keeps_django_list(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse('admin:app_list', args=['pricing']))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([app['app_label'] for app in response.context['app_list']], ['pricing'])


class AdminGroupingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.request = request_of(make_staff(superuser=True))

    def test_site_is_the_project_one(self):
        self.assertIsInstance(admin.site, AutoforyouAdminSite)

    def test_every_registered_model_appears_exactly_once(self):
        shown = model_labels(admin.site.get_app_list(self.request))
        self.assertCountEqual(shown, [model._meta.label for model in admin.site._registry])

    def test_every_mapped_label_is_a_registered_model(self):
        # A renamed or mistyped label would silently send its model to «Технічне».
        registered = {model._meta.label for model in admin.site._registry}
        mapped = [label for *_, labels in GROUPS for label in labels]
        self.assertEqual(set(mapped) - registered, set())
        self.assertEqual(len(mapped), len(set(mapped)))

    def test_model_missing_from_the_mapping_falls_into_the_fallback_group(self):
        model = mock.Mock()
        model._meta.label = 'newapp.Newcomer'
        apps = [{'app_label': 'newapp', 'models': [{'model': model, 'name': 'Newcomer'}]}]
        groups = group_apps(apps)
        self.assertEqual([group['app_label'] for group in groups], [FALLBACK_SLUG])
        self.assertEqual(model_labels(groups), ['newapp.Newcomer'])
