"""9.16: two admins who save overlapping tariff periods at the same moment."""
from decimal import Decimal
from unittest import skipUnless

from django.db import connection
from django.test import Client, TransactionTestCase
from django.urls import reverse

from tests.factories import make_user
from tests.races import overtaken

from .models import PromotionTariff


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
class TariffPeriodRaceTests(TransactionTestCase):
    def setUp(self):
        # Any tariff makes the second save wait. On the site there always is one: they cannot be deleted.
        PromotionTariff.objects.all().delete()
        PromotionTariff.objects.create(code='bump', name='Bump', type='bump', price=Decimal('10'))
        self.root = make_user('root@test.com', is_staff=True, is_superuser=True)

    def add(self, code):
        browser = Client()
        browser.force_login(self.root)
        return lambda: browser.post(reverse('admin:local_listings_promotiontariff_add'), {
            'code': code, 'name': code, 'type': 'top', 'price': '100', 'currency': 'UAH', 'duration_days': '7',
            'active': 'on', 'valid_from': '2027-01-01', 'valid_to': '',
        })

    def test_only_the_first_of_two_overlapping_tariffs_is_saved(self):
        first, second = overtaken('audit.services.log_action', self.add('top-a'), self.add('top-b'))
        self.assertRedirects(first, reverse('admin:local_listings_promotiontariff_changelist'), fetch_redirect_response=False)
        self.assertRedirects(
            second, reverse('admin:local_listings_promotiontariff_add'), fetch_redirect_response=False)
        self.assertEqual(list(PromotionTariff.objects.filter(type='top').values_list('code', flat=True)), ['top-a'])
