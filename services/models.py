from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Count, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone

from core.uploads import SanitizedImageField, UuidUploadTo

MAX_PHOTOS = 12


class ProKind(models.TextChoices):
    PRIVATE = 'private', 'Приватний майстер'
    FOP = 'fop', 'ФОП'
    STO = 'sto', 'СТО'


class ProStatus(models.TextChoices):
    DRAFT = 'draft', 'Чернетка'
    MODERATION = 'moderation', 'На модерації'
    PUBLISHED = 'published', 'Опубліковано'
    REJECTED = 'rejected', 'Відхилено'
    BLOCKED = 'blocked', 'Заблоковано'


class PriceCurrency(models.TextChoices):
    UAH = 'UAH', 'грн'
    USD = 'USD', 'USD'
    EUR = 'EUR', 'EUR'


class RequestStatus(models.TextChoices):
    NEW = 'new', 'Нова'
    ACCEPTED = 'accepted', 'Прийнята'
    DONE = 'done', 'Виконана'
    DECLINED = 'declined', 'Відхилена майстром'
    CANCELLED = 'cancelled', 'Скасована клієнтом'


OPEN_REQUEST_STATUSES = (RequestStatus.NEW, RequestStatus.ACCEPTED)


class ServiceCategory(models.Model):
    name = models.CharField('Назва', max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    icon = models.CharField('Іконка', max_length=40, blank=True, help_text='Імʼя іконки lucide, напр. paintbrush.')
    order = models.PositiveSmallIntegerField('Порядок', default=0)
    is_active = models.BooleanField('Активна', default=True)

    class Meta:
        verbose_name = 'Спеціальність'
        verbose_name_plural = 'Спеціальності'
        ordering = ['order', 'name']

    def __str__(self):
        return self.name


# An account that may be seen and counted: not blocked, not deleted, not waiting for deletion.
_LIVE_ACCOUNT = Q(user__is_active=True, user__deleted_at__isnull=True, user__deletion_scheduled_at__isnull=True)


class ProProfileQuerySet(models.QuerySet):
    def public(self):
        """Published profiles of live accounts: the only ones anybody but the owner and staff may see."""
        return self.filter(_LIVE_ACCOUNT, status=ProStatus.PUBLISHED)

    def with_saves_count(self):
        """`saves_count`: live accounts that saved the master. A subquery, so that other joins do not multiply it."""
        saves = (
            SavedMaster.objects.filter(_LIVE_ACCOUNT, profile=OuterRef('pk'))
            .order_by().values('profile').annotate(total=Count('pk')).values('total')
        )
        return self.annotate(saves_count=Coalesce(Subquery(saves), 0))


class ProProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='pro_profile', verbose_name='Користувач',
    )
    # Every field may stay empty in a draft: the form is filled step by step (see workflow.missing_fields).
    display_name = models.CharField('Імʼя або назва', max_length=100, blank=True)
    kind = models.CharField('Тип', max_length=10, choices=ProKind.choices, blank=True)
    phone = models.CharField('Телефон', max_length=16, blank=True)
    region = models.ForeignKey(
        'local_listings.Region', null=True, blank=True, on_delete=models.PROTECT, related_name='+',
        verbose_name='Область',
    )
    city = models.ForeignKey(
        'local_listings.City', null=True, blank=True, on_delete=models.PROTECT, related_name='+',
        verbose_name='Місто',
    )
    address = models.CharField('Адреса', max_length=200, blank=True)
    description = models.TextField('Про себе', max_length=3000, blank=True)
    schedule = models.CharField('Графік', max_length=200, blank=True)
    works_on_site = models.BooleanField('Виїжджає до клієнта', default=False)
    categories = models.ManyToManyField(ServiceCategory, through='ProService', related_name='profiles')

    status = models.CharField('Статус', max_length=12, choices=ProStatus.choices, default=ProStatus.DRAFT)
    moderation_comment = models.CharField('Причина відмови', max_length=500, blank=True)
    submitted_at = models.DateTimeField('Подано на модерацію', null=True, blank=True)
    # Grows with every edit by the master, so a moderator cannot approve a text he has not seen.
    content_revision = models.PositiveIntegerField('Версія вмісту', default=1)

    is_verified = models.BooleanField('Перевірений', default=False)
    verified_at = models.DateTimeField('Перевірено', null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
        verbose_name='Хто перевірив',
    )

    # Denormalised from published reviews (workflow.recalculate_rating).
    rating_avg = models.DecimalField('Рейтинг', max_digits=3, decimal_places=2, null=True, blank=True)
    rating_count = models.PositiveIntegerField('Відгуків', default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ProProfileQuerySet.as_manager()

    class Meta:
        verbose_name = 'Профіль майстра'
        verbose_name_plural = 'Профілі майстрів'
        ordering = ['-created_at']
        permissions = [('moderate_proprofile', 'Може модерувати профілі майстрів')]
        indexes = [models.Index(fields=['status', 'city'], name='pro_status_city_idx')]

    def __str__(self):
        return self.display_name or f'Профіль #{self.pk}'


class SavedMaster(models.Model):
    """A master the user keeps in «Мої майстри». Others see only how many users did it."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='saved_masters', verbose_name='Користувач',
    )
    profile = models.ForeignKey(ProProfile, on_delete=models.CASCADE, related_name='saves', verbose_name='Майстер')
    created_at = models.DateTimeField('Збережено', auto_now_add=True)

    class Meta:
        verbose_name = 'Збережений майстер'
        verbose_name_plural = 'Збережені майстри'
        ordering = ['-created_at', '-pk']
        constraints = [models.UniqueConstraint(fields=['user', 'profile'], name='uniq_saved_master')]

    def __str__(self):
        return f'#{self.user_id} → майстер #{self.profile_id}'


class ProService(models.Model):
    profile = models.ForeignKey(ProProfile, on_delete=models.CASCADE, related_name='services')
    category = models.ForeignKey(
        ServiceCategory, on_delete=models.PROTECT, related_name='offers', verbose_name='Спеціальність',
    )
    price_from = models.DecimalField(
        'Ціна від', max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)],
    )
    currency = models.CharField('Валюта', max_length=3, choices=PriceCurrency.choices, default=PriceCurrency.UAH)

    class Meta:
        verbose_name = 'Послуга майстра'
        verbose_name_plural = 'Послуги майстрів'
        ordering = ['category__order', 'category__name']
        constraints = [models.UniqueConstraint(fields=['profile', 'category'], name='uniq_pro_service')]

    def __str__(self):
        return f'{self.profile_id}: {self.category_id}'


class ProPhoto(models.Model):
    profile = models.ForeignKey(ProProfile, on_delete=models.CASCADE, related_name='photos')
    image = SanitizedImageField('Фото', upload_to=UuidUploadTo('services'))
    thumbnail = SanitizedImageField('Мініатюра', upload_to=UuidUploadTo('services/thumbs'))
    caption = models.CharField('Опис роботи', max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Фото роботи'
        verbose_name_plural = 'Фото робіт'
        ordering = ['created_at', 'pk']

    def __str__(self):
        return f'Фото #{self.pk}'


class ProContactView(models.Model):
    """One reveal of a master's phone. The number itself is not stored; rows live CONTACT_VIEW_RETENTION_DAYS."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='pro_contact_views', verbose_name='Користувач',
    )
    profile = models.ForeignKey(
        ProProfile, on_delete=models.CASCADE, related_name='contact_views', verbose_name='Майстер',
    )
    created_at = models.DateTimeField('Коли', default=timezone.now, db_index=True)

    class Meta:
        verbose_name = 'Перегляд телефону майстра'
        verbose_name_plural = 'Перегляди телефонів майстрів'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', 'created_at'], name='pcv_user_created_idx')]

    def __str__(self):
        return f'#{self.user_id} → майстер #{self.profile_id}'


class ServiceRequest(models.Model):
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='service_requests', verbose_name='Клієнт',
    )
    master = models.ForeignKey(
        ProProfile, on_delete=models.PROTECT, related_name='requests', verbose_name='Майстер',
    )
    category = models.ForeignKey(
        ServiceCategory, on_delete=models.PROTECT, related_name='+', verbose_name='Спеціальність',
    )
    car_make = models.CharField('Марка', max_length=50, blank=True)
    car_model = models.CharField('Модель', max_length=50, blank=True)
    car_year = models.PositiveSmallIntegerField(
        'Рік', null=True, blank=True, validators=[MinValueValidator(1900), MaxValueValidator(2100)],
    )
    description = models.TextField('Опис', max_length=2000, blank=True)
    desired_date = models.DateField('Бажана дата', null=True, blank=True)
    # Shown to the master of this request only, so that he can call back.
    contact_phone = models.CharField('Телефон клієнта', max_length=16, blank=True)
    consent_at = models.DateTimeField('Згода на передачу телефону майстру')
    status = models.CharField('Статус', max_length=10, choices=RequestStatus.choices, default=RequestStatus.NEW)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Заявка майстру'
        verbose_name_plural = 'Заявки майстрам'
        ordering = ['-created_at', '-pk']
        constraints = [
            models.UniqueConstraint(
                fields=['author', 'master', 'category'], condition=Q(status__in=['new', 'accepted']),
                name='uniq_open_service_request',
            ),
        ]

    def __str__(self):
        return f'Заявка #{self.pk}'


_SCORE = [MinValueValidator(1), MaxValueValidator(5)]


class ProReview(models.Model):
    """One review per finished request; the author is the author of the request."""
    request = models.OneToOneField(
        ServiceRequest, on_delete=models.CASCADE, related_name='review', verbose_name='Заявка',
    )
    quality = models.PositiveSmallIntegerField('Якість', validators=_SCORE)
    politeness = models.PositiveSmallIntegerField('Ввічливість', validators=_SCORE)
    punctuality = models.PositiveSmallIntegerField('Пунктуальність', validators=_SCORE)
    text = models.TextField('Текст', max_length=2000, blank=True)
    reply = models.TextField('Відповідь майстра', max_length=1000, blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)
    is_published = models.BooleanField('Опубліковано', default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Відгук про майстра'
        verbose_name_plural = 'Відгуки про майстрів'
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return f'Відгук #{self.pk}'

    @property
    def score(self) -> Decimal:
        total = self.quality + self.politeness + self.punctuality
        return (Decimal(total) / 3).quantize(Decimal('0.01'))
