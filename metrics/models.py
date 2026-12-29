from django.db import models


class MetricKey(models.TextChoices):
    """Counter keys. A new key is one line (8.8 and stage 9 extend the list)."""
    CALCULATOR_VISIT = 'calculator_visit', 'Візит калькулятора'
    LANDING_VISIT = 'landing_visit', 'Візит лендингу'
    CALCULATION = 'calculation', 'Розрахунок'
    LEAD = 'lead', 'Заявка'
    REGISTRATION = 'registration', 'Реєстрація'
    LISTING_SUBMITTED = 'listing_submitted', 'Подано оголошення'
    PHONE_VIEW = 'phone_view', 'Показ телефону'
    MOBILE_BAR_CLICK = 'mobile_bar_click', 'Клік по мобільній панелі'
    LEAD_FORM_START = 'lead_form_start', 'Початок заповнення форми заявки'
    LEAD_SUBMIT_ERROR = 'lead_submit_error', 'Помилка відправки заявки'
    HOME_VISIT = 'home_visit', 'Візит головної'
    HOME_CTA_HERO = 'home_cta_hero', 'Головна: клік hero'
    HOME_CTA_DIRECTIONS = 'home_cta_directions', 'Головна: клік по напрямках'
    HOME_CTA_MODELS = 'home_cta_models', 'Головна: клік по моделях'
    TELEGRAM_CLICK = 'telegram_click', 'Клік на Telegram (бот/канал)'
    FAVORITE_ADDED = 'favorite_added', 'Додано в обране'
    VIBER_CLICK = 'viber_click', 'Клік на Viber'
    AI_BOT_VISIT = 'ai_bot_visit', 'Візит ШІ-бота'
    AI_REFERRAL = 'ai_referral', 'Перехід з ChatGPT/Perplexity'


class DailyMetric(models.Model):
    """Counter per day and key. No user, no IP, no URL, no other identifiers (brief §3)."""
    date = models.DateField('Дата', db_index=True)
    key = models.CharField('Ключ', max_length=40, choices=MetricKey.choices)
    value = models.BigIntegerField('Значення', default=0)

    class Meta:
        verbose_name = 'Щоденна метрика'
        verbose_name_plural = 'Щоденні метрики'
        ordering = ['-date', 'key']
        constraints = [
            models.UniqueConstraint(fields=['date', 'key'], name='uniq_dailymetric_date_key'),
        ]

    def __str__(self):
        return f'{self.date} {self.key}: {self.value}'
