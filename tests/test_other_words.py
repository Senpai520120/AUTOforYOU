"""One word out of several: the choice by a name, a kind or a state, tried with every neighbour. Found by pairs of live mutants."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from local_listings import link_import
from local_listings.models import LocalListing
from messaging import direct
from messaging.models import RecipientRole
from pricing import calculator, nbu
from pricing.models import BrokerServiceFee, ExchangeRate, RateSource
from saved_searches import lot_alerts
from telegram_bot import channel, moderation, texts
from telegram_bot.models import ChannelPost
from tests.base import CleanCacheTestCase
from tests.factories import make_local_listing, make_moderator, make_user
from users import oidc, oidc_views


class MoneyTests(CleanCacheTestCase):
    def test_the_repair_range_that_was_chosen(self):
        ranges = [SimpleNamespace(pk=pk) for pk in (2, 1, 3)]
        with patch('pricing.calculator.is_active', return_value=True):
            self.assertEqual([getattr(calculator.pick_repair_range(ranges, pk, None), 'pk', None) for pk in (1, 2, 3, 4, None)], [1, 2, 3, None, None])

    def test_price_of_a_repair_in_words(self):
        for mode, text in (('fixed', '$500'), ('percent', '10% від ціни аукціону')):
            with self.subTest(mode=mode):
                self.assertEqual(str(BrokerServiceFee(title='x', fee_mode=mode, amount_usd=500, percent=10)), f'x: {text}')

    def test_a_rate_is_saved_again_only_when_it_differs(self):
        day = date(2026, 5, 5)

        def store(rate, source):
            return nbu._save(SimpleNamespace(from_currency='USD', to_currency='UAH', rate=Decimal(rate), source=source), day)
        for rate, source, saved in (('41', RateSource.NBU, True), ('41', RateSource.NBU, False), ('40', RateSource.NBU, True), ('42', RateSource.NBU, True)):
            with self.subTest(rate=rate, source=source):
                self.assertIs(store(rate, source), saved)
                self.assertEqual(ExchangeRate.objects.get(date=day, from_currency='USD', to_currency='UAH').rate, Decimal(rate))

    def test_the_sum_belongs_to_the_same_car(self):
        facts = {'engine_cc': 2000, 'fuel_type': 'petrol', 'vehicle_year': 2020}
        vehicle = SimpleNamespace(engine_cc=2000, fuel_type='petrol', year=2020)
        for change in ({}, {'engine_cc': 1999}, {'engine_cc': 2001}, {'fuel_type': 'diesel'}, {'fuel_type': 'z'}, {'vehicle_year': 2019}, {'vehicle_year': 2021},
                       {'auction_price_usd': '99'}, {'auction_price_usd': '101'}):
            calculation = SimpleNamespace(inputs_snapshot={'auction_price_usd': '100', **facts, **change}, breakdown={'total_usd_full': 'sum'})
            with self.subTest(change=change):
                listing = SimpleNamespace(calculation=calculation, currency='USD', vehicle=vehicle, price=Decimal(100))
                self.assertEqual(lot_alerts._turnkey_total_usd(listing), None if change else 'sum')


class PageOfAnotherSiteTests(SimpleTestCase):
    def test_which_script_holds_the_facts(self):
        for kind, kept in (('application/ld+json', 1), (' Application/LD+JSON ', 1), ('application/json', 0), ('text/javascript', 0), ('', 0)):
            parser = link_import._Reader()
            parser.feed(f'<style type="application/ld+json">{{}}</style><script type="{kind}">{{"a": 1}}</script><noscript>x</noscript>')
            with self.subTest(kind=kind):
                self.assertEqual(len(parser.ld), kept)
                self.assertEqual(parser.ld, ['{"a": 1}'] * kept)

    def test_currency_of_another_sum_is_left_out(self):
        def read(*found):
            page = SimpleNamespace(texts=['x'] * len(found), description='')
            with patch('local_listings.link_import.ad_text.read', side_effect=[SimpleNamespace(data=data) for data in found]):
                return link_import._read(page)[0]
        for price, currency in (('100', 'USD'), ('99', None), ('101', None), (None, None)):
            second = {'currency': 'USD'} if price is None else {'price': price, 'currency': 'USD'}
            with self.subTest(price=price):
                self.assertEqual(read({'price': '100'}, second).get('currency'), currency)
        self.assertEqual(read({'year': '2020'}, {'currency': 'USD'})['currency'], 'USD')


class BotTextTests(SimpleTestCase):
    def errors(self, text):
        checker = texts._TagChecker()
        checker.feed(text)
        return len(checker.errors)

    def test_tags(self):
        for text, errors in (
            ('<a href="https://a.test">x</a>', 0), ('<b href="https://a.test">x</b>', 1), ('<u href="https://a.test">x</u>', 1), ('<a class="x" href="https://a.test">x</a>', 1),
            ('<a title="x">x</a>', 1), ('<code class="language-python">x</code>', 0), ('<code href="x">x</code>', 1), ('<code title="x">x</code>', 1),
            ('<code class="x">x</code>', 1), ('<a href="https://a.test"><a href="https://a.test">x</a></a>', 1), ('<a href="https://a.test"><b>x</b></a>', 0),
            ('<b><i>x</b></i>', 1), ('<i><b>x</i></b>', 1), ('</b>', 1),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.errors(text), errors)


class BotTests(CleanCacheTestCase):
    def test_sold(self):
        for status in LocalListing.Status.values:
            with self.subTest(status=status):
                self.assertIs(channel.is_sold(LocalListing(status=status)), status == LocalListing.Status.SOLD)

    def test_a_forced_post_replaces_only_a_posted_one(self):
        ad = make_local_listing(make_user())
        states = channel.ChannelPostStatus
        for status, again in ((states.POSTED, True), (states.SENDING, False), (states.QUEUED, False)):
            ChannelPost.objects.all().delete()
            post = ChannelPost.objects.create(local_listing=ad, chat_id='@a', status=status, message_id=5)
            with self.subTest(status=status), patch('telegram_bot.channel.pick_local_channel', return_value=('@a', '')), patch('telegram_bot.channel._publish_blocker', return_value=''):
                channel.request_publish(ad, force=True)
                post.refresh_from_db()
                self.assertEqual(post.status, states.QUEUED if again else status)
                self.assertIs(post.message_id is None, again)

    def test_a_faster_moderator(self):
        moderator, S = make_moderator(), LocalListing.Status
        for step, own in ((lambda ad: moderation.approve(moderator, ad.pk, ''), S.ACTIVE), (lambda ad: moderation.reject(moderator, ad.pk, '0'), S.REJECTED)):
            for status in S.values:
                ad = make_local_listing(make_user(), status=S.PENDING)

                def decide(ad, *_, new=status, **__):
                    ad.status = new
                with self.subTest(own=own, status=status), patch('telegram_bot.moderation.approve_listing', side_effect=decide), \
                        patch('telegram_bot.moderation.reject_listing', side_effect=decide):
                    self.assertIs(step(ad).text.startswith(texts.get_text('md_gone')), status != own)


class NameTests(CleanCacheTestCase):
    def test_a_master_in_the_list_of_blocked(self):
        for roles, name in (((RecipientRole.MASTER,), 'n0'), (('a', RecipientRole.MASTER, 'z'), 'n1'), (('a',), 'own'), (('z',), 'own')):
            with self.subTest(roles=roles), patch('messaging.direct.Conversation') as found, patch('messaging.direct.public_display_name', return_value='own'), \
                    patch('messaging.direct.identity', side_effect=[(f'n{number}', role) for number, role in enumerate(roles)]):
                shared = MagicMock()
                shared.filter.return_value.exists.return_value = False
                shared.__iter__.return_value = iter(roles)
                found.objects.filter.return_value.filter.return_value = shared
                self.assertEqual(direct.name_for(None, None), name)

    def test_a_cancelled_sign_in(self):
        view = next(c for c in vars(oidc_views).values() if hasattr(c, '_load_flow'))
        for error, code in (('access_denied', 'cancelled'), ('a', 'failed'), ('server_error', 'failed')):
            with self.subTest(error=error), self.assertRaises(oidc.OidcError) as refused:
                view._load_flow(SimpleNamespace(query_params={'error': error}))
            self.assertEqual(refused.exception.code, code)
