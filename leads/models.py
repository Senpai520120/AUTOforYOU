import string
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator, validate_email
from django.db import models
from django.utils import timezone

from pricing.models import DateRangeModel


class LeadStatus(models.TextChoices):
    NEW = 'new', 'Нова'
    IN_PROGRESS = 'in_progress', 'У роботі'
    CONTRACT = 'contract', 'Договір'
    CAR_BOUGHT = 'car_bought', 'Авто куплено'
    IN_TRANSIT = 'in_transit', 'В дорозі'
    CUSTOMS = 'customs', 'Розмитнення'
    DELIVERED = 'delivered', 'Видано'
    REJECTED = 'rejected', 'Відмова'
    SPAM = 'spam', 'Спам'


class PartnerStatus(models.TextChoices):
    """Status as told by the partner; the broker enters it by hand, do not mix it with LeadStatus."""
    NO_ANSWER = 'no_answer', 'Не додзвонились'
    THINKING = 'thinking', 'Думає'
    DEPOSIT = 'deposit', 'Депозит'
    BOUGHT = 'bought', 'Куплено'
    REJECTED = 'rejected', 'Відмова'


class Qualification(models.TextChoices):
    UNRATED = 'unrated', 'Не оцінено'
    HOT = 'hot', 'Гаряча'
    COLD = 'cold', 'Холодна'


class LeadSource(models.TextChoices):
    CALCULATOR = 'calculator', 'Калькулятор'
    LISTING = 'listing', 'Лот'
    LANDING = 'landing', 'Лендінг'
    # 4.12: «import a similar one» on a private ad; `listing` is only for lots.
    LOCAL_LISTING = 'local_listing', 'Оголошення по Україні'
    # 13.15: the short form on the home page, no calculation behind it.
    HOME = 'home', 'Головна'
    # 9.42: `/prigon` in the bot; the public API refuses it.
    TELEGRAM = 'telegram', 'Telegram-бот'
    # 9.30: the form on an ad page /l/<slug>; which page it was is kept in `page_url`.
    AD_LANDING = 'ad_landing', 'Рекламна сторінка'


class DealCurrency(models.TextChoices):
    USD = 'USD', 'USD'
    EUR = 'EUR', 'EUR'
    UAH = 'UAH', 'UAH'


class ClientAnswer(models.TextChoices):
    """What the client says about the outcome (10.11): a check independent of the partner's status."""
    BOUGHT = 'bought', 'Купив авто через партнера'
    IN_PROGRESS = 'in_progress', 'Ще в процесі'
    NOT_BOUGHT = 'not_bought', 'Не купив'


class ContactMethod(models.TextChoices):
    PHONE = 'phone', 'Дзвінок'
    TELEGRAM = 'telegram', 'Telegram'
    VIBER = 'viber', 'Viber'


class NeededWhen(models.TextChoices):
    ASAP = 'asap', 'Якнайшвидше'
    MONTH = 'month', 'Протягом місяця'
    THREE_MONTHS = 'three_months', 'Протягом 3 місяців'
    LATER = 'later', 'Пізніше / поки придивляюсь'


class NotifyStatus(models.TextChoices):
    PENDING = 'pending', 'Очікує'
    SENT = 'sent', 'Надіслано'
    SKIPPED = 'skipped_not_configured', 'Канал не налаштовано'
    FAILED = 'failed', 'Помилка'
    SENDING = 'sending', 'Надсилається'


def validate_template(value: str) -> None:
    """Placeholders — plain names only: no attributes, indexes, !r or :format."""
    try:
        parsed = list(string.Formatter().parse(value))
    except ValueError:
        raise ValidationError('Некоректні фігурні дужки в шаблоні.') from None
    for _, field, spec, conv in parsed:
        if field is None:
            continue
        if conv or spec or not field.isidentifier():
            raise ValidationError(f'Недопустимий плейсхолдер {{{field}}}: лише прості імена без . [ ! :')


def validate_email_lines(value: str) -> None:
    """Broker addresses: one per line, each a valid email."""
    for line in value.splitlines():
        line = line.strip()
        if line:
            try:
                validate_email(line)
            except ValidationError:
                raise ValidationError('Некоректна адреса у списку: по одній адресі в рядку.') from None


class LeadNotificationSettings(models.Model):
    """Singleton (pk=1): who gets the notice about a new lead and what it says."""
    telegram_enabled = models.BooleanField('Сповіщати в Telegram', default=True)
    telegram_chat_id = models.CharField(
        'Telegram chat_id', max_length=64, blank=True,
        validators=[RegexValidator(r'^-?\d+$', 'Лише числовий chat_id (наприклад -1001234567890).')],
        help_text='Числовий ID приватного чату або групи брокера. Не вказуйте публічний канал чи @username: '
                  'заявки містять персональні дані. Порожньо → TELEGRAM_BROKER_CHAT_ID з .env')
    backup_telegram_chat_id = models.CharField(
        'Запасний Telegram chat_id', max_length=64, blank=True,
        validators=[RegexValidator(r'^-?\d+$', 'Лише числовий chat_id (наприклад -1001234567890).')],
        help_text='Другий отримувач заявок (приватний чат або група). Повідомлення йде сюди, якщо основний chat_id '
                  'не прийняв його після всіх спроб, або якщо основний не задано. У заявці це видно: '
                  'у «Код помилки Telegram» буде via_backup:... Якщо основний відповів із '
                  'таймаутом уже після фактичної доставки, у запасний чат можливий дубль. '
                  'Порожньо → запасного отримувача немає')
    new_lead_template = models.TextField(
        'Шаблон повідомлення', blank=True, validators=[validate_template],
        help_text='HTML Telegram (<b>, <i>). {total_usd_full} — повна сума з розмитненням (орієнтовно), '
                  '{total_usd} — старий плейсхолдер (без розмитнення). Плейсхолдери: {id} {name} {phone} {email} {contact_method} '
                  '{contact_handle} {car} {total_usd_full} {total_usd} {total_uah} {source} {source_details} {utm_source} '
                  '{utm_medium} {utm_campaign} {utm_content} {referrer} {page_url} {comment} {admin_url} '
                  '{cabinet_url}. Значення екрануються автоматично.')
    notify_brokers_in_app = models.BooleanField('Сповіщення брокерам на сайті', default=True)
    broker_emails = models.TextField(
        'Резервний email брокера', blank=True, validators=[validate_email_lines],
        help_text='По одній адресі в рядку. Лист іде, якщо Telegram не налаштовано чи не доставив '
                  '(або завжди, якщо ввімкнено «Листа брокеру надсилати завжди»). '
                  'Порожньо → BROKER_NOTIFY_EMAIL з .env')
    email_always = models.BooleanField(
        'Листа брокеру надсилати завжди', default=False,
        help_text='Вимкнено: лист іде лише коли Telegram не доставив. Увімкнено: лист іде завжди, незалежно від '
                  'Telegram. У листі немає імені, телефону, email, контакту в месенджері та коментаря клієнта: '
                  'лише номер заявки, авто, сума і посилання в адмінку та кабінет. Якщо Telegram доставив, а лист '
                  'не дійшов, повторно він не надсилається автоматично: помилка видна в заявці (адмінка).')
    email_subject_template = models.CharField(
        'Тема листа', max_length=200, blank=True, validators=[validate_template],
        help_text='Ті самі плейсхолдери, що й у шаблоні Telegram, але без HTML. Переноси рядків видаляються. '
                  'У листі {name} {phone} {email} {contact_handle} {comment} {referrer} {page_url} завжди порожні.')
    email_body_template = models.TextField(
        'Текст листа', blank=True, validators=[validate_template],
        help_text='Звичайний текст (без HTML), значення вставляються як є. Плейсхолдери як у шаблоні Telegram, '
                  'але персональні поля ({name} {phone} {email} {contact_handle} {comment} {referrer} {page_url}) '
                  'у листі завжди порожні.')

    class Meta:
        verbose_name = 'Налаштування сповіщень про заявки'
        verbose_name_plural = 'Налаштування сповіщень про заявки'

    def __str__(self):
        return 'Налаштування сповіщень про заявки'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        return cls.objects.get_or_create(pk=1)[0]


class LeadJournalSettings(models.Model):
    """Singleton (pk=1): qualification thresholds and attribution window — data, not code constants."""
    hot_min_score = models.PositiveSmallIntegerField(
        'Мінімум «так» для гарячої заявки', default=3, validators=[MinValueValidator(1), MaxValueValidator(4)],
        help_text='З чотирьох питань квалифікації.')
    hot_budget_usd = models.DecimalField(
        'Поріг бюджету, USD', max_digits=10, decimal_places=2, default=8000, validators=[MinValueValidator(0)],
        help_text='Бюджет не нижче цієї суми вважається достатнім.')
    journal_retry_minutes = models.PositiveSmallIntegerField(
        'Повтор журналу через, хв', default=10, validators=[MinValueValidator(1)],
        help_text='Заявки без підтвердження відправки в групу журналу старші за цей термін надсилаються повторно.')
    attribution_window_months = models.PositiveSmallIntegerField(
        'Вікно атрибуції, міс.', default=12, validators=[MinValueValidator(1), MaxValueValidator(120)],
        help_text='Діє для нових заявок; уже створені не змінюються.')

    class Meta:
        verbose_name = 'Налаштування журналу заявок'
        verbose_name_plural = 'Налаштування журналу заявок'

    def __str__(self):
        return 'Налаштування журналу заявок'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        return cls.objects.get_or_create(pk=1)[0]


DEAL_COMMENT_MAX_LENGTH = 500


def _actual_amount(label: str):
    return models.DecimalField(
        label, max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])


class LeadCounter(models.Model):
    """Counter of lead numbers per year (read under select_for_update)."""
    year = models.PositiveIntegerField(primary_key=True)
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = 'Лічильник заявок'
        verbose_name_plural = 'Лічильники заявок'

    def __str__(self):
        return f'{self.year}: {self.last_number}'


class Lead(models.Model):
    public_id = models.CharField('Номер', max_length=16, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='leads', verbose_name='Користувач',
    )
    name = models.CharField('Імʼя', max_length=100)
    phone = models.CharField('Телефон', max_length=16)
    email = models.EmailField('Email', blank=True)
    contact_method = models.CharField('Спосіб звʼязку', max_length=16, choices=ContactMethod.choices, blank=True)
    contact_handle = models.CharField('Нік / контакт', max_length=64, blank=True)
    comment = models.CharField('Коментар', max_length=1000, blank=True)
    source = models.CharField('Точка входу', max_length=16, choices=LeadSource.choices)
    landing_slug = models.CharField('Лендінг', max_length=100, blank=True)

    budget_usd = models.DecimalField('Бюджет, USD', max_digits=10, decimal_places=2, null=True, blank=True,
                                     validators=[MinValueValidator(0)])
    needed_when = models.CharField('Коли потрібне авто', max_length=16, choices=NeededWhen.choices, blank=True)
    city = models.CharField('Місто', max_length=100, blank=True)
    vehicle_label = models.CharField('Марка / модель', max_length=150, blank=True)

    utm = models.JSONField('UTM', default=dict, blank=True)
    referrer = models.CharField(max_length=500, blank=True)
    entry_page_url = models.CharField(max_length=500, blank=True)
    page_url = models.CharField(max_length=500, blank=True)

    calculation = models.ForeignKey(
        'pricing.Calculation', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='leads', verbose_name='Розрахунок',
    )
    listing = models.ForeignKey(
        'listings.Listing', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='leads', verbose_name='Лот',
    )
    local_listing = models.ForeignKey(
        'local_listings.LocalListing', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='import_leads', verbose_name='Оголошення по Україні',
    )
    calculation_snapshot = models.JSONField('Знімок розрахунку', default=dict, blank=True)
    total_usd = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    total_uah = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    status = models.CharField('Статус', max_length=16, choices=LeadStatus.choices, default=LeadStatus.NEW)
    partner_status = models.CharField('Статус партнера', max_length=16, choices=PartnerStatus.choices, blank=True)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='assigned_leads', verbose_name='Відповідальний',
    )
    first_response_at = models.DateTimeField('Перша відповідь', null=True, blank=True)
    client_answer = models.CharField('Відповідь клієнта', max_length=16, choices=ClientAnswer.choices, blank=True)
    client_answered_at = models.DateTimeField('Клієнт відповів', null=True, blank=True)

    qualification = models.CharField(
        'Кваліфікація', max_length=8, choices=Qualification.choices, default=Qualification.UNRATED)
    q_budget_ok = models.BooleanField('Бюджет не нижче порога', null=True, blank=True)
    q_term_ok = models.BooleanField('Термін не більше 3 місяців', null=True, blank=True)
    q_knows_repair = models.BooleanField('Знає про ремонт', null=True, blank=True)
    q_ready_deposit = models.BooleanField('Готовий до депозиту', null=True, blank=True)
    attribution_until = models.DateTimeField('Атрибуція до', null=True, blank=True, editable=False)

    journal_message_id = models.BigIntegerField('ID повідомлення в журналі', null=True, blank=True, editable=False)
    journal_sent_at = models.DateTimeField('Надіслано в журнал', null=True, blank=True, editable=False)
    journal_sending_at = models.DateTimeField(null=True, blank=True, editable=False)  # lock on sending

    consent_at = models.DateTimeField('Згода на обробку ПДн')
    partner_name = models.CharField('Партнер (знімок)', max_length=255)
    partner_consent_at = models.DateTimeField('Згода на передачу партнеру')
    partner_consent_text = models.CharField('Текст згоди партнеру', max_length=500)
    marketing_unsubscribed_at = models.DateTimeField('Відписався від розсилки', null=True, blank=True, editable=False)

    telegram_status = models.CharField(
        'Telegram брокеру', max_length=32, choices=NotifyStatus.choices, default=NotifyStatus.PENDING)
    telegram_sent_at = models.DateTimeField('Надіслано в Telegram', null=True, blank=True)
    telegram_error = models.CharField('Код помилки Telegram', max_length=200, blank=True)
    broker_in_app_sent = models.BooleanField(default=False, editable=False)
    email_status = models.CharField(
        'Email брокеру', max_length=32, choices=NotifyStatus.choices, default=NotifyStatus.PENDING)
    email_sent_at = models.DateTimeField('Надіслано email', null=True, blank=True)
    email_error = models.CharField('Код помилки email', max_length=200, blank=True)
    notify_attempts = models.PositiveSmallIntegerField('Спроб сповіщення', default=0)
    last_notify_attempt_at = models.DateTimeField('Остання спроба сповіщення', null=True, blank=True)
    undelivered_alerted_at = models.DateTimeField('Адмінів попереджено', null=True, blank=True, editable=False)

    # 10.13: duplicate protection. The client's key (one form submission); a repeat of the same phone within the
    # window refers to the first lead.
    idempotency_key = models.UUIDField('Ключ ідемпотентності', null=True, blank=True, unique=True, editable=False)
    duplicate_of = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL, related_name='duplicates',
        editable=False, verbose_name='Повтор заявки',
    )

    # Set when the client's data were erased: nothing about the person may be written here afterwards.
    anonymized_at = models.DateTimeField('Дані стерто', null=True, blank=True, editable=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Заявка'
        verbose_name_plural = 'Заявки'
        ordering = ['-created_at']
        permissions = [('view_funnel', 'Може переглядати «Воронку за місяць»')]
        indexes = [
            models.Index(fields=['status', '-created_at'], name='lead_status_created_idx'),
            models.Index(fields=['phone', '-created_at'], name='lead_phone_created_idx'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=[c[0] for c in LeadStatus.choices]),
                name='lead_status_valid',
            ),
            models.CheckConstraint(
                condition=models.Q(source__in=[c[0] for c in LeadSource.choices]),
                name='lead_source_valid',
            ),
            models.CheckConstraint(
                condition=models.Q(qualification__in=[c[0] for c in Qualification.choices]),
                name='lead_qualification_valid',
            ),
            models.CheckConstraint(
                condition=models.Q(budget_usd__isnull=True) | models.Q(budget_usd__gte=0),
                name='lead_budget_non_negative',
            ),
        ]

    def __str__(self):
        return self.public_id


class LeadStatusChange(models.Model):
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name='status_changes')
    from_status = models.CharField(max_length=16, blank=True)
    to_status = models.CharField(max_length=16)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    note = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Зміна статусу заявки'
        verbose_name_plural = 'Зміни статусу заявок'
        ordering = ['created_at', 'pk']

    def __str__(self):
        return f'{self.lead_id}: {self.from_status} -> {self.to_status}'



class AppendOnlyQuerySet(models.QuerySet):
    """The journal is append-only: mass update/delete are forbidden (cascades go through the Collector)."""

    def update(self, **kwargs):
        raise ValidationError('Журнал не змінюється.')

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError('Журнал не змінюється.')

    def delete(self):
        raise ValidationError('Записи журналу не видаляються.')


class LeadPartnerStatusChange(models.Model):
    """partner_status journal: who, when, from where, to where. Append-only."""
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name='partner_status_changes')
    from_status = models.CharField(max_length=16, blank=True)
    to_status = models.CharField(max_length=16, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        verbose_name = 'Зміна статусу партнера'
        verbose_name_plural = 'Зміни статусу партнера'
        ordering = ['created_at', 'pk']

    def __str__(self):
        return f'{self.lead_id}: {self.from_status or "-"} -> {self.to_status or "-"}'

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Запис журналу не змінюється.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Записи журналу не видаляються.')


LEAD_NOTE_MAX_LENGTH = 1000


class LeadNote(models.Model):
    """A broker's working note. Seen by brokers and admins only: never by the client, the export or a notice.

    Append-only; the only way out is erasure with the client's account (anonymize_user_leads).
    """
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name='notes')
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
        verbose_name='Автор',
    )
    text = models.TextField('Нотатка', max_length=LEAD_NOTE_MAX_LENGTH)
    created_at = models.DateTimeField('Коли', auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        verbose_name = 'Нотатка до заявки'
        verbose_name_plural = 'Нотатки до заявок'
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return f'note lead={self.lead_id}'

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Нотатка не змінюється.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Нотатки не видаляються.')


class ReminderStatus(models.TextChoices):
    OPEN = 'open', 'Очікує'
    DONE = 'done', 'Виконано'
    CANCELLED = 'cancelled', 'Скасовано'


class LeadReminder(models.Model):
    """«Call back» at a set time. Holds no text, so its notice cannot carry personal data."""
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name='reminders')
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    remind_at = models.DateTimeField('Коли нагадати')
    status = models.CharField('Стан', max_length=10, choices=ReminderStatus.choices, default=ReminderStatus.OPEN)
    # Set once, when the due reminder was looked at: the notice was sent, or nobody was left to get it.
    handled_at = models.DateTimeField(null=True, blank=True, editable=False)
    # Empty on a handled reminder: the author had lost the right to it, so a new author still has to hear of it.
    notified_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Нагадування по заявці'
        verbose_name_plural = 'Нагадування по заявках'
        ordering = ['-created_at', '-pk']
        constraints = [
            models.UniqueConstraint(
                fields=['lead'], condition=models.Q(status=ReminderStatus.OPEN), name='lead_one_open_reminder'),
        ]
        indexes = [
            models.Index(
                fields=['remind_at'], condition=models.Q(status=ReminderStatus.OPEN), name='lead_reminder_open_idx'),
        ]

    def __str__(self):
        return f'reminder lead={self.lead_id} {self.status}'


class LeadExportLog(models.Model):
    """CSV export audit: who, when, with which filter, how many rows. No personal data."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    channel = models.CharField(max_length=8)  # api / admin
    filters = models.JSONField(default=dict, blank=True)
    row_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        verbose_name = 'Експорт заявок'
        verbose_name_plural = 'Журнал експортів заявок'
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return f'{self.created_at:%Y-%m-%d %H:%M} {self.channel} {self.row_count}'

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Запис журналу не змінюється.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Записи журналу не видаляються.')


class CommissionMode(models.TextChoices):
    PERCENT = 'percent', 'Відсоток від суми угоди'
    FIXED = 'fixed', 'Фіксована сума'


class CommissionTerms(DateRangeModel):
    """Agreed partner commission (10.11). A tariff like the others: entered in the admin, no rate in the code.

    There is one partner, so periods of any two records must not overlap.
    """
    mode = models.CharField('Режим', max_length=10, choices=CommissionMode.choices)
    percent = models.DecimalField(
        'Відсоток від суми угоди', max_digits=5, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0.01')), MaxValueValidator(Decimal('100'))])
    amount = models.DecimalField(
        'Фіксована сума', max_digits=12, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal('0.01'))])
    currency = models.CharField(
        'Валюта фіксованої суми', max_length=3, choices=DealCurrency.choices, blank=True,
        help_text='Лише для фіксованої суми. Відсоток завжди рахується у валюті угоди.')
    payment_days = models.PositiveSmallIntegerField(
        'Строк оплати, днів від угоди', null=True, blank=True,
        help_text='Заповнює «Сплатити до» в новому записі. Порожньо - прострочення не позначається.')

    overlap_key_fields = ()

    class Meta(DateRangeModel.Meta):
        verbose_name = 'Умови комісії'
        verbose_name_plural = 'Умови комісії'
        ordering = ['-valid_from', '-pk']
        constraints = [
            *DateRangeModel.Meta.constraints,
            models.CheckConstraint(
                condition=(models.Q(mode='percent', percent__gt=0, percent__lte=100, amount__isnull=True, currency='')
                           | models.Q(mode='fixed', amount__gt=0, percent__isnull=True,
                                      currency__in=DealCurrency.values)),
                name='commission_terms_mode_fields',
            ),
        ]

    def clean(self):
        super().clean()
        if self.mode == CommissionMode.PERCENT and (self.percent is None or self.amount is not None or self.currency):
            raise ValidationError('Режим «Відсоток»: заповніть лише відсоток, суму та валюту залиште порожніми.')
        if self.mode == CommissionMode.FIXED and (self.amount is None or not self.currency or self.percent is not None):
            raise ValidationError('Режим «Фіксована сума»: заповніть суму й валюту, відсоток залиште порожнім.')

    def __str__(self):
        value = f'{self.percent}%' if self.mode == CommissionMode.PERCENT else f'{self.amount} {self.currency}'
        return f'{value} з {self.valid_from}'


class CommissionState(models.TextChoices):
    DUE = 'due', 'До сплати'
    PARTLY = 'partly', 'Сплачено частково'
    PAID = 'paid', 'Сплачено'
    CANCELLED = 'cancelled', 'Скасовано'


class LeadCommission(models.Model):
    """Commission of one closed deal (10.11). The money record outlives the client's personal data."""
    lead = models.OneToOneField(
        Lead, on_delete=models.PROTECT, related_name='commission', verbose_name='Заявка')
    deal_date = models.DateField('Дата угоди')
    deal_amount = models.DecimalField(
        'Сума угоди', max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    deal_currency = models.CharField('Валюта угоди', max_length=3, choices=DealCurrency.choices)
    commission_due = models.DecimalField(
        'Комісія до сплати', max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0'))])
    commission_paid = models.DecimalField(
        'Комісія сплачена', max_digits=12, decimal_places=2, default=Decimal('0'),
        validators=[MinValueValidator(Decimal('0'))])
    commission_currency = models.CharField('Валюта комісії', max_length=3, choices=DealCurrency.choices)
    terms_snapshot = models.JSONField('Застосовані умови', default=dict, blank=True, editable=False)
    due_date = models.DateField('Сплатити до', null=True, blank=True)
    paid_date = models.DateField('Дата оплати', null=True, blank=True)
    cancelled_at = models.DateField('Скасовано (дата)', null=True, blank=True)
    document_ref = models.CharField(
        'Документ', max_length=500, blank=True,
        help_text='Номер акта чи посилання. Без імені та контактів клієнта: поле потрапляє в акт звірки. '
                  'Стирається при знеособленні клієнта.')
    note = models.CharField(
        'Примітка', max_length=500, blank=True,
        help_text='Лише для власника. Без персональних даних клієнта.')
    updated_at = models.DateTimeField('Оновлено', auto_now=True)

    class Meta:
        verbose_name = 'Комісія за угодою'
        verbose_name_plural = 'Облік комісії'
        ordering = ['-deal_date', '-pk']
        permissions = [('manage_commission', 'Може вести облік комісії')]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(deal_amount__gt=0, commission_due__gte=0, commission_paid__gte=0),
                name='commission_amounts_valid',
            ),
            models.CheckConstraint(
                condition=models.Q(commission_paid__lte=models.F('commission_due')),
                name='commission_paid_within_due',
            ),
            models.CheckConstraint(
                condition=models.Q(cancelled_at__isnull=True) | models.Q(commission_paid=0),
                name='commission_cancelled_unpaid',
            ),
            models.CheckConstraint(
                condition=models.Q(deal_currency__in=DealCurrency.values,
                                   commission_currency__in=DealCurrency.values),
                name='commission_currencies_valid',
            ),
        ]

    def __str__(self):
        return f'{self.lead.public_id}: {self.commission_due} {self.commission_currency}'

    def clean(self):
        super().clean()
        if self._state.adding and self.lead_id and self.lead.status == LeadStatus.SPAM:
            raise ValidationError('Заявка позначена як спам: угоди за нею бути не може.')
        due, paid = self.commission_due, self.commission_paid
        if paid is None:
            return
        if due is not None and paid > due:
            raise ValidationError({'commission_paid': 'Сплачено більше, ніж належить. Перевірте суми.'})
        if paid > 0 and not self.paid_date:
            raise ValidationError({'paid_date': 'Вкажіть дату оплати.'})
        if paid == 0 and self.paid_date:
            raise ValidationError({'paid_date': 'Оплати ще немає: приберіть дату.'})
        if paid > 0 and self.cancelled_at:
            raise ValidationError({'cancelled_at': 'Угоду з отриманими грошима не скасовують: спершу виправте оплату.'})

    @property
    def state(self) -> CommissionState:
        if self.cancelled_at:
            return CommissionState.CANCELLED
        if self.commission_paid >= self.commission_due:
            return CommissionState.PAID
        return CommissionState.PARTLY if self.commission_paid else CommissionState.DUE

    @property
    def balance(self) -> Decimal:
        """What the partner still owes, in `commission_currency`."""
        return Decimal('0') if self.cancelled_at else self.commission_due - self.commission_paid

    @property
    def is_overdue(self) -> bool:
        return bool(self.balance > 0 and self.due_date and self.due_date < timezone.localdate())


class DealActual(models.Model):
    """What a delivered car really cost, line by line, next to the calculation the client was shown (9.52).

    Figures only, no personal data. Erased with the client's data (erase_leads): the request keeps its number,
    and the partner can tell by it whose money this was.
    """
    lead = models.OneToOneField(Lead, on_delete=models.CASCADE, related_name='deal_actual', verbose_name='Заявка')
    calculation = models.ForeignKey(
        'pricing.Calculation', null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
        verbose_name='Розрахунок',
    )
    auction_price_usd = _actual_amount('Ціна на аукціоні, $')
    auction_fee_usd = _actual_amount('Аукціонні збори, $')
    us_delivery_usd = _actual_amount('Доставка по США, $')
    ocean_freight_usd = _actual_amount('Морський фрахт, $')
    eu_delivery_usd = _actual_amount('Доставка з Європи в Україну, $')
    customs_usd = _actual_amount('Розмитнення та пенсійний збір, $')
    ua_delivery_usd = _actual_amount('Доставка по Україні, $')
    services_usd = _actual_amount('Послуги, $')
    other_usd = _actual_amount('Інше, $')
    comment = models.CharField('Коментар', max_length=DEAL_COMMENT_MAX_LENGTH, blank=True)
    case = models.ForeignKey(
        'content.ImportCase', null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
        verbose_name='Чернетка кейсу',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField('Оновлено', auto_now=True)

    class Meta:
        verbose_name = 'Фактичні витрати угоди'
        verbose_name_plural = 'Фактичні витрати угод'
        ordering = ['-updated_at', '-pk']

    def __str__(self):
        return f'{self.lead.public_id}: факт'
