from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.crypto import salted_hmac


class ConsentDocument(models.TextChoices):
    TERMS = 'terms', 'Умови використання'
    PRIVACY = 'privacy', 'Політика конфіденційності'
    DEALER_PROCESSING = 'dealer_processing', 'Обробка даних (заявка дилера)'
    LEAD_PROCESSING = 'lead_processing', 'Обробка даних (заявка на підбір)'
    AGE_18 = 'age_18', 'Підтвердження 18+'
    PARTNER_TRANSFER = 'partner_transfer', 'Передача контактів партнеру'
    MARKETING = 'marketing', 'Згода на розсилку'


class ConsentMethod(models.TextChoices):
    REGISTER = 'register', 'Реєстрація'
    DEALER_FORM = 'dealer_form', 'Заявка дилера'
    LEAD_FORM = 'lead_form', 'Заявка на підбір'
    TELEGRAM = 'telegram', 'Telegram-бот'
    CONTACT_FORM = 'contact_form', 'Форма звернення'


class AccountType(models.TextChoices):
    """Who the user says they are. Self-declared profile data: grants no rights (see CustomUser.role)."""
    PRIVATE = 'private', 'Приватна особа'
    MASTER = 'master', 'Майстер'
    DEALER = 'dealer', 'Перекуп / дилер'
    IMPORTER = 'importer', 'Пригонщик'


class ImportRegion(models.TextChoices):
    USA = 'usa', 'США'
    EUROPE = 'europe', 'Європа'
    ASIA = 'asia', 'Азія'


def default_account_types():
    return [AccountType.PRIVATE.value]


class CustomUserManager(BaseUserManager):
    def brokers_and_admins(self):
        """Брокеры и администраторы (роль), включая суперпользователей."""
        return self.filter(
            models.Q(role=CustomUser.Role.BROKER)
            | models.Q(role=CustomUser.Role.ADMIN, is_staff=True)
            | models.Q(is_superuser=True)
        )

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('Email обязателен')
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def get_by_natural_key(self, username):
        # D2 (1.17): вход не зависит от регистра email; уникальность - UniqueConstraint(Lower('email')).
        return self.get(**{f'{self.model.USERNAME_FIELD}__iexact': username})

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', 'admin')
        return self.create_user(email, password, **extra_fields)


class CustomUser(AbstractUser):
    class Role(models.TextChoices):
        BUYER = 'buyer', 'Покупатель'
        DEALER = 'dealer', 'Перекупщик'
        BROKER = 'broker', 'Брокер'
        MODERATOR = 'moderator', 'Модератор'
        ADMIN = 'admin', 'Администратор'

    objects = CustomUserManager()

    username = None
    email = models.EmailField(unique=True, verbose_name='Email')
    phone = models.CharField(max_length=20, blank=True, verbose_name='Телефон')
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.BUYER, verbose_name='Роль')
    is_verified_dealer = models.BooleanField(default=False, verbose_name='Верифицированный дилер')
    # 9.19: a dealer the owner brought in to fill the catalogue. Set only by the admin action.
    is_partner_dealer = models.BooleanField(default=False, verbose_name='Партнер AUTOforYOU')
    # Self-declared, private; values are AccountType / ImportRegion, validated by the API serializers.
    account_types = models.JSONField('Типи акаунта', default=default_account_types)
    import_regions = models.JSONField('Регіони пригону', default=list, blank=True)
    telegram_id = models.BigIntegerField(null=True, blank=True, unique=True, verbose_name='Telegram ID')
    # 4.10: телефон, подтверждённый собственным контактом в Telegram (E.164, уникален). `phone` выше - из профиля.
    verified_phone = models.CharField(max_length=16, null=True, blank=True, unique=True,
                                      verbose_name='Підтверджений телефон')
    phone_verified_at = models.DateTimeField(null=True, blank=True, verbose_name='Телефон підтверджено')
    agreed_to_terms_at = models.DateTimeField(null=True, blank=True, verbose_name='Дата згоди з умовами')
    is_banned = models.BooleanField(default=False, verbose_name='Забанений')
    is_email_verified = models.BooleanField(default=False, verbose_name='Email підтверджено')
    # Версия сессий (1.7): claim `sv` в JWT. revoke_all_sessions увеличивает её, токены со старой
    # версией (и без claim, как версия 0) отклоняются сразу - и access, и refresh.
    session_version = models.PositiveIntegerField(default=0, verbose_name='Версія сесій')
    # Удаление аккаунта (1.8, Q3): запрос ставит deletion_scheduled_at (начало периода отмены),
    # по истечении периода anonymize_user ставит deleted_at. deleted_at отличает удалённого
    # от забаненного и неактивного: по нему контрагенты видят «Користувач видалений».
    deletion_scheduled_at = models.DateTimeField(null=True, blank=True, verbose_name='Видалення заплановано')
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True, verbose_name='Видалено (знеособлено)')
    # Источник первого касания (2.14): пишется один раз при регистрации, дальше не меняется.
    # Только для admin (право view_attribution); в API пользователю и другим не отдаётся.
    first_touch_utm = models.JSONField('UTM першого візиту', default=dict, blank=True, editable=False)
    first_touch_referrer = models.CharField('Реферер першого візиту', max_length=500, blank=True, editable=False)
    first_touch_entry_url = models.CharField('Сторінка входу', max_length=500, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = 'Пользователь'
        verbose_name_plural = 'Пользователи'
        permissions = [('view_attribution', 'Може бачити джерело візиту (UTM, реферер)')]
        constraints = [
            # D2 (1.17): один аккаунт на адрес независимо от регистра.
            models.UniqueConstraint(Lower('email'), name='users_customuser_email_lower_uniq'),
        ]

    def __str__(self):
        return self.email

    def set_password(self, raw_password):
        # D1 (1.17): любая смена пароля существующего пользователя (форма админки, changepassword,
        # API, shell) отзывает сессии при сохранении. Пересчёт хэша при входе (check_password)
        # пароль не меняет и сессии не трогает.
        super().set_password(raw_password)
        if self.pk and not getattr(self, '_rehashing', False):
            self._revoke_sessions_on_save = True

    def set_unusable_password(self):
        super().set_unusable_password()
        if self.pk and not getattr(self, '_rehashing', False):
            self._revoke_sessions_on_save = True

    async def acheck_password(self, raw_password):
        self._rehashing = True
        try:
            return await super().acheck_password(raw_password)
        finally:
            self._rehashing = False

    def check_password(self, raw_password):
        self._rehashing = True
        try:
            return super().check_password(raw_password)
        finally:
            self._rehashing = False

    def _get_session_auth_hash(self, secret=None):
        # Django compares this hash on every request of a Django Admin session. With the version in it,
        # revoke_all_sessions ends the admin sessions together with the JWT ones.
        return salted_hmac(
            'users.CustomUser.session_auth_hash', f'{self.password}|{self.session_version}',
            secret=secret, algorithm='sha256',
        ).hexdigest()

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.lower()
        update_fields = kwargs.get('update_fields')
        revoke = getattr(self, '_revoke_sessions_on_save', False) and (
            update_fields is None or 'password' in update_fields
        )
        if not revoke:
            return super().save(*args, **kwargs)
        from .services import revoke_all_sessions
        with transaction.atomic():
            super().save(*args, **kwargs)
            self._revoke_sessions_on_save = False
            revoke_all_sessions(self)

    @property
    def is_partner(self):
        # The mark is suspended while the account is banned or is not a verified dealer.
        return self.is_partner_dealer and self.is_verified_dealer and not self.is_banned

    @property
    def is_admin_role(self):
        # Голое поле role прав не даёт: admin подтверждается is_staff (его ставит только админка).
        return self.is_superuser or (self.role == self.Role.ADMIN and self.is_staff)

    @property
    def is_broker(self):
        return self.role == self.Role.BROKER

    @property
    def is_moderator(self):
        return self.role == self.Role.MODERATOR


class OidcIdentity(models.Model):
    """Связь пользователя с учёткой Keycloak (SSO-1): `sub` не меняется, даже если сменился email."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='oidc_identity', verbose_name='Користувач',
    )
    sub = models.CharField('Keycloak sub', max_length=255, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Вхід через SSO'
        verbose_name_plural = 'Входи через SSO'

    def __str__(self):
        return f'{self.user} ↔ {self.sub}'


class IdentityProvider(models.TextChoices):
    GOOGLE = 'google', 'Google'
    TELEGRAM = 'telegram', 'Telegram'


class ExternalIdentity(models.Model):
    """A way to sign in through Google or Telegram (9.68). Keycloak keeps its own OidcIdentity.

    `subject` is the Google `sub` or the Telegram user id (the same number the bot sees).
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='external_identities',
        verbose_name='Користувач',
    )
    provider = models.CharField('Провайдер', max_length=16, choices=IdentityProvider.choices)
    subject = models.CharField('Ідентифікатор у провайдера', max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Вхід через Google або Telegram'
        verbose_name_plural = 'Входи через Google і Telegram'
        constraints = [
            models.UniqueConstraint(fields=['provider', 'subject'], name='external_identity_subject_uniq'),
            models.UniqueConstraint(fields=['user', 'provider'], name='external_identity_user_provider_uniq'),
        ]

    def __str__(self):
        return f'{self.provider} user#{self.user_id}'


class TrustedShop(models.Model):
    class ShopType(models.TextChoices):
        SERVICE = 'service', 'СТО'
        PAINTER = 'painter', 'Маляр/кузовщик'
        PARTS = 'parts', 'Запчасти'
        OTHER = 'other', 'Другое'

    owner = models.ForeignKey(
        CustomUser, on_delete=models.CASCADE,
        related_name='trusted_shops', verbose_name='Владелец'
    )
    name = models.CharField(max_length=200, verbose_name='Название')
    type = models.CharField(max_length=10, choices=ShopType.choices, default=ShopType.SERVICE, verbose_name='Тип')
    contacts = models.TextField(blank=True, verbose_name='Контакты')
    rating = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        verbose_name='Рейтинг (1-5)'
    )
    notes = models.TextField(blank=True, verbose_name='Заметки')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Проверенный партнёр'
        verbose_name_plural = 'Проверенные партнёры'
        ordering = ['-rating', 'name']

    def __str__(self):
        return f'{self.name} ({self.get_type_display()}) — {self.owner.email}'


class DealerApplication(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'На рассмотрении'
        APPROVED = 'approved', 'Одобрено'
        REJECTED = 'rejected', 'Отклонено'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='dealer_applications',
        verbose_name='Пользователь',
    )
    company_name = models.CharField(max_length=200, verbose_name='Название компании')
    full_name = models.CharField(max_length=200, verbose_name='ФИО')
    contact_phone = models.CharField(max_length=30, verbose_name='Контактный телефон')
    documents = models.URLField(blank=True, verbose_name='Ссылка на документы')
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, verbose_name='Статус'
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='reviewed_applications',
        verbose_name='Рассмотрел',
    )
    review_notes = models.TextField(blank=True, verbose_name='Заметки рассмотрения')
    # Согласие на обработку ПД. Хранится метка времени, а не булев флаг:
    # доказывать нужно не только факт, но и момент — форма собирает ПІБ,
    # телефон и ссылку на выписку ЄДР.
    agreed_to_processing_at = models.DateTimeField(
        null=True, blank=True, verbose_name='Дата згоди на обробку даних',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Заявка дилера'
        verbose_name_plural = 'Заявки дилеров'
        ordering = ['-created_at']
        constraints = [
            # D8 (1.17): не больше одной заявки на рассмотрении на пользователя.
            models.UniqueConstraint(
                fields=['user'], condition=models.Q(status='pending'), name='dealerapp_one_pending_per_user',
            ),
        ]

    def __str__(self):
        return f'{self.user.email} — {self.company_name} [{self.get_status_display()}]'


class ImmutableError(Exception):
    """Попытка изменить или удалить запись журнала согласий."""


class ConsentRecordQuerySet(models.QuerySet):
    """Журнал только дополняется. SET_NULL при удалении пользователя/заявки идёт через
    Collector (sql.UpdateQuery), а не через QuerySet.update, поэтому продолжает работать."""

    def update(self, **kwargs):
        raise ImmutableError('Журнал згод не змінюється.')

    def bulk_update(self, objs, fields, batch_size=None):
        raise ImmutableError('Журнал згод не змінюється.')

    def delete(self):
        raise ImmutableError('Записи журналу згод не видаляються.')


class ConsentRecord(models.Model):
    """
    Журнал згод: що, коли, якої версії документів і яким способом. Тільки створюється.
    IP, user-agent і текст чекбокса не зберігаються (мінімум ПДн). Запис переживає
    видалення акаунта (user -> NULL) як доказ згоди; строк зберігання визначає юрист.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='consent_records', verbose_name='Користувач',
    )
    lead = models.ForeignKey(
        'leads.Lead', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='consent_records', verbose_name='Заявка',
    )
    document = models.CharField('Документ', max_length=20, choices=ConsentDocument.choices)
    doc_version = models.CharField('Версія документів', max_length=32, blank=True, default='')
    partner_name = models.CharField(
        'Назва партнера на момент згоди', max_length=255, blank=True, default='',
        help_text='Заповнюється лише для передачі контактів партнеру.',
    )
    given_at = models.DateTimeField('Дата згоди', default=timezone.now, editable=False)
    method = models.CharField('Спосіб', max_length=12, choices=ConsentMethod.choices)
    lead_public_id = models.CharField(
        'Номер заявки (копія)', max_length=20, blank=True, default='',
        help_text='AFY-ГГГГ-NNNN, не ПДн: лишається, коли заявку обезличено або видалено.',
    )

    objects = ConsentRecordQuerySet.as_manager()

    class Meta:
        verbose_name = 'Згода'
        verbose_name_plural = 'Журнал згод'
        ordering = ['-given_at', '-id']
        indexes = [
            models.Index(fields=['user', 'document'], name='consent_user_doc_idx'),
            models.Index(fields=['document', 'doc_version'], name='consent_doc_ver_idx'),
        ]

    def __str__(self):
        return f'{self.document} v{self.doc_version or "-"} {self.given_at:%Y-%m-%d}'

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableError('Запис журналу згод не змінюється.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableError('Записи журналу згод не видаляються.')


class UserBlock(models.Model):
    """Блокировка пользователя с причиной и автором (1.13, C6.4).

    Активная — строка с unblocked_at IS NULL (не больше одной на пользователя). История хранится.
    user — PROTECT: блокировка переживает попытку удаления; обезличивание (1.8) строку
    пользователя не удаляет, поэтому причина блокировки сохраняется.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='blocks', verbose_name='Користувач',
    )
    reason = models.TextField(verbose_name='Причина блокування')
    blocked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Заблокував',
    )
    blocked_at = models.DateTimeField(default=timezone.now, verbose_name='Заблоковано')
    unblocked_at = models.DateTimeField(null=True, blank=True, verbose_name='Розблоковано')
    unblocked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Розблокував',
    )
    unblock_reason = models.TextField(blank=True, verbose_name='Причина розблокування')
    # 9.5: empty for a permanent block, which every block made before this field is.
    expires_at = models.DateTimeField(null=True, blank=True, verbose_name='Діє до')
    # What the block found, so that its end puts back only what it changed (empty: an older block).
    was_active = models.BooleanField(null=True, blank=True, editable=False, verbose_name='Був активним')
    # Reasons written before 9.5 were meant for staff only.
    reason_shown = models.BooleanField(default=False, db_default=False, editable=False,
                                       verbose_name='Причину показано користувачу')

    class Meta:
        ordering = ['-blocked_at', '-pk']
        verbose_name = 'Блокування'
        verbose_name_plural = 'Блокування'
        constraints = [
            models.UniqueConstraint(
                fields=['user'], condition=models.Q(unblocked_at__isnull=True),
                name='userblock_one_active_per_user',
            ),
            models.CheckConstraint(
                condition=~models.Q(reason=''), name='userblock_reason_not_empty',
            ),
        ]

    def __str__(self):
        return f'block#{self.pk} user#{self.user_id}'

    @property
    def is_active(self):
        return self.unblocked_at is None


class EmailChangeRequest(models.Model):
    """A pending email change (9.15). Deleted when confirmed, cancelled or expired."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+', verbose_name='Користувач',
    )
    new_email = models.EmailField('Новий email')
    confirm_hash = models.CharField(max_length=64, unique=True)
    cancel_hash = models.CharField(max_length=64, unique=True)
    binding = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = 'Запит на зміну email'
        verbose_name_plural = 'Запити на зміну email'


class EmailChangeUndo(models.Model):
    """Lets the previous address take the account back after a confirmed change (9.15)."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+', verbose_name='Користувач',
    )
    old_email = models.EmailField('Попередній email', db_index=True)
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = 'Повернення попереднього email'
        verbose_name_plural = 'Повернення попередніх email'


class UserSession(models.Model):
    """One signed-in device (9.15), see users/sessions.py."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+', verbose_name='Користувач',
    )
    sid = models.CharField(max_length=32, unique=True)
    device = models.CharField('Пристрій', max_length=60)
    last_seen_at = models.DateTimeField('Остання активність', default=timezone.now)

    class Meta:
        verbose_name = 'Сесія'
        verbose_name_plural = 'Сесії'
