"""Findings of the second security review of the broker's working place (9.23)."""
from importlib import import_module
from io import StringIO
from unittest import skipUnless

from django.apps import apps
from django.core.management import call_command
from django.db import connection
from django.test import Client, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from leads.models import Lead, LeadStatus, LeadStatusChange
from leads.services import (
    AccountGone,
    anonymize_user_leads,
    create_lead,
    erase_guest_leads,
    qualify_lead,
    set_partner_status,
    take_lead,
)
from leads.tests_crm import CrmBase
from leads.tests_crm_fixes import AdminBase
from site_settings.models import SiteSettings
from tests.base import CleanCacheTestCase
from tests.factories import make_broker, make_staff, make_user
from tests.races import overtaken
from users.services import anonymize_user

DATA = {'name': 'Марія', 'phone': '0671234599', 'contact_method': 'telegram', 'source': 'landing'}
URL = '/api/v1/leads/'


def set_partner():
    site = SiteSettings.load()
    site.partner_name = 'Партнер Тест'
    site.save()


class ErasedFreeTextTests(CrmBase):
    def setUp(self):
        super().setUp()
        self.owner = make_user()
        self.obj = create_lead(user=self.owner, data={
            **DATA, 'city': 'Дрогобич, вул. Стрийська 1', 'vehicle_label': 'Audi Марії',
            'referrer': 'https://example.com/u/maria?phone=1#x', 'page_url': '/prigon?name=maria#x'})

    def test_city_and_car_are_erased_and_addresses_carry_no_query(self):
        anonymize_user_leads(self.owner)
        self.obj.refresh_from_db()
        self.assertEqual((self.obj.city, self.obj.vehicle_label), ('', ''))
        self.assertEqual((self.obj.referrer, self.obj.page_url), ('https://example.com', '/prigon'))

    def test_migration_clears_erased_requests_only(self):
        guest = self.lead(phone='0671234501', city='Львів', vehicle_label='BMW')
        Lead.objects.filter(pk=self.obj.pk).update(anonymized_at=timezone.now())
        step = import_module('leads.migrations.0026_erase_city_and_car').erase_city_and_car
        step(apps, None)
        step(apps, None)
        self.obj.refresh_from_db()
        guest.refresh_from_db()
        self.assertEqual((self.obj.city, self.obj.vehicle_label), ('', ''))
        self.assertEqual((guest.city, guest.vehicle_label), ('Львів', 'BMW'))

    def test_command_finishes_the_erasure_of_an_old_worker(self):
        LeadStatusChange.objects.create(lead=self.obj, to_status=LeadStatus.REJECTED, note='Марія')
        Lead.objects.filter(pk=self.obj.pk).update(
            name='Користувач видалений', phone='', email='', user=None)
        for _ in range(2):
            call_command('repeat_lead_erasure', stdout=StringIO())
        self.obj.refresh_from_db()
        self.assertIsNotNone(self.obj.anonymized_at)
        self.assertEqual((self.obj.city, self.obj.vehicle_label), ('', ''))
        self.assertFalse(LeadStatusChange.objects.exclude(note='').exists())


class GoneAccountTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        set_partner()
        self.user = make_user()

    def switch(self, **fields):
        type(self.user).objects.filter(pk=self.user.pk).update(**fields)

    def test_nothing_is_stored_for_a_deleted_or_switched_off_account(self):
        for fields in ({'deleted_at': timezone.now()}, {'deleted_at': None, 'is_active': False}):
            with self.subTest(fields=fields):
                self.switch(**fields)
                with self.assertRaises(AccountGone):
                    create_lead(user=self.user, data=DATA)
                self.assertFalse(Lead.objects.exists())

    def test_api_answers_like_for_an_ended_session(self):
        client = APIClient()
        client.force_authenticate(self.user)  # authenticated before the erasure
        self.switch(deleted_at=timezone.now())
        response = client.post(URL, {**DATA, 'consent': True, 'partner_consent': True}, format='json')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['code'], 'token_revoked')
        self.assertFalse(Lead.objects.exists())

    def test_staff_erases_requests_left_on_a_deleted_account(self):
        lead = create_lead(user=self.user, data=DATA)
        admin = make_staff(superuser=True)
        self.assertEqual(erase_guest_leads(Lead.objects.all(), by=admin), 0)  # a live account keeps them
        self.switch(deleted_at=timezone.now())
        site = Client()
        site.force_login(admin)
        response = site.post(reverse('admin:leads_lead_changelist'),
                             {'action': 'erase_data', '_selected_action': [lead.pk], 'confirm': 'yes'})
        self.assertEqual(response.status_code, 302)
        lead.refresh_from_db()
        self.assertEqual((lead.phone, lead.user), ('', None))


class AdminHandOverTests(AdminBase):
    def test_hand_over_together_with_other_changes(self):
        for user in (self.broker, other := make_broker()):
            user.is_staff = True
            user.save(update_fields=['is_staff'])
        take_lead(self.obj, self.broker)
        self.site.force_login(self.broker)
        self.save(self.page_data(), assigned_to=str(other.pk), partner_status='thinking', q_term_ok='true',
                  status=LeadStatus.CONTRACT)
        self.assertEqual(
            (self.obj.assigned_to, self.obj.partner_status, self.obj.q_term_ok, self.obj.status),
            (other, 'thinking', True, LeadStatus.CONTRACT))


@skipUnless(connection.vendor == 'postgresql', 'row locks are only real on PostgreSQL')
class ReviewRaceTests(TransactionTestCase):
    def setUp(self):
        set_partner()
        self.owner = make_user()

    def test_request_that_waited_for_the_erasure_is_refused(self):
        stale = type(self.owner).objects.get(pk=self.owner.pk)

        def attempt():
            try:
                create_lead(user=stale, data=DATA)
            except AccountGone:
                return 'refused'
            return 'written'

        result = overtaken('users.services.default_account_types', lambda: anonymize_user(self.owner), attempt)[1]
        self.assertEqual(result, 'refused')
        self.assertFalse(Lead.objects.exists())

    def test_two_requests_of_one_phone_at_once_are_a_request_and_its_repeat(self):
        def send():
            return create_lead(user=None, data=DATA)

        first, second = overtaken('leads.services.record_consents', send, send)
        self.assertEqual((first.duplicate_of, second.duplicate_of), (None, first))

    def test_writes_of_a_broker_and_his_erasure_do_not_deadlock(self):
        for number, write in enumerate((
                lambda lead, by: set_partner_status(lead, 'thinking', by=by),
                lambda lead, by: qualify_lead(lead, {'q_term_ok': True}, by=by))):
            with self.subTest(number=number):
                broker = make_broker()
                lead = create_lead(user=broker, data={**DATA, 'phone': f'067123458{number}'})
                overtaken('leads.services.check_owner', lambda: write(lead, broker), lambda: anonymize_user(broker))
                lead.refresh_from_db()
                self.assertIsNotNone(lead.anonymized_at)
