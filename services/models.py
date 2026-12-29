from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Count, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone

from core.uploads import SanitizedImageField, UuidUploadTo, private_media_storage

# A job that fell through without a date, or by the client's word only, waits this long after the acceptance.
REVIEW_AFTER_ACCEPTANCE = timedelta(days=1)
MAX_PHOTOS = 12
MAX_REQUEST_PHOTOS = 5
MAX_WORK_CARDS = 10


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


class ClientOutcome(models.TextChoices):
    """The client's word on how a request ended; empty until the client says it."""
    COMPLETED = 'completed', 'Роботу виконано'
    NO_AGREEMENT = 'no_agreement', 'Не домовились'
    NOT_DONE = 'not_done', 'Роботу не виконано'


class VisitType(models.TextChoices):
    TO_CLIENT = 'to_client', 'Майстер приїде до мене'
    TO_MASTER = 'to_master', 'Приїду сам'
    ANY = 'any', 'Будь-який варіант'


class FeedStatus(models.TextChoices):
    """State of a request published to all masters."""
    OPEN = 'open', 'Відкрита'
    CHOSEN = 'chosen', 'Майстра обрано'
    CLOSED = 'closed', 'Закрита клієнтом'
    EXPIRED = 'expired', 'Строк минув'


class OfferStatus(models.TextChoices):
    ACTIVE = 'active', 'Чекає на рішення'
    CHOSEN = 'chosen', 'Обрано'
    NOT_CHOSEN = 'not_chosen', 'Не обрано'
    WITHDRAWN = 'withdrawn', 'Відкликано'


class OfferPriceType(models.TextChoices):
    FROM = 'from', 'Від'
    EXACT = 'exact', 'Точна ціна'


LIFETIME_DAYS = (1, 2, 3)


class BookingStatus(models.TextChoices):
    PROPOSED = 'proposed', 'Чекає на підтвердження'
    CONFIRMED = 'confirmed', 'Підтверджено'
    DECLINED = 'declined', 'Відхилено майстром'
    CANCELLED = 'cancelled', 'Скасовано клієнтом'
    EXPIRED = 'expired', 'Без відповіді майстра'


# Statuses that occupy the slot.
# A request to the chosen master that is alive or done: only then the client and the master stay connected.
ALIVE_CHOSEN_STATUSES = (RequestStatus.NEW, RequestStatus.ACCEPTED, RequestStatus.DONE)
LIVE_BOOKING_STATUSES = (BookingStatus.PROPOSED, BookingStatus.CONFIRMED)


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

    # Denormalised from jobs confirmed by clients (workflow.recalculate_jobs_done).
    jobs_done_count = models.PositiveIntegerField('Виконано робіт', default=0, db_default=0)
    last_job_done_at = models.DateTimeField('Остання виконана робота', null=True, blank=True)
    notify_open_requests = models.BooleanField('Сповіщати про нові заявки в стрічці', default=True, db_default=True)
    # The counter of fresh requests counts from here.
    feed_seen_at = models.DateTimeField('Стрічку відкривали', null=True, blank=True)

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


class WorkCard(models.Model):
    """One job of a master shown as «до/після»; moderated together with the profile."""
    profile = models.ForeignKey(ProProfile, on_delete=models.CASCADE, related_name='works')
    before = SanitizedImageField('Фото «до»', upload_to=UuidUploadTo('services/works'))
    before_thumbnail = SanitizedImageField('Мініатюра «до»', upload_to=UuidUploadTo('services/works/thumbs'))
    after = SanitizedImageField('Фото «після»', upload_to=UuidUploadTo('services/works'))
    after_thumbnail = SanitizedImageField('Мініатюра «після»', upload_to=UuidUploadTo('services/works/thumbs'))
    text = models.CharField('Опис роботи', max_length=500)
    price_uah = models.DecimalField('Ціна, грн', max_digits=10, decimal_places=2, null=True, blank=True)
    position = models.PositiveSmallIntegerField('Порядок', default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Робота «до/після»'
        verbose_name_plural = 'Роботи «до/після»'
        ordering = ['position', 'pk']
        constraints = [
            models.CheckConstraint(
                condition=Q(price_uah__isnull=True) | Q(price_uah__gt=0), name='work_card_price_positive',
            ),
        ]

    def __str__(self):
        return f'Робота #{self.pk}'

    def files(self) -> list:
        return [self.before, self.before_thumbnail, self.after, self.after_thumbnail]


class BookingSlot(models.Model):
    """Time a master has marked as free. Slots of one master do not overlap (booking.create_slot)."""
    master = models.ForeignKey(ProProfile, on_delete=models.CASCADE, related_name='slots', verbose_name='Майстер')
    starts_at = models.DateTimeField('Початок')
    ends_at = models.DateTimeField('Кінець')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Вільний час майстра'
        verbose_name_plural = 'Вільний час майстрів'
        ordering = ['starts_at', 'pk']
        constraints = [
            models.UniqueConstraint(fields=['master', 'starts_at'], name='uniq_slot_start_per_master'),
            models.CheckConstraint(condition=Q(ends_at__gt=models.F('starts_at')), name='slot_ends_after_start'),
        ]
        indexes = [models.Index(fields=['ends_at'], name='slot_ends_idx')]

    def __str__(self):
        return f'Слот #{self.pk}'


class Booking(models.Model):
    """A client's proposal to come at the time of a slot; the master decides."""
    slot = models.ForeignKey(BookingSlot, on_delete=models.CASCADE, related_name='bookings', verbose_name='Час')
    client = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='service_bookings', verbose_name='Клієнт',
    )
    status = models.CharField('Статус', max_length=10, choices=BookingStatus.choices, default=BookingStatus.PROPOSED)
    created_at = models.DateTimeField('Створено', auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Запис до майстра'
        verbose_name_plural = 'Записи до майстрів'
        ordering = ['-created_at', '-pk']
        constraints = [
            # No double booking, whatever the code above does.
            models.UniqueConstraint(
                fields=['slot'], condition=Q(status__in=['proposed', 'confirmed']), name='uniq_live_booking_per_slot',
            ),
        ]

    def __str__(self):
        return f'Запис #{self.pk}'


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
    # Kept whatever happens later: the client's right to a review rests on it.
    accepted_at = models.DateTimeField('Прийнята майстром', null=True, blank=True, editable=False)
    client_outcome = models.CharField(
        'Підсумок за словами клієнта', max_length=12, choices=ClientOutcome.choices, blank=True,
        default='', db_default='',
    )
    client_outcome_at = models.DateTimeField('Підсумок вказано', null=True, blank=True)
    # Decided at confirmation and kept: the public counter must not change when the client later leaves.
    job_counted = models.BooleanField('Зараховано в лічильник', default=False, db_default=False, editable=False)
    job_voided_at = models.DateTimeField('Підтвердження скасовано', null=True, blank=True, editable=False)
    # HMAC of the client's verified phone, only while it can stop a second count (workflow.JOB_COUNT_PERIOD).
    client_phone_hmac = models.CharField(max_length=64, blank=True, default='', db_default='', editable=False)
    # Made by a choice in the feed, so its copied text follows the retention of the feed.
    from_feed = models.BooleanField('Зі стрічки', default=False, db_default=False, editable=False)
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

    @property
    def can_be_reviewed(self) -> bool:
        """A finished job, or an accepted one that fell through after its day had come.

        A master must not escape a bad review by declining what he had accepted. The client's word alone that
        the work was not done counts only some time after the acceptance, whatever date was asked for.
        """
        if self.status == RequestStatus.DONE:
            return True
        fell_through = self.status == RequestStatus.DECLINED or self.client_outcome == ClientOutcome.NOT_DONE
        if not fell_through or self.accepted_at is None:
            return False
        if self.desired_date is not None and self.desired_date > timezone.localdate():
            return False
        if self.status == RequestStatus.DECLINED and self.desired_date is not None:
            return True
        # Else a rival could ask, be accepted and leave a bad review in a minute.
        return self.accepted_at <= timezone.now() - REVIEW_AFTER_ACCEPTANCE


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


class OpenRequest(models.Model):
    """A request published to all masters of a speciality. It never holds the client's phone."""
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='open_requests', verbose_name='Клієнт',
    )
    category = models.ForeignKey(
        ServiceCategory, on_delete=models.PROTECT, related_name='+', verbose_name='Спеціальність',
    )
    city = models.ForeignKey('local_listings.City', on_delete=models.PROTECT, related_name='+', verbose_name='Місто')
    car_make = models.CharField('Марка', max_length=50, blank=True)
    car_model = models.CharField('Модель', max_length=50, blank=True)
    car_year = models.PositiveSmallIntegerField(
        'Рік', null=True, blank=True, validators=[MinValueValidator(1900), MaxValueValidator(2100)],
    )
    description = models.TextField('Опис', max_length=2000, blank=True)
    visit = models.CharField('Як зустрітися', max_length=10, choices=VisitType.choices, default=VisitType.ANY)
    budget_uah = models.DecimalField(
        'Орієнтовний бюджет, грн', max_digits=10, decimal_places=2, null=True, blank=True,
    )
    lifetime_days = models.PositiveSmallIntegerField('Строк, днів', default=LIFETIME_DAYS[-1])
    status = models.CharField('Статус', max_length=8, choices=FeedStatus.choices, default=FeedStatus.OPEN)
    expires_at = models.DateTimeField('Діє до')
    extended_at = models.DateTimeField('Продовжено', null=True, blank=True)
    closed_at = models.DateTimeField('Закрито', null=True, blank=True)
    # The request that the client's choice turned into.
    service_request = models.ForeignKey(
        ServiceRequest, null=True, blank=True, on_delete=models.SET_NULL, related_name='open_requests',
        verbose_name='Заявка майстру',
    )
    hidden_at = models.DateTimeField('Приховано', null=True, blank=True)
    hidden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
        verbose_name='Хто приховав',
    )
    hidden_reason = models.CharField('Причина приховування', max_length=500, blank=True)
    # One-time marks of the background tasks: each notice is sent at most once.
    masters_notified_at = models.DateTimeField(null=True, blank=True, editable=False)
    warned_at = models.DateTimeField(null=True, blank=True, editable=False)
    no_offers_notified_at = models.DateTimeField(null=True, blank=True, editable=False)
    # The last time the client was told of new offers; NULL until the first one.
    offers_notified_at = models.DateTimeField(null=True, blank=True, editable=False)
    text_erased_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField('Створено', auto_now_add=True)

    class Meta:
        verbose_name = 'Заявка в стрічці'
        verbose_name_plural = 'Заявки в стрічці'
        ordering = ['-created_at', '-pk']
        constraints = [
            models.CheckConstraint(
                condition=Q(lifetime_days__gte=LIFETIME_DAYS[0], lifetime_days__lte=LIFETIME_DAYS[-1]),
                name='open_request_lifetime_1_3',
            ),
            models.CheckConstraint(
                condition=Q(budget_uah__isnull=True) | Q(budget_uah__gt=0), name='open_request_budget_positive',
            ),
        ]
        indexes = [
            models.Index(fields=['status', 'city', 'category', '-created_at'], name='openreq_feed_idx'),
            models.Index(fields=['status', 'expires_at'], name='openreq_expiry_idx'),
            models.Index(fields=['author', 'status'], name='openreq_author_idx'),
        ]

    def __str__(self):
        return f'Заявка в стрічці #{self.pk}'


class OpenRequestPhoto(models.Model):
    """The client's photo of the problem. Private: a plate, a yard or a document may be in the frame."""
    request = models.ForeignKey(OpenRequest, on_delete=models.CASCADE, related_name='photos', verbose_name='Заявка')
    image = SanitizedImageField(
        'Фото', upload_to=UuidUploadTo('request_photos'), storage=private_media_storage,
    )
    thumbnail = SanitizedImageField(
        'Мініатюра', upload_to=UuidUploadTo('request_photos/thumbs'), storage=private_media_storage,
    )
    created_at = models.DateTimeField('Додано', auto_now_add=True)

    class Meta:
        verbose_name = 'Фото заявки в стрічці'
        verbose_name_plural = 'Фото заявок у стрічці'
        ordering = ['pk']

    def __str__(self):
        return f'Фото заявки #{self.pk}'


class RequestOffer(models.Model):
    """A master's answer to an open request. Only the client of the request and the master see the price."""
    request = models.ForeignKey(OpenRequest, on_delete=models.CASCADE, related_name='offers', verbose_name='Заявка')
    master = models.ForeignKey(ProProfile, on_delete=models.CASCADE, related_name='offers_made', verbose_name='Майстер')
    price_uah = models.DecimalField('Ціна, грн', max_digits=10, decimal_places=2)
    price_type = models.CharField('Тип ціни', max_length=5, choices=OfferPriceType.choices)
    text = models.TextField('Коментар', max_length=1000, blank=True)
    status = models.CharField('Статус', max_length=10, choices=OfferStatus.choices, default=OfferStatus.ACTIVE)
    created_at = models.DateTimeField('Створено', auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Відгук на заявку'
        verbose_name_plural = 'Відгуки на заявки'
        ordering = ['created_at', 'pk']
        constraints = [
            # A withdrawn offer frees the place: the master may answer again.
            models.UniqueConstraint(
                fields=['request', 'master'], condition=~Q(status='withdrawn'), name='uniq_live_offer_per_master',
            ),
            models.UniqueConstraint(
                fields=['request'], condition=Q(status='chosen'), name='uniq_chosen_offer',
            ),
            models.CheckConstraint(condition=Q(price_uah__gt=0), name='offer_price_positive'),
        ]
        indexes = [models.Index(fields=['request', 'status'], name='offer_request_status_idx')]

    def __str__(self):
        return f'Відгук на заявку #{self.pk}'
