import logging

from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.template.response import TemplateResponse
from kombu.exceptions import OperationalError

from core.admin_actions import has_own_page

from . import retry
from .models import FailedTask

logger = logging.getLogger(__name__)


@admin.register(FailedTask)
class FailedTaskAdmin(admin.ModelAdmin):
    """Read-only, admin role only; the «retry» action (9.35) also needs the retry_failedtask permission."""
    list_display = ('failed_at', 'task_name', 'exception_class', 'retries', 'queue', 'retried_at')
    list_filter = ('task_name', 'failed_at', ('retried_at', admin.EmptyFieldListFilter))
    search_fields = ('task_name',)
    date_hierarchy = 'failed_at'
    readonly_fields = ('task_name', 'task_id', 'failed_at', 'retries', 'exception_class', 'error', 'args',
                       'kwargs', 'queue', 'retried_at')
    actions = ['retry_tasks']

    def _is_admin(self, request):
        return bool(request.user.is_active and request.user.is_admin_role)

    def has_module_permission(self, request):
        return self._is_admin(request)

    def has_view_permission(self, request, obj=None):
        return self._is_admin(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_retry_permission(self, request):
        return self._is_admin(request) and request.user.has_perm('task_ledger.retry_failedtask')

    @has_own_page
    @admin.action(permissions=['retry'], description='Повторити вибрані завдання')
    def retry_tasks(self, request, queryset):
        if 'apply' not in request.POST:
            return self._confirm_retry(request, queryset)
        done = 0
        for failed in queryset:
            reason = retry.refusal_reason(failed)
            if reason is None:
                try:
                    if retry.retry(failed, request.user, request):
                        done += 1
                        continue
                    reason = 'вже запускалося повторно'
                except (OperationalError, OSError) as exc:
                    # Every next publish would wait for the same broker: stop here.
                    logger.warning('task retry: broker unavailable (%s)', type(exc).__name__)
                    self.message_user(
                        request, f'Брокер недоступний ({type(exc).__name__}), решту завдань не запускали.',
                        messages.ERROR)
                    break
                except Exception as exc:  # the task failed again (eager mode)
                    logger.warning('task retry: enqueue failed (%s)', type(exc).__name__)
                    reason = f'не вдалося поставити в чергу ({type(exc).__name__})'
            self.message_user(request, f'#{failed.pk} {failed.task_name}: {reason}.', messages.WARNING)
        if done:
            self.message_user(request, f'Поставлено в чергу: {done}.', messages.SUCCESS)

    def _confirm_retry(self, request, queryset):
        rows = list(queryset)
        context = {
            **self.admin_site.each_context(request),
            'title': 'Повторити завдання',
            'objects': rows,
            'deletes_data': any(row.task_name in retry.DELETING_TASKS for row in rows),
            'opts': self.model._meta,
            'action_checkbox_name': helpers.ACTION_CHECKBOX_NAME,
        }
        return TemplateResponse(request, 'admin/task_ledger/retry_confirm.html', context)
