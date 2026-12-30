"""Transactional emails to the client (10.14). Fixed templates: no text typed by a visitor gets into a letter."""
from urllib.parse import urlencode

from django.utils import timezone

from core.links import site_url
from integrations.email import EmailProvider, send_email
from notifications.tokens import make_lead_token
from pricing.cache import get_calculator_settings
from users.models import ConsentDocument
from users.throttles import consume_email_slot

from .models import Lead

# Calculator inputs that make up a shareable link: numbers and choices only, no personal data.
LINK_PARAMS = (
    'auction_price_usd', 'engine_cc', 'fuel_type', 'hybrid_engine', 'vehicle_year', 'battery_capacity_kwh', 'auction',
    'auction_location', 'us_state', 'us_port', 'eu_port', 'member_type', 'payment_type', 'title_type',
    'ua_delivery_rate', 'repair_rate', 'repair_min_usd', 'repair_max_usd',
)
CALCULATION_SUBJECT = 'AUTOforYOU: ваш розрахунок вартості авто «під ключ»'
LEAD_SUBJECT = 'AUTOforYOU: заявку {code} отримано'
MAILING_KIND = 'marketing'
MAILING_TOPIC = 'пропозиції та новини'


def email_available() -> bool:
    return EmailProvider().resolution().configured


def calculation_url(calculation) -> str:
    """Link that fills the calculator with the same inputs; prices are recounted with the current rates."""
    inputs = calculation.inputs_snapshot or {}
    params = {key: inputs[key] for key in LINK_PARAMS if inputs.get(key) not in (None, '')}
    params['show'] = 1
    return f'{site_url()}/calculator?{urlencode(params)}'


def _calculation_lines(calculation) -> list[str]:
    total = (calculation.breakdown or {}).get('total_usd_full') or calculation.total_usd
    repair = (calculation.breakdown or {}).get('repair')
    repair_lines = [
        f'Ремонт (орієнтовно, у суму «Разом» не входить): ${repair["min_usd"]} - ${repair["max_usd"]}, '
        + ('власна оцінка.' if repair['source'] == 'user' else f'пошкодження: {repair["damage_type"]}.')
    ] if repair else []
    demo_lines = []
    # A snapshot written before the flag existed cannot vouch for its rates (as on the shared link).
    if (calculation.rates_snapshot or {}).get('is_demo', True):
        texts = get_calculator_settings()
        demo_lines = [f'{texts.demo_banner_title}. {texts.demo_banner_text}']
    return [
        *demo_lines,
        f'Разом: ${total} (орієнтовно).',
        *repair_lines,
        f'Відкрити розрахунок: {calculation_url(calculation)}',
        'Суми на сторінці рахуються за тарифами, чинними на день відкриття.',
    ]


def send_calculation(email: str, calculation) -> bool:
    """True if the letter was queued. The per-address limit keeps the form from flooding a stranger's inbox:
    over the limit the answer is the same, the letter is just not sent."""
    if not consume_email_slot(email, kind='calculation'):
        return True
    body = '\n'.join([
        'Ви попросили надіслати собі розрахунок на сайті AUTOforYOU.', '',
        *_calculation_lines(calculation), '',
        'Якщо ви цього не просили, просто проігноруйте лист.',
    ])
    return send_email(email, CALCULATION_SUBJECT, body)['queued']


def send_lead_confirmation(lead_id: int) -> None:
    lead = Lead.objects.select_related('calculation').filter(pk=lead_id).first()
    if lead is None or not lead.email or not consume_email_slot(lead.email, kind='lead'):
        return
    lines = [
        f'Вашу заявку отримано. Код заявки: {lead.public_id}.', '',
        'Навіщо код: назвіть його менеджеру партнера'
        f' «{lead.partner_name}». За ним він знайде саме вашу заявку, а ми зможемо перевірити, що її опрацювали.',
    ]
    if lead.calculation:
        lines += ['', *_calculation_lines(lead.calculation)]
    lines += ['', 'Якщо ви не залишали заявку, просто проігноруйте лист.']
    headers = None
    # The separate mailing consent must be as easy to take back as it was to give (RFC 8058 one-click).
    if lead.consent_records.filter(document=ConsentDocument.MARKETING).exists():
        token = make_lead_token(lead.pk)
        lines += ['', f'Відписатися від розсилки: {site_url()}/unsubscribe/{token}']
        headers = {'List-Unsubscribe': f'<{site_url()}/api/v1/notifications/unsubscribe/{token}/>',
                   'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click'}
    send_email(lead.email, LEAD_SUBJECT.format(code=lead.public_id), '\n'.join(lines), headers=headers,
               critical=True)


class _MailingSubscription:
    """Opt-out of the mailing for the address of one request; covers every request with that address."""
    kind, topic = MAILING_KIND, MAILING_TOPIC

    def __init__(self, lead):
        self.lead = lead

    def is_unsubscribed(self) -> bool:
        return self.lead.marketing_unsubscribed_at is not None

    def set_unsubscribed(self, value: bool) -> None:
        self.lead.marketing_unsubscribed_at = timezone.now() if value else None
        Lead.objects.filter(email__iexact=self.lead.email).update(
            marketing_unsubscribed_at=self.lead.marketing_unsubscribed_at)


def mailing_subscription(lead_id: int) -> _MailingSubscription | None:
    # An anonymised request has no address: filtering by '' would touch every request without one.
    lead = Lead.objects.filter(pk=lead_id).exclude(email='').first()
    return None if lead is None else _MailingSubscription(lead)
