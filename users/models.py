from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.crypto import salted_hmac

from core.uploads import SanitizedImageField, UuidUploadTo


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
        """Brokers and administrators (role), including superusers."""
        return self.filter(
            models.Q(role=CustomUser.Role.BROKER)
            | models.Q(role=CustomUser.Role.ADMIN, is_staff=True)
            | models.Q(is_superuser=True)
        )

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('Email обов’язковий')
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user_without_email(self, **extra_fields):
        """An account that signs in through Telegram only (9.94): no address and no password."""
        user = self.model(email=None, **extra_fields)
        user.set_unusable_password()
        user.save(using=self._db)
        return user

    def get_by_natural_key(self, username):
        # `iexact=None` is IS NULL: an empty name must not find an account without an address.
        if not username:
            raise self.model.DoesNotExist
        # D2 (1.17): login does not depend on the email case; uniqueness — UniqueConstraint(Lower('email')).
        return self.get(**{f'{self.model.USERNAME_FIELD}__iexact': username})

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', 'admin')
        return self.create_user(email, password, **extra_fields)


class CustomUser(AbstractUser):
    class Role(models.TextChoices):
        BUYER = 'buyer', 'Покупець'
        DEALER = 'dealer', 'Перекупник'
        BROKER = 'broker', 'Брокер'
        MODERATOR = 'moderator', 'Модератор'
        ADMIN = 'admin', 'Адміністратор'

    objects = CustomUserManager()

    username = None
    # NULL, never '', for an account without an address (9.94).
    email = models.EmailField(unique=True, null=True, blank=True, verbose_name='Email')
    phone = models.CharField(max_length=20, blank=True, verbose_name='Телефон')
    # Written only by users/avatars.py, which cuts the square and removes the replaced files.
    # db_default: the previous release still inserts rows while a deploy migrates the database
    avatar = SanitizedImageField(
        'Фото профілю', upload_to=UuidUploadTo('avatars'), blank=True, editable=False, default='', db_default='')
    avatar_thumbnail = SanitizedImageField(
        'Мініатюра фото профілю', upload_to=UuidUploadTo('avatars/thumbs'), blank=True, editable=False,
        default='', db_default='')
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.BUYER, verbose_name='Роль')
    is_verified_dealer = models.BooleanField(default=False, verbose_name='Перевірений дилер')
    # 9.19: a dealer the owner brought in to fill the catalogue. Set only by the admin action.
    is_partner_dealer = models.BooleanField(default=False, verbose_name='Партнер AUTOforYOU')
    # Self-declared, private; values are AccountType / ImportRegion, validated by the API serializers.
    account_types = models.JSONField('Типи акаунта', default=default_account_types)
    import_regions = models.JSONField('Регіони пригону', default=list, blank=True)
    telegram_id = models.BigIntegerField(null=True, blank=True, unique=True, verbose_name='Telegram ID')
    # 4.10: the phone confirmed by one's own contact in Telegram (E.164, unique). `phone` above — from the
    # profile.
    verified_phone = models.CharField(max_length=16, null=True, blank=True, unique=True,
                                      verbose_name='Підтверджений телефон')
    phone_verified_at = models.DateTimeField(null=True, blank=True, verbose_name='Телефон підтверджено')
    agreed_to_terms_at = models.DateTimeField(null=True, blank=True, verbose_name='Дата згоди з умовами')
    is_banned = models.BooleanField(default=False, verbose_name='Забанений')
    is_email_verified = models.BooleanField(default=False, verbose_name='Email підтверджено')
    # Session version (1.7): the `sv` claim in the JWT. revoke_all_sessions increments it; tokens with the old
    # version (and without the claim, as version 0) are rejected at once — both access and refresh.
    session_version = models.PositiveIntegerField(default=0, verbose_name='Версія сесій')
    # Account deletion (1.8, Q3): the request sets deletion_scheduled_at (start of the cancellation period),
    # on expiry anonymize_user sets deleted_at. deleted_at distinguishes a deleted account
    # from a banned and inactive one: by it the counterparties see «Користувач видалений».
    deletion_scheduled_at = models.DateTimeField(null=True, blank=True, verbose_name='Видалення заплановано')
    # The term in force at the request: the date named to the person does not move with the setting.
    deletion_grace_days = models.PositiveIntegerField(
        null=True, blank=True, editable=False, verbose_name='Строк скасування видалення, днів')
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True, verbose_name='Видалено (знеособлено)')
    # Source of the first touch (2.14): written once at registration, does not change after.
    # Only for admin (the view_attribution right); it is not given to the user or others in the API.
    first_touch_utm = models.JSONField('UTM першого візиту', default=dict, blank=True, editable=False)
    first_touch_referrer = models.CharField('Реферер першого візиту', max_length=500, blank=True, editable=False)
    first_touch_entry_url = models.CharField('Сторінка входу', max_length=500, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = 'Користувач'
        verbose_name_plural = 'Користувачі'
        permissions = [('view_attribution', 'Може бачити джерело візиту (UTM, реферер)')]
        constraints = [
            # D2 (1.17): one account per address regardless of case.
            models.UniqueConstraint(Lower('email'), name='users_customuser_email_lower_uniq'),
        ]

    def __str__(self):
        return self.email or f'Користувач №{self.pk}'

    def set_password(self, raw_password):
        # D1 (1.17): any password change of an existing user (admin form, changepassword,
        # API, shell) revokes sessions on save. Recomputing the hash at login (check_password)
        # does not change the password and does not touch the sessions.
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
        # AbstractUser.clean() turns None into '', and two '' would break the unique constraint.
        self.email = self.email.lower() if self.email else None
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
        # A bare role field grants no rights: admin is confirmed by is_staff (which only the admin sets).
        return self.is_superuser or (self.role == self.Role.ADMIN and self.is_staff)

    @property
    def is_broker(self):
        return self.role == self.Role.BROKER

    @property
    def is_moderator(self):
        return self.role == self.Role.MODERATOR


class OidcIdentity(models.Model):
    """Link of a user to a Keycloak account (SSO-1): `sub` does not change, even if the email changed."""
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
        PARTS = 'parts', 'Запчастини'
        OTHER = 'other', 'Другое'

    owner = models.ForeignKey(
        CustomUser, on_delete=models.CASCADE,
        related_name='trusted_shops', verbose_name='Владелец'
    )
    name = models.CharField(max_length=200, verbose_name='Назва')
    type = models.CharField(max_length=10, choices=ShopType.choices, default=ShopType.SERVICE, verbose_name='Тип')
    contacts = models.TextField(blank=True, verbose_name='Контакти')
    rating = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        verbose_name='Рейтинг (1-5)'
    )
    notes = models.TextField(blank=True, verbose_name='Заметки')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Перевірений партнер'
        verbose_name_plural = 'Перевірені партнери'
        ordering = ['-rating', 'name']

    def __str__(self):
        return f'{self.name} ({self.get_type_display()}) — {self.owner}'


class DealerApplication(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'На розгляді'
        APPROVED = 'approved', 'Схвалено'
        REJECTED = 'rejected', 'Відхилено'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='dealer_applications',
        verbose_name='Користувач',
    )
    company_name = models.CharField(max_length=200, verbose_name='Назва компанії')
    full_name = models.CharField(max_length=200, verbose_name='ПІБ')
    contact_phone = models.CharField(max_length=30, verbose_name='Контактний телефон')
    documents = models.URLField(blank=True, verbose_name='Посилання на документи')
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, verbose_name='Статус'
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='reviewed_applications',
        verbose_name='Розглянув',
    )
    review_notes = models.TextField(blank=True, verbose_name='Причина відмови (її бачить заявник)')
    # Consent to personal data processing. A timestamp is stored, not a boolean flag:
    # one must prove not only the fact but also the moment — the form collects full name,
    # phone and a link to the EDR extract.
    agreed_to_processing_at = models.DateTimeField(
        null=True, blank=True, verbose_name='Дата згоди на обробку даних',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Заявка дилера'
        verbose_name_plural = 'Заявки дилерів'
        ordering = ['-created_at']
        constraints = [
            # D8 (1.17): no more than one application under review per user.
            models.UniqueConstraint(
                fields=['user'], condition=models.Q(status='pending'), name='dealerapp_one_pending_per_user',
            ),
        ]

    def __str__(self):
        return f'{self.user} — {self.company_name} [{self.get_status_display()}]'


class ImmutableError(Exception):
    """Attempt to change or delete a consent journal record."""


class ConsentRecordQuerySet(models.QuerySet):
    """The journal is only appended to. SET_NULL on deletion of the user/request goes through
    the Collector (sql.UpdateQuery), not through QuerySet.update, so it keeps working."""

    def update(self, **kwargs):
        raise ImmutableError('Журнал згод не змінюється.')

    def bulk_update(self, objs, fields, batch_size=None):
        raise ImmutableError('Журнал згод не змінюється.')

    def delete(self):
        raise ImmutableError('Записи журналу згод не видаляються.')


class ConsentRecord(models.Model):
    """
    Consent journal: what, when, which document version, and by what means. Create only.
    IP, user-agent and the checkbox text are not stored (minimum PII). The record survives
    deletion of the account (user -> NULL) as proof of consent; the retention period is set by the lawyer.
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
    """User block with a reason and an author (1.13, C6.4).

    Active — a row with unblocked_at IS NULL (no more than one per user). History is kept.
    user — PROTECT: the block survives an attempt to delete. Anonymization (1.8) does not delete the user
    row, so the block reason is kept.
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
    # The current refresh token and the one it replaced (users/jwt.py). db_default: the old code still
    # running during a deploy inserts rows without these columns.
    refresh_jti = models.CharField(max_length=255, blank=True, default='', db_default='', editable=False)
    previous_refresh_jti = models.CharField(max_length=255, blank=True, default='', db_default='', editable=False)
    last_seen_at = models.DateTimeField('Остання активність', default=timezone.now)

    class Meta:
        verbose_name = 'Сесія'
        verbose_name_plural = 'Сесії'
