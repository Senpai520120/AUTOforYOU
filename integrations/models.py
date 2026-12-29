from django.conf import settings
from django.db import models


class LotAdapterKind(models.TextChoices):
    DEMO = 'demo', 'Демо (вигадані лоти)'
    CSV = 'csv', 'CSV-файл'


class LotSource(models.Model):
    """A place lots come from (11.2). Nothing is collected until the owner switches a source on."""

    code = models.SlugField(max_length=30, unique=True, verbose_name='Код')
    title = models.CharField(max_length=100, verbose_name='Назва')
    adapter = models.CharField(max_length=10, choices=LotAdapterKind.choices, verbose_name='Тип джерела')
    enabled = models.BooleanField(default=False, verbose_name='Увімкнено')
    daily_limit = models.PositiveSmallIntegerField(default=5, verbose_name='Нових лотів на добу')
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='lot_sources',
        verbose_name='Продавець лотів', help_text='Порожньо - LOTS_IMPORT_SELLER_EMAIL.',
    )
    csv_data = models.TextField(blank=True, verbose_name='Вміст CSV')
    csv_uploaded_at = models.DateTimeField(null=True, blank=True, verbose_name='Файл завантажено')
    column_mapping = models.JSONField(
        default=dict, blank=True, verbose_name='Відповідність колонок CSV',
        help_text='{"поле": "назва колонки"}. Порожньо - колонки названі як поля.',
    )
    last_report = models.TextField(blank=True, verbose_name='Відхилені рядки файлу')
    licence_note = models.TextField(
        blank=True, verbose_name='Ліцензія / підстава', help_text='Лише для адміністраторів.',
    )
    disclaimer = models.TextField(
        blank=True, verbose_name='Застереження на сайті', help_text='Показується біля лотів цього джерела, якщо заповнено.',
    )
    photos_allowed = models.BooleanField(
        default=False, verbose_name='Фото дозволені',
        help_text='Вмикати лише за наявності прав. Без позначки посилання на фото не зберігаються і не показуються.',
    )

    notify_favorites = models.BooleanField(
        default=False, verbose_name='Сповіщати тих, хто додав в обране',
        help_text='Сповіщення на сайті, коли лот знято або продано.',
    )

    class Meta:
        verbose_name = 'Джерело лотів'
        verbose_name_plural = 'Джерела лотів'
        ordering = ['code']

    def __str__(self):
        return self.title


class LotSyncKind(models.TextChoices):
    COLLECT = 'collect', 'Збір нових'
    CHECK = 'check', 'Перевірка актуальності'


class LotSyncRun(models.Model):
    """Journal of one run of one source (11.4)."""

    source = models.ForeignKey(LotSource, on_delete=models.CASCADE, related_name='runs', verbose_name='Джерело')
    kind = models.CharField(max_length=10, choices=LotSyncKind.choices, verbose_name='Операція')
    started_at = models.DateTimeField(auto_now_add=True, verbose_name='Коли')
    found = models.PositiveIntegerField(default=0, verbose_name='Переглянуто')
    created = models.PositiveIntegerField(default=0, verbose_name='Створено')
    removed = models.PositiveIntegerField(default=0, verbose_name='Знято')
    sold = models.PositiveIntegerField(default=0, verbose_name='Продано')
    errors = models.PositiveIntegerField(default=0, verbose_name='Помилок')
    message = models.TextField(blank=True, verbose_name='Подробиці')

    class Meta:
        verbose_name = 'Запуск джерела лотів'
        verbose_name_plural = 'Запуски джерел лотів'
        ordering = ['-started_at', '-pk']

    def __str__(self):
        return f'{self.source_id} {self.kind} {self.started_at:%Y-%m-%d %H:%M}'


class RegistryOutcome(models.TextChoices):
    """What a register said about a car in one check (9.28); «not checked» is the absence of a result."""
    FOUND = 'found', 'Є запис'
    CLEAR = 'clear', 'Не повідомляє'
    CLEAR_VIN_UNKNOWN = 'clear_vin_unknown', 'Не повідомляє, VIN не звірено'
    NOT_FOUND = 'not_found', 'Не знайдено'
    OTHER_VIN = 'other_vin', 'Інший VIN'
    UNAVAILABLE = 'unavailable', 'Сервіс недоступний'


class RegistryReport(models.Model):
    """Cache of reports from Ukrainian registries (Opendatabot and future providers)."""
    vin = models.CharField(max_length=17, blank=True, null=True, verbose_name='VIN')
    plate = models.CharField(max_length=20, blank=True, null=True, verbose_name='Госномер')
    provider = models.CharField(max_length=50, verbose_name='Провайдер')
    payload = models.JSONField(verbose_name='Дані звіту')
    demo = models.BooleanField(default=False, verbose_name='Демо-дані')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Звіт реєстру'
        verbose_name_plural = 'Звіти реєстрів'
        ordering = ['-created_at']

    def __str__(self):
        key = self.vin or self.plate or '—'
        flag = ' [ДЕМО]' if self.demo else ''
        return f'{self.provider}: {key}{flag}'


class VinReport(models.Model):
    """VIN report cache - we do not repeat the request to the provider for the same VIN."""
    vin = models.CharField(max_length=17, verbose_name='VIN')
    provider = models.CharField(max_length=50, verbose_name='Провайдер')
    report_data = models.JSONField(verbose_name='Дані звіту')
    demo = models.BooleanField(default=False, verbose_name='Демо-дані')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'VIN-звіт'
        verbose_name_plural = 'VIN-звіти'
        unique_together = [('vin', 'provider')]
        ordering = ['-created_at']

    def __str__(self):
        flag = ' [ДЕМО]' if self.demo else ''
        return f'{self.vin} / {self.provider}{flag}'


class MvsImportStatus(models.TextChoices):
    RUNNING = 'running', 'Виконується'
    ACTIVE = 'active', 'Діючий'
    REPLACED = 'replaced', 'Замінений'
    FAILED = 'failed', 'Помилка'


class MvsImport(models.Model):
    """One load of a yearly file of the open MVS register (9.62); readers see only the active one of a year."""

    source_year = models.PositiveSmallIntegerField(verbose_name='Рік файлу')
    status = models.CharField(
        max_length=10, choices=MvsImportStatus.choices, default=MvsImportStatus.RUNNING, verbose_name='Стан',
    )
    slice_date = models.DateField(null=True, blank=True, verbose_name='Дані по')
    resource_url = models.URLField(max_length=500, verbose_name='Файл')
    resource_modified = models.CharField(max_length=40, blank=True, verbose_name='Файл оновлено')
    rows_read = models.PositiveIntegerField(default=0, verbose_name='Прочитано')
    rows_stored = models.PositiveIntegerField(default=0, verbose_name='Збережено')
    rows_skipped = models.PositiveIntegerField(default=0, verbose_name='Пропущено (не легкові або без VIN)')
    rows_bad = models.PositiveIntegerField(default=0, verbose_name='Зіпсованих')
    error = models.CharField(max_length=500, blank=True, verbose_name='Помилка')
    started_at = models.DateTimeField(auto_now_add=True, verbose_name='Почато')
    finished_at = models.DateTimeField(null=True, blank=True, verbose_name='Завершено')

    class Meta:
        verbose_name = 'Імпорт реєстру МВС'
        verbose_name_plural = 'Імпорти реєстру МВС'
        ordering = ['-started_at', '-pk']
        constraints = [
            models.UniqueConstraint(
                fields=['source_year'], condition=models.Q(status=MvsImportStatus.ACTIVE), name='mvs_one_active_per_year',
            ),
            # the lock of the import: one at a time across all processes
            models.UniqueConstraint(
                fields=['status'], condition=models.Q(status=MvsImportStatus.RUNNING), name='mvs_one_running',
            ),
        ]

    def __str__(self):
        return f'{self.source_year} ({self.get_status_display()})'


class MvsRegistration(models.Model):
    """One registration operation of a passenger car. No owner, department, colour or plate."""

    # db_index=False: the unique constraint below starts with the batch
    batch = models.ForeignKey(MvsImport, on_delete=models.CASCADE, related_name='registrations', db_index=False)
    vin = models.CharField(max_length=17, db_index=True)
    reg_date = models.DateField()
    operation = models.CharField(max_length=120)
    make = models.CharField(max_length=60, blank=True)
    model = models.CharField(max_length=80, blank=True)
    make_year = models.PositiveSmallIntegerField(null=True)
    engine_cc = models.PositiveIntegerField(null=True)
    fuel = models.CharField(max_length=60, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['batch', 'vin', 'reg_date', 'operation'], name='mvs_one_operation'),
        ]


class IntegrationHealth(models.Model):
    """Health log of an external provider: the last success and the last error (task 3.1).

    Without it the admin would not see failures: they do not read the logs. The error text is stored without
    secrets.
    """
    provider_key = models.CharField(max_length=50, unique=True, verbose_name='Ключ провайдера')
    last_success_at = models.DateTimeField(null=True, blank=True, verbose_name='Останній успіх')
    last_error_at = models.DateTimeField(null=True, blank=True, verbose_name='Остання помилка')
    last_error = models.CharField(max_length=500, blank=True, verbose_name='Текст последней ошибки')
    error_count = models.PositiveIntegerField(default=0, verbose_name='Кількість помилок')
    skipped_count = models.PositiveIntegerField(default=0, verbose_name='Пропусків (не налаштовано)')

    class Meta:
        verbose_name = 'Стан інтеграції'
        verbose_name_plural = 'Стан інтеграцій'
        ordering = ['provider_key']

    def __str__(self):
        return self.provider_key


class OutboxMessage(models.Model):
    """What the demo mode would send instead of the real service (emails, Telegram) - task 3.4a.

    Needed so that the owner and e2e see notifications without SMTP and the bot. Written only in demo mode;
    the last `DEMO_OUTBOX_KEEP` records are kept. Read-only in the admin.
    """
    PROVIDER_CHOICES = [('email', 'Пошта'), ('telegram', 'Telegram')]

    provider = models.CharField(max_length=20, choices=PROVIDER_CHOICES, verbose_name='Провайдер')
    recipient = models.CharField(max_length=255, blank=True, verbose_name='Отримувач')
    subject = models.CharField(max_length=255, blank=True, verbose_name='Тема')
    body = models.TextField(blank=True, verbose_name='Текст')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Час')

    class Meta:
        verbose_name = 'Outbox (демо-відправка)'
        verbose_name_plural = 'Outbox (демо-відправки)'
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return f'{self.provider} -> {self.recipient or "-"}: {self.subject[:40]}'


def write_outbox(provider: str, recipient: str = '', subject: str = '', body: str = '') -> 'OutboxMessage':
    """Records a demo send and trims the table to the last `DEMO_OUTBOX_KEEP` records."""
    from django.conf import settings

    row = OutboxMessage.objects.create(
        provider=provider, recipient=str(recipient)[:255], subject=str(subject)[:255], body=body,
    )
    keep = max(1, int(getattr(settings, 'DEMO_OUTBOX_KEEP', 200)))
    stale = OutboxMessage.objects.order_by('-created_at', '-pk').values_list('pk', flat=True)[keep:]
    stale_ids = list(stale)
    if stale_ids:
        OutboxMessage.objects.filter(pk__in=stale_ids).delete()
    return row
