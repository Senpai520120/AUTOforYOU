"""Rules that hold for the whole project: rights of the admin actions, tasks that the queue knows."""
import ast
import inspect
import re
from types import SimpleNamespace
from unittest.mock import patch

from celery import current_app
from django.apps import apps
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import Permission
from django.db.models.signals import post_delete, post_save
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import get_resolver
from rest_framework.throttling import ScopedRateThrottle

from content import models as content
from local_listings.models import LocalListing
from pricing.cache import KEYS
from tests.factories import make_local_listing, make_staff, make_user
from users.permissions import IsEmailVerified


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


def views_with(method: str):
    """Views of the project whose own code gives another `method` to a request that writes."""
    def walk(patterns):
        for pattern in patterns:
            if hasattr(pattern, 'url_patterns'):
                yield from walk(pattern.url_patterns)
            elif view := getattr(pattern.callback, 'cls', None) or getattr(pattern.callback, 'view_class', None):
                yield view

    found = set()
    for view in walk(get_resolver().url_patterns):
        owner = next((part for part in view.__mro__ if method in vars(part)), None)
        if owner and owner.__module__.split('.')[0] in LOCAL_APPS and re.search(r"request\.method == '(POST|DELETE)'", inspect.getsource(vars(owner)[method])):
            found.add(view)
    return sorted(found, key=lambda view: view.__name__)


def answer_of(view, method: str, verb: str) -> set:
    instance = view()
    instance.request = SimpleNamespace(method=verb, user=None)
    return {type(item) for item in getattr(instance, method)()}


class ReadingIsFreeTests(SimpleTestCase):
    """A page that is only opened must not spend the limit of sending and must not ask for a confirmed email."""

    def test_limits(self):
        views = views_with('get_throttles')
        self.assertGreater(len(views), 5)
        for view in views:
            with self.subTest(view=view.__name__):
                self.assertNotIn(ScopedRateThrottle, answer_of(view, 'get_throttles', 'GET'))
                self.assertTrue(any(ScopedRateThrottle in answer_of(view, 'get_throttles', verb) for verb in ('POST', 'DELETE')))

    def test_rights(self):
        views = views_with('get_permissions')
        self.assertGreater(len(views), 3)
        for view in views:
            reading, writing = (answer_of(view, 'get_permissions', verb) for verb in ('GET', 'POST'))
            with self.subTest(view=view.__name__):
                self.assertNotIn(IsEmailVerified, reading)
                self.assertNotEqual(reading, writing)


class CacheTests(SimpleTestCase):
    """What the administrator saves or deletes is on the site at once, not after the cache runs out."""

    def test_every_tariff_drops_its_own_cache(self):
        drops = {}
        for signal in (post_save, post_delete):
            for model in apps.get_app_config('pricing').get_models():
                with patch('pricing.signals.invalidate') as invalidate:
                    signal.send(sender=model, instance=model(), created=False, raw=False, using='default', update_fields=None)
                if invalidate.called:
                    drops.setdefault(invalidate.call_args.args[0], []).append(model.__name__)
        derived = {'estimate_version', 'landings_version'}  # every tariff drops them too
        self.assertEqual(set(drops), {key for key in KEYS if key not in derived})
        self.assertEqual({key: models for key, models in drops.items() if len(models) != 2 or len(set(models)) != 1}, {})

    def test_texts_of_the_site(self):
        for signal in (post_save, post_delete):
            for model in (content.ImportStep, content.FaqItem, content.Article, content.ServicePrice, content.ImportCase, content.BlogPost):
                with self.subTest(model=model.__name__), patch('content.signals.cache.delete_many') as delete:
                    signal.send(sender=model, instance=model(), created=False, raw=False, using='default', update_fields=None)
                    delete.assert_called_once()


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
