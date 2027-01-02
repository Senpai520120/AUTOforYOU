"""Data of the owner's dashboard (9.32): aggregates only, no personal data.

The number of queries does not depend on the number of rows. Days are Europe/Kyiv days, a day without data is zero.
"""
import logging
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Count, Exists, Min, OuterRef, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from audit.models import AuditAction, AuditLog
from core.c2c import switch_states
from core.modules import MODULE_FLAGS, module_enabled
from core.switches import allowed_by_environment, is_on
from feedback.models import ContactMessage, MessageStatus
from leads.models import Lead, LeadPartnerStatusChange, LeadStatus, PartnerStatus
from local_listings.models import LocalListing, PendingLocalListingProxy
from messaging.models import Conversation
from payments.models import Payment
from reports.models import Report
from services.models import ProProfile, ProService, ProStatus
from site_settings.models import SectionPause
from task_ledger.models import FailedTask
from users.models import DealerApplication

from .models import DailyMetric, MetricKey
from .reports import unanswered_lead_queryset

logger = logging.getLogger(__name__)

PERIODS = (7, 30, 90)
CENT = Decimal('0.01')
SPECIALITIES_SHOWN = 5
CHART_HEIGHT = 100

COUNTER_SERIES = (
    (MetricKey.CALCULATION, 'Розрахунки'),
    (MetricKey.REGISTRATION, 'Реєстрації'),
    (MetricKey.LISTING_SUBMITTED, 'Подані оголошення'),
    (MetricKey.PHONE_VIEW, 'Покази телефону в оголошеннях'),
)

MODULE_LABELS = {
    'lots': 'Лоти аукціонів',
    'b2b': 'Гуртовий розділ B2B',
    'dealers': 'Каталог дилерів',
    'shipments': 'Відстеження контейнерів',
    'vin_reports': 'Платні VIN-звіти',
    'buy_vs_import': '«Купити готове чи пригнати» в оголошенні',
    'mvs_registry': 'Реєстрації за реєстром МВС',
    'dealer_feed': 'Оголошення дилера з файлу за посиланням',
    'link_import': 'Перенесення оголошення за посиланням',
    'services': 'Майстри',
    'service_feed': 'Стрічка заявок для майстрів',
    'service_feed_photos': 'Фото в заявці майстрам',
    'service_works': 'Роботи майстра «до і після»',
    'service_booking': 'Запис до майстра на час',
    'direct_messages': 'Особисті повідомлення без оголошення',
}


def site_sections() -> list[dict]:
    """Which parts of the site are on (9.36).

    `allowed` - the environment lets it work; `pause` - the SectionPause of an administrator, if any;
    `blocked` - it is allowed and not paused, but the section it belongs to is off.
    """
    pauses = SectionPause.objects.in_bulk()
    rows = [
        *switch_states(),
        *((MODULE_LABELS.get(name, name), flag, module_enabled(name)) for name, flag in MODULE_FLAGS.items()),
        ('Вхід через Google', 'GOOGLE_LOGIN_ENABLED', is_on('GOOGLE_LOGIN_ENABLED')),
        ('Вхід через Telegram', 'TELEGRAM_LOGIN_ENABLED', is_on('TELEGRAM_LOGIN_ENABLED')),
    ]
    return [_section(label, flag, enabled, pauses.get(flag)) for label, flag, enabled in rows]


def _section(label: str, flag: str, enabled: bool, pause: SectionPause | None) -> dict:
    allowed = allowed_by_environment(flag)
    return {'label': label, 'flag': flag, 'enabled': enabled, 'allowed': allowed, 'pause': pause,
            'blocked': allowed and not enabled and pause is None}


def _safe(count_queue) -> dict:
    """One broken counter must not take down the admin home page: it is logged and shown as «—»."""
    try:
        return count_queue()
    except Exception:
        logger.exception('Admin queue counter failed')
        return {'count': None, 'oldest': None}


def _queue(queryset, since_field: str) -> dict:
    return _safe(lambda: queryset.aggregate(count=Count('pk'), oldest=Min(since_field)))


def _listing_queue() -> dict:
    data = LocalListing.objects.filter(status=LocalListing.Status.PENDING).aggregate(
        # pending_since is empty for ads saved around LocalListing.save(), same rule as the moderation queue
        count=Count('pk'), oldest=Min('pending_since'), oldest_created=Min('created_at', filter=Q(pending_since=None)))
    data['oldest'] = min(filter(None, (data['oldest'], data.pop('oldest_created'))), default=None)
    return data


def _waiting_specialities() -> str:
    """What the masters in moderation apply as. Empty on a failure: a note must not take down the page."""
    try:
        rows = list(
            ProService.objects.filter(profile__status=ProStatus.MODERATION)
            .values('category__name').annotate(total=Count('pk'))
            .order_by('-total', 'category__order', 'category__name'))
    except Exception:
        logger.exception('Admin queue note failed')
        return ''
    parts = [f'{row["category__name"]}: {row["total"]}' for row in rows[:SPECIALITIES_SHOWN]]
    if len(rows) > SPECIALITIES_SHOWN:
        parts.append(f'ще {len(rows) - SPECIALITIES_SHOWN}')
    return ', '.join(parts)


def action_items(now=None) -> list[dict]:
    """What waits for a person right now. `target` is (model, query string) of the filtered admin list."""
    now = now or timezone.now()
    warn_at = now - timedelta(hours=int(settings.LEAD_UNANSWERED_WARN_HOURS))
    leads = _safe(lambda: unanswered_lead_queryset().aggregate(
        count=Count('pk'), oldest=Min('created_at'), overdue=Count('pk', filter=Q(created_at__lte=warn_at))))
    listings = _safe(_listing_queue)

    def item(label, data, model, query='', detail=''):
        return {'label': label, 'target': (model, query), 'detail': detail, **data}

    return [
        item('Заявки без відповіді', leads, Lead, 'unanswered=all'),
        item(f'Із них чекають понад {settings.LEAD_UNANSWERED_WARN_HOURS} год',
             {'count': leads.get('overdue'), 'oldest': None}, Lead, 'unanswered=overdue'),
        item('Оголошення на модерації', listings, PendingLocalListingProxy),
        item('Анкети майстрів на модерації',
             _queue(ProProfile.objects.filter(status=ProStatus.MODERATION), 'submitted_at'),
             ProProfile, f'status__exact={ProStatus.MODERATION}', _waiting_specialities()),
        item('Заявки дилерів на розгляді',
             _queue(DealerApplication.objects.filter(status=DealerApplication.Status.PENDING), 'created_at'),
             DealerApplication, f'status__exact={DealerApplication.Status.PENDING}'),
        item('Відкриті скарги', _queue(Report.objects.filter(status=Report.Status.NEW), 'created_at'),
             Report, f'status__exact={Report.Status.NEW}'),
        item('Нові звернення з контактної форми',
             _queue(ContactMessage.objects.filter(status=MessageStatus.NEW), 'created_at'),
             ContactMessage, f'status__exact={MessageStatus.NEW}'),
        item('Невдалі завдання без повтору', _queue(FailedTask.objects.filter(retried_at=None), 'failed_at'),
             FailedTask, 'retried_at__isempty=1'),
    ]


class _Window:
    """The current period (the last full days up to yesterday), the one before it, and today."""

    def __init__(self, days: int, today: date):
        self.today = today
        self.days = [today - timedelta(days=offset) for offset in range(days, 0, -1)]
        self.previous_days = [day - timedelta(days=days) for day in self.days]
        tz = timezone.get_current_timezone()
        self.since = timezone.make_aware(datetime.combine(self.previous_days[0], time.min), tz)
        self.period_since = timezone.make_aware(datetime.combine(self.days[0], time.min), tz)
        self.period_until = timezone.make_aware(datetime.combine(today, time.min), tz)

    def row(self, label: str, by_day: dict, zero=0) -> dict:
        daily = [by_day.get(day, zero) for day in self.days]
        current = sum(daily, zero)
        previous = sum((by_day.get(day, zero) for day in self.previous_days), zero)
        peak = max(daily)
        return {
            'label': label, 'current': current, 'previous': previous, 'today': by_day.get(self.today, zero),
            'delta': current - previous,
            'delta_percent': round((current - previous) * 100 / previous) if previous else None,
            'daily': daily, 'peak': peak,
            'bars': [
                {'x': index * 10 + 1, 'y': CHART_HEIGHT - height, 'height': height, 'day': day, 'value': value}
                for index, (day, value) in enumerate(zip(self.days, daily))
                for height in [int(value * CHART_HEIGHT / peak) if value else 0]
            ],
            'width': len(daily) * 10,
        }


def _by_day(queryset, field: str, *group, **annotations):
    tz = timezone.get_current_timezone()
    return queryset.annotate(day=TruncDate(field, tzinfo=tz)).values('day', *group).annotate(**annotations).order_by()


def _event_series(window: _Window) -> list[dict]:
    counters: dict[str, dict] = {key: {} for key, _ in COUNTER_SERIES}
    for key, day, value in DailyMetric.objects.filter(
            key__in=counters, date__gte=window.previous_days[0], date__lte=window.today,
    ).values_list('key', 'date', 'value'):
        counters[key][day] = value

    def rows_since(queryset, field):
        return {r['day']: r['n'] for r in _by_day(
            queryset.filter(**{f'{field}__gte': window.since}), field, n=Count('pk'))}

    leads = rows_since(_real_leads(), 'created_at')
    approved = rows_since(AuditLog.objects.filter(action=AuditAction.LISTING_APPROVE), 'created_at')
    dialogues = rows_since(Conversation.objects.all(), 'created_at')

    series = [window.row(label, counters[key]) for key, label in COUNTER_SERIES]
    series.insert(1, window.row('Заявки на пригін (без повторів і спаму)', leads))
    series.insert(4, window.row('Схвалення оголошень', approved))
    series.insert(5, window.row('Нові діалоги', dialogues))
    return series


def _payment_series(window: _Window) -> tuple[list[dict], list[dict]]:
    """Completed payments by the day of the order (as in the CSV export): counts, and sums per currency."""
    counts: dict[date, int] = {}
    sums: dict[str, dict] = {}
    completed = Payment.objects.filter(status=Payment.Status.COMPLETED, created_at__gte=window.since)
    for row in _by_day(completed, 'created_at', 'currency', n=Count('pk'), total=Sum('amount')):
        counts[row['day']] = counts.get(row['day'], 0) + row['n']
        sums.setdefault(row['currency'], {})[row['day']] = Decimal(row['total']).quantize(CENT)
    zero = Decimal('0.00')
    money = [window.row(f'Сума оплат, {currency}', by_day, zero) for currency, by_day in sorted(sums.items())]
    return [window.row('Успішні оплати (кількість)', counts)], money


def _real_leads():
    return Lead.objects.filter(duplicate_of=None).exclude(status=LeadStatus.SPAM)


def _lead_funnel(window: _Window, calculations: int) -> list[dict]:
    """Leads of the period and how far they got. The journal shows a status even if it has changed since."""
    def reached(*statuses):
        return Exists(LeadPartnerStatusChange.objects.filter(lead=OuterRef('pk'), to_status__in=statuses))

    counts = _real_leads().filter(
        created_at__gte=window.period_since, created_at__lt=window.period_until,
    ).exclude(calculation_snapshot={}).annotate(
        deposit=reached(PartnerStatus.DEPOSIT, PartnerStatus.BOUGHT), bought=reached(PartnerStatus.BOUGHT),
    ).aggregate(
        leads=Count('pk'), deposits=Count('pk', filter=Q(deposit=True)), deals=Count('pk', filter=Q(bought=True)))

    steps = [('Розрахунки', calculations), ('Заявки з розрахунком', counts['leads']),
             ('Із них внесли депозит', counts['deposits']), ('Із них викупили авто', counts['deals'])]
    result, before = [], None
    for label, value in steps:
        result.append({'label': label, 'value': value,
                       'conversion': f'{value * 100 / before:.1f}%' if before else '—'})
        before = value
    return result


def collect(days: int, today: date | None = None) -> dict:
    window = _Window(days, today or timezone.localdate())
    events = _event_series(window)
    payment_counts, money = _payment_series(window)
    return {
        'start': window.days[0],
        'end': window.days[-1],
        'previous_start': window.previous_days[0],
        'previous_end': window.previous_days[-1],
        'days': window.days,
        'series': events + payment_counts,
        'money': money,
        'funnel': _lead_funnel(window, events[0]['current']),
    }
