from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

PUBLIC_CACHE_KEY = 'site_settings:public'


class OwnerLegalForm(models.TextChoices):
    FOP = 'fop', 'ФОП'
    TOV = 'tov', 'ТОВ'
    OTHER = 'other', 'Інше'


owner_code_validator = RegexValidator(
    r'^(\d{8}|\d{10})$',
    'ЄДРПОУ — 8 цифр, РНОКПП — 10 цифр.',
)

# A page of this site or an https address; «//host» would be another site.
announcement_url_validator = RegexValidator(
    r'^(/(?![/\\])|https://)\S*$',
    'Сторінка сайту (наприклад /calculator) або адреса https://…',
)

# A viber:// deep link or an https link to Viber's own hosts; anything else would open somewhere unexpected.
viber_url_validator = RegexValidator(
    r'^(viber://|https://(invite\.viber\.com|chats\.viber\.com|vb\.me)/)\S+$',
    'Посилання Viber: viber://… або https://invite.viber.com/…, https://chats.viber.com/…, https://vb.me/…',
)


class SiteSettings(models.Model):
    """Singleton (pk=1): реквізити власника ПДн, контакти, юридичні документи."""

    # Власник ПДн
    owner_legal_form = models.CharField(
        'Правова форма', max_length=10, choices=OwnerLegalForm.choices, blank=True, default='',
        help_text='ФОП / ТОВ / інше — з виписки ЄДР.',
    )
    owner_legal_name = models.CharField(
        'Юридична назва', max_length=255, blank=True, default='',
        help_text='Повна назва з виписки ЄДР (для ФОП — ПІБ).',
    )
    owner_code = models.CharField(
        'ЄДРПОУ / РНОКПП', max_length=10, blank=True, default='', validators=[owner_code_validator],
        help_text='8 цифр (ЄДРПОУ) або 10 цифр (РНОКПП). Ті самі реквізити, що для мерчанта LiqPay.',
    )
    owner_address = models.TextField(
        'Адреса', blank=True, default='', help_text='Юридична адреса з виписки ЄДР.',
    )

    # Контакти
    support_email = models.EmailField('Email підтримки', blank=True, default='')
    privacy_email = models.EmailField(
        'Email для звернень щодо ПДн', blank=True, default='',
        help_text='Сюди суб\'єкти ПДн надсилають запити (доступ, видалення).',
    )
    phone = models.CharField('Телефон', max_length=32, blank=True, default='')
    # 8.6 (C8.1): баннер «не вносите предоплату»; пусто - баннер скрыт. ПРОВЕРИТЬ формулировку.
    prepayment_warning_text = models.TextField(
        'Текст банера «не вносьте передоплату»', blank=True,
        default='Не переказуйте передоплату чи «завдаток» продавцю, не побачивши авто та документи. '
                'Шахраї часто просять гроші наперед.',
    )
    # 9.6: advice to the reader of a chat message and next to a revealed phone. ПРОВЕРИТЬ формулювання.
    suspicious_phrases = models.TextField(
        'Підозрілі фрази в листуванні: по одній у рядку', blank=True,
        default='передоплат\nпредоплат\nзавдаток\nзавдатк\nзадаток\nаванс\nпереказ на карт\nскиньте на карт\n'
                'перекиньте на карт\nперевод на карт',
        help_text='Повідомлення співрозмовника з такою фразою отримує попередження, текст не змінюється. '
                  'Фраза шукається з початку слова. Порожньо — фрази не перевіряються (картки, месенджери '
                  'й посилання перевіряються завжди). Відвідувачам список не показується.',
    )
    card_request_phrases = models.TextField(
        'Фрази про дані картки та код із SMS: по одній у рядку', blank=True,
        default='номер карт\ncvv\ncvc\nкод із смс\nкод із sms\nкод з смс\nкод з sms\nкод из смс\nкод из sms',
        help_text='Окреме попередження «не повідомляйте CVV і код із SMS». Фраза шукається з початку слова. '
                  'Порожньо — фрази не перевіряються. Відвідувачам список не показується.',
    )
    phone_safety_note = models.TextField(
        'Порада під відкритим телефоном продавця', blank=True,
        default='Не переказуйте гроші й не повідомляйте дані картки чи код із SMS телефоном. '
                'Домовляйтеся про особистий огляд авто.',
        help_text='Порожньо — порада не показується.',
    )
    manager_contact = models.CharField(
        'Контакт менеджера', max_length=255, blank=True, default='',
        help_text='Показується клієнтам у кабінеті відстеження доставки.',
    )
    telegram_channel_url = models.URLField('Посилання на Telegram-канал', blank=True, default='')
    viber_url = models.CharField(
        'Посилання Viber', max_length=255, blank=True, default='', validators=[viber_url_validator],
        help_text='viber://… або https-посилання Viber. Порожньо — кнопок і посилань Viber на сайті немає.',
    )

    # 9.31: one line above every page.
    announcement_text = models.CharField(
        'Текст банера вгорі сайту', max_length=200, blank=True, default='',
        help_text='Одне-два речення, видно на всіх сторінках. Порожньо — банера немає.',
    )
    announcement_url = models.CharField(
        'Посилання банера', max_length=255, blank=True, default='', validators=[announcement_url_validator],
        help_text='Сторінка сайту (/calculator) або https://… Порожньо — банер без посилання.',
    )
    announcement_until = models.DateField(
        'Показувати банер до (включно)', null=True, blank=True, help_text='Порожньо — поки не приберете текст.',
    )

    # Партнер
    partner_name = models.CharField(
        'Назва партнера', max_length=255, blank=True, default='',
        help_text='Заповнити після підписання договору. Поки порожньо — згода на передачу даних партнеру неактивна.',
    )
    partner_legal_name = models.CharField(
        'Юрособа партнера', max_length=255, blank=True, default='',
        help_text='Для політики конфіденційності (отримувач даних).',
    )

    # 13.27: the wording is a lawyer's; empty = nothing is shown.
    partner_service_note = models.TextField(
        'Пояснення «послугу надає партнер» біля форми заявки', blank=True, default='',
        help_text='Текст погоджує юрист. Порожньо — блок біля форми на головній прихований.',
    )

    # ПДн і документи
    data_retention_years = models.PositiveSmallIntegerField(
        'Строк зберігання платіжних документів, років', null=True, blank=True,
        validators=[MinValueValidator(1)],
        help_text='Платіжні документи й знеособлені угоди. Цифру надає бухгалтер; до відповіді — порожньо.',
    )
    log_retention_days = models.PositiveIntegerField(
        'Строк зберігання журналів з IP, днів', default=90, validators=[MinValueValidator(1)],
    )
    account_deletion_grace_days = models.PositiveIntegerField(
        'Період скасування видалення акаунта, днів', default=14, validators=[MinValueValidator(1)],
    )
    legal_docs_approved = models.BooleanField(
        'Юридичні документи перевірено юристом', default=False,
        help_text='Поки не відмічено, на сторінках показується плашка «Шаблон».',
    )
    legal_docs_updated_at = models.DateField(
        'Дата редакції документів', null=True, blank=True, help_text='Одна дата для всіх документів.',
    )
    legal_docs_version = models.CharField(
        'Версія документів', max_length=32, blank=True, default='',
        help_text='Наприклад 2026-10-01. Змінюйте при кожній правці тексту.',
    )
    legal_docs_reconsent_required = models.BooleanField(
        'Потрібна повторна згода', default=False,
        help_text='Тільки якщо змінились категорії даних, цілі, отримувачі або строки зберігання.',
    )

    # 10.8: довіра. Порожньо = нічого не показується.
    about_text = models.TextField(
        'Текст сторінки "Про нас"', blank=True, default='',
        help_text='Звичайний текст, абзаци розділяйте порожнім рядком, HTML не підтримується. '
                  'Порожньо - сторінки й посилання на неї немає.',
    )
    lead_response_hours = models.PositiveSmallIntegerField(
        'Орієнтовний час відповіді на заявку, годин', null=True, blank=True,
        validators=[MinValueValidator(1)],
        help_text='Не обіцяйте те, чого не можете виконати; порожньо - строк не показується.',
    )
    lead_next_steps = models.TextField(
        'Що далі після заявки: по одному кроку в рядку', blank=True, default='',
        help_text='Показується на екрані після відправки заявки (до 6 кроків). Порожньо - блок прихований.',
    )
    # 10.29: поради «як перевірити авто» на картці оголошення C2C.
    listing_check_tips = models.TextField(
        'Поради «Як перевірити авто перед купівлею»: по одній пораді в рядку', blank=True, default='',
        help_text='Показуються на картці оголошення в розділі «Оголошення по Україні» (до 10 порад). '
                  'Порожньо - блок прихований. Тексти вносить власник.',
    )
    # 10.25: строк модерації оголошення C2C. Порожньо - строк не показується.
    listing_moderation_hours = models.PositiveSmallIntegerField(
        'Орієнтовний строк модерації оголошення, годин', null=True, blank=True,
        validators=[MinValueValidator(1)],
        help_text='Показується біля кнопки «Надіслати на модерацію». Не обіцяйте те, чого не можете '
                  'виконати; порожньо - строк не показується.',
    )

    # 13.18: feed of local listings on the home page; empty = no feed.
    home_listings_min = models.PositiveSmallIntegerField(
        'Показувати свіжі оголошення на головній від кількості', null=True, blank=True,
        validators=[MinValueValidator(1)],
        help_text='Стрічка на головній з\'являється, коли в каталозі не менше стільки справжніх (не [DEMO]) '
                  'оголошень. Порожньо — стрічки немає.',
    )

    # 4.3a (Q9, F6): настройки жизненного цикла объявлений. Пусто - значение по умолчанию из .env
    # (LOCAL_LISTING_EXPIRY_WARN_DAYS, LISTING_EXPIRY_REMIND_ON_DAY, LOCAL_LISTING_SOLD_NOINDEX_DAYS).
    listing_expiry_warn_days = models.PositiveSmallIntegerField(
        'За скільки днів нагадувати про кінець строку оголошення', null=True, blank=True,
        help_text='Порожньо - значення з налаштувань сервера (за замовчуванням 3). 0 - не нагадувати заздалегідь.',
    )
    listing_expiry_remind_on_day = models.BooleanField(
        'Нагадувати в день завершення строку', null=True, blank=True,
        help_text='Порожньо - значення з налаштувань сервера (за замовчуванням так).',
    )
    listing_sold_noindex_days = models.PositiveSmallIntegerField(
        'Через скільки днів після продажу сховати сторінку «Продано» від пошуковиків', null=True, blank=True,
        help_text='Порожньо - значення з налаштувань сервера (за замовчуванням 90).',
    )

    updated_at = models.DateTimeField('Оновлено', auto_now=True)

    class Meta:
        verbose_name = 'Налаштування сайту'
        verbose_name_plural = 'Налаштування сайту'

    def __str__(self):
        return 'Налаштування сайту'

    @property
    def deletion_outruns_email_undo(self) -> bool:
        """An account erased sooner could not be taken back by its previous address (9.15)."""
        days = self.account_deletion_grace_days
        return days is not None and days < settings.EMAIL_CHANGE_UNDO_DAYS

    def clean(self):
        super().clean()
        if self.deletion_outruns_email_undo:
            raise ValidationError({'account_deletion_grace_days': (
                f'Не менше {settings.EMAIL_CHANGE_UNDO_DAYS} днів: стільки попередня адреса може повернути акаунт '
                'після зміни email.'
            )})

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def current_announcement(self) -> str:
        until = self.announcement_until
        return self.announcement_text.strip() if until is None or timezone.localdate() <= until else ''

    @property
    def owner_configured(self) -> bool:
        return all([self.owner_legal_form, self.owner_legal_name, self.owner_code, self.owner_address])


class SectionPause(models.Model):
    """A section an administrator has switched off for now (9.36); the row exists while it is off.

    Read through core/switches.py, changed only through site_settings/sections.py: who and when is in the audit log.
    """

    flag = models.CharField('Змінна розділу', max_length=60, primary_key=True)
    reason = models.CharField('Причина', max_length=300)
    created_at = models.DateTimeField('Вимкнено', auto_now_add=True)

    class Meta:
        verbose_name = 'Вимкнений розділ'
        verbose_name_plural = 'Вимкнені розділи'

    def __str__(self):
        return self.flag
