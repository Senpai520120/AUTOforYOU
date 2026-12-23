from django.conf import settings
from django.db import models

TEXT_MAX_LENGTH = 2000


class MessageTopic(models.TextChoices):
    IMPORT = 'import', 'Пригін авто'
    LISTING = 'listing', 'Оголошення на сайті'
    SITE = 'site', 'Робота сайту'
    PERSONAL_DATA = 'personal_data', 'Персональні дані'
    OTHER = 'other', 'Інше'


class MessageStatus(models.TextChoices):
    NEW = 'new', 'Нове'
    ANSWERED = 'answered', 'Відповіли'
    CLOSED = 'closed', 'Закрите'


class ContactMessage(models.Model):
    """A message from the form on /contacts (9.37). Personal data: read in the admin only."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='contact_messages', verbose_name='Користувач',
    )
    name = models.CharField('Ім\'я', max_length=100, blank=True, default='')
    reply_to = models.CharField('Куди відповісти', max_length=254, help_text='Email або телефон.')
    topic = models.CharField('Тема', max_length=20, choices=MessageTopic.choices)
    text = models.TextField('Текст', max_length=TEXT_MAX_LENGTH)
    status = models.CharField(
        'Статус', max_length=10, choices=MessageStatus.choices, default=MessageStatus.NEW, db_index=True,
    )
    consent_at = models.DateTimeField('Згода на обробку даних')
    consent_doc_version = models.CharField('Версія документів', max_length=32, blank=True, default='')
    created_at = models.DateTimeField('Надіслано', auto_now_add=True, db_index=True)
    # When the owner's alert channel was told about the message; empty - still waiting for a notification.
    announced_at = models.DateTimeField(null=True, blank=True, editable=False, db_index=True)

    class Meta:
        verbose_name = 'Звернення'
        verbose_name_plural = 'Звернення'
        ordering = ['-created_at', '-pk']

    def __str__(self):
        # The admin log stores this text and outlives the message: no personal data here.
        return f'Звернення №{self.pk}'
