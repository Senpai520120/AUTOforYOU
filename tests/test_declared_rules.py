"""Rules that hold for the whole project: rights of the admin actions, tasks that the queue knows."""
import ast
import re

from celery import current_app
from django.apps import apps
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import Permission
from django.test import RequestFactory, SimpleTestCase, TestCase

from local_listings.models import LocalListing
from tests.factories import make_local_listing, make_staff, make_user


class AdminActionRightsTests(TestCase):
    # They change nothing but the reader's own list, or only show what is on the page already.
    READ_ONLY = {'export_csv', 'export_act', 'mark_all_read'}
    # Shown to every reader, but refuse by themselves: the test below.
    REFUSE_INSIDE = {'approve_listings', 'reject_with_reason'}

    @classmethod
    def setUpTestData(cls):
        reader = make_staff()
        reader.user_permissions.set(Permission.objects.filter(codename__startswith='view_'))
        cls.reader = type(reader).objects.get(pk=reader.pk)

    def test_a_reader_gets_no_action_that_changes(self):
        request = RequestFactory().get('/admin/')
        request.user = self.reader
        offered = {
            f'{model._meta.label}.{name}' for model, model_admin in admin.site._registry.items()
            if model._meta.app_config.name in LOCAL_APPS and model_admin.has_view_permission(request)
            for name in model_admin.get_actions(request) if name not in self.READ_ONLY | self.REFUSE_INSIDE
        }
        self.assertEqual(offered, set())

    def test_a_reader_cannot_moderate(self):
        ad = make_local_listing(make_user(), status=LocalListing.Status.PENDING)
        self.client.force_login(self.reader)
        for action in self.REFUSE_INSIDE:
            with self.subTest(action=action):
                answer = self.client.post('/admin/local_listings/locallisting/', {'action': action, '_selected_action': [ad.pk], 'confirm': '1'}, follow=True)
                self.assertContains(answer, 'Немає права модерувати')
                ad.refresh_from_db()
                self.assertEqual(ad.status, LocalListing.Status.PENDING)


LOCAL_APPS = {config.name for config in apps.get_app_configs() if (settings.BASE_DIR / config.name.replace('.', '/')).is_dir()}


class TaskTests(SimpleTestCase):
    def test_every_scheduled_task_exists(self):
        current_app.loader.import_default_modules()
        self.assertEqual({item['task'] for item in settings.CELERY_BEAT_SCHEDULE.values()} - set(current_app.tasks), set())

    def test_whatever_is_sent_to_the_queue_is_a_task(self):
        """A function without @shared_task fails only when the code gets to `.delay`."""
        current_app.loader.import_default_modules()
        known = {task.run.__name__ for task in current_app.tasks.values()}
        sent = set()
        for app in LOCAL_APPS:
            for path in (settings.BASE_DIR / app).rglob('*.py'):
                if re.match(r'tests?(_|\.|$)', path.name) or 'migrations' in path.parts:
                    continue
                for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ('delay', 'apply_async')
                            and isinstance(node.func.value, ast.Name)):
                        sent.add(node.func.value.id)
        self.assertGreater(len(sent), 20)
        self.assertEqual(sent - known - {'task', 'self'}, set())
