import os
import time

from celery import Celery
from celery.signals import beat_init, before_task_publish, worker_process_init

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')

app = Celery('autoforyou')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()
# Not imported in AppConfig.ready(): it loads aiogram (about 130 MB) into every process, the web workers included.
app.autodiscover_tasks(['telegram_bot'], related_name='ad_tasks')


# Error monitoring (7.6): in every worker process and in beat. Empty SENTRY_DSN - disabled.
@worker_process_init.connect
def _init_monitoring_worker(**kwargs):
    from core.monitoring import init_monitoring
    init_monitoring('celery')


@beat_init.connect
def _init_monitoring_beat(**kwargs):
    from core.monitoring import init_monitoring
    init_monitoring('celery')


# Beat catches up on a job missed while the machine was off, but only from the saved time of its last run. A job
# that has never run has none, so on a machine that is off at 3-4 a.m. the night jobs (erasing accounts among them)
# would never start.
@beat_init.connect
def _give_new_jobs_a_starting_point(**kwargs):
    from django.utils import timezone
    from django_celery_beat.models import PeriodicTask
    # Enabled ones only: a job switched on months later must not count as missed all that time.
    PeriodicTask.objects.filter(enabled=True, last_run_at__isnull=True).update(last_run_at=timezone.now())


# The watchdog measures its own wait in the queue (9.34). Connected here: beat publishes it.
@before_task_publish.connect(sender='core.tasks.run_watchdog')
def _stamp_enqueue_time(headers=None, **kwargs):
    headers['enqueued_at'] = time.time()
