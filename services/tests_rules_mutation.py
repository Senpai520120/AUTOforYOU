"""Masters, messages, complaints and deals: rules that the mutation run found untested."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from deals.models import Deal
from messaging.direct import messages_left
from messaging.models import ContactBlock
from messaging.safety import _is_own_link, _passes_luhn
from notifications.models import Notification
from reports.models import Report
from services.contact_log import record_contact_view
from services.filters import _int, _money, weighted_rating
from services.models import ProContactView, ProPhoto, ProProfile, RequestStatus, WorkCard
from services.tests_reviews import make_request, review
from services.tests_works import WorkTestCase, make_card, picture
from services.workflow import end_accepted_between
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_pro, make_user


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


class BlockEndsAcceptedJobTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.master = make_pro()
        self.client_user = make_user()
        make_request(self.client_user, self.master, RequestStatus.ACCEPTED)

    def told(self):
        return list(Notification.objects.filter(type='service_request_status').values_list('user_id', flat=True))

    def test_a_client_who_blocks_tells_the_master(self):
        end_accepted_between(self.client_user.pk, self.master.user_id)
        self.assertEqual(self.told(), [self.master.user_id])

    def test_a_master_who_blocks_tells_the_client(self):
        end_accepted_between(self.master.user_id, self.client_user.pk)
        self.assertEqual(self.told(), [self.client_user.pk])
        self.assertFalse(ContactBlock.objects.exists())


class CabinetEditTests(WorkTestCase):
    def test_a_form_patch_of_one_field_keeps_the_others(self):
        self.master.works_on_site = True
        self.master.save(update_fields=['works_on_site'])
        response = auth_client(self.master.user).patch(
            reverse('service-my-profile'), {'description': 'Електрика'}, format='multipart')
        self.assertEqual(response.status_code, 200)
        self.master.refresh_from_db()
        self.assertIs(self.master.works_on_site, True)

    def test_a_too_long_caption_of_a_new_photo_is_400(self):
        response = auth_client(self.master.user).post(
            reverse('service-my-photos'), {'image': picture(), 'caption': 'x' * 301}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(ProPhoto.objects.exists())

    def test_a_too_long_caption_in_an_edit_is_400(self):
        photo = ProPhoto.objects.create(profile=self.master, image='a.jpg', thumbnail='t.jpg')
        response = auth_client(self.master.user).patch(
            reverse('service-my-photo', args=[photo.pk]), {'caption': 'x' * 301}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_a_new_text_of_a_work_card_is_stored(self):
        card = make_card(self.master)
        self.assertEqual(self.patch_card(card, {'text': 'Замінили генератор'}).status_code, 200)
        self.assertEqual(WorkCard.objects.get(pk=card.pk).text, 'Замінили генератор')


class ReviewFlowEdgeTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        self.master = make_pro()
        self.author = make_user()
        self.job = make_request(self.author, self.master, RequestStatus.DONE)

    def test_an_unknown_outcome_is_400(self):
        response = auth_client(self.author).post(
            reverse('service-request-outcome', args=[self.job.pk]), {'outcome': 'maybe'}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_only_the_first_reply_is_news_to_the_author(self):
        left = review(self.job, 4)
        master = auth_client(self.master.user)
        news = Notification.objects.filter(user=self.author, type='service_review_new')
        for text in ('Дякую', 'Дякую за відгук'):
            response = master.post(reverse('service-review-reply', args=[left.pk]), {'reply': text}, format='json')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(news.count(), 1)

    def test_a_report_with_an_unknown_reason_is_400(self):
        left = review(self.job, 1)
        response = auth_client(make_user()).post(
            reverse('service-review-report', args=[left.pk]), {'reason': 'nonsense'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Report.objects.exists())

    def test_the_client_sees_the_review_left_on_the_request(self):
        unreviewed = make_request(self.author, self.master, RequestStatus.DONE)
        review(self.job, 4)
        rows = auth_client(self.author).get(reverse('service-requests')).data
        rows = rows['results'] if isinstance(rows, dict) else rows
        by_id = {row['id']: row['review'] for row in rows}
        self.assertEqual((by_id[self.job.pk]['quality'], by_id[unreviewed.pk]), (4, None))
