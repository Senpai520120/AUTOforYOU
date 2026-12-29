from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from core.uploads import SanitizedImageField, UuidUploadTo

from .personal_data import find_personal_data

HOW_IT_WORKS_CACHE_KEY = 'content:how-it-works'
FAQ_CACHE_KEY = 'content:faq:{place}'
FAQ_PLACES = ('calculator',)
ARTICLE_CACHE_KEY = 'content:article:{slug}'
PRICES_CACHE_KEY = 'content:prices'
CASES_CACHE_KEY = 'content:cases'
BLOG_CACHE_KEY = 'content:blog'
# updated_at in the key: an edited article never hits its old cached copy.
BLOG_POST_CACHE_KEY = 'content:blog:{slug}:{updated_at}'

# Explainer pages carry no rates: those change by law and live only in the calculator.
RATE_MARKERS = ('%', '€', '$')
RATE_MARKER_ERROR = 'Приберіть цифри ставок (%, €, $): ставки показує лише калькулятор.'

# Draft texts from the migration contain the marker «[ПЕРЕВІРИТИ З БРОКЕРОМ: ...]». A record with it must
# not be enabled, so that a draft does not get onto the site.
DRAFT_MARKER = 'ПЕРЕВІРИТИ'
DRAFT_MARKER_ERROR = 'Приберіть позначку «перевірити з брокером» перед публікацією'


def has_draft_marker(*texts: str) -> bool:
    return any(DRAFT_MARKER in (t or '').upper() for t in texts)


class _PublishableText(models.Model):
    """A record that must not be enabled while the draft marker remains in its text."""

    text_fields: tuple[str, ...] = ()

    order = models.PositiveIntegerField('Порядок', default=0, db_index=True)
    is_active = models.BooleanField('Активно', default=False)

    class Meta:
        abstract = True
        ordering = ['order', 'id']

    def clean(self):
        super().clean()
        if self.is_active and has_draft_marker(*(getattr(self, f) for f in self.text_fields)):
            raise ValidationError(DRAFT_MARKER_ERROR)


class ImportStep(_PublishableText):
    """Import stage for the page «Як працює пригон». All fields are text, no numbers from the code."""

    text_fields = ('title', 'description', 'duration')

    title = models.CharField('Заголовок', max_length=200)
    description = models.TextField('Опис', blank=True)
    duration = models.CharField('Термін', max_length=200, blank=True,
                                help_text='Вільний текст, наприклад «2–3 тижні». Порожньо - не показується.')

    class Meta(_PublishableText.Meta):
        verbose_name = 'Етап пригону'
        verbose_name_plural = 'Етапи пригону'

    def __str__(self):
        return self.title


class FaqItem(_PublishableText):
    """Question and answer for /how-it-works and (behind a flag) for the calculator page."""

    text_fields = ('question', 'answer')

    question = models.CharField('Питання', max_length=300)
    answer = models.TextField('Відповідь', help_text='Звичайний текст; HTML не підтримується.')
    show_on_calculator = models.BooleanField('Показувати під калькулятором', default=False)

    class Meta(_PublishableText.Meta):
        verbose_name = 'Питання та відповідь'
        verbose_name_plural = 'Питання та відповіді'

    def __str__(self):
        return self.question


class ArticleSlug(models.TextChoices):
    CUSTOMS = 'customs', 'Розмитнення авто (/customs)'


class Article(models.Model):
    """Indexable explainer page; the owner writes the text."""

    slug = models.CharField('Сторінка', max_length=30, choices=ArticleSlug.choices, unique=True)
    title = models.CharField('Заголовок', max_length=200)
    body = models.TextField('Текст', help_text='Звичайний текст без HTML; абзаци розділяються порожнім рядком.')
    is_published = models.BooleanField('Опубліковано', default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Пояснювальна сторінка'
        verbose_name_plural = 'Пояснювальні сторінки'

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if not self.is_published:
            return
        if has_draft_marker(self.title, self.body):
            raise ValidationError(DRAFT_MARKER_ERROR)
        if any(marker in f'{self.title}{self.body}' for marker in RATE_MARKERS):
            raise ValidationError(RATE_MARKER_ERROR)


class PriceCurrency(models.TextChoices):
    USD = 'USD', 'USD'
    UAH = 'UAH', 'грн'
    EUR = 'EUR', 'EUR'


class ServicePrice(_PublishableText):
    """One row of the open price list (/prices); the page exists only while there is an active row."""

    text_fields = ('service', 'payment_stage', 'refund_condition')

    service = models.CharField('Послуга', max_length=200)
    price = models.DecimalField('Ціна', max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    currency = models.CharField('Валюта', max_length=3, choices=PriceCurrency.choices)
    payment_stage = models.CharField('Коли оплачується', max_length=200)
    refund_condition = models.TextField(
        'Умови повернення', blank=True, help_text='Наприклад, якщо лот не виграно. Порожньо - не показується.')

    class Meta(_PublishableText.Meta):
        verbose_name = 'Рядок прайсу'
        verbose_name_plural = 'Прайс послуг'

    def __str__(self):
        return self.service


CONSENT_REQUIRED_ERROR = 'Без зафіксованої згоди клієнта кейс не публікується'
PERSONAL_DATA_ERROR = 'Приберіть персональні дані з тексту: знайдено %(kind)s'


class ImportCase(_PublishableText):
    """«Plan versus fact» case of a delivered car. Public fields carry no personal data."""

    text_fields = ('title', 'comment')

    title = models.CharField('Авто', max_length=200, help_text='Марка, модель, рік. Без імені, VIN і держномера.')
    comment = models.TextField(
        'Чому відрізняється', blank=True, help_text='Без імені, VIN, держномера, телефону та міста проживання.')
    planned_usd = models.DecimalField('За розрахунком, $', max_digits=12, decimal_places=2,
                                      validators=[MinValueValidator(0)])
    actual_usd = models.DecimalField('Фактично, $', max_digits=12, decimal_places=2,
                                     validators=[MinValueValidator(0)])
    consent_date = models.DateField('Дата згоди клієнта', null=True, blank=True)
    consent_reference = models.CharField(
        'Де зберігається згода', max_length=200, blank=True,
        help_text='Службове поле, на сайті не показується: номер договору чи документа, без ПДн.')

    class Meta(_PublishableText.Meta):
        verbose_name = 'Кейс «план і факт»'
        verbose_name_plural = 'Кейси «план і факт»'
        constraints = [models.CheckConstraint(
            condition=models.Q(is_active=False) | (models.Q(consent_date__isnull=False) & ~models.Q(consent_reference='')),
            name='import_case_published_with_consent', violation_error_message=CONSENT_REQUIRED_ERROR)]

    def __str__(self):
        return self.title

    @property
    def difference_usd(self):
        return self.actual_usd - self.planned_usd

    def clean(self):
        super().clean()
        kind = find_personal_data(self.title, self.comment)
        if kind:
            raise ValidationError(PERSONAL_DATA_ERROR, params={'kind': kind})
        if self.consent_date and self.consent_date > timezone.localdate():
            raise ValidationError({'consent_date': 'Дата згоди не може бути в майбутньому'})


class BlogPost(models.Model):
    """Blog article written by the owner; public once published and its date has come."""

    text_fields = ('title', 'summary', 'body')

    slug = models.SlugField('Адреса (slug)', max_length=100, unique=True, help_text='Частина адреси: /blog/<slug>.')
    title = models.CharField('Заголовок', max_length=200)
    summary = models.CharField(
        'Короткий опис', max_length=300, help_text='Показується в списку статей і в описі для пошуковиків.')
    body = models.TextField('Текст', help_text=(
        'Без HTML. Абзаци розділяються порожнім рядком. «## » і «### » на початку рядка - підзаголовки, '
        '«- » або «1. » - списки, [текст](https://...) або [текст](/calculator) - посилання.'))
    cover = SanitizedImageField('Обкладинка', upload_to=UuidUploadTo('blog'), blank=True)
    published_at = models.DateTimeField(
        'Дата публікації', default=timezone.now, db_index=True,
        help_text='Стаття з майбутньою датою з\'явиться на сайті в цей час (із затримкою до 5 хвилин).')
    is_published = models.BooleanField('Опубліковано', default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Стаття блогу'
        verbose_name_plural = 'Статті блогу'
        ordering = ['-published_at', '-id']

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.is_published and has_draft_marker(*(getattr(self, f) for f in self.text_fields)):
            raise ValidationError(DRAFT_MARKER_ERROR)
