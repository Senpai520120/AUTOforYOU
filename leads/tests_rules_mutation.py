"""Partner commission and actual costs: rules that the mutation run found untested."""
from datetime import date, timedelta
from decimal import Decimal
from itertools import count
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from leads import commission
from leads.deal_actual import create_case, may_edit
from leads.funnel import DIRECT, month_bounds, parse_month, source_counts
from leads.models import (
    CommissionTerms,
    DealActual,
    Lead,
    LeadCommission,
    LeadJournalSettings,
    LeadStatus,
    Qualification,
)
from leads.notify import TELEGRAM_LIMIT, render_new_lead_text, tg_len
from leads.services import (
    Q_FIELDS,
    compute_qualification,
    create_lead,
    find_phone_duplicate,
    journal_text,
    qualify_lead,
)
from leads.views import MAX_FILTER_LEN
from site_settings.models import SiteSettings
from tests.factories import auth_client, make_broker, make_lead

DAY = date(2026, 5, 10)
_numbers = count(1)


def numbered_lead(**kw):
    return make_lead(public_id=f'AFY-R-{next(_numbers):04d}', **kw)


class CommissionFormTests(TestCase):
    def test_terms_fill_only_their_mode(self):
        for mode, percent, amount, currency, good in (
            ('percent', 5, None, '', True), ('percent', None, None, '', False), ('percent', 5, 1, '', False),
            ('percent', 5, None, 'USD', False), ('fixed', None, 1, 'USD', True), ('fixed', None, None, 'USD', False),
            ('fixed', None, 1, '', False), ('fixed', 5, 1, 'USD', False),
        ):
            with self.subTest(mode=mode, percent=percent, amount=amount, currency=currency):
                terms = CommissionTerms(mode=mode, percent=percent, amount=amount, currency=currency, valid_from=DAY)
                if good:
                    terms.clean()
                else:
                    with self.assertRaises(ValidationError):
                        terms.clean()

    def test_payment_dates(self):
        for paid, paid_date, cancelled, bad in (
            (0, None, None, None), (0, DAY, None, 'paid_date'), (1, None, None, 'paid_date'), (1, DAY, None, None),
            (1, DAY, DAY, 'cancelled_at'), (0, None, DAY, None), (100, DAY, None, None), (101, DAY, None, 'commission_paid'),
        ):
            with self.subTest(paid=paid, paid_date=paid_date, cancelled=cancelled):
                record = LeadCommission(commission_due=Decimal(100), commission_paid=Decimal(paid), paid_date=paid_date,
                                        cancelled_at=cancelled)
                if bad is None:
                    record.clean()
                    continue
                with self.assertRaises(ValidationError) as caught:
                    record.clean()
                self.assertEqual(list(caught.exception.message_dict), [bad])

    def test_state_and_overdue(self):
        today = timezone.localdate()

        def record(paid, due_date=None, **kw):
            return LeadCommission(commission_due=Decimal(100), commission_paid=Decimal(paid), due_date=due_date, **kw)
        self.assertEqual([record(p).state for p in (0, 1, 100)], ['due', 'partly', 'paid'])
        yesterday = today - timedelta(days=1)
        self.assertEqual(
            [record(0, yesterday).is_overdue, record(0, today).is_overdue, record(0).is_overdue,
             record(100, yesterday).is_overdue, record(0, yesterday, cancelled_at=today).is_overdue],
            [True, False, False, False, False])


class CommissionDatesTests(SimpleTestCase):
    def test_first_and_last_day_belong_to_the_terms(self):
        snapshot = {'valid_from': '2026-05-01', 'valid_to': '2026-05-31', 'terms_id': 1}
        with patch.object(commission, 'terms_on', return_value=None):
            for day, left in (((2026, 4, 30), True), ((2026, 5, 1), False), ((2026, 5, 31), False), ((2026, 6, 1), True)):
                with self.subTest(day=day):
                    self.assertIs(commission._left_period(snapshot, date(*day)), left)

    def test_date_typed_by_a_person_stays(self):
        previous = SimpleNamespace(deal_date=DAY, due_date=date(2026, 5, 20), terms_snapshot={'days': 10})
        later = DAY + timedelta(days=5)
        with patch.object(commission, '_due_date', side_effect=lambda terms, day: day + timedelta(days=terms['days'])):
            def due(typed, day):
                return commission._resolve_due_date(typed, day, previous, {'days': 10})
            self.assertEqual(due(date(2026, 5, 20), later), date(2026, 5, 25))  # a computed one follows the deal
            for typed in (date(2026, 5, 19), date(2026, 5, 21), None):
                with self.subTest(typed=typed):
                    self.assertEqual(due(typed, later), typed)
            for day in (DAY - timedelta(days=1), DAY):
                self.assertEqual(due(date(2026, 5, 20), day), day + timedelta(days=10))
            previous.due_date = date(2026, 5, 22)  # typed before: does not follow the deal
            self.assertEqual(due(date(2026, 5, 22), later), date(2026, 5, 22))

    def test_nothing_is_computed_from_half_of_a_deal(self):
        full = {'deal_date': DAY, 'deal_amount': Decimal(100), 'deal_currency': 'USD'}
        for missing in full:
            with self.subTest(missing=missing):
                self.assertEqual(commission.resolve_amounts({**full, missing: None}, None), {})


class ActualCostsTests(TestCase):
    def test_who_may_edit(self):
        def user(pk, admin=False):
            return SimpleNamespace(pk=pk, is_admin_role=admin)

        def lead(status=LeadStatus.DELIVERED, anonymized_at=None):
            return SimpleNamespace(status=status, anonymized_at=anonymized_at, assigned_to_id=1)
        self.assertTrue(may_edit(lead(), user(1)))
        self.assertTrue(may_edit(lead(), user(2, admin=True)))
        self.assertFalse(may_edit(lead(), user(2)))
        for closed in (lead(anonymized_at=timezone.now()), *(lead(s) for s in LeadStatus if s != LeadStatus.DELIVERED)):
            self.assertFalse(may_edit(closed, user(1, admin=True)))

    def test_case_only_of_a_delivered_car_with_its_client(self):
        compared = {'total': {'plan': Decimal(10), 'actual': Decimal(12), 'difference': Decimal(2)}}
        with patch('leads.deal_actual.compare', return_value=compared):
            for fields in ({'status': LeadStatus.NEW}, {'status': LeadStatus.DELIVERED, 'anonymized_at': timezone.now()}):
                with self.subTest(fields=fields):
                    self.assertIsNone(create_case(DealActual.objects.create(lead=numbered_lead(**fields))))
            record = DealActual.objects.create(lead=numbered_lead(status=LeadStatus.DELIVERED))
            self.assertEqual(create_case(record).actual_usd, 12)
            self.assertIsNone(create_case(record))  # one draft for a deal

    def test_budget_at_the_limit_is_enough(self):
        limit, broker = LeadJournalSettings.get_solo().hot_budget_usd, make_broker()
        for budget, expected in ((limit - 1, False), (limit, True), (limit + 1, True)):
            with self.subTest(budget=budget):
                lead = qualify_lead(numbered_lead(budget_usd=budget, assigned_to=broker), {}, by=broker)
                lead.refresh_from_db()
                self.assertIs(lead.q_budget_ok, expected)


class FunnelMonthTests(TestCase):
    def test_month_from_the_address(self):
        now = timezone.localtime()
        for raw, expected in (
            ('2026-05', (2026, 5)), ('2000-01', (2000, 1)), ('2100-12', (2100, 12)), (' 2026-12 ', (2026, 12)),
            *((bad, (now.year, now.month)) for bad in ('1999-12', '2101-01', '2026-00', '2026-13', '2026-5', '', None)),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(parse_month(raw), expected)

    def test_month_ends_where_the_next_one_starts(self):
        for year, month, following in ((2026, 5, (2026, 6)), (2026, 12, (2027, 1))):
            start, end = month_bounds(year, month)
            self.assertEqual(((start.year, start.month, start.day), (end.year, end.month, end.day)), ((year, month, 1), (*following, 1)))

    def test_the_most_frequent_source_goes_first(self):
        for source in ('b', 'b', 'a', None, None, None):
            numbered_lead(utm={'source': source} if source else {})
        self.assertEqual(source_counts(Lead.objects.all()), [(DIRECT, 3), ('b', 2), ('a', 1)])


class BrokerMessageTests(TestCase):
    def test_long_comment_is_cut_to_the_telegram_limit(self):
        lead = numbered_lead()
        lead.comment = '😀<' * 3000  # longer than the column: PostgreSQL would not store it
        text = render_new_lead_text(lead, '{id} {comment}')
        self.assertTrue(TELEGRAM_LIMIT // 3 < tg_len(text) <= TELEGRAM_LIMIT)
        self.assertIn(lead.public_id, text)
        self.assertNotIn('<', text)

    def test_length_is_counted_in_utf16_units(self):
        self.assertEqual([tg_len(text) for text in ('', 'я', '😀')], [0, 1, 2])


class RepeatedRequestTests(TestCase):
    def test_window(self):
        now, phone = timezone.now(), '+380671112233'
        lead = numbered_lead(phone=phone)
        for minutes, ago, found in ((10, 9, True), (10, 10, False), (0, 0, False), (1, 0, True), (None, 0, False)):
            Lead.objects.filter(pk=lead.pk).update(created_at=now - timedelta(minutes=ago))
            with self.subTest(minutes=minutes, ago=ago), override_settings(LEAD_DUPLICATE_WINDOW_MINUTES=minutes):
                self.assertEqual(find_phone_duplicate(phone, now=now), lead if found else None)
        numbered_lead(phone='')
        with override_settings(LEAD_DUPLICATE_WINDOW_MINUTES=10):
            self.assertIsNone(find_phone_duplicate(''))


class QualificationEdgeTests(TestCase):
    def test_a_budget_above_the_threshold_answers_the_budget_question(self):
        site = SiteSettings.load()
        site.partner_name = 'ТОВ Партнер'
        site.save()
        budget = LeadJournalSettings.get_solo().hot_budget_usd + Decimal('1')
        lead = create_lead(user=None, data={'name': 'Тест', 'phone': '+380501234567', 'budget_usd': budget})
        self.assertIs(lead.q_budget_ok, True)

    def test_thresholds_given_by_the_caller_win_over_the_saved_ones(self):
        answered = make_lead(**dict.fromkeys(Q_FIELDS, False))
        self.assertEqual(compute_qualification(answered, LeadJournalSettings(hot_min_score=0)), Qualification.HOT)

    def test_without_given_thresholds_the_saved_ones_apply(self):
        answered = make_lead(**dict.fromkeys(Q_FIELDS, True))
        self.assertEqual(compute_qualification(answered), Qualification.HOT)


class JournalCarYearTests(TestCase):
    def test_a_known_year_is_shown_when_the_car_has_no_name(self):
        lead = make_lead(calculation_snapshot={'inputs_snapshot': {'year': 2019}})
        self.assertIn('🚗 2019', journal_text(lead))


class BrokerFilterLengthTests(TestCase):
    def test_a_filter_of_exactly_the_longest_length_is_accepted(self):
        response = auth_client(make_broker()).get('/api/v1/broker/leads/', {'search': 'x' * MAX_FILTER_LEN})
        self.assertEqual(response.status_code, 200)
