import datetime

from django.conf import settings
from django.db import models


class Notification(models.Model):
    class Type(models.TextChoices):
        NEW_MESSAGE = 'new_message', 'Нове повідомлення'
        LISTING_APPROVED = 'listing_approved', 'Оголошення опубліковано'
        LISTING_REJECTED = 'listing_rejected', 'Оголошення відхилено'
        LISTING_EXPIRING = 'listing_expiring', 'Оголошення скоро закінчується'  # stub, C2C prompt 5
        DEALER_PLAN_ENDING = 'dealer_plan_ending', 'Пакет дилера скоро закінчується'
        DEALER_PLAN_ENDED = 'dealer_plan_ended', 'Пакет дилера закінчився'
        DEALER_DECISION = 'dealer_decision', 'Рішення щодо заявки дилера'
        DEALER_FEED = 'dealer_feed', 'Оновлення з файлу дилера'
        SAVED_SEARCH_MATCH = 'saved_search_match', 'Нове авто за збереженим пошуком'
        DEAL_PROPOSED = 'deal_proposed', 'Пропозиція угоди'
        DEAL_CONFIRMED = 'deal_confirmed', 'Угода підтверджена'
        DEAL_CANCELLED = 'deal_cancelled', 'Угода скасована'
        REVIEW_RECEIVED = 'review_received', 'Новий відгук'
        NEW_LEAD = 'new_lead', 'Нова заявка брокеру'
        LEAD_REMINDER = 'lead_reminder', 'Нагадування по заявці'
        LEAD_UNDELIVERED = 'lead_undelivered', 'Заявку не доставлено брокеру'
        CONTACT_ANOMALY = 'contact_anomaly', 'Масовий перегляд телефонів'
        LISTING_EXPIRES_TODAY = 'listing_expires_today', 'Оголошення закінчується сьогодні'
        LISTING_EXPIRES_TOMORROW = 'listing_expires_tomorrow', 'Оголошення закінчується завтра зранку'
        LISTING_EXPIRED = 'listing_expired', 'Оголошення знято з каталогу'
        MODERATION_PENDING = 'moderation_pending', 'Нове оголошення на модерації'
        REPORT_NEW = 'report_new', 'Нова скарга'
        LISTING_HIDDEN = 'listing_hidden', 'Оголошення приховано за скаргою'
        REPORT_REVIEWED = 'report_reviewed', 'Скаргу розглянуто'
        AUTOHIDE_DEFERRED = 'autohide_deferred', 'Багато скарг без приховування'
        USER_REPORT_NEW = 'user_report_new', 'Нова скарга на користувача'
        ACCOUNT_WARNING = 'account_warning', 'Попередження від модератора'
        SERVICE_REQUEST_NEW = 'service_request_new', 'Нова заявка майстру'
        SERVICE_REQUEST_STATUS = 'service_request_status', 'Статус заявки майстру'
        SERVICE_REVIEW_ASK = 'service_review_ask', 'Прохання залишити відгук'
        SERVICE_REVIEW_NEW = 'service_review_new', 'Новий відгук про майстра'
        SERVICE_PROFILE_STATUS = 'service_profile_status', 'Рішення щодо профілю майстра'
        SERVICE_MODERATION = 'service_moderation', 'Майстри: потрібна перевірка'
        OPEN_REQUEST_NEW = 'open_request_new', 'Нова заявка в стрічці'
        OPEN_REQUEST_OFFER = 'open_request_offer', 'Відгук на вашу заявку'
        OPEN_REQUEST_CLOSING = 'open_request_closing', 'Заявка скоро закриється'
        OPEN_REQUEST_NO_OFFERS = 'open_request_no_offers', 'На заявку ніхто не відгукнувся'
        OPEN_REQUEST_CHOSEN = 'open_request_chosen', 'Клієнт обрав вас'
        OPEN_REQUEST_ENDED = 'open_request_ended', 'Заявку в стрічці закрито'
        OPEN_REQUEST_HIDDEN = 'open_request_hidden', 'Заявку приховано модератором'
        LEAD_STATUS = 'lead_status', 'Статус заявки на пригон'
        BOOKING_PROPOSED = 'booking_proposed', 'Новий запис на час'
        BOOKING_CONFIRMED = 'booking_confirmed', 'Запис підтверджено'
        BOOKING_DECLINED = 'booking_declined', 'Запис відхилено'
        BOOKING_CANCELLED = 'booking_cancelled', 'Запис скасовано'
        FAVORITE_PRICE_DROP = 'favorite_price_drop', 'Знижена ціна в обраному'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    type = models.CharField(max_length=30, choices=Type.choices, db_index=True)
    title = models.CharField(max_length=255)
    text = models.TextField(blank=True)
    link = models.CharField(max_length=500, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Сповіщення'
        verbose_name_plural = 'Сповіщення'
        ordering = ['-created_at']
        # Unread counter and list without a full scan (4.7, 06-Q13).
        indexes = [
            models.Index(fields=['user', 'is_read'], name='notif_user_is_read_idx'),
            models.Index(fields=['user', '-created_at'], name='notif_user_created_idx'),
        ]

    def __str__(self):
        return f'[{self.type}] {self.title} → {self.user_id}'


class NotificationTemplate(models.Model):
    """Notification text, editable in the admin (4.7, 06-C5). Placeholders are in notifications/defaults.py."""
    code = models.CharField(max_length=30, choices=Notification.Type.choices, unique=True, verbose_name='Тип')
    title = models.CharField(max_length=255, verbose_name='Заголовок',
                             help_text='Плейсхолдери: {listing}, {sender}, {preview}, {rating}')
    text = models.TextField(blank=True, verbose_name='Текст',
                            help_text='Плейсхолдери: {listing}, {sender}, {preview}, {rating}')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Шаблон сповіщення'
        verbose_name_plural = 'Шаблони сповіщень'

    def __str__(self):
        return self.get_code_display()


class EmailUnsubscribe(models.Model):
    """A user's opt-out from one unsubscribable kind of email (task 4.9, see notifications/email_kinds.py)."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='email_unsubscribes',
    )
    kind = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'kind'], name='uniq_email_unsubscribe_user_kind'),
        ]

    def __str__(self):
        return f'unsubscribe {self.kind} user={self.user_id}'


class NotificationPreference(models.Model):
    """A user's notification settings (9.20), see notifications/preferences.py. No row = everything is on."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notification_preference',
    )
    # Switched-off channels as "group:channel".
    muted = models.JSONField(default=list, blank=True)
    quiet_enabled = models.BooleanField(default=False)
    quiet_start = models.TimeField(default=datetime.time(22, 0))
    quiet_end = models.TimeField(default=datetime.time(8, 0))

    def __str__(self):
        return f'notification preference user={self.user_id}'


class DeferredMessage(models.Model):
    """A message waiting for the end of the quiet hours; deleted once handed to its queue."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    channel = models.CharField(max_length=10)
    group = models.CharField(max_length=20, blank=True)
    # E-mail: the kind of the letter (notifications/email_kinds.py). Telegram: a type with its own condition.
    kind = models.CharField(max_length=40, blank=True)
    # Set when the message is about this ad being in the catalog.
    listing = models.ForeignKey(
        'local_listings.LocalListing', null=True, blank=True, on_delete=models.CASCADE, related_name='+')
    subject = models.CharField(max_length=255, blank=True)
    text = models.TextField()
    headers = models.JSONField(null=True, blank=True)
    buttons = models.JSONField(null=True, blank=True)
    send_after = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'deferred {self.channel} user={self.user_id}'


class DeliveryLog(models.Model):
    """What happened to a notification sent outside the site. No texts and no addresses."""

    class Status(models.TextChoices):
        QUEUED = 'queued', 'Передано в чергу'
        SENT = 'sent', 'Надіслано'
        DEFERRED = 'deferred', 'Відкладено (тихі години)'
        FAILED = 'failed', 'Не доставлено'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+', verbose_name='Користувач')
    channel = models.CharField('Канал', max_length=10)
    group = models.CharField('Група', max_length=20, blank=True)
    status = models.CharField('Результат', max_length=10, choices=Status.choices)
    created_at = models.DateTimeField('Коли', auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        verbose_name = 'Доставка сповіщення'
        verbose_name_plural = 'Журнал доставки сповіщень'

    def __str__(self):
        return f'{self.channel} {self.status} user={self.user_id}'


class MarketingSettings(models.Model):
    """Singleton (pk=1) for the separate mailing consent (10.14). No text = no checkbox and no consent records."""
    consent_text = models.CharField(
        'Текст згоди на розсилку', max_length=500, blank=True,
        help_text='Окремий прапорець у формі заявки (не відмічений). Порожньо: прапорця немає, згода не '
                  'записується, клієнт отримує лише службові листи. Текст затверджує юрист; після зміни '
                  'тексту оновіть версію документів у «Налаштуваннях сайту».')

    class Meta:
        verbose_name = 'Згода на розсилку'
        verbose_name_plural = 'Згода на розсилку'

    def __str__(self):
        return 'Згода на розсилку'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def current_text(cls) -> str:
        row = cls.objects.filter(pk=1).first()
        return row.consent_text.strip() if row else ''
