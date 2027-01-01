"""Weekly comparison of the auction fees with an independent service (9.51). The answers are the ones the service gave
on 2026-12-26; the network is never touched."""
import json
from datetime import date
from decimal import Decimal as D
from unittest import mock

import httpx
from celery.exceptions import Retry
from django.conf import settings
from django.test import override_settings

from pricing import fee_watch
from pricing.models import AuctionFeeTier, AuctionFixedFee
from pricing.tasks import check_auction_fees
from pricing.tests_helpers import cache_invalidation_immediate
from tests.base import CleanCacheTestCase

START = date(2026, 1, 1)
SERVICE = {
    ('copart', 'secured', 1500): 670, ('copart', 'secured', 16000): 1490,
    ('copart', 'unsecured', 1500): 755, ('iaai', 'standard', 8500): 1230,
}
OWNER = override_settings(FAILED_TASK_ALERT_CHAT_ID='100', FAILED_TASK_ALERT_EMAIL='')
REAL_CLIENT = httpx.Client


class FeeWatchCase(CleanCacheTestCase):
    @classmethod
    def setUpTestData(cls):
        def tier(auction, payment, title, low, high, **fee):
            AuctionFeeTier.objects.create(
                auction=auction, member_type='public', payment_type=payment, title_type=title, bid_min=D(low),
                bid_max=high and D(high), valid_from=START, **fee)

        tier('copart', 'secured', 'salvage', '1500', '1599.99', fee_flat=D('445'))
        tier('copart', 'secured', 'salvage', '15000', None, fee_percent=D('0.075'))
        tier('copart', 'secured', 'clean', '1700', '1799.99', fee_flat=D('1'))  # the service has no clean titles
        tier('copart', 'unsecured', 'salvage', '1500', '1599.99', fee_flat=D('530'))
        tier('iaai', 'secured', 'any', '8500', '8999.99', fee_flat=D('945'))
        fixed = [('copart', 'gate', '95', None, None), ('copart', 'environmental', '15', None, None),
                 ('copart', 'virtual_bid', '95', '1500', '1999.99'), ('copart', 'virtual_bid', '160', '8000', None),
                 ('iaai', 'gate', '105', None, None), ('iaai', 'title_handling', '20', None, None),
                 ('iaai', 'virtual_bid', '160', '8000', None)]
        for auction, fee_type, amount, low, high in fixed:
            AuctionFixedFee.objects.create(
                auction=auction, fee_type=fee_type, title_type='any', amount=D(amount), valid_from=START,
                bid_min=low and D(low), bid_max=high and D(high))

    def setUp(self):
        super().setUp()
        self.answers = dict(SERVICE)
        self.asked = []
        self.reply = None  # a whole answer in place of the usual one
        client = mock.patch.object(fee_watch.httpx, 'Client', side_effect=lambda **kwargs: REAL_CLIENT(
            transport=httpx.MockTransport(self._service), **kwargs))
        client.start()
        self.addCleanup(client.stop)
        self.sleep = mock.patch.object(fee_watch.time, 'sleep').start()
        self.sender = mock.patch('telegram_bot.sender.send_message', return_value=mock.Mock(ok=True)).start()
        self.addCleanup(mock.patch.stopall)

    def _service(self, request):
        body = json.loads(request.content)
        self.assertEqual(str(request.url).rstrip('/'), settings.FEE_CHECK_API_URL)
        key = (body['auction'], body['bidPay'], body['bidAmount'])
        self.asked.append(key)
        if self.reply is not None:
            return self.reply
        return httpx.Response(200, json={'quote': {'auctionFees': {'auctionFee': self.answers[key]}}})

    def _messages(self):
        return [call.args[1] for call in self.sender.call_args_list]


class CompareTests(FeeWatchCase):
    def test_same_fees_give_no_difference(self):
        self.assertEqual(fee_watch.compare_with_service(), (4, []))
        self.assertEqual(self.asked, list(SERVICE))  # one price inside every step in force
        self.assertEqual(self.sleep.call_count, 3)   # a pause between the requests, not before the first

    def test_changed_fee_is_found(self):
        self.answers['copart', 'secured', 1500] = 680
        compared, differences = fee_watch.compare_with_service()
        self.assertEqual(compared, 4)
        self.assertEqual([(d.grid.auction, d.bid, d.ours, d.theirs) for d in differences],
                         [('copart', 1500, D('650.00'), D('660'))])

    def test_closed_step_is_not_asked(self):
        tier = AuctionFeeTier.objects.get(auction='copart', payment_type='secured', bid_max=None)
        tier.valid_to = date(2026, 2, 1)
        with cache_invalidation_immediate:
            tier.save()
        self.assertEqual(fee_watch.compare_with_service()[0], 3)

    def test_unusable_answers_are_errors(self):
        for reply in (httpx.Response(200, text='<html>'), httpx.Response(200, json={'quote': None}),
                      httpx.Response(200, json={'quote': {'auctionFees': {'auctionFee': 0}}}),
                      httpx.Response(200, text='{"quote": {"auctionFees": {"auctionFee": NaN}}}')):
            with self.subTest(reply=reply.text):
                self.reply = reply
                with self.assertRaises(fee_watch.FeeServiceError):
                    fee_watch.compare_with_service()

    def test_no_fees_of_ours_is_an_error(self):
        with cache_invalidation_immediate:
            for tier in AuctionFeeTier.objects.filter(auction='iaai'):
                tier.delete()
        with self.assertRaisesMessage(fee_watch.FeeServiceError, 'iaai/secured'):
            fee_watch.compare_with_service()


@OWNER
class CheckAuctionFeesTaskTests(FeeWatchCase):
    def test_owner_hears_nothing_when_fees_match(self):
        check_auction_fees()
        self.assertEqual(self._messages(), [])

    def test_owner_is_told_about_a_difference_and_rates_stay(self):
        self.answers['iaai', 'standard', 8500] = 1300
        before = list(AuctionFeeTier.objects.order_by('pk').values())
        check_auction_fees()
        [text] = self._messages()
        self.assertIn('1 з 4', text)
        self.assertIn('IAAI (secured), ставка $8500: у нас $1230.00, там $1300', text)
        self.assertIn(fee_watch.SOURCE_PAGES['iaai'], text)
        self.assertNotIn(fee_watch.SOURCE_PAGES['copart'], text)
        self.assertEqual(list(AuctionFeeTier.objects.order_by('pk').values()), before)

    def test_long_list_is_cut(self):
        grid = fee_watch.GRIDS[0]
        text = fee_watch.difference_text(45, [fee_watch.Difference(grid, bid, D('1'), D('2')) for bid in range(1, 8)])
        self.assertEqual(text.count('ставка $'), 5)
        self.assertIn('…і ще 2.', text)

    def test_failure_is_retried_first(self):
        self.reply = httpx.Response(429)
        with mock.patch.object(check_auction_fees, 'retry', side_effect=Retry()) as retry, self.assertRaises(Retry):
            check_auction_fees()
        self.assertEqual(retry.call_count, 1)
        self.assertEqual(self._messages(), [])

    def test_last_failure_is_reported(self):
        self.reply = httpx.Response(429)
        check_auction_fees.push_request(retries=check_auction_fees.max_retries)
        self.addCleanup(check_auction_fees.pop_request)
        check_auction_fees.run()
        self.assertEqual(self._messages(), [fee_watch.FAILURE_TEXT])

    @override_settings(FEE_CHECK_ENABLED=False)
    def test_switched_off_check_asks_nothing(self):
        check_auction_fees()
        self.assertEqual(self.asked, [])

    @override_settings(FAILED_TASK_ALERT_CHAT_ID='')
    def test_no_channel_is_logged(self):
        self.answers['iaai', 'standard', 8500] = 1300
        with self.assertLogs('core.tasks', 'WARNING'):
            check_auction_fees()
        self.assertEqual(self._messages(), [])

    def test_schedule_is_weekly(self):
        entry = settings.CELERY_BEAT_SCHEDULE['check-auction-fees-weekly']
        self.assertEqual(entry['task'], check_auction_fees.name)
        self.assertEqual(entry['schedule'].day_of_week, {1})
