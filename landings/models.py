from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models

from content.models import (
    DRAFT_MARKER_ERROR,
    RATE_MARKER_ERROR,
    RATE_MARKERS,
    _PublishableText,
    has_draft_marker,
)
from pricing.models import AuctionFeeTier

SLUG_VALIDATOR = RegexValidator(
    r'^[a-z0-9]+(?:-[a-z0-9]+)*$', 'Лише малі латинські літери, цифри та дефіс.')
NO_CALCULATION_ERROR = (
    'Не можна опублікувати без розрахунку: заповніть вхідні дані та переконайтеся, що діють усі ставки.')

THIN_TEXT_ERROR = ('Текст замалий: {length} із {minimum} символів (вступ, опис, що входить у ціну). '
                   'Допишіть унікальний текст про модель.')


class LandingFuel(models.TextChoices):
    PETROL = 'petrol', 'Бензин'
    DIESEL = 'diesel', 'Дизель'
    ELECTRIC = 'electric', 'Електро'
    HYBRID = 'hybrid', 'Гібрид'
    PHEV = 'phev', 'Гібрид (PHEV)'


class HybridEngine(models.TextChoices):
    PETROL = 'petrol', 'Бензиновий'
    DIESEL = 'diesel', 'Дизельний'


class SelectionKind(models.TextChoices):
    BUDGET = 'budget', 'За бюджетом'
    ELECTRIC = 'electric', 'Електромобілі'


TOO_FEW_MODELS_ERROR = ('Замало моделей для сторінки: {count} із {minimum}. Опублікуйте більше сторінок моделей '
                        'з розрахунком.')


class ModelLandingPage(models.Model):
    """SEO page «Пригон [модель] з США». Input data and texts are kept by the owner in the admin."""

    slug = models.CharField('Slug', max_length=100, unique=True, validators=[SLUG_VALIDATOR],
                            help_text='Латиницею, адреса: /prigon/<slug>. Після публікації не змінюйте.')
    make = models.CharField('Марка', max_length=60)
    model = models.CharField('Модель', max_length=80)
    year_from = models.PositiveSmallIntegerField('Роки випуску: від', null=True, blank=True,
                                                 validators=[MinValueValidator(1900), MaxValueValidator(2100)])
    year_to = models.PositiveSmallIntegerField('Роки випуску: до', null=True, blank=True,
                                               validators=[MinValueValidator(1900), MaxValueValidator(2100)])

    # Typical calculation inputs (the same fields and reference data as the calculator).
    calc_year = models.PositiveSmallIntegerField(
        'Рік авто для розрахунку', null=True, blank=True,
        validators=[MinValueValidator(1900), MaxValueValidator(2100)],
        help_text='Від нього залежить акциз (вік авто). Має лежати між «від» і «до».')
    auction_price_usd = models.DecimalField(
        'Типова ціна на аукціоні, USD', max_digits=10, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(0)], help_text='Вносить власник; без неї сторінку не опублікувати.')
    fuel_type = models.CharField('Паливо', max_length=10, choices=LandingFuel.choices, blank=True)
    hybrid_engine = models.CharField(
        'Двигун гібрида', max_length=10, choices=HybridEngine.choices, default=HybridEngine.PETROL,
        help_text='Лише для гібридів: дизельний має іншу ставку акцизу.')
    engine_cc = models.PositiveIntegerField('Об’єм двигуна, см³', null=True, blank=True,
                                            validators=[MaxValueValidator(10000)])
    battery_capacity_kwh = models.DecimalField(
        'Ємність батареї, кВт·год', max_digits=5, decimal_places=1, null=True, blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(300)], help_text='Лише для електро.')
    generation = models.CharField('Покоління / кузов', max_length=100, blank=True,
                                  help_text='Вільний текст, наприклад «XV70». Порожньо - не показується.')
    auction = models.CharField('Аукціон', max_length=10, choices=AuctionFeeTier.Auction.choices,
                               default=AuctionFeeTier.Auction.COPART)
    auction_location = models.CharField('Локація майданчика', max_length=100, blank=True)
    us_port = models.CharField('Порт США', max_length=50, blank=True)
    eu_port = models.CharField('Порт ЄС', max_length=20, blank=True)

    # Texts.
    h1 = models.CharField('Заголовок H1', max_length=200, blank=True,
                          help_text='Порожньо - «Пригон <марка модель> з США - ціна під ключ».')
    intro = models.TextField('Вступ', blank=True)
    description = models.TextField('Опис', blank=True)
    included_text = models.TextField('Що входить у ціну', blank=True)
    typical_term_text = models.CharField(
        'Орієнтовний термін', max_length=200, blank=True,
        help_text='Вільний текст, який вносить власник; не обчислюється.')
    meta_title = models.CharField('Meta title', max_length=120, blank=True)
    meta_description = models.CharField('Meta description', max_length=300, blank=True)

    is_published = models.BooleanField('Опубліковано', default=False)
    is_home_example = models.BooleanField(
        'Приклад на головній', default=False,
        help_text='Лише одна сторінка: її розрахунок головна показує як приклад.')
    sort_order = models.PositiveIntegerField('Порядок', default=0, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'make', 'model', 'id']
        verbose_name = 'Сторінка моделі'
        verbose_name_plural = 'Сторінки моделей'
        constraints = [models.UniqueConstraint(
            fields=['is_home_example'], condition=models.Q(is_home_example=True),
            name='landing_single_home_example',
            violation_error_message='Приклад на головній уже вибрано: спершу зніміть позначку з іншої сторінки.')]

    TEXT_FIELDS = ('h1', 'intro', 'description', 'included_text', 'typical_term_text',
                   'meta_title', 'meta_description')

    def __str__(self):
        return f'{self.make} {self.model}'.strip()

    @property
    def title(self) -> str:
        return f'{self.make} {self.model}'.strip()

    def has_draft_marker(self) -> bool:
        return has_draft_marker(*(getattr(self, f) for f in self.TEXT_FIELDS))

    def _was_published(self) -> bool:
        return bool(self.pk) and ModelLandingPage.objects.filter(pk=self.pk, is_published=True).exists()

    def publication_error(self, *, check_text: bool = True) -> str | None:
        """
    The only place for the publication conditions: the mark, the calculation, the text threshold (checked
    only on transition).
"""
        from .services import can_publish, text_length_error
        if self.has_draft_marker():
            return DRAFT_MARKER_ERROR
        if not can_publish(self):
            return NO_CALCULATION_ERROR
        return text_length_error(self) if check_text else None

    def clean(self):
        super().clean()
        errors = {}
        if self.year_from and self.year_to and self.year_from > self.year_to:
            errors['year_to'] = 'Рік «до» не може бути меншим за «від».'
        if self.calc_year:
            if (self.year_from and self.calc_year < self.year_from) or (self.year_to and self.calc_year > self.year_to):
                errors['calc_year'] = 'Рік для розрахунку поза діапазоном років випуску.'
        if self.is_published:
            error = self.publication_error(check_text=not self._was_published())
            if error:
                errors['is_published'] = error
        if errors:
            raise ValidationError(errors)


class LandingSettings(models.Model):
    """Singleton (pk=1): the recommended limit of published pages. Raise it to 50 — a field edit."""

    max_published = models.PositiveSmallIntegerField(
        'Рекомендована максимальна кількість опублікованих сторінок', default=30,
        validators=[MinValueValidator(1)],
        help_text='Перевищення не блокує публікацію, лише показує попередження в адмінці.')
    min_text_chars = models.PositiveSmallIntegerField(
        'Мінімальна довжина унікального тексту', default=600, validators=[MinValueValidator(100)],
        help_text='Сума символів «Вступ» + «Опис» + «Що входить у ціну». Перевіряється лише при публікації; '
                  'уже опубліковані сторінки не знімаються.')

    hub_intro = models.TextField(
        'Вступний текст на /prigon', blank=True, help_text='Порожньо - не показується.')
    min_selection_models = models.PositiveSmallIntegerField(
        'Мінімум моделей на сторінці підбірки', default=3, validators=[MinValueValidator(2)],
        help_text='Підбірка з меншою кількістю моделей не показується на сайті й не потрапляє в sitemap.')

    class Meta:
        verbose_name = 'Налаштування сторінок моделей'
        verbose_name_plural = 'Налаштування сторінок моделей'

    def __str__(self):
        return 'Налаштування сторінок моделей'

    def clean(self):
        super().clean()
        if has_draft_marker(self.hub_intro):
            raise ValidationError({'hub_intro': DRAFT_MARKER_ERROR})

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        return cls.objects.get_or_create(pk=1)[0]


class LandingFaqItem(_PublishableText):
    """
    Question and answer about a specific model. Shown on the page only if it is active and has no draft
    mark.
"""

    text_fields = ('question', 'answer')

    page = models.ForeignKey(ModelLandingPage, on_delete=models.CASCADE, related_name='faq_items',
                             verbose_name='Сторінка моделі')
    question = models.CharField('Питання', max_length=300)
    answer = models.TextField('Відповідь', help_text='Звичайний текст; HTML не підтримується.')

    class Meta(_PublishableText.Meta):
        verbose_name = 'Питання про модель'
        verbose_name_plural = 'Питання про модель'

    def __str__(self):
        return self.question


class LandingSelection(models.Model):
    """Budget or electric page built from published model pages; the owner sets the step and writes the text."""

    kind = models.CharField('Тип', max_length=10, choices=SelectionKind.choices)
    slug = models.CharField('Slug', max_length=100, unique=True, validators=[SLUG_VALIDATOR],
                            help_text='Латиницею, адреса: /prigon/selection/<slug>.')
    title = models.CharField('Заголовок', max_length=200)
    intro = models.TextField('Вступ')
    max_total_usd = models.DecimalField(
        'Бюджет «під ключ» до, $', max_digits=12, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(1)], help_text='Лише для типу «За бюджетом».')
    is_published = models.BooleanField('Опубліковано', default=False)
    sort_order = models.PositiveIntegerField('Порядок', default=0, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'max_total_usd', 'id']
        verbose_name = 'Підбірка моделей'
        verbose_name_plural = 'Підбірки моделей'

    def __str__(self):
        return self.title

    def has_draft_marker(self) -> bool:
        return has_draft_marker(self.title, self.intro)

    def clean(self):
        super().clean()
        is_budget = self.kind == SelectionKind.BUDGET
        if is_budget and self.max_total_usd is None:
            raise ValidationError({'max_total_usd': 'Вкажіть бюджет.'})
        if not is_budget and self.max_total_usd is not None:
            raise ValidationError({'max_total_usd': 'Бюджет заповнюється лише для типу «За бюджетом».'})
        if not self.is_published:
            return
        if self.has_draft_marker():
            raise ValidationError({'is_published': DRAFT_MARKER_ERROR})
        from .services import too_few_models_error
        error = too_few_models_error(self)
        if error:
            raise ValidationError({'is_published': error})


MIN_BENEFITS, MAX_BENEFITS = 3, 6
BENEFITS_COUNT_ERROR = 'Для публікації потрібно від {minimum} до {maximum} переваг, зараз {count}.'
UNPUBLISHED_MODEL_PAGE_ERROR = 'Оберіть опубліковану сторінку моделі.'


class AdLandingPage(models.Model):
    """Short page /l/<slug> for one ad campaign with a single action: the lead form. Noindex."""

    slug = models.CharField('Slug', max_length=100, unique=True, validators=[SLUG_VALIDATOR],
                            help_text='Латиницею, адреса: /l/<slug>. Після запуску реклами не змінюйте.')
    title = models.CharField('Заголовок', max_length=120)
    subtitle = models.CharField('Підзаголовок', max_length=300, blank=True)
    benefits = models.TextField('Переваги', blank=True,
                                help_text='Кожна перевага з нового рядка, від 3 до 6.')
    model_page = models.ForeignKey(
        ModelLandingPage, on_delete=models.SET_NULL, null=True, blank=True, related_name='ad_pages',
        verbose_name='Сторінка моделі',
        help_text='Необов’язково: з її розрахунку показується орієнтовна ціна. Без зв’язку ціни немає.')
    is_published = models.BooleanField('Опубліковано', default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']
        verbose_name = 'Рекламна сторінка'
        verbose_name_plural = 'Рекламні сторінки'

    def __str__(self):
        return self.title

    @property
    def benefit_list(self) -> list[str]:
        return [line.strip() for line in self.benefits.splitlines() if line.strip()]

    def has_draft_marker(self) -> bool:
        return has_draft_marker(self.title, self.subtitle, self.benefits)

    def _publication_error(self) -> str | None:
        count = len(self.benefit_list)
        if not MIN_BENEFITS <= count <= MAX_BENEFITS:
            return BENEFITS_COUNT_ERROR.format(minimum=MIN_BENEFITS, maximum=MAX_BENEFITS, count=count)
        if self.has_draft_marker():
            return DRAFT_MARKER_ERROR
        # A price comes only from the linked calculation, never from the owner's text.
        if any(marker in f'{self.title}{self.subtitle}{self.benefits}' for marker in RATE_MARKERS):
            return RATE_MARKER_ERROR
        return None

    def clean(self):
        super().clean()
        errors = {}
        if self.model_page_id and not self.model_page.is_published:
            errors['model_page'] = UNPUBLISHED_MODEL_PAGE_ERROR
        if self.is_published and (error := self._publication_error()):
            errors['is_published'] = error
        if errors:
            raise ValidationError(errors)
