"""Audit log of moderator and administrator actions (task 1.13, Q10).

Append-only: a record cannot be changed or deleted, neither via save()/delete() nor via
queryset.update()/delete() of the `objects` manager. The only deletion path is purge_audit_log
by retention period (via `_base_manager`). Personal data (email, phone, name) is not written to the log:
the user is referenced via FK and a numeric id snapshot; `target_repr` looks like `customuser#45`.
"""
from django.conf import settings
from django.db import models


class AuditAction(models.TextChoices):
    LISTING_APPROVE = 'listing.approve', 'Оголошення схвалено'
    LISTING_REJECT = 'listing.reject', 'Оголошення відхилено'
    LISTING_HIDE = 'listing.hide', 'Оголошення сховано'
    LISTING_BLOCK = 'listing.block', 'Оголошення заблоковано'
    LISTING_UNBLOCK = 'listing.unblock', 'Оголошення розблоковано'
    LISTING_REGISTRY_CHECK = 'listing.registry_check', 'Авто перевірено в реєстрі'
    ADMIN_CODE_ISSUED = 'admin.code_issued', 'Видано код входу в адмінку з сервера'
    REPORT_DISMISS = 'report.dismiss', 'Скаргу відхилено'
    REPORT_REVIEW = 'report.review', 'Скаргу розглянуто'
    REPORT_DIALOGUE_VIEW = 'report.dialogue_view', 'Відкрито діалог за скаргою'
    USER_ANONYMIZE = 'user.anonymize', 'Акаунт анонімізовано'
    USER_WARN = 'user.warn', 'Користувача попереджено'
    USER_AVATAR_REMOVE = 'user.avatar_remove', 'Фото профілю прибрано'
    USER_BLOCK = 'user.block', 'Користувача заблоковано'
    USER_UNBLOCK = 'user.unblock', 'Користувача розблоковано'
    USER_BLOCK_TERM = 'user.block_term', 'Строк блокування змінено'
    USER_KEEP_DISABLED = 'user.keep_disabled', 'Акаунт не вмикати після блокування'
    USER_ROLE_ASSIGN = 'user.role_assign', 'Роль призначено'
    USER_ROLE_REVOKE = 'user.role_revoke', 'Роль знято'
    USER_PARTNER_ASSIGN = 'user.partner_assign', 'Позначку партнера надано'
    USER_PARTNER_REVOKE = 'user.partner_revoke', 'Позначку партнера знято'
    DEALER_PLAN_GRANT = 'dealer.plan_grant', 'Пакет дилера видано'
    DEALER_PLAN_END = 'dealer.plan_end', 'Пакет дилера завершено'
    DEALER_FEED_CHANGE = 'dealer.feed_change', 'Файл дилера для оновлення змінено'
    USER_PHONE_RESET = 'user.phone_reset', 'Підтвердження телефону скинуто'
    USER_EMAIL_CHANGE = 'user.email_change', 'Email змінено'
    USER_EMAIL_RESTORE = 'user.email_restore', 'Email повернуто'
    USER_IDENTITY_LINK = 'user.identity_link', 'Спосіб входу підключено'
    USER_IDENTITY_UNLINK = 'user.identity_unlink', 'Спосіб входу відключено'
    USER_TELEGRAM_LINK = 'user.telegram_link', 'Telegram прив\'язано'
    SETTINGS_CHANGE = 'settings.change', 'Налаштування змінено'
    SECTION_PAUSE = 'section.pause', 'Розділ сайту вимкнено'
    SECTION_RESUME = 'section.resume', 'Розділ сайту повернуто'
    COMMISSION_CHANGE = 'commission.change', 'Облік комісії змінено'
    AUDIT_PURGE = 'audit.purge', 'Очищення журналу за терміном'
    TASK_RETRY = 'task.retry', 'Невдале завдання запущено повторно'
    PAYMENTS_EXPORT = 'payments.export', 'Платежі вивантажено в CSV'
    INSTAGRAM_PUBLISH = 'instagram.publish', 'Instagram: запит на публікацію'
    INSTAGRAM_REMOVE = 'instagram.remove', 'Instagram: запит на видалення'
    INSTAGRAM_RESOLVE = 'instagram.resolve', 'Instagram: пост перевірено вручну'
    OPEN_REQUEST_HIDE = 'open_request.hide', 'Заявку в стрічці приховано'
    OPEN_REQUEST_UNHIDE = 'open_request.unhide', 'Заявку повернуто в стрічку'
    LEAD_ASSIGN = 'lead.assign', 'Відповідального за заявку змінено'
    LEAD_ERASE = 'lead.erase', 'Дані заявки стерто'
    DEAL_ACTUAL_SAVE = 'deal_actual.save', 'Фактичні витрати угоди змінено'
    JOB_CONFIRMATION_VOID = 'service_request.void_confirmation', 'Підтвердження виконаної роботи скасовано'


class ImmutableAuditLog(Exception):
    """Attempt to change or delete an audit log record."""


class AuditLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableAuditLog('Журнал аудиту не змінюється.')

    def delete(self):
        raise ImmutableAuditLog('Журнал аудиту не видаляється (лише purge_audit_log за терміном).')


class AuditLog(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name='Час')
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Автор',
    )
    actor_id_snapshot = models.PositiveBigIntegerField(null=True, blank=True, verbose_name='ID автора (знімок)')
    actor_role_snapshot = models.CharField(max_length=20, blank=True, verbose_name='Роль автора (знімок)')
    action = models.CharField(max_length=40, choices=AuditAction.choices, db_index=True, verbose_name='Дія')
    target_type = models.CharField(max_length=60, blank=True, verbose_name="Тип об'єкта")
    target_id = models.CharField(max_length=64, blank=True, verbose_name="ID об'єкта")
    target_repr = models.CharField(max_length=80, blank=True, verbose_name="Об'єкт")
    reason = models.TextField(blank=True, verbose_name='Причина')
    before = models.JSONField(null=True, blank=True, verbose_name='До')
    after = models.JSONField(null=True, blank=True, verbose_name='Після')
    ip_hash = models.CharField(max_length=64, blank=True, verbose_name='Хеш IP')

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at', '-pk']
        verbose_name = 'Запис журналу аудиту'
        verbose_name_plural = 'Журнал аудиту'
        indexes = [models.Index(fields=['target_type', 'target_id'], name='audit_target_idx')]

    def __str__(self):
        return f'{self.get_action_display()} {self.target_repr}'.strip()

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ImmutableAuditLog('Журнал аудиту не змінюється.')
        kwargs['force_insert'] = True
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableAuditLog('Журнал аудиту не видаляється (лише purge_audit_log за терміном).')
