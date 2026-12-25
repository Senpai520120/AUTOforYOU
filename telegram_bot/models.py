import datetime
import hashlib
import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone


class TelegramLinkToken(models.Model):
    """One-time account linking token. Only its SHA-256 is stored; the raw value exists in the deep-link (10.32)."""
    # Unused since 10.32, always NULL in new rows. Dropping the column is a separate migration (owner decision).
    token = models.UUIDField(null=True, unique=True, editable=False)
    token_hash = models.CharField(max_length=64, null=True, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='telegram_link_tokens',
        verbose_name='Користувач',
    )
    expires_at = models.DateTimeField(verbose_name='Діє до')
    used = models.BooleanField(default=False, verbose_name='Использован')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Код прив'язки Telegram"
        verbose_name_plural = "Коди прив'язки Telegram"
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user.email} — {"использован" if self.used else "активний"}'

    @staticmethod
    def hash_token(raw: str) -> str:
        # Plain SHA-256 is enough: the token is 256 random bits, there is nothing to brute-force.
        return hashlib.sha256(raw.encode()).hexdigest()

    @classmethod
    def issue(cls, user, expires_at, **extra) -> 'TelegramLinkToken':
        """Create a token. The raw value is only on the returned object, as ``raw_token``."""
        raw = secrets.token_urlsafe(32)  # 43 chars; a Telegram start payload holds 64 of [A-Za-z0-9_-]
        obj = cls.objects.create(user=user, expires_at=expires_at, token_hash=cls.hash_token(raw), **extra)
        obj.raw_token = raw
        return obj

    def is_valid(self) -> bool:
        return not self.used and self.expires_at > timezone.now()

    @classmethod
    def revoke_unused(cls, user) -> int:
        """Гасит все неиспользованные токены пользователя: старая ссылка больше не привяжет аккаунт."""
        return cls.objects.filter(user=user, used=False).update(used=True)


def unlink_telegram(user_id: int, only_telegram_id: int | None = None) -> bool:
    """Отвязывает Telegram от аккаунта и аннулирует его неиспользованные токены.

    Общий код для сайта, команды /unlink и заблокированного бота. True, если привязка была.
    `only_telegram_id`: отвязать, только если привязан именно этот id (гонка: пользователь мог
    успеть привязать другой Telegram, новую привязку и токены не трогаем).
    """
    from django.contrib.auth import get_user_model

    qs = get_user_model().objects.filter(pk=user_id, telegram_id__isnull=False)
    if only_telegram_id is not None:
        qs = qs.filter(telegram_id=only_telegram_id)
    with transaction.atomic():
        telegram_id = qs.select_for_update().values_list('telegram_id', flat=True).first()
        # 10.23: подтверждение телефона держится на привязанном чате - при отвязке сбрасывается
        # (номера в объявлениях перестают показываться, пока владелец не подтвердит заново).
        changed = qs.update(telegram_id=None, verified_phone=None, phone_verified_at=None)
        if changed or only_telegram_id is None:
            TelegramLinkToken.objects.filter(user_id=user_id, used=False).update(used=True)
        if changed:
            from telegram_bot.ad_dialog import forget_dialog
            from telegram_bot.prigon_state import drop_request

            transaction.on_commit(lambda: forget_dialog(telegram_id))
            transaction.on_commit(lambda: drop_request(telegram_id))
    return bool(changed)


class BotText(models.Model):
    """Текст бота или шаблон поста, редактируется в админке. Реестр ключей и дефолты - `text_registry.REGISTRY`."""
    key = models.CharField('Ключ', max_length=64, unique=True)
    text = models.TextField('Текст')
    updated_at = models.DateTimeField('Змінено', auto_now=True)

    class Meta:
        verbose_name = 'Текст Telegram-бота'
        verbose_name_plural = 'Тексти Telegram-бота'
        ordering = ['key']

    def __str__(self):
        return self.key

    def clean(self):
        from telegram_bot.texts import validate_text

        errors = validate_text(self.key, self.text or '')
        if errors:
            raise ValidationError({'text': errors})


@receiver([post_save, post_delete], sender=BotText)
def _invalidate_bot_text(sender, instance, **kwargs):
    from telegram_bot.texts import invalidate

    invalidate(instance.key)


# --- Channel publishing (task 5.2) --------------------------------------------
# TextChoices live at module level: Meta cannot see classes nested in the model.

class ChannelPostStatus(models.TextChoices):
    QUEUED = 'queued', 'У черзі'
    SENDING = 'sending', 'Відправляється'
    POSTED = 'posted', 'Опубліковано'
    SKIPPED = 'skipped', 'Пропущено'
    FAILED = 'failed', 'Помилка'
    DELETED = 'deleted', 'Видалено'


ACTIVE_POST_STATUSES = (ChannelPostStatus.QUEUED, ChannelPostStatus.SENDING, ChannelPostStatus.POSTED)


class OnSoldAction(models.TextChoices):
    MARK = 'mark', 'Позначити «ПРОДАНО»'
    DELETE = 'delete', 'Видалити пост'


class ChannelPublishingSettings(models.Model):
    """Singleton (pk=1): what goes to the Telegram channel. Edited in the admin, not in .env."""
    enabled = models.BooleanField('Публікація в канал увімкнена', default=True)
    autopost_listings = models.BooleanField(
        'Автопост нових лотів', default=False,
        help_text='Лот, створений імпортом, автоматично не публікується ніколи.',
    )
    autopost_local_listings = models.BooleanField(
        'Автопост оголошень по Україні після схвалення', default=False,
        help_text='Схвалене модератором оголошення публікується в канал без телефону та імені продавця.',
    )
    on_sold = models.CharField(
        'Що робити з постом при продажу', max_length=10,
        choices=OnSoldAction.choices, default=OnSoldAction.MARK,
    )
    digest_enabled = models.BooleanField(
        'Щоденна добірка лотів увімкнена', default=False,
        help_text='Один пост на день: свіжі лоти з готовим розрахунком. Діє, лише коли публікація в канал увімкнена.',
    )
    digest_time = models.TimeField(
        'Час добірки (за Києвом)', default=datetime.time(12, 0),
        help_text='Якщо увімкнути після цього часу, добірка вийде протягом кількох хвилин.',
    )
    digest_size = models.PositiveSmallIntegerField(
        'Лотів у добірці', default=3, validators=[MinValueValidator(1), MaxValueValidator(10)],
    )
    updated_at = models.DateTimeField('Змінено', auto_now=True)

    class Meta:
        verbose_name = 'Налаштування публікації в Telegram'
        verbose_name_plural = 'Налаштування публікації в Telegram'

    def __str__(self):
        return 'Налаштування публікації в Telegram'

    def save(self, *args, **kwargs):
        self.pk = 1  # one row only
        super().save(*args, **kwargs)

    @classmethod
    def load(cls) -> 'ChannelPublishingSettings':
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class ChannelPost(models.Model):
    """One publication of an object in one Telegram chat: keeps `message_id` for edit/delete (07-Q4).

    Shared by lots (`listing`, 5.2) and C2C ads (`local_listing`, 5.3). FKs are SET_NULL so the row
    with `chat_id`/`message_id` outlives the object: hence the check is «not both», zero means deleted.
    """
    listing = models.ForeignKey(
        'listings.Listing', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='channel_posts', verbose_name='Лот',
    )
    local_listing = models.ForeignKey(
        'local_listings.LocalListing', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='channel_posts', verbose_name='Оголошення',
    )
    chat_id = models.CharField('Канал', max_length=64, blank=True)
    message_id = models.BigIntegerField('ID повідомлення', null=True, blank=True)
    status = models.CharField(
        'Статус', max_length=10, choices=ChannelPostStatus.choices, default=ChannelPostStatus.QUEUED,
    )
    reason = models.CharField('Причина', max_length=64, blank=True)
    is_demo = models.BooleanField('Демо (нічого не відправлено)', default=False)
    created_at = models.DateTimeField('Створено', auto_now_add=True)
    updated_at = models.DateTimeField('Змінено', auto_now=True)
    posted_at = models.DateTimeField('Опубліковано', null=True, blank=True)

    class Meta:
        verbose_name = 'Пост у Telegram'
        verbose_name_plural = 'Пости в Telegram'
        ordering = ['-created_at']
        # Publishing to the channel is a separate right, not «change listing» (07-S1): admins group only.
        permissions = [('publish_channelpost', 'Може публікувати в Telegram-канал')]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(listing__isnull=False, local_listing__isnull=False),
                name='channelpost_single_target',
            ),
            models.UniqueConstraint(
                fields=['listing', 'chat_id'], condition=models.Q(listing__isnull=False),
                name='channelpost_unique_listing_chat',
            ),
            models.UniqueConstraint(
                fields=['local_listing', 'chat_id'], condition=models.Q(local_listing__isnull=False),
                name='channelpost_unique_local_listing_chat',
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=[c[0] for c in ChannelPostStatus.choices]),
                name='channelpost_status_valid',
            ),
        ]

    def __str__(self):
        target = f'лот #{self.listing_id}' if self.listing_id else (
            f'оголошення #{self.local_listing_id}' if self.local_listing_id else 'видалений об\'єкт')
        return f'{target} → {self.chat_id or "—"} [{self.status}]'


class DailyDigestStatus(models.TextChoices):
    QUEUED = 'queued', 'Чекає на відправлення'
    SENDING = 'sending', 'Відправляється'
    POSTED = 'posted', 'Опубліковано'
    SKIPPED = 'skipped', 'Пропущено'
    FAILED = 'failed', 'Помилка (не надіслано)'
    UNKNOWN = 'unknown', 'Невідомо, чи надіслано: перевірте канал'


class DailyDigest(models.Model):
    """Journal of the daily digest (9.44): at most one row, so at most one post, per local date."""
    date = models.DateField('Дата', unique=True)
    status = models.CharField(
        'Статус', max_length=10, choices=DailyDigestStatus.choices, default=DailyDigestStatus.QUEUED,
    )
    reason = models.CharField('Причина', max_length=64, blank=True)
    chat_id = models.CharField('Канал', max_length=64, blank=True)
    message_id = models.BigIntegerField('ID повідомлення', null=True, blank=True)
    lots = models.ManyToManyField('listings.Listing', blank=True, related_name='+', verbose_name='Лоти')
    attempts = models.PositiveSmallIntegerField('Спроб', default=0)
    retry_at = models.DateTimeField('Повторити не раніше', null=True, blank=True)
    is_demo = models.BooleanField('Демо (нічого не відправлено)', default=False)
    created_at = models.DateTimeField('Створено', auto_now_add=True)
    updated_at = models.DateTimeField('Змінено', auto_now=True)
    posted_at = models.DateTimeField('Опубліковано', null=True, blank=True)

    class Meta:
        verbose_name = 'Добірка лотів у Telegram'
        verbose_name_plural = 'Добірки лотів у Telegram'
        ordering = ['-date']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=[c[0] for c in DailyDigestStatus.choices]),
                name='dailydigest_status_valid',
            ),
        ]

    def __str__(self):
        return f'{self.date} [{self.status}]'
