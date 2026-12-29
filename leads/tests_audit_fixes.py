"""Journal car line, broker search, monthly funnel and the partner export."""
from datetime import UTC, date, datetime
from itertools import count

from django.test import TestCase

from tests import factories
from tests.factories import auth_client, make_broker, make_local_listing, make_user

from . import exports, funnel
from .models import LeadStatus
from .services import journal_text

_numbers = count(1)


def make_lead(**kw):
    kw.setdefault('public_id', f'AFY-2026-{next(_numbers):04d}')
    return factories.make_lead(**kw)


class JournalCarTests(TestCase):
    def test_model_digits_next_to_the_year_are_not_taken_for_a_phone(self):
        ad = make_local_listing(make_user(), make='BMW', model='530', year=2021)
        self.assertIn('🚗 BMW 530 2021\n', journal_text(make_lead(source='local_listing', local_listing=ad)))

    def test_car_from_a_calculation_keeps_the_year(self):
        lead = make_lead(calculation_snapshot={'inputs_snapshot': {'make': 'BMW', 'model': '530', 'year': 2021}})
        self.assertIn('🚗 BMW 530 2021\n', journal_text(lead))

    def test_phone_typed_as_a_model_is_still_hidden(self):
        lead = make_lead(calculation_snapshot={'inputs_snapshot': {'model': '067 123 45 67', 'year': 2021}})
        self.assertNotIn('067 123', journal_text(lead))

    def test_year_that_is_not_a_year_is_left_out(self):
        lead = make_lead(calculation_snapshot={'inputs_snapshot': {'make': 'BMW', 'year': '0671234567'}})
        self.assertIn('🚗 BMW\n', journal_text(lead))


class BrokerSearchTests(TestCase):
    def test_finds_a_lead_by_its_number(self):
        wanted, _other = make_lead(public_id='AFY-2026-9007'), make_lead(public_id='AFY-2026-9008')
        resp = auth_client(make_broker()).get('/api/v1/broker/leads/', {'search': 'afy-2026-9007'})
        self.assertEqual([row['id'] for row in resp.data['results']], [wanted.pk])


class FunnelCountsPeopleTests(TestCase):
    def test_repeats_and_spam_are_not_counted(self):
        first = make_lead(utm={'source': 'tiktok'}, qualification='hot')
        make_lead(utm={'source': 'tiktok'}, qualification='hot', duplicate_of=first)
        make_lead(utm={'source': 'tiktok'}, qualification='hot', status=LeadStatus.SPAM)
        now = first.created_at.astimezone()
        data = funnel.funnel(now.year, now.month)
        self.assertEqual((data['total'], data['hot']), (1, 1))
        self.assertEqual(data['by_source'], [('tiktok', 1)])
        self.assertEqual(dict(data['by_partner_status'])[funnel.NOT_SET], 1)


class ExportTests(TestCase):
    def _city(self, city):
        return exports.lead_row(make_lead(city=city))[exports.COLUMNS.index('city')]

    def test_contacts_typed_as_a_city_are_not_exported(self):
        for typed in ('067 123 45 67', 'me@example.com', 't.me/someone'):
            with self.subTest(typed=typed):
                self.assertEqual(self._city(typed), 'не вказано')

    def test_city_is_exported_and_an_empty_one_stays_empty(self):
        self.assertEqual((self._city('Львів'), self._city('')), ('Львів', ''))

    def test_the_last_day_of_the_calendar_is_a_valid_upper_bound(self):
        lead = make_lead()
        self.assertEqual(list(exports.filter_leads(date_to=date.max)), [lead])

    def test_upper_bound_still_includes_its_whole_day_only(self):
        lead = make_lead()
        type(lead).objects.filter(pk=lead.pk).update(created_at=datetime(2026, 3, 11, 0, 0, tzinfo=UTC))
        self.assertEqual(list(exports.filter_leads(date_to=date(2026, 3, 10))), [])
