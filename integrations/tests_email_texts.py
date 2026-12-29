"""Every kind of e-mail: a one-line subject, the link or the key data in the body, nothing left unrendered."""
import re
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone

from core import tasks as core_tasks
from core import throttles, watchdog
from feedback.models import ContactMessage
from feedback.tasks import announce_waiting_messages
from integrations import lot_collect
from integrations.models import LotAdapterKind, LotSource
from integrations.tests_email import ProjectMailsThroughServiceTests
from leads import client_mail, notify
from leads.tasks import alert_unanswered_leads
from local_listings.models import LocalListing, PromotionTariff
from local_listings.moderation_notify import notify_account_warning, notify_listing_hidden
from local_listings.services import approve_listing, reject_listing
from local_listings.tasks import warn_expiring_listings
from metrics import reports
from payments.models import Payment
from payments.tasks import alert_not_applied, remind_not_applied
from pricing import fee_watch
from pricing.models import Calculation
from pricing.tasks import check_auction_fees
from saved_searches.emails import email_matches
from saved_searches.models import SavedSearch
from site_settings.models import SiteSettings
from task_ledger.models import FailedTask
from tests.base import CleanCacheTestCase
from tests.factories import make_lead, make_local_listing, make_staff, make_user
from users import emails
from users.services import approve_application, block_user, change_block_term, reject_application, unblock_user

SITE = 'https://site.test'
SUPPORT = 'help@support.test'
UNRENDERED = re.compile(r'\{|\}|\bNone\b')


@override_settings(SITE_URL=SITE, FAILED_TASK_ALERT_EMAIL='owner@e2e.test', FAILED_TASK_ALERT_CHAT_ID='',
                   FUNNEL_REPORT_EMAIL='owner@e2e.test', FUNNEL_REPORT_CHAT_ID='')
class EmailTextTests(CleanCacheTestCase):
    """A row of a table is (name, action that sends one letter, fragments the body must contain)."""

    def assert_letters(self, rows):
        for name, send, fragments in rows:
            with self.subTest(name):
                cache.clear()
                mail.outbox.clear()
                with self.captureOnCommitCallbacks(execute=True):
                    send()
                self.assertEqual(len(mail.outbox), 1)
                letter = mail.outbox[0]
                self.assertTrue(letter.subject.strip())
                self.assertNotIn('\n', letter.subject)
                self.assertIsNone(UNRENDERED.search(letter.subject))
                self.assertIsNone(UNRENDERED.search(letter.body), letter.body)
                for fragment in fragments:
                    self.assertIn(fragment, letter.body)

    def test_account_letters(self):
        SiteSettings.load()
        SiteSettings.objects.update(support_email=SUPPORT)
        user = make_user()
        due = timezone.now() + timedelta(days=30)
        removed = emails.send_sign_in_methods_removed
        self.assert_letters([
            ('verify', lambda: emails.send_verification_email(user), [f'{SITE}/verify-email?uid=']),
            ('password reset', lambda: emails.send_password_reset_email(user),
             [f'{SITE}/password-reset/confirm?uid=']),
            ('already registered', lambda: emails.send_already_registered_email(user),
             [f'{SITE}/login', f'{SITE}/password-reset']),
            ('deletion scheduled', lambda: emails.send_account_deletion_scheduled_email(user, due),
             [f'{SITE}/me/data', timezone.localtime(due).strftime('%d.%m.%Y')]),
            ('account deleted', lambda: emails.send_account_deleted_email('gone@mail.test'), ['видалено']),
            ('change confirm', lambda: emails.send_email_change_confirmation('new@mail.test', 'tok1'),
             [f'{SITE}/email-change/confirm?token=tok1']),
            ('change confirm, way back',
             lambda: emails.send_email_change_confirmation('new@mail.test', 'tok1', new_password_needed=True),
             [f'{SITE}/email-change/confirm?token=tok1', f'{SITE}/password-reset']),
            ('change notice', lambda: emails.send_email_change_notice(user, 'new@mail.test', 'tok2'),
             [f'{SITE}/email-change/cancel?token=tok2', 'n***@mail.test']),
            ('changed, with undo', lambda: emails.send_email_changed_notice('old@mail.test', 'new@mail.test', 'tok3'),
             [f'{SITE}/email-change/undo?token=tok3', 'n***@mail.test']),
            ('changed, no undo', lambda: emails.send_email_changed_notice('old@mail.test', 'new@mail.test'),
             ['n***@mail.test', SUPPORT]),
            ('email restored', lambda: emails.send_email_restored_notice('new@mail.test'), [SUPPORT]),
            ('sign-in connected', lambda: emails.send_sign_in_method_notice(user, 'Google', connected=True),
             ['Google', f'{SITE}/me/security']),
            ('sign-in disconnected', lambda: emails.send_sign_in_method_notice(user, 'Google', connected=False),
             ['Google', f'{SITE}/me/security']),
            ('telegram linked', lambda: emails.send_telegram_linked_notice(user, replaced=False),
             [f'{SITE}/me/telegram', f'{SITE}/me/security']),
            ('telegram replaced', lambda: emails.send_telegram_linked_notice(user, replaced=True),
             [f'{SITE}/me/telegram', 'змінено']),
            ('telegram unlinked', lambda: emails.send_telegram_unlinked_notice(user), [f'{SITE}/me/security']),
            *[(f'methods removed: {reason}',
               lambda reason=reason: removed(user, ['Google'], reason=reason, chat_unlinked=True),
               ['Google', 'Telegram', f'{SITE}/me/security'])
              for reason in ('password_reset', 'password_change', 'password_by_support', 'role')],
        ])

    def test_decision_letters(self):
        admin = make_staff(superuser=True)
        blocked = make_user()
        owner = make_user()
        rejected_application = ProjectMailsThroughServiceTests._application(self)

        def approved_application():
            application = ProjectMailsThroughServiceTests._application(self)
            approve_application(application, admin)

        def pending():
            return make_local_listing(owner, status=LocalListing.Status.PENDING)

        listing = make_local_listing(owner)
        self.assert_letters([
            ('dealer rejected', lambda: reject_application(rejected_application, admin, 'Немає виписки'),
             ['Немає виписки']),
            ('dealer approved', lambda: (rejected_application.user.delete(), approved_application()), ['схвалено']),
            ('blocked', lambda: block_user(blocked, admin, 'Спам'), ['Спам', f'{SITE}/contacts']),
            ('block term changed',
             lambda: change_block_term(blocked, admin, timezone.now() + timedelta(days=7), 'Спам удруге'),
             ['Спам удруге', f'{SITE}/contacts']),
            ('unblocked', lambda: unblock_user(blocked, admin, 'Помилка'), ['знято']),
            ('ad approved', lambda: approve_listing(pending(), admin), ['Toyota Camry 2020', f'{SITE}/local/']),
            ('ad rejected', lambda: reject_listing(pending(), admin, 'Нечіткі фото'),
             ['Нечіткі фото', f'{SITE}/me/local-listings']),
            ('ad hidden', lambda: notify_listing_hidden(listing, 'Шахрайство'), ['Toyota Camry 2020', 'Шахрайство']),
            ('account warning', lambda: notify_account_warning(owner, 'Образи'), ['Образи']),
        ])

    def test_ad_term_and_search_letters(self):
        owner = make_user()
        search = SavedSearch.objects.create(user=owner, name='Мій пошук', kind='local', filters={}, email=True)

        def ad_expires():
            make_local_listing(owner, expires_at=timezone.now() + timedelta(days=2))
            warn_expiring_listings()

        self.assert_letters([
            ('ad expires', ad_expires, [f'{SITE}/me/local-listings', f'{SITE}/unsubscribe/']),
            ('saved search',
             lambda: email_matches(owner.pk, search, 'Нові оголошення', [('Skoda Fabia', '/local/7')], 3, '/local'),
             [f'{SITE}/local/7', f'{SITE}/local', 'Мій пошук', f'{SITE}/unsubscribe/']),
        ])

    def test_calculation_letter(self):
        calculation = Calculation.objects.create(
            inputs_snapshot={'auction_price_usd': '5000', 'engine_cc': 2000, 'fuel_type': 'petrol',
                             'vehicle_year': 2020},
            rates_snapshot={}, breakdown={'total_usd_full': '15000.00'},
            total_usd=Decimal('12000'), total_uah=Decimal('600000'))
        self.assert_letters([
            ('calculation', lambda: client_mail.send_calculation('c@mail.test', calculation),
             ['$15000.00', f'{SITE}/calculator?auction_price_usd=5000']),
        ])

    def test_admin_test_letter_and_funnel_report(self):
        self.client.force_login(make_staff('boss@mail.test', superuser=True))
        report = reports.build_report()
        self.assert_letters([
            ('admin test', lambda: self.client.post('/admin/integrations/status/test-email/'), ['тестовий лист']),
            ('funnel report', lambda: reports.dispatch_report(report), ['Воронка AUTOforYOU', 'Заявки: 0']),
        ])

    def test_owner_alerts(self):
        lead = make_lead()
        ContactMessage.objects.create(reply_to='c@mail.test', topic='other', text='Питання', consent_at=timezone.now())
        FailedTask.objects.create(task_name='pricing.tasks.sample')
        source = LotSource.objects.create(code='demo-source', title='Demo', adapter=LotAdapterKind.values[0])
        tariff = PromotionTariff.objects.create(
            code='na-top', name='ТОП', type='top', price=Decimal('79.00'), currency='UAH', duration_days=7)
        payment = Payment.objects.create(
            user=make_user(), tariff=tariff, order_id='promo-1-na-top-5f1c', amount=Decimal('79.00'), currency='UAH',
            status=Payment.Status.COMPLETED, purpose=Payment.Purpose.LOCAL_LISTING_PROMOTE)
        Payment.objects.filter(pk=payment.pk).update(updated_at=timezone.now() - timedelta(days=2))
        self.assertEqual(list(Payment.objects.not_applied()), [payment])
        leads_url = f'{SITE}/admin/leads/lead/'

        def fee_check():
            with override_settings(FEE_CHECK_ENABLED=True), \
                    mock.patch.object(fee_watch, 'compare_with_service', return_value=(3, ['x'])), \
                    mock.patch.object(fee_watch, 'difference_text', return_value='⚠ збори розійшлися: 1 з 3'):
                check_auction_fees()

        def unanswered():
            with mock.patch('metrics.reports.unanswered_leads', return_value=([lead.pk], [])):
                alert_unanswered_leads()

        def disk():
            with override_settings(DISK_ALERT_THRESHOLD_PERCENT=0):
                core_tasks.alert_disk_usage()

        def failed_tasks():
            with override_settings(FAILED_TASK_ALERT_THRESHOLD=1):
                core_tasks.alert_failed_task_growth()

        self.assert_letters([
            ('failed tasks', failed_tasks, ['pricing.tasks.sample']),
            ('disk', disk, ['диск заповнено', 'docs/RUNBOOK.md']),
            ('watchdog', lambda: core_tasks._report_watchdog('beat', watchdog.Problem('stale', 'Beat мовчить')),
             ['Beat мовчить', 'docs/RUNBOOK.md']),
            ('cache down', throttles._notify_owner, ['Redis', 'docs/RUNBOOK.md']),
            ('contact message', announce_waiting_messages, [f'{SITE}/admin/feedback/contactmessage/']),
            ('lot source', lambda: lot_collect._alert(source.pk, 'timeout'), ['demo-source', 'timeout']),
            ('lead undelivered', lambda: notify.alert_owner_undelivered([lead]), [lead.public_id, leads_url]),
            ('lead backup chat', lambda: notify.alert_owner_backup_used(lead, 'forbidden'),
             [lead.public_id, 'forbidden', leads_url]),
            ('leads unanswered', unanswered, [': 1,', leads_url]),
            ('payment not applied', lambda: alert_not_applied(payment.pk), [payment.order_id]),
            ('payment reminder', remind_not_applied, [payment.order_id]),
            ('auction fees', fee_check, ['1 з 3']),
        ])
