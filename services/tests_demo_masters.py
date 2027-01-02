import os
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from rest_framework.test import APIClient

from services.models import ProProfile, ServiceRequest
from tests.base import CleanCacheTestCase
from tests.factories import make_pro, make_region_city, make_user

FIRST = 'demo-master-1@demo.test'


def seed(*args) -> str:
    out = StringIO()
    call_command('seed_demo_masters', *args, stdout=out)
    return out.getvalue().strip()


@mock.patch.dict(os.environ, {'DEMO_SEED_ALLOWED': 'true'})
class SeedDemoMastersTests(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        make_region_city()

    def test_refused_without_the_flag(self):
        with mock.patch.dict(os.environ, {'DEMO_SEED_ALLOWED': ''}):
            with self.assertRaisesMessage(CommandError, 'DEMO_SEED_ALLOWED'):
                seed()
        self.assertEqual(ProProfile.objects.count(), 0)

    def test_creates_masters_seen_in_the_public_catalogue(self):
        self.assertEqual(seed(), 'created: 12, was: 0')
        response = APIClient().get(reverse('service-pros'))
        self.assertEqual(response.data['count'], 12)

    def test_second_run_keeps_what_was_edited(self):
        seed()
        ProProfile.objects.filter(user__email=FIRST).update(schedule='Тільки вночі')
        self.assertEqual(seed(), 'created: 0, was: 12')
        self.assertEqual(ProProfile.objects.get(user__email=FIRST).schedule, 'Тільки вночі')

    def test_clear_keeps_other_masters(self):
        other = make_pro(make_user('demo-master-13@demo.test'))
        seed()
        self.assertEqual(seed('--clear'), 'deleted: 12')
        self.assertEqual(list(ProProfile.objects.all()), [other])

    def test_clear_deletes_nothing_when_a_request_protects_a_master(self):
        seed()
        profile = ProProfile.objects.get(user__email=FIRST)
        ServiceRequest.objects.create(
            author=make_user(), master=profile, category=profile.services.get(category__slug='diahnostyka').category,
            consent_at=profile.created_at,
        )
        with self.assertRaisesMessage(CommandError, 'services.ServiceRequest'):
            seed('--clear')
        self.assertEqual(get_user_model().objects.filter(email__endswith='@demo.test').count(), 12)
