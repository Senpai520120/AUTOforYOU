"""Conditions that were tested with one value only: here is the other one. Found by pairs of live mutants (`==` as `>=` and as `<=`)."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, override_settings
from PIL import Image

from content import views as content_views
from core import health, launch, monitoring, uploads
from favorites import services as favorites
from integrations import captcha, checks, registry
from integrations.base import MODE_DEMO, MODE_REAL
from landings import views as landing_views
from leads import tasks as lead_tasks
from leads.models import CommissionMode, CommissionTerms
from tests.base import CleanCacheTestCase
from tests.factories import make_lead


class LookupTests(CleanCacheTestCase):
    """The page asked for, not the first one of the list."""
    SLUGS = ('b', 'a', 'c')

    def test_article(self):
        with patch('content.views._blog_cards', return_value=[{'slug': slug, 'updated_at': slug} for slug in self.SLUGS]), \
                patch('content.views.cache.get', side_effect=lambda key: {'key': key}), \
                patch('content.views._with_absolute_cover', side_effect=lambda data, _: data):
            for slug in self.SLUGS:
                answer = content_views.BlogPostView().get(None, slug)
                with self.subTest(slug=slug):
                    self.assertEqual(answer.data['key'], content_views.BLOG_POST_CACHE_KEY.format(slug=slug, updated_at=slug))

    def test_selection(self):
        pairs = [(SimpleNamespace(slug=slug), []) for slug in self.SLUGS]
        with patch('landings.views.available_selections', return_value=pairs), patch('landings.views.SelectionDetailSerializer') as shown:
            shown.side_effect = lambda pair: SimpleNamespace(data=pair[0].slug)
            self.assertEqual([landing_views.SelectionDetailView().get(None, slug).data for slug in self.SLUGS], list(self.SLUGS))


class StateTests(CleanCacheTestCase):
    def test_a_cache_that_answers_something_else(self):
        for answer, healthy in (('1', True), ('0', False), ('2', False), (None, False)):
            with self.subTest(answer=answer), patch('core.health.cache') as cache:
                cache.get.return_value = answer
                self.assertIs(health._check_cache(), healthy)

    def test_only_the_first_wave_is_checked(self):
        for wave in (0, 2):
            with self.subTest(wave=wave), self.assertRaises(ValueError):
                launch.run_checks(wave=wave)

    def test_only_the_component_becomes_a_tag(self):
        scope = MagicMock()
        with patch('core.monitoring._enabled', True), patch('sentry_sdk.new_scope') as opened, patch('sentry_sdk.capture_message'):
            opened.return_value.__enter__.return_value = scope
            monitoring.capture_message('x', extra={'a': '1', 'component': 'web', 'z': '2'})
        scope.set_tag.assert_called_once_with('component', 'web')
        self.assertEqual(scope.set_extra.call_count, 3)

    def test_warning_about_test_payments(self):
        for key, mode, warned, about_money in (('liqpay', MODE_DEMO, True, True), ('liqpay', MODE_REAL, False, False), ('carvertical', MODE_DEMO, True, False),
                                               ('sms', MODE_DEMO, True, False)):
            status = SimpleNamespace(key=key, mode=mode, title='x', mode_setting='X', configured=True, reason='', env_vars=())
            with self.subTest(key=key, mode=mode), override_settings(DEBUG=False), patch.object(checks, 'get_statuses', return_value=[status]):
                found = [message.msg for message in checks.check_integration_modes(None) if message.id == 'integrations.W002']
                self.assertEqual((len(found), any('sandbox' in text for text in found)), (int(warned), about_money))

    def test_captcha_without_a_key(self):
        for provider, key, verifier, public in (
            ('off', '', captcha.DisabledVerifier, 'off'), ('turnstile', 'k', captcha.TurnstileVerifier, 'turnstile'),
            ('honeypot', 'k', captcha.HoneypotVerifier, 'honeypot'), ('zzz', 'k', captcha.HoneypotVerifier, 'honeypot'),
        ):
            with self.subTest(provider=provider), override_settings(CAPTCHA_PROVIDER=provider, TURNSTILE_SECRET_KEY=key, TURNSTILE_SITE_KEY='site'):
                self.assertIs(type(captcha.get_captcha_verifier()), verifier)
                config = captcha.captcha_public_config()
                self.assertEqual((config['provider'], config['site_key'], 'form_token' in config),
                                 (public, 'site' if public == 'turnstile' else '', public == 'honeypot'))

    def test_note_about_the_sender(self):
        for state, notes in ((registry.ENV_SET, 0), ('а', 1), ('я', 1), ('', 1)):
            with self.subTest(state=state), patch('integrations.registry.env_state', return_value=state):
                self.assertEqual(sum('DEFAULT_FROM_EMAIL' in note and state in note for note in registry._email().notes), notes)


class LeadTests(CleanCacheTestCase):
    def test_terms_by_name(self):
        for mode, text in ((CommissionMode.PERCENT, '5%'), (CommissionMode.FIXED, '100 USD')):
            with self.subTest(mode=mode):
                terms = CommissionTerms(mode=mode, percent=Decimal(5), amount=Decimal(100), currency='USD', valid_from='2026-01-01')
                self.assertEqual(str(terms), f'{text} з 2026-01-01')
                self.assertRaises(ValidationError, terms.clean)

    @override_settings(LEAD_JOURNAL_CHAT_ID='@x')
    def test_only_sent_ones_are_counted(self):
        leads = [make_lead(public_id=f'T-{number}') for number in range(5)]
        type(leads[0]).objects.update(created_at=lead_tasks.timezone.now() - lead_tasks.RESEND_MAX_AGE / 2)
        with patch('leads.services.send_journal_message', side_effect=['sent', 'failed', 'already_sent', 'zzz', 'sent']):
            self.assertEqual(lead_tasks.resend_journal(), {'sent': 2, 'tried': 5})


class SmallTests(SimpleTestCase):
    def test_colours_of_a_photo(self):
        for fmt, mode, target in (('PNG', 'L', 'L'), ('PNG', 'P', 'RGB'), ('PNG', '1', 'RGB'), ('PNG', 'RGBA', 'RGBA'), ('WEBP', 'L', 'RGB'), ('JPEG', 'L', 'L'),
                                  ('JPEG', 'RGBA', 'RGB')):
            with self.subTest(fmt=fmt, mode=mode):
                self.assertEqual(uploads._target_mode(Image.new(mode, (1, 1)), fmt), target)

    def test_folders_of_uploads(self):
        self.assertEqual([uploads.UuidUploadTo('b') == other for other in (uploads.UuidUploadTo('b/'), uploads.UuidUploadTo('a'), uploads.UuidUploadTo('c'), 'b')],
                         [True, False, False, False])

    def test_the_next_portion_of_notices(self):
        for found, handled, again in ((3, 1, True), (3, 0, False), (2, 1, False)):
            with self.subTest(found=found, handled=handled), patch('favorites.services.BATCH_SIZE', 3), \
                    patch('favorites.services._send_notice', return_value=handled), patch('favorites.services.PriceDropNotice') as notices, \
                    patch('favorites.tasks.send_price_drop_notices.delay') as again_later:
                notices.objects.filter.return_value.order_by.return_value.values_list.return_value = range(found)
                favorites.send_price_drop_notices()
                self.assertIs(again_later.called, again)
