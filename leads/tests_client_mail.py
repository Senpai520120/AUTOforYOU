"""Second chance (10.14): calculation link, «send to myself», the letter with the request code, mailing consent."""
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.core import mail
from django.test import override_settings
from django_redis.exceptions import ConnectionInterrupted

from integrations.tasks import send_email_task
from leads import client_mail
from leads.models import Lead
from leads.services import create_lead
from notifications.models import MarketingSettings
from notifications.tokens import make_lead_token
from pricing.models import DEFAULT_DEMO_BANNER_TITLE, Calculation
from pricing.services import calculation_token
from site_settings.models import SiteSettings
from tests.base import CleanCacheTestCase
from tests.factories import auth_client, make_user
from users.models import ConsentDocument, ConsentRecord

SEND_URL = '/api/v1/leads/send-calculation/'
OPTIONS_URL = '/api/v1/leads/email-options/'
TO = 'client@example.com'


def make_calculation(user=None):
    return Calculation.objects.create(
        user=user, total_usd='12000.00', total_uah='500000.00', rates_snapshot={},
        breakdown={'total_usd_full': '15000.00'},
        inputs_snapshot={'auction_price_usd': '8500.00', 'fuel_type': 'petrol', 'vehicle_year': 2019,
                         'engine_cc': 2000, 'ua_delivery_rate': None, 'calculation_date': '2046-01-01'},
    )


@override_settings(CAPTCHA_PROVIDER='off', EMAIL_MODE='real', DEFAULT_FROM_EMAIL='noreply@site.test', SITE_URL='https://site.test')
class SendCalculationTests(CleanCacheTestCase):
    def send(self, calculation, *, client=None, to=TO, token=None):
        data = {'email': to, 'calculation_id': calculation.pk,
                'calculation_token': calculation_token(calculation) if token is None else token,
                'comment': 'BUY NOW http://spam.example'}
        with self.captureOnCommitCallbacks(execute=True):
            return (client or self.client).post(SEND_URL, data, content_type='application/json') \
                if client is None else client.post(SEND_URL, data, format='json')

    def test_guest_gets_the_fixed_letter_with_the_link(self):
        response = self.send(make_calculation())
        self.assertEqual(response.status_code, 204)
        [letter] = mail.outbox
        self.assertEqual(letter.to, [TO])
        self.assertIn('$15000.00', letter.body)
        self.assertNotIn('spam.example', letter.body)
        link = next(word for word in letter.body.split() if word.startswith('https://site.test/calculator?'))
        self.assertEqual(parse_qs(urlsplit(link).query), {
            'auction_price_usd': ['8500.00'], 'fuel_type': ['petrol'], 'vehicle_year': ['2019'],
            'engine_cc': ['2000'], 'show': ['1'],
        })

    def test_repair_range_is_a_separate_line_and_stays_in_the_link(self):
        calculation = make_calculation()
        calculation.breakdown['repair'] = {
            'source': 'admin', 'damage_type': 'Передня частина', 'min_usd': '1200.00', 'max_usd': '2500.00',
        }
        calculation.inputs_snapshot.update(repair_rate=3, repair_min_usd=None, repair_max_usd=None)
        calculation.save()
        self.send(calculation)
        [letter] = mail.outbox
        self.assertIn('Ремонт (орієнтовно, у суму «Разом» не входить): $1200.00 - $2500.00, '
                      'пошкодження: Передня частина.', letter.body)
        self.assertIn('$15000.00', letter.body)
        link = next(word for word in letter.body.split() if word.startswith('https://site.test/calculator?'))
        self.assertEqual(parse_qs(urlsplit(link).query)['repair_rate'], ['3'])

    def test_own_repair_figures_are_not_presented_as_ours(self):
        calculation = make_calculation()
        calculation.breakdown['repair'] = {
            'source': 'user', 'damage_type': '', 'min_usd': '100.00', 'max_usd': '200.00',
        }
        calculation.save()
        self.send(calculation)
        self.assertIn('$100.00 - $200.00, власна оцінка.', mail.outbox[0].body)

    def test_wrong_token_is_not_found(self):
        self.assertEqual(self.send(make_calculation(), token='wrong').status_code, 404)
        self.assertEqual(mail.outbox, [])

    def test_someone_elses_calculation_is_not_found(self):
        calculation = make_calculation(user=make_user())
        self.assertEqual(self.send(calculation).status_code, 404)
        self.assertEqual(self.send(calculation, client=auth_client(make_user())).status_code, 404)
        self.assertEqual(mail.outbox, [])

    def test_owner_sends_own_calculation(self):
        owner = make_user()
        self.assertEqual(self.send(make_calculation(user=owner), client=auth_client(owner)).status_code, 204)
        self.assertEqual(len(mail.outbox), 1)

    def test_one_address_is_not_flooded(self):
        calculation = make_calculation()
        codes = [self.send(calculation).status_code for _ in range(4)]
        self.assertEqual(codes, [204] * 4)
        self.assertEqual(len(mail.outbox), 3)

    def test_ip_limit(self):
        calculation = make_calculation()
        codes = [self.send(calculation, to=f'c{i}@example.com').status_code for i in range(6)]
        self.assertEqual(codes, [204] * 5 + [429])

    @override_settings(CAPTCHA_PROVIDER='honeypot')
    def test_captcha_is_required(self):
        self.assertEqual(self.send(make_calculation()).status_code, 400)
        self.assertEqual(mail.outbox, [])

    @override_settings(EMAIL_MODE='off')
    def test_without_mail_the_block_is_off(self):
        self.assertIs(self.client.get(OPTIONS_URL).json()['email_available'], False)
        self.assertEqual(self.send(make_calculation()).status_code, 503)


@override_settings(EMAIL_MODE='real', DEFAULT_FROM_EMAIL='noreply@site.test', SITE_URL='https://site.test')
class LeadLetterAndConsentTests(CleanCacheTestCase):
    def setUp(self):
        super().setUp()
        settings_row = SiteSettings.load()
        settings_row.partner_name = 'Партнер Тест'
        settings_row.save()

    def lead(self, **kw):
        data = {'name': 'Spam http://spam.example', 'phone': '0671234567', 'email': TO, 'source': 'landing',
                'comment': 'visitor text'}
        data.update(kw)
        with self.captureOnCommitCallbacks(execute=True):
            return create_lead(user=None, data=data, calculation=kw.pop('calculation', None))

    def client_letters(self):
        return [m for m in mail.outbox if m.to == [TO]]

    def test_client_gets_the_code_and_link_without_visitor_text(self):
        data = {'name': 'Spam http://spam.example', 'phone': '0671234567', 'email': TO, 'source': 'calculator'}
        with self.captureOnCommitCallbacks(execute=True):
            lead = create_lead(user=None, data=data, calculation=make_calculation())
        [letter] = self.client_letters()
        self.assertIn(lead.public_id, letter.subject)
        self.assertIn(lead.public_id, letter.body)
        self.assertIn('https://site.test/calculator?', letter.body)
        self.assertNotIn('spam.example', letter.body)

    def test_no_letter_without_email_or_for_a_repeat(self):
        self.lead(email='')
        self.assertEqual(self.client_letters(), [])
        self.lead(phone='0679999999')
        self.lead(phone='0679999999')
        self.assertEqual(len(self.client_letters()), 1)

    def consents(self):
        return ConsentRecord.objects.filter(document=ConsentDocument.MARKETING)

    def test_marketing_consent_needs_a_tick_a_text_and_an_address(self):
        self.lead(marketing_consent=True)
        self.assertFalse(self.consents().exists())  # no text yet
        MarketingSettings.objects.create(consent_text='Надсилайте мені новини')
        self.lead(phone='0670000001', marketing_consent=False)
        self.lead(phone='0670000002', marketing_consent=True, email='')
        self.assertFalse(self.consents().exists())
        lead = self.lead(phone='0670000003', marketing_consent=True)
        self.assertEqual([c.lead for c in self.consents()], [lead])

    def test_no_mailing_consent_for_a_repeat(self):
        MarketingSettings.objects.create(consent_text='Надсилайте мені новини')
        self.lead(email='own@example.com')
        self.lead(marketing_consent=True)
        self.assertFalse(self.consents().exists())

    def test_new_request_does_not_undo_the_opt_out(self):
        MarketingSettings.objects.create(consent_text='Надсилайте мені новини')
        client_mail.mailing_subscription(self.lead().pk).set_unsubscribed(True)
        again = self.lead(phone='0670000009', email=TO.upper(), marketing_consent=True)
        self.assertIsNotNone(again.marketing_unsubscribed_at)
        self.assertFalse(self.consents().exists())

    def test_options_show_the_admin_text(self):
        self.assertEqual(self.client.get(OPTIONS_URL).json()['marketing_consent_text'], '')
        MarketingSettings.objects.create(consent_text=' Надсилайте мені новини ')
        self.assertEqual(self.client.get(OPTIONS_URL).json()['marketing_consent_text'], 'Надсилайте мені новини')

    def unsubscribe_url(self, token):
        return f'/api/v1/notifications/unsubscribe/{token}/'

    @patch('django.core.signing.time.time', return_value=1_800_000_000)  # the token holds the second it was made in
    def test_unsubscribe_link_only_with_the_mailing_consent(self, _time):
        MarketingSettings.objects.create(consent_text='Надсилайте мені новини')
        self.lead(marketing_consent=False)
        [plain] = self.client_letters()
        self.assertNotIn('/unsubscribe/', plain.body)
        self.assertNotIn('List-Unsubscribe', plain.extra_headers)
        mail.outbox.clear()
        lead = self.lead(phone='0670000009', marketing_consent=True, email='Other@example.com')
        [letter] = mail.outbox[-1:]
        token = make_lead_token(lead.pk)
        self.assertIn(f'https://site.test/unsubscribe/{token}', letter.body)
        self.assertEqual(letter.extra_headers['List-Unsubscribe'],
                         f'<https://site.test{self.unsubscribe_url(token)}>')

    def test_guest_unsubscribes_every_request_of_the_address_without_login(self):
        first = self.lead()
        self.lead(phone='0670000001', email='other@example.com')
        second = self.lead(phone='0670000002', email=TO.upper())
        url = self.unsubscribe_url(make_lead_token(first.pk))
        self.assertIs(self.client.get(url).json()['unsubscribed'], False)
        self.assertFalse(Lead.objects.filter(marketing_unsubscribed_at__isnull=False).exists())  # GET changes nothing
        response = self.client.post(url)
        self.assertEqual(response.json(), {
            'kind': 'marketing', 'topic': 'пропозиції та новини', 'unsubscribed': True})
        self.assertEqual(set(Lead.objects.filter(marketing_unsubscribed_at__isnull=False)), {first, second})
        self.client.post(url, {'action': 'resubscribe'})
        self.assertFalse(Lead.objects.filter(marketing_unsubscribed_at__isnull=False).exists())

    def test_forged_or_anonymised_link_changes_nothing(self):
        lead = self.lead()
        self.lead(phone='0670000001', email='')
        token = make_lead_token(lead.pk)
        self.assertEqual(self.client.post(self.unsubscribe_url(token[:-1] + ('a' if token[-1] != 'a' else 'b'))
                                          ).status_code, 400)
        Lead.objects.filter(pk=lead.pk).update(email='')
        self.assertEqual(self.client.post(self.unsubscribe_url(token)).status_code, 400)
        self.assertFalse(Lead.objects.filter(marketing_unsubscribed_at__isnull=False).exists())

    def test_redelivered_email_task_is_not_sent_twice(self):
        for _ in range(2):
            send_email_task.apply(args=[TO, 'Тема', 'Текст'], task_id='same-message')
        self.assertEqual(len(mail.outbox), 1)

    def test_broken_cache_does_not_lose_or_fail_a_letter(self):
        for method in ('get', 'set'):
            with self.subTest(method), patch(f'integrations.tasks.cache.{method}', side_effect=ConnectionInterrupted(None)):
                mail.outbox.clear()
                result = send_email_task.apply(args=[TO, 'Тема', 'Текст'], task_id=f'broken-{method}')
                self.assertTrue(result.successful())
                self.assertEqual(len(mail.outbox), 1)

    def test_url_skips_empty_inputs(self):
        self.assertNotIn('ua_delivery_rate', client_mail.calculation_url(make_calculation()))


@override_settings(EMAIL_MODE='real', DEFAULT_FROM_EMAIL='noreply@site.test', SITE_URL='https://site.test')
class DemoRatesLetterTests(CleanCacheTestCase):
    def test_only_a_calculation_on_checked_rates_goes_without_the_mark(self):
        for snapshot, marked in (({}, True), ({'is_demo': True}, True), ({'is_demo': False}, False)):
            with self.subTest(snapshot=snapshot):
                mail.outbox.clear()
                calculation = make_calculation()
                calculation.rates_snapshot = snapshot
                with self.captureOnCommitCallbacks(execute=True):
                    client_mail.send_calculation(f'{len(snapshot)}{marked}@example.com', calculation)
                [letter] = mail.outbox
                self.assertIs(DEFAULT_DEMO_BANNER_TITLE in letter.body, marked)
