"""Final failure of a Celery task -> FailedTask and an event to monitoring (task 8.9).

task_failure arrives once: after the retries are exhausted (intermediate ones give task_retry).
The handler never raises: a write error is only logged (without the task arguments).
"""
import logging

from celery.signals import task_failure

from core.monitoring import capture_message

logger = logging.getLogger(__name__)


def _param_names(sender) -> list:
    """The task parameter names (without self) - so that positional ids get into the sanitize allowlist."""
    try:
        import inspect
        positional = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        return [n for n, p in inspect.signature(sender.run).parameters.items() if p.kind in positional]
    except Exception:
        return []


@task_failure.connect
def record_failed_task(sender=None, task_id=None, exception=None, args=None, kwargs=None, **extra):
    task_name, retries, exception_class = 'unknown', 0, ''
    try:
        task_name = str(getattr(sender, 'name', None) or sender)
        request = getattr(sender, 'request', None)
        retries = int(getattr(request, 'retries', 0) or 0)
        delivery = getattr(request, 'delivery_info', None) or {}
        exception_class = type(exception).__name__ if exception is not None else ''
        from .models import FailedTask
        from .sanitize import safe_args, safe_error, safe_kwargs

        FailedTask.objects.create(
            task_name=task_name[:200], task_id=str(task_id or '')[:64], retries=retries,
            exception_class=exception_class[:200], error=safe_error(exception) if exception is not None else '',
            args=safe_args(args, _param_names(sender)), kwargs=safe_kwargs(kwargs),
            queue=str(delivery.get('routing_key') or '')[:100],
        )
    except Exception:
        logger.exception('Failed to write FailedTask for %s', task_name)
    try:
        capture_message(
            f'Celery task failed: {task_name}', level='error',
            extra={'task_name': task_name, 'task_id': str(task_id or ''), 'retries': retries,
                   'exception_class': exception_class},
        )
    except Exception:
        logger.exception('Failed to send the failure %s to monitoring', task_name)
