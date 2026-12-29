"""Masters, messages, complaints and deals: rules that the mutation run found untested."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from deals.models import Deal
from messaging.direct import messages_left
from messaging.safety import _is_own_link, _passes_luhn
from reports.models import Report
from services.contact_log import record_contact_view
from services.filters import _int, _money, weighted_rating
from services.models import ProContactView, ProProfile
from tests.factories import make_pro, make_user


class ChatWarningTests(SimpleTestCase):
    def test_card_checksum(self):
        for digits, expected in (
            ('4111111111111111', True), ('5555555555554444', True), ('4111111111111112', False), ('4111111111111110', False),
            ('5555555555554440', False), ('1234567812345678', False), ('0000000000000000', True),
        ):
            with self.subTest(digits=digits):
                self.assertIs(_passes_luhn(digits), expected)

    @override_settings(SITE_URL='https://www.auto.test')
    def test_own_link(self):
        for link, expected in (
            ('https://auto.test/a', True), ('www.auto.test/a', True), ('auto.test', True), ('https://auto.tesa', False),
            ('https://zauto.test', False), ('https://auto.test.evil.top', False), ('evil.top\\@auto.test', False),
            ('https://[broken', False), ('', False),
        ):
            with self.subTest(link=link):
                self.assertIs(_is_own_link(link), expected)


class QueryNumbersTests(SimpleTestCase):
    def test_what_is_read_as_a_number(self):
        self.assertEqual([_int(v) for v in ('5', '999999999', '1000000000', '', None, '-1', '٥', 'x')],
                         [5, 999999999, None, None, None, None, None, None])
        self.assertEqual([_money(v) for v in ('0', '99999999', '100000000', '-1', 'NaN', None, 'x')],
                         [Decimal(0), Decimal(99999999), None, None, None, None, None])


class MasterRulesTests(TestCase):
    def test_one_five_does_not_beat_forty_almost_fives(self):
        for average, count, expected in ((5, 1, 25 / 6), (4.9, 40, 216 / 45), (None, 0, 4.0)):
            profile = make_pro()
            ProProfile.objects.filter(pk=profile.pk).update(rating_avg=average, rating_count=count)
            with self.subTest(average=average, count=count):
                score = ProProfile.objects.annotate(score=weighted_rating()).get(pk=profile.pk).score
                self.assertAlmostEqual(score, expected, places=6)

    @override_settings(CONTACT_VIEW_ALERT_THRESHOLD=2)
    def test_many_phones_of_masters_in_a_day_are_reported(self):
        reader, masters = make_user(), [make_pro() for _ in range(3)]
        with patch('services.contact_log.alert_contact_anomaly') as alert:
            record_contact_view(masters[0], reader)
            record_contact_view(masters[0], reader)
            self.assertEqual(ProContactView.objects.count(), 1)
            ProContactView.objects.update(created_at=timezone.now() - timedelta(hours=25))
            record_contact_view(masters[1], reader)
            alert.assert_not_called()
            record_contact_view(masters[2], reader)
            self.assertEqual(alert.call_args.kwargs['count'], 2)


class FormRulesTests(SimpleTestCase):
    def test_complaint_has_exactly_one_target(self):
        fields = ('listing_id', 'reported_user_id', 'pro_review_id', 'open_request_id')
        for field in fields:
            Report(**{field: 1}).clean()
        for targets in ((), fields[:2], fields):
            with self.subTest(targets=targets), self.assertRaises(ValidationError):
                Report(**dict.fromkeys(targets, 1)).clean()

    def test_nobody_buys_from_oneself(self):
        for seller, buyer in ((1, 2), (2, 1), (None, None), (1, None), (None, 1)):
            Deal(seller_id=seller, buyer_id=buyer).clean()
        with self.assertRaises(ValidationError):
            Deal(seller_id=1, buyer_id=1).clean()


class FirstMessagesTests(SimpleTestCase):
    def test_how_many_are_left_before_an_answer(self):
        def left(limit=3, sent=1, answered=False, key='1:2', sender=1):
            messages = MagicMock()
            messages.exclude.return_value.exists.return_value = answered
            messages.count.return_value = sent
            with override_settings(DIRECT_UNANSWERED_MESSAGES=limit):
                return messages_left(
                    SimpleNamespace(pk=sender), SimpleNamespace(direct_key=key, initiator_id=1, messages=messages))
        self.assertEqual([left(), left(sent=3), left(sent=4), left(limit=1, sent=0)], [2, 0, 0, 1])
        for options in ({'limit': 0}, {'answered': True}, {'key': None}, {'sender': 2}):
            with self.subTest(options=options):
                self.assertIsNone(left(**options))
