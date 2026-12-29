"""Instagram autoposting of private ads (task 5.6): admin switch and the publication log."""
from django.db import models


class InstagramPostStatus(models.TextChoices):
    QUEUED = 'queued', 'У черзі'
    PROCESSING = 'processing', 'Обробляється'
    PUBLISHING = 'publishing', 'Публікується'
    POSTED = 'posted', 'Опубліковано'
    UNKNOWN = 'unknown', 'Невідомо, чи опубліковано'
    DELETING = 'deleting', 'Видаляється'
    DELETED = 'deleted', 'Видалено'
    MANUAL_DELETE = 'manual_delete', 'Потрібне ручне видалення'
    SKIPPED = 'skipped', 'Пропущено'
    FAILED = 'failed', 'Помилка'


# A post that exists on Instagram or may still appear there: one per ad.
LIVE_STATUSES = (
    InstagramPostStatus.QUEUED, InstagramPostStatus.PROCESSING, InstagramPostStatus.PUBLISHING,
    InstagramPostStatus.POSTED, InstagramPostStatus.UNKNOWN, InstagramPostStatus.DELETING,
    InstagramPostStatus.MANUAL_DELETE,
)


class InstagramSettings(models.Model):
    """Singleton (pk=1). Everything is off until the owner turns it on."""
    enabled = models.BooleanField(
        'Публікація в Instagram увімкнена', default=False,
        help_text='Вимкнення зупиняє нові пости. Видалення постів неактивних оголошень триває.',
    )
    consent_from = models.DateTimeField(
        'Публікувати оголошення, створені з', null=True, blank=True,
        help_text='Фото та дані авто передаються третій стороні (Meta). Формулювання умов для користувачів - '
                  'відкрите питання власника та юриста. Старі оголошення подавалися без нього, тому публікуються '
                  'лише створені з цієї дати. Порожньо - нічого не публікується.',
    )
    # Set by the code. The hash tells a replaced token from the rejected one without storing the token.
    rejected_token_hash = models.CharField(max_length=64, blank=True, editable=False)
    token_rejected_at = models.DateTimeField('Токен відхилено', null=True, blank=True, editable=False)
    paused_until = models.DateTimeField('Пауза після відмови Instagram до', null=True, blank=True, editable=False)
    pause_reason = models.CharField('Причина паузи', max_length=64, blank=True, editable=False)
    updated_at = models.DateTimeField('Змінено', auto_now=True)

    class Meta:
        verbose_name = 'Налаштування публікації в Instagram'
        verbose_name_plural = 'Налаштування публікації в Instagram'

    def __str__(self):
        return 'Налаштування публікації в Instagram'

    def save(self, *args, **kwargs):
        self.pk = 1  # one row only
        super().save(*args, **kwargs)

    @classmethod
    def load(cls) -> 'InstagramSettings':
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class InstagramPost(models.Model):
    """One publication of a private ad. The FK is SET_NULL: the row with `media_id` outlives the ad."""
    local_listing = models.ForeignKey(
        'local_listings.LocalListing', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='instagram_posts', verbose_name='Оголошення',
    )
    status = models.CharField(
        'Статус', max_length=16, choices=InstagramPostStatus.choices, default=InstagramPostStatus.QUEUED,
    )
    reason = models.CharField('Причина', max_length=64, blank=True)
    container_id = models.CharField('ID контейнера', max_length=64, blank=True)
    media_id = models.CharField('ID поста', max_length=64, blank=True)
    caption = models.TextField('Підпис', blank=True)
    fingerprint = models.CharField('Знімок ціни та моделі', max_length=300, blank=True)
    # db_default: the previous release still inserts rows while a deploy migrates the database
    details = models.CharField('Знімок року, пробігу та міста', max_length=64, blank=True, default='', db_default='')
    attempts = models.PositiveSmallIntegerField('Невдалі спроби', default=0)
    polls = models.PositiveSmallIntegerField('Перевірки контейнера', default=0)
    next_step_at = models.DateTimeField('Наступний крок не раніше', null=True, blank=True)
    publish_started_at = models.DateTimeField('Запит публікації', null=True, blank=True, db_index=True)
    posted_at = models.DateTimeField('Опубліковано', null=True, blank=True)
    held = models.BooleanField(
        'Не публікувати знову автоматично', default=False, help_text='Пост прибрав адміністратор.',
    )
    is_demo = models.BooleanField('Демо (нічого не відправлено)', default=False)
    created_at = models.DateTimeField('Створено', auto_now_add=True)
    updated_at = models.DateTimeField('Змінено', auto_now=True)

    class Meta:
        verbose_name = 'Пост в Instagram'
        verbose_name_plural = 'Пости в Instagram'
        ordering = ['-created_at', '-pk']
        permissions = [('publish_instagrampost', 'Може публікувати в Instagram')]
        indexes = [models.Index(fields=['status', 'next_step_at'], name='ig_status_step_idx')]
        constraints = [
            models.UniqueConstraint(
                fields=['local_listing'],
                condition=models.Q(local_listing__isnull=False, status__in=[str(s) for s in LIVE_STATUSES]),
                name='instagrampost_one_live_per_ad',
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=[c[0] for c in InstagramPostStatus.choices]),
                name='instagrampost_status_valid',
            ),
        ]

    def __str__(self):
        target = f'оголошення #{self.local_listing_id}' if self.local_listing_id else 'видалене оголошення'
        return f'{target} [{self.status}]'
