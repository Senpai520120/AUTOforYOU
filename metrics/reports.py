"""Weekly funnel report for the owner (9.50). Counters only, no personal data.

Visits and calculations come from DailyMetric. Leads come from Lead, as in «Воронке» 2.15
(spam is not excluded).
Deposit and buyout are journal events for the period: a lead could have arrived earlier,
so this is not a cohort.
Thresholds are not kept here: the repository is public.
"""
import logging
import re
from datetime import date, datetime, time, timedelta
from statistics import median

from django.conf import settings
from django.db.models import F, Q, Sum
from django.utils import timezone

from leads.funnel import source_counts
from leads.models import (
    Lead,
    LeadPartnerStatusChange,
    LeadSource,
    LeadStatus,
    NotifyStatus,
    PartnerStatus,
    Qualification,
)
from task_ledger.models import FailedTask

from .models import DailyMetric, MetricKey

logger = logging.getLogger(__name__)

TOP_SOURCES = 5
SOURCE_MAX_LEN = 40
LONG_DIGITS_RE = re.compile(r'\d{7,}')
HIDDEN_SOURCE = '(приховано)'
HOME_CLICK_KEYS = (
    (MetricKey.HOME_CTA_HERO, 'hero'),
    (MetricKey.HOME_CTA_DIRECTIONS, 'напрямки'),
    (MetricKey.HOME_CTA_MODELS, 'моделі'),
    (MetricKey.TELEGRAM_CLICK, 'Telegram'),
    (MetricKey.VIBER_CLICK, 'Viber'),
)
EMAIL_SUBJECT = 'AUTOforYOU: воронка за період'


def report_period(days: int, today: date | None = None) -> tuple[date, date]:
    """The last `days` full days, yesterday included (dates by TIME_ZONE)."""
    end = (today or timezone.localdate()) - timedelta(days=1)
    return end - timedelta(days=days - 1), end


def _metric_total(key: str, start: date, end: date) -> int:
    rows = DailyMetric.objects.filter(key=key, date__gte=start, date__lte=end)
    return rows.aggregate(total=Sum('value'))['total'] or 0


def unanswered_lead_queryset():
    """Leads the broker has not answered. Repeats (10.13) are not counted: they are answered by the first one.
    A repeat sent after the first answer counts: the client is waiting again."""
    return Lead.objects.filter(
        Q(duplicate_of__isnull=True) | Q(created_at__gt=F('duplicate_of__first_response_at')),
        first_response_at__isnull=True, status=LeadStatus.NEW,
    )


def unanswered_leads(now=None):
    """Leads without a broker answer: first_response_at empty, status «нова» (10.6).
One definition for the alert and the report.

    Returns (warn_ids, critical_ids): ids of leads older than LEAD_UNANSWERED_WARN_HOURS
    (boundary included) and older than LEAD_UNANSWERED_CRITICAL_HOURS.
    The second ones are part of the first.
    """
    now = now or timezone.now()
    base = unanswered_lead_queryset()
    warn_at = now - timedelta(hours=int(settings.LEAD_UNANSWERED_WARN_HOURS))
    critical_at = now - timedelta(hours=int(settings.LEAD_UNANSWERED_CRITICAL_HOURS))
    warn_ids = list(base.filter(created_at__lte=warn_at).order_by('pk').values_list('pk', flat=True))
    critical_ids = list(base.filter(created_at__lte=critical_at).order_by('pk').values_list('pk', flat=True))
    return warn_ids, critical_ids


def collect_funnel(start: date, end: date) -> dict:
    tz = timezone.get_current_timezone()
    since = timezone.make_aware(datetime.combine(start, time.min), tz)
    until = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), tz)

    leads = Lead.objects.filter(created_at__gte=since, created_at__lt=until)
    changes = LeadPartnerStatusChange.objects.filter(created_at__gte=since, created_at__lt=until)

    def status_leads(status: str) -> int:
        return changes.filter(to_status=status).values('lead_id').distinct().count()

    answered = Lead.objects.filter(first_response_at__gte=since, first_response_at__lt=until)
    delays = [
        (answered_at - created_at).total_seconds()
        for answered_at, created_at in answered.values_list('first_response_at', 'created_at')
    ]
    undelivered = leads.exclude(telegram_status=NotifyStatus.SENT).exclude(email_status=NotifyStatus.SENT)
    unanswered_warn, unanswered_critical = unanswered_leads()

    return {
        'start': start,
        'end': end,
        'landing_visits': _metric_total(MetricKey.LANDING_VISIT, start, end),
        'home_visits': _metric_total(MetricKey.HOME_VISIT, start, end),
        'home_clicks': [(label, _metric_total(key, start, end)) for key, label in HOME_CLICK_KEYS],
        'calculator_visits': _metric_total(MetricKey.CALCULATOR_VISIT, start, end),
        'ai_bot_visits': _metric_total(MetricKey.AI_BOT_VISIT, start, end),
        'ai_referrals': _metric_total(MetricKey.AI_REFERRAL, start, end),
        'calculations': _metric_total(MetricKey.CALCULATION, start, end),
        'form_starts': _metric_total(MetricKey.LEAD_FORM_START, start, end),
        'submit_errors': _metric_total(MetricKey.LEAD_SUBMIT_ERROR, start, end),
        'leads': leads.count(),
        'home_leads': leads.filter(source=LeadSource.HOME).count(),
        'hot': leads.filter(qualification=Qualification.HOT).count(),
        'no_answer': status_leads(PartnerStatus.NO_ANSWER),
        'deposits': status_leads(PartnerStatus.DEPOSIT),
        'bought': status_leads(PartnerStatus.BOUGHT),
        'median_response_seconds': median(delays) if delays else None,
        'sources': source_counts(leads)[:TOP_SOURCES],
        'failed_tasks': FailedTask.objects.filter(failed_at__gte=since, failed_at__lt=until).count(),
        'undelivered': undelivered.count(),
        'unanswered_warn': len(unanswered_warn),
        'unanswered_critical': len(unanswered_critical),
    }


def _percent(part: int, whole: int) -> str:
    return f'{100 * part / whole:.1f}%' if whole else '—'


def _duration(seconds: float | None) -> str:
    if seconds is None:
        return 'немає даних'
    hours, minutes = divmod(round(seconds / 60), 60)
    return f'{hours} год {minutes} хв'


def _source_label(raw: str) -> str:
    # clean_attribution lets digits through: a phone number from utm_source must not get into the report.
    if LONG_DIGITS_RE.search(raw):
        return HIDDEN_SOURCE
    return ' '.join(raw.split())[:SOURCE_MAX_LEN]


def render_report(data: dict) -> str:
    """Plain text without markup: utm_source comes from the URL and must not be parsed as HTML in Telegram."""
    visits = data['landing_visits'] + data['calculator_visits']
    lines = [
        f"Воронка AUTOforYOU, {data['start']:%d.%m.%Y} – {data['end']:%d.%m.%Y}",
        '',
        f"Візити лендингів: {data['landing_visits']}",
        f"Візити головної: {data['home_visits']}",
        f"Візити калькулятора: {data['calculator_visits']}",
        f"Сторінки для ШІ-ботів: {data['ai_bot_visits']}; переходи з ChatGPT/Perplexity: {data['ai_referrals']}",
        f"Розрахунки: {data['calculations']}",
        f"Початок заповнення форми: {data['form_starts']}",
        f"Помилки відправки заявки: {data['submit_errors']}",
        f"Заявки: {data['leads']}",
        f"Заявки з форми на головній: {data['home_leads']}",
        f"Гарячі заявки: {data['hot']}",
        f"Депозити: {data['deposits']}",
        f"Викупи: {data['bought']}",
        f"Не додзвонились: {data['no_answer']}",
        '',
        'Конверсії:',
        f"візит → заявка: {_percent(data['leads'], visits)}",
        f"усі заявки / візит головної: {_percent(data['leads'], data['home_visits'])}",
        f"старт форми → заявка: {_percent(data['leads'], data['form_starts'])}",
        f"розрахунок → заявка: {_percent(data['leads'], data['calculations'])}",
        f"заявка → гаряча: {_percent(data['hot'], data['leads'])}",
        f"гаряча → депозит: {_percent(data['deposits'], data['hot'])}",
        f"депозит → викуп: {_percent(data['bought'], data['deposits'])}",
        f"не додзвонились: {_percent(data['no_answer'], data['leads'])}",
        '',
        'Кліки на головній:',
        *[f'{label}: {count}' for label, count in data['home_clicks']],
        '',
        f"Медіана першої відповіді: {_duration(data['median_response_seconds'])}",
        f"Недоставлені заявки: {data['undelivered']}",
        f"Без відповіді зараз > {settings.LEAD_UNANSWERED_WARN_HOURS} год: {data['unanswered_warn']}",
        f"Без відповіді зараз > {settings.LEAD_UNANSWERED_CRITICAL_HOURS} год: {data['unanswered_critical']}",
        f"Невдалі завдання: {data['failed_tasks']}",
    ]
    if data['sources']:
        lines += ['', 'Джерела заявок:']
        lines += [f'{_source_label(name)}: {count}' for name, count in data['sources']]
    lines += ['', 'Депозити й викупи - події за період, заявка могла надійти раніше.']
    return '\n'.join(lines)


def build_report(days: int = 7, today: date | None = None) -> str:
    start, end = report_period(days, today)
    return render_report(collect_funnel(start, end))


def dispatch_report(text: str) -> list[str]:
    """Queues sending to the configured channels and returns their names. Channels do not depend on each other."""
    from integrations.email import send_email

    from .tasks import send_funnel_report_telegram

    channels = []
    if settings.FUNNEL_REPORT_EMAIL:
        result = send_email(settings.FUNNEL_REPORT_EMAIL, EMAIL_SUBJECT, text)
        if result.get('queued'):
            channels.append('email')
        else:
            logger.warning('funnel_report: email was not queued')
    if settings.FUNNEL_REPORT_CHAT_ID:
        send_funnel_report_telegram.delay(text)
        channels.append('telegram')
    if not channels:
        logger.warning('funnel_report: no channel available')
    return channels
