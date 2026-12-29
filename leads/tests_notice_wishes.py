"""The broker notice carries the budget, wanted time and city; the partner group journal stays as it was."""
from decimal import Decimal

from leads import notify
from leads.models import LeadNotificationSettings, NeededWhen
from leads.services import journal_text
from tests.base import CleanCacheTestCase
from tests.factories import make_lead

WISHES = dict(budget_usd=Decimal('12000'), needed_when=NeededWhen.MONTH, city='Львів <центр>')


class NoticeWishesTests(CleanCacheTestCase):
    def test_telegram_notice_has_all_three_escaped(self):
        text = notify.render_new_lead_text(make_lead(**WISHES), '{id}')
        self.assertIn('Бюджет: $12 000', text)
        self.assertIn('Коли потрібне авто: Протягом місяця', text)
        self.assertIn('Місто: Львів &lt;центр&gt;', text)

    def test_nothing_is_added_when_the_client_gave_nothing(self):
        lead = make_lead()
        self.assertEqual(notify.render_new_lead_text(lead, '{id}'), lead.public_id)
        _subject, body = notify.render_new_lead_email(lead, LeadNotificationSettings(email_body_template='{id}'))
        self.assertEqual(body, lead.public_id)

    def test_mail_hides_a_phone_typed_into_the_city(self):
        lead = make_lead(**{**WISHES, 'city': 'Київ +380671112233'})
        _subject, body = notify.render_new_lead_email(lead, LeadNotificationSettings(email_body_template='{id}'))
        self.assertIn('Бюджет: $12 000', body)
        self.assertIn('Коли потрібне авто: Протягом місяця', body)
        self.assertNotIn('380671112233', body)

    def test_city_cannot_add_lines_to_the_notice(self):
        lead = make_lead(city='Київ\r\nТелефон: інший\u2028кінець')
        line = 'Місто: Київ Телефон: інший кінець'
        self.assertIn(line, notify.render_new_lead_text(lead, '{id}'))
        _subject, body = notify.render_new_lead_email(lead, LeadNotificationSettings(email_body_template='{id}'))
        self.assertIn(line, body)

    def test_journal_to_the_partner_group_does_not_gain_the_wanted_time(self):
        self.assertNotIn('Протягом місяця', journal_text(make_lead(**WISHES)))
